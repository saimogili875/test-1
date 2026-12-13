from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import (
    Course,
    CourseChapter,
    Subject,
    Chapter,
    get_or_create_academic_class,
)
from apps.content.models import ScheduleEvent
from apps.coursecontent.models import Asset, ContentItem, CourseSection
from apps.questions.models import DPP, Question
from apps.tests.models import Test

User = get_user_model()


class Phase3AdminWorkspaceAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='p3_admin',
            email='p3_admin@example.com',
            password='Password123!',
            role=User.Role.ADMIN,
        )
        self.student = User.objects.create_user(
            username='p3_student',
            email='p3_student@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.client.force_authenticate(user=self.admin)

        self.cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        self.subj = Subject.objects.create(academic_class=self.cls11, name='P3 Physics', slug='p3-physics')
        self.chap = Chapter.objects.create(subject=self.subj, name='P3 Gravitation', slug='p3-gravitation')
        self.course = Course.objects.create(title='P3 Course', slug='p3-course', price=0, is_published=True)
        self.course.classes.add(self.cls11)
        self.course.subjects.add(self.subj)

        self.question = Question.objects.create(
            subject=self.subj,
            chapter=self.chap,
            question_text='What is escape velocity on Earth?',
            difficulty=Question.Difficulty.EASY,
        )
        self.dpp = DPP.objects.create(
            course=self.course,
            chapter=self.chap,
            dpp_number=1,
            title='Gravitation DPP 1',
            is_published=True,
        )
        self.test = Test.objects.create(
            title='Gravitation Mini Exam',
            test_type=Test.TestType.MOCK,
            duration_minutes=60,
            total_marks=100,
            is_published=True,
        )
        self.pdf_asset = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key='courses/modules/p3_gravitation.pdf',
            original_filename='p3_gravitation.pdf',
            size_bytes=2048,
            content_type='application/pdf',
            sha256='9' * 64,
        )

    def test_question_add_to_dpp_and_add_to_exam_actions(self):
        res_dpp = self.client.post(
            f'/api/admin-panel/questions/{self.question.id}/add-to-dpp/',
            {'dpp_id': str(self.dpp.id)},
            format='json',
        )
        self.assertEqual(res_dpp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_dpp.data['question_count'], 1)

        # Duplicate attach is idempotent
        res_dpp_dup = self.client.post(
            f'/api/admin-panel/questions/{self.question.id}/add-to-dpp/',
            {'dpp_id': str(self.dpp.id)},
            format='json',
        )
        self.assertEqual(res_dpp_dup.status_code, status.HTTP_200_OK)
        self.assertEqual(res_dpp_dup.data['status'], 'already_present')

        res_exam = self.client.post(
            f'/api/admin-panel/questions/{self.question.id}/add-to-exam/',
            {'test_id': str(self.test.id)},
            format='json',
        )
        self.assertEqual(res_exam.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_exam.data['question_count'], 1)

    def test_content_item_auto_creates_section_and_course_chapter_for_modules_and_short_notes(self):
        res_mod = self.client.post(
            '/api/course-content/admin/items/',
            {
                'course': str(self.course.id),
                'section_type': 'MODULES',
                'subject': self.subj.id,
                'chapter': str(self.chap.id),
                'title': 'Gravitation Module 1',
                'pdf_asset': str(self.pdf_asset.id),
                'is_published': True,
            },
            format='json',
        )
        self.assertEqual(res_mod.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_mod.data['resolved_section_type'], 'MODULES')
        self.assertEqual(res_mod.data['viewer_mode'], 'STRONG')
        self.assertTrue(CourseSection.objects.filter(course=self.course, section_type='MODULES').exists())
        self.assertTrue(CourseChapter.objects.filter(course=self.course, chapter=self.chap).exists())

    def test_schedule_event_can_target_student_without_course(self):
        now = timezone.now()
        res = self.client.post(
            '/api/admin-panel/schedule/',
            {
                'student': str(self.student.id),
                'event_type': ScheduleEvent.EventType.PRACTICE_DEADLINE,
                'title': 'Personal DPP Revision',
                'dpp': str(self.dpp.id),
                'start_time': now.isoformat(),
                'end_time': (now + timedelta(hours=1)).isoformat(),
                'is_published': True,
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(res.data['course'])
        self.assertEqual(str(res.data['student']), str(self.student.id))
