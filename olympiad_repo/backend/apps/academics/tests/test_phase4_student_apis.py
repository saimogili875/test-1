from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import (
    Chapter,
    Course,
    CourseChapter,
    Enrollment,
    Lecture,
    Subject,
    get_or_create_academic_class,
)
from apps.content.models import Video
from apps.coursecontent.models import Asset, ContentItem, CourseSection
from apps.questions.models import DPP
from apps.tests.models import Test

User = get_user_model()


class Phase4StudentCourseAndExamTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.enrolled_student = User.objects.create_user(
            username='p4_enrolled',
            email='p4_enrolled@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.other_student = User.objects.create_user(
            username='p4_other',
            email='p4_other@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )

        self.cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        self.subj = Subject.objects.create(academic_class=self.cls11, name='P4 Chemistry', slug='p4-chemistry')
        self.chap = Chapter.objects.create(subject=self.subj, name='P4 Atomic Structure', slug='p4-atomic')
        self.course = Course.objects.create(
            title='P4 JEE Comprehensive',
            slug='p4-jee-comprehensive',
            price=2499,
            is_published=True,
        )
        self.course.classes.add(self.cls11)
        self.course.subjects.add(self.subj)
        CourseChapter.objects.create(course=self.course, chapter=self.chap, order=1)

        Enrollment.objects.create(user=self.enrolled_student, course=self.course, status='ACTIVE')

        self.pdf_asset = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key='courses/modules/p4_atomic.pdf',
            original_filename='p4_atomic.pdf',
            size_bytes=4096,
            content_type='application/pdf',
            sha256='8' * 64,
        )
        self.mod_section = CourseSection.objects.create(
            course=self.course, section_type='MODULES', title='Modules', order=1, is_published=True
        )
        self.notes_section = CourseSection.objects.create(
            course=self.course, section_type='SHORT_NOTES', title='Short Notes', order=2, is_published=True
        )
        ContentItem.objects.create(
            course=self.course,
            section=self.mod_section,
            subject=self.subj,
            chapter=self.chap,
            title='Atomic Module 1',
            pdf_asset=self.pdf_asset,
            is_published=True,
        )
        ContentItem.objects.create(
            course=self.course,
            section=self.notes_section,
            subject=self.subj,
            chapter=self.chap,
            title='Atomic Formula Short Notes',
            pdf_asset=self.pdf_asset,
            is_published=True,
        )
        video = Video.objects.create(
            title='Bohr Model',
            video_source_type=Video.VideoSourceType.YOUTUBE,
            youtube_video_id='dQw4w9WgXcQ',
            status=Video.Status.READY,
            is_published=True,
        )
        Lecture.objects.create(
            course=self.course,
            chapter=self.chap,
            lecture_number=1,
            title='Bohr Atomic Model',
            video=video,
            is_published=True,
        )
        DPP.objects.create(
            course=self.course,
            chapter=self.chap,
            dpp_number=1,
            title='Atomic DPP 1',
            duration_minutes=25,
            is_published=True,
        )

        now = timezone.now()
        self.test_open = Test.objects.create(
            title='Open All Exam',
            audience=Test.Audience.ALL_LOGGED_IN,
            is_published=True,
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=5),
        )
        self.test_course_only = Test.objects.create(
            title='Course Exclusive Exam',
            audience=Test.Audience.SELECTED_COURSES,
            is_published=True,
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=5),
        )
        self.test_course_only.audience_courses.add(self.course)
        self.test_selected_student = Test.objects.create(
            title='Special Student Exam',
            audience=Test.Audience.SELECTED_STUDENTS,
            is_published=True,
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=5),
        )
        self.test_selected_student.audience_students.add(self.other_student)

    def test_course_hierarchy_tree_exposes_four_kinds_with_lock_state(self):
        # Unenrolled sees hierarchy but every paid item is locked
        self.client.force_authenticate(user=self.other_student)
        res_locked = self.client.get(f'/api/course-content/courses/{self.course.slug}/')
        self.assertEqual(res_locked.status_code, status.HTTP_200_OK)
        self.assertFalse(res_locked.data['course']['is_enrolled'])
        chap = res_locked.data['hierarchy_tree'][0]['subjects'][0]['chapters'][0]
        self.assertTrue(chap['modules'][0]['is_locked'])
        self.assertTrue(chap['lectures'][0]['is_locked'])
        self.assertTrue(chap['dpps'][0]['is_locked'])
        self.assertTrue(chap['short_notes'][0]['is_locked'])

        # Enrolled student sees all 4 kinds unlocked
        self.client.force_authenticate(user=self.enrolled_student)
        res_open = self.client.get(f'/api/course-content/courses/{self.course.slug}/')
        self.assertEqual(res_open.status_code, status.HTTP_200_OK)
        self.assertTrue(res_open.data['course']['is_enrolled'])
        chap_open = res_open.data['hierarchy_tree'][0]['subjects'][0]['chapters'][0]
        self.assertFalse(chap_open['modules'][0]['is_locked'])
        self.assertFalse(chap_open['lectures'][0]['is_locked'])
        self.assertFalse(chap_open['dpps'][0]['is_locked'])
        self.assertFalse(chap_open['short_notes'][0]['is_locked'])

    def test_student_exams_list_respects_audience_and_returns_time_window(self):
        self.client.force_authenticate(user=self.enrolled_student)
        res_enrolled = self.client.get('/api/tests/?status=all')
        self.assertEqual(res_enrolled.status_code, status.HTTP_200_OK)
        items = res_enrolled.data.get('results', res_enrolled.data) if isinstance(res_enrolled.data, dict) else res_enrolled.data
        titles_enrolled = {t['title'] for t in items}
        self.assertIn('Open All Exam', titles_enrolled)
        self.assertIn('Course Exclusive Exam', titles_enrolled)
        self.assertNotIn('Special Student Exam', titles_enrolled)
        for item in items:
            self.assertIn('start_time', item)
            self.assertIn('end_time', item)

        self.client.force_authenticate(user=self.other_student)
        res_other = self.client.get('/api/tests/?status=all')
        items_other = res_other.data.get('results', res_other.data) if isinstance(res_other.data, dict) else res_other.data
        titles_other = {t['title'] for t in items_other}
        self.assertIn('Open All Exam', titles_other)
        self.assertNotIn('Course Exclusive Exam', titles_other)
        self.assertIn('Special Student Exam', titles_other)
