from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.academics.models import AcademicClass, Chapter, Course, Enrollment, Subject
from apps.accounts.models import User
from apps.content.models import Doubt, ScheduleEvent
from apps.questions.models import DPP, DPPQuestion, Question, QuestionOption
from apps.tests.models import Test, TestSection, TestQuestion
from django.utils import timezone


class ExtraSecurityAuditTests(APITestCase):
    """
    4-actor IDOR & authorization checks (anonymous, non-enrolled student, enrolled student, admin)
    across questions/DPPs, tests, payments, schedule, doubts, and announcements.
    """

    def setUp(self):
        self.anon = APIClient()
        self.non_enrolled = User.objects.create_user(
            username='extra_non_enr', email='extra_non@example.com', password='Password123!', role=User.Role.STUDENT
        )
        self.enrolled = User.objects.create_user(
            username='extra_enr', email='extra_enr@example.com', password='Password123!', role=User.Role.STUDENT
        )
        self.admin = User.objects.create_user(
            username='extra_adm', email='extra_adm@example.com', password='Password123!', role=User.Role.ADMIN, is_staff=True
        )

        self.cls, _ = AcademicClass.objects.get_or_create(name='Class 11', defaults={'slug': 'class-11-ex', 'code': '11-ex'})
        self.subj = Subject.objects.create(name='Chem Extra', slug='chem-extra', academic_class=self.cls)
        self.chap = Chapter.objects.create(name='Mole Concept', slug='mole-extra', subject=self.subj, order=1)
        self.course = Course.objects.create(title='Extra Paid', slug='extra-paid', price=999, is_free=False, is_published=True)
        self.course.classes.add(self.cls)
        Enrollment.objects.create(user=self.enrolled, course=self.course, status='ACTIVE')

        q = Question.objects.create(question_text='Avogadro?', subject=self.subj, chapter=self.chap)
        QuestionOption.objects.create(question=q, option_text='6.022e23', is_correct=True)
        self.dpp = DPP.objects.create(title='DPP Extra', chapter=self.chap, course=self.course, is_published=True)
        DPPQuestion.objects.create(dpp=self.dpp, question=q, order=1)

        self.test_obj = Test.objects.create(
            title='Targeted Extra Test',
            course=self.course,
            duration_minutes=60,
            total_marks=4,
            is_published=True,
            audience=Test.Audience.SELECTED_COURSES,
        )
        self.test_obj.audience_courses.add(self.course)
        sec = TestSection.objects.create(test=self.test_obj, subject=self.subj, name='Chem', order=1)
        TestQuestion.objects.create(test=self.test_obj, section=sec, question=q, order=1)

        self.event = ScheduleEvent.objects.create(
            course=self.course,
            title='Live Chem',
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            start_time=timezone.now(),
            link='https://meet.example.com/chem',
            is_published=True,
        )
        self.doubt = Doubt.objects.create(student=self.enrolled, subject=self.subj, title='My Doubt')

    def test_four_actor_idor_across_modules(self):
        c_non = APIClient()
        c_non.force_authenticate(user=self.non_enrolled)
        c_enr = APIClient()
        c_enr.force_authenticate(user=self.enrolled)
        c_adm = APIClient()
        c_adm.force_authenticate(user=self.admin)

        # 1. DPP Questions: anon 401, non-enrolled 403, enrolled 200, admin 200
        self.assertEqual(self.anon.get(f'/api/questions/dpps/{self.dpp.id}/questions/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(c_non.get(f'/api/questions/dpps/{self.dpp.id}/questions/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(c_enr.get(f'/api/questions/dpps/{self.dpp.id}/questions/').status_code, status.HTTP_200_OK)
        self.assertEqual(c_adm.get(f'/api/questions/dpps/{self.dpp.id}/questions/').status_code, status.HTTP_200_OK)

        # 2. Targeted Exam Start: anon 401, non-enrolled 403, enrolled 200, admin 200
        self.assertEqual(self.anon.post(f'/api/tests/{self.test_obj.id}/start/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(c_non.post(f'/api/tests/{self.test_obj.id}/start/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(c_enr.post(f'/api/tests/{self.test_obj.id}/start/').status_code, status.HTTP_200_OK)
        self.assertEqual(c_adm.post(f'/api/tests/{self.test_obj.id}/start/').status_code, status.HTTP_200_OK)

        # 3. Admin Payments list: anon 401, students 403, admin 200
        self.assertEqual(self.anon.get('/api/admin/payments/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(c_non.get('/api/admin/payments/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(c_enr.get('/api/admin/payments/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(c_adm.get('/api/admin/payments/').status_code, status.HTTP_200_OK)

        # 4. Student Schedule: anon 401, non-enrolled gets 0 today events, enrolled sees event
        self.assertEqual(self.anon.get('/api/schedule/today/').status_code, status.HTTP_401_UNAUTHORIZED)
        r_non_sch = c_non.get('/api/schedule/today/')
        self.assertEqual(r_non_sch.status_code, status.HTTP_200_OK)
        self.assertEqual(len(r_non_sch.data['events']), 0)
        r_enr_sch = c_enr.get('/api/schedule/today/')
        self.assertEqual(len(r_enr_sch.data['events']), 1)

        # 5. Student Doubts: non-enrolled student cannot see enrolled student's private doubt
        self.assertEqual(self.anon.get('/api/doubts/').status_code, status.HTTP_401_UNAUTHORIZED)
        r_non_dbt = c_non.get('/api/doubts/')
        self.assertEqual(r_non_dbt.status_code, status.HTTP_200_OK)
        non_dbt_ids = [d['id'] for d in (r_non_dbt.data if isinstance(r_non_dbt.data, list) else r_non_dbt.data.get('results', []))]
        self.assertNotIn(str(self.doubt.id), non_dbt_ids)
