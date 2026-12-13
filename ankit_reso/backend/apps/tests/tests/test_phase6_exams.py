from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import Course, Enrollment, get_or_create_academic_class
from apps.accounts.models import User
from apps.tests.analysis import recompute_test_ranks_and_percentiles
from apps.tests.models import Test, TestAttempt


class Phase6ExamsAudienceExpiryDeleteRankTests(TestCase):
    def setUp(self):
        self.cls, _ = get_or_create_academic_class('Class 12', slug='class-12', code='class12')
        self.course_a = Course.objects.create(title='Exam Course A', slug='exam-course-a', price=0, is_published=True)
        self.course_a.classes.add(self.cls)

        self.student_in = User.objects.create_user(
            username='exam_in', email='exam_in@example.com', password='Password123!', role=User.Role.STUDENT
        )
        Enrollment.objects.create(user=self.student_in, course=self.course_a, status='ACTIVE')

        self.student_out = User.objects.create_user(
            username='exam_out', email='exam_out@example.com', password='Password123!', role=User.Role.STUDENT
        )
        self.admin = User.objects.create_user(
            username='exam_admin', email='exam_admin@example.com', password='Password123!', role=User.Role.ADMIN, is_staff=True
        )
        self.client = APIClient()

    def test_audience_scoping_and_expiry_enforcement(self):
        # Course-scoped live test
        t_course = Test.objects.create(
            title='Course A Only Exam',
            audience=Test.Audience.SELECTED_COURSES,
            is_published=True,
            duration_minutes=60,
        )
        t_course.audience_courses.add(self.course_a)

        # Expired all-student test
        t_expired = Test.objects.create(
            title='Expired Exam',
            audience=Test.Audience.ALL_LOGGED_IN,
            is_published=True,
            end_time=timezone.now() - timedelta(hours=1),
            duration_minutes=60,
        )

        # Outsider cannot start course-scoped test
        self.client.force_authenticate(user=self.student_out)
        res_out = self.client.post(f'/api/tests/{t_course.id}/start/')
        self.assertEqual(res_out.status_code, status.HTTP_403_FORBIDDEN)

        # Neither student can start expired test
        res_exp = self.client.post(f'/api/tests/{t_expired.id}/start/')
        self.assertEqual(res_exp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('expired', str(res_exp.data).lower())

        # Expired test excluded from status=available
        res_avail = self.client.get('/api/tests/?status=available')
        titles = [item['title'] for item in res_avail.data] if isinstance(res_avail.data, list) else [item['title'] for item in res_avail.data.get('results', [])]
        self.assertNotIn('Expired Exam', titles)
        self.assertNotIn('Course A Only Exam', titles)

        # Enrolled student CAN start course-scoped test
        self.client.force_authenticate(user=self.student_in)
        res_in = self.client.post(f'/api/tests/{t_course.id}/start/')
        self.assertEqual(res_in.status_code, status.HTTP_200_OK)

    def test_admin_delete_exam_with_attempts_soft_deletes_and_preserves_results(self):
        test_obj = Test.objects.create(
            title='Attempted Exam',
            audience=Test.Audience.ALL_LOGGED_IN,
            is_published=True,
            duration_minutes=60,
        )
        att = TestAttempt.objects.create(
            test=test_obj,
            user=self.student_in,
            status=TestAttempt.Status.SUBMITTED,
            score=180,
        )

        self.client.force_authenticate(user=self.admin)
        res_del = self.client.delete(f'/api/admin-panel/tests/{test_obj.id}/')
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertTrue(res_del.data.get('soft_deleted'))

        test_obj.refresh_from_db()
        self.assertTrue(test_obj.is_deleted)
        self.assertFalse(test_obj.is_published)
        self.assertIsNotNone(test_obj.deleted_at)
        self.assertTrue(TestAttempt.objects.filter(id=att.id).exists())

        # Student cannot start deleted test anymore
        self.client.force_authenticate(user=self.student_out)
        self.assertEqual(self.client.post(f'/api/tests/{test_obj.id}/start/').status_code, status.HTTP_404_NOT_FOUND)

    def test_rank_and_percentile_ties_and_ordering(self):
        test_obj = Test.objects.create(title='Rank Test', is_published=True, duration_minutes=60)
        a1 = TestAttempt.objects.create(test=test_obj, user=self.student_in, status=TestAttempt.Status.SUBMITTED, score=200, time_taken_seconds=100)
        a2 = TestAttempt.objects.create(test=test_obj, user=self.student_out, status=TestAttempt.Status.SUBMITTED, score=200, time_taken_seconds=120)
        a3 = TestAttempt.objects.create(test=test_obj, user=self.admin, status=TestAttempt.Status.SUBMITTED, score=100, time_taken_seconds=90)

        recompute_test_ranks_and_percentiles(test_obj)
        a1.refresh_from_db()
        a2.refresh_from_db()
        a3.refresh_from_db()

        self.assertEqual(a1.rank, 1)
        self.assertEqual(a2.rank, 1)
        self.assertEqual(a3.rank, 3)
        self.assertGreater(a1.percentile, a3.percentile)
        self.assertEqual(float(a3.percentile), 0.0)
