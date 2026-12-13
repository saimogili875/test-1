from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from apps.academics.models import Exam, AcademicClass, Subject, Course, Enrollment
from apps.content.models import ScheduleEvent, Video
from apps.adminpanel.serializers import AdminScheduleEventSerializer

User = get_user_model()


class LiveClassScheduleTests(TestCase):
    def setUp(self):
        self.client_student = APIClient()
        self.client_unenrolled = APIClient()
        self.client_admin = APIClient()

        self.student = User.objects.create_user(
            email='student_live@test.com',
            username='student_live',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.unenrolled_student = User.objects.create_user(
            email='unenrolled@test.com',
            username='unenrolled',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.admin = User.objects.create_user(
            email='admin_live@test.com',
            username='admin_live',
            password='Password123!',
            role=User.Role.ADMIN,
        )

        self.client_student.force_authenticate(user=self.student)
        self.client_unenrolled.force_authenticate(user=self.unenrolled_student)
        self.client_admin.force_authenticate(user=self.admin)

        # Create academic hierarchy
        self.exam = Exam.objects.create(name='JEE Main Live', slug='jee-main-live')
        self.academic_class = AcademicClass.objects.create(name='Class 12', slug='class-12')
        self.subject = Subject.objects.create(academic_class=self.academic_class, name='Physics', slug='physics')

        # Courses
        self.course_a = Course.objects.create(
            exam=self.exam,
            title='Course A - Enrolled',
            slug='course-a-enrolled',
            is_published=True,
        )
        self.course_b = Course.objects.create(
            exam=self.exam,
            title='Course B - Other',
            slug='course-b-other',
            is_published=True,
        )

        # Enroll student in course_a only
        Enrollment.objects.create(
            user=self.student,
            course=self.course_a,
            status='ACTIVE'
        )

        # Video recording
        self.recording_video = Video.objects.create(
            title='Physics Live 01 Master Recording',
            video_source_type=Video.VideoSourceType.YOUTUBE,
            status=Video.Status.READY
        )

    def test_live_class_model_validation_https_required(self):
        now = timezone.now()
        event = ScheduleEvent(
            course=self.course_a,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Insecure HTTP Live Class',
            start_time=now,
            link='http://zoom.us/j/12345678'
        )
        with self.assertRaises(ValidationError):
            event.full_clean()

        # Reject javascript: pseudo-protocol
        event.link = 'javascript:alert(1)'
        with self.assertRaises(ValidationError):
            event.full_clean()

        # Reject data: pseudo-protocol
        event.link = 'data:text/html,<script>alert(1)</script>'
        with self.assertRaises(ValidationError):
            event.full_clean()

        # Valid https link passes clean
        event.link = 'https://zoom.us/j/12345678'
        event.full_clean()
        event.save()
        self.assertIsNotNone(event.id)

    def test_live_class_default_end_time(self):
        now = timezone.now()
        event = ScheduleEvent.objects.create(
            course=self.course_a,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Auto End Time Live Class',
            start_time=now,
            link='https://meet.google.com/abc-defg-hij'
        )
        self.assertIsNotNone(event.end_time)
        self.assertEqual(event.end_time, now + timedelta(minutes=60))

    def test_live_class_end_before_start_rejected(self):
        now = timezone.now()
        event = ScheduleEvent(
            course=self.course_a,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Invalid Times Live Class',
            start_time=now,
            end_time=now - timedelta(minutes=10),
            link='https://zoom.us/j/999'
        )
        with self.assertRaises(ValidationError):
            event.full_clean()

    def test_admin_serializer_validation(self):
        now = timezone.now()
        # Missing https link
        data = {
            'course': str(self.course_a.id),
            'event_type': 'LIVE_CLASS',
            'title': 'Test Admin Event',
            'start_time': now.isoformat(),
            'link': 'http://unsecure.com/meeting'
        }
        serializer = AdminScheduleEventSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('link', serializer.errors)

        # Valid https link
        data['link'] = 'https://zoom.us/j/123456'
        serializer = AdminScheduleEventSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        saved = serializer.save()
        self.assertEqual(saved.event_type, ScheduleEvent.EventType.LIVE_CLASS)
        self.assertIsNotNone(saved.end_time)

    def test_admin_attach_recording_endpoint(self):
        now = timezone.now()
        event = ScheduleEvent.objects.create(
            course=self.course_a,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Class to Record',
            start_time=now,
            link='https://zoom.us/j/123'
        )

        # Attach recording
        url = f'/api/admin-panel/schedule/{event.id}/attach-recording/'
        resp = self.client_admin.post(url, {'video_id': str(self.recording_video.id)}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        event.refresh_from_db()
        self.assertEqual(event.recording_video, self.recording_video)

        # Detach recording
        resp_detach = self.client_admin.post(url, {'video_id': None}, format='json')
        self.assertEqual(resp_detach.status_code, status.HTTP_200_OK)
        event.refresh_from_db()
        self.assertIsNone(event.recording_video)

    def test_join_url_enrolled_vs_unenrolled_and_window(self):
        now = timezone.now()

        # Class starting in 10 minutes (within 15-minute window)
        live_now_class = ScheduleEvent.objects.create(
            course=self.course_a,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Physics Live In 10 Min',
            start_time=now + timedelta(minutes=10),
            end_time=now + timedelta(minutes=70),
            link='https://zoom.us/j/secretmeet123'
        )

        # 1. Enrolled student accesses schedule
        resp = self.client_student.get('/api/schedule/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        today_items = resp.data.get('today', [])
        found_event = next((item for item in today_items if item['id'] == str(live_now_class.id)), None)
        self.assertIsNotNone(found_event)
        # Inside 15m window: join_url is visible!
        self.assertEqual(found_event['join_url'], 'https://zoom.us/j/secretmeet123')

        # 2. Unenrolled student: schedule has 0 items and NEVER leaks join_url
        resp_unenrolled = self.client_unenrolled.get('/api/schedule/')
        self.assertEqual(resp_unenrolled.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_unenrolled.data.get('enrolled_courses_count'), 0)
        self.assertEqual(len(resp_unenrolled.data.get('today', [])), 0)

    def test_join_url_outside_window_does_not_leak(self):
        now = timezone.now()

        # Class starting in 3 hours (far outside 15-minute window)
        future_class = ScheduleEvent.objects.create(
            course=self.course_a,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Far Future Live Class',
            start_time=now + timedelta(hours=3),
            end_time=now + timedelta(hours=4),
            link='https://zoom.us/j/futuresecret'
        )

        resp = self.client_student.get('/api/schedule/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        today_items = resp.data.get('today', [])
        found_event = next((item for item in today_items if item['id'] == str(future_class.id)), None)
        self.assertIsNotNone(found_event)
        # Far before start: join_url is None!
        self.assertIsNone(found_event['join_url'])
        self.assertEqual(found_event['link'], '')

    def test_recording_returned_after_end_time(self):
        now = timezone.now()

        # Class that ended 1 hour ago with recording attached
        ended_class = ScheduleEvent.objects.create(
            course=self.course_a,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Past Live Class with Recording',
            start_time=now - timedelta(hours=2),
            end_time=now - timedelta(hours=1),
            link='https://zoom.us/j/expiredmeet',
            recording_video=self.recording_video
        )

        resp = self.client_student.get('/api/schedule/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        all_events = resp.data.get('today', []) + resp.data.get('past', [])
        found_event = next((item for item in all_events if item['id'] == str(ended_class.id)), None)
        self.assertIsNotNone(found_event)
        # join_url expired
        self.assertIsNone(found_event['join_url'])
        # recording returned!
        self.assertIsNotNone(found_event['recording'])
        self.assertEqual(found_event['recording']['video_id'], str(self.recording_video.id))
        self.assertEqual(found_event['recording']['title'], self.recording_video.title)

    def test_cross_course_isolation(self):
        now = timezone.now()
        event_b = ScheduleEvent.objects.create(
            course=self.course_b,
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            title='Course B Private Live Session',
            start_time=now,
            end_time=now + timedelta(minutes=60),
            link='https://zoom.us/j/privatecourseb'
        )

        resp = self.client_student.get('/api/schedule/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        all_ids = [e['id'] for e in resp.data.get('today', []) + resp.data.get('upcoming', []) + resp.data.get('past', [])]
        # Student enrolled in Course A must NEVER see Course B event
        self.assertNotIn(str(event_b.id), all_ids)
