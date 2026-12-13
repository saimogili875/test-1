from unittest.mock import patch
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import (
    AcademicClass,
    Chapter,
    Course,
    Enrollment,
    Lecture,
    Subject,
    get_or_create_academic_class,
)
from apps.accounts.models import User
from apps.content.models import Video, VideoComment, VideoLike


class Phase2VideoPlaybackAndSocialTests(TestCase):
    def setUp(self):
        self.cls, _ = get_or_create_academic_class('Class 11', slug='class-11', code='class11')
        self.subj = Subject.objects.create(academic_class=self.cls, name='Physics P2', slug='physics-p2')
        self.chap = Chapter.objects.create(subject=self.subj, name='Kinematics P2', slug='kinematics-p2')
        self.course = Course.objects.create(title='Course P2', slug='course-p2', price=0, is_published=True)
        self.course.classes.add(self.cls)
        self.course.subjects.add(self.subj)

        self.enrolled_student = User.objects.create_user(
            username='p2_enrolled', email='p2e@example.com', password='Password123!', role=User.Role.STUDENT
        )
        Enrollment.objects.create(user=self.enrolled_student, course=self.course, status='ACTIVE')

        self.outsider_student = User.objects.create_user(
            username='p2_outsider', email='p2o@example.com', password='Password123!', role=User.Role.STUDENT
        )
        self.admin = User.objects.create_user(
            username='p2_admin', email='p2a@example.com', password='Password123!', role=User.Role.ADMIN, is_staff=True
        )

        self.yt_video = Video.objects.create(
            title='YT Lecture',
            video_source_type=Video.VideoSourceType.YOUTUBE,
            youtube_video_id='dQw4w9WgXcQ',
            status=Video.Status.READY,
        )
        self.yt_lecture = Lecture.objects.create(
            course=self.course, chapter=self.chap, title='YT Lec', lecture_number=1, video=self.yt_video
        )

        self.cloud_video = Video.objects.create(
            title='Cloud MP4',
            video_source_type=Video.VideoSourceType.CLOUD,
            original_key='originals/sample.mp4',
            status=Video.Status.READY,
        )
        self.cloud_lecture = Lecture.objects.create(
            course=self.course, chapter=self.chap, title='Cloud Lec', lecture_number=2, video=self.cloud_video
        )

        self.client = APIClient()

    @override_settings(VIDEO_STREAMING_DOMAIN='stream.example.com')
    def test_youtube_playback_does_not_emit_fake_hls_manifest(self):
        self.client.force_authenticate(user=self.enrolled_student)
        res = self.client.get(f'/api/content/lectures/{self.yt_lecture.id}/playback/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['youtube_video_id'], 'dQw4w9WgXcQ')
        self.assertIsNone(res.data['manifest_url'])

    @override_settings(VIDEO_STREAMING_DOMAIN='')
    @patch('storage.service.storage_service.get_secure_video_url', return_value='https://r2.signed/originals/sample.mp4')
    def test_cloud_video_falls_back_to_original_key_when_no_hls(self, mock_url):
        self.client.force_authenticate(user=self.enrolled_student)
        res = self.client.get(f'/api/content/lectures/{self.cloud_lecture.id}/playback/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['manifest_url'], 'https://r2.signed/originals/sample.mp4')
        mock_url.assert_called_once_with('originals/sample.mp4')

    def test_unenrolled_student_blocked_from_playback_like_and_comments(self):
        self.client.force_authenticate(user=self.outsider_student)
        self.assertEqual(
            self.client.get(f'/api/content/lectures/{self.yt_lecture.id}/playback/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(f'/api/content/videos/{self.yt_video.id}/like/', {}).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(f'/api/content/videos/{self.yt_video.id}/comments/', {'body': 'Hi'}).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_enrolled_student_like_comment_reply_sanitization_and_moderation(self):
        self.client.force_authenticate(user=self.enrolled_student)

        # Toggle like on/off
        res_like1 = self.client.post(f'/api/content/videos/{self.yt_video.id}/like/', {})
        self.assertEqual(res_like1.status_code, status.HTTP_200_OK)
        self.assertTrue(res_like1.data['liked'])
        self.assertEqual(res_like1.data['likes_count'], 1)

        res_like2 = self.client.post(f'/api/content/videos/{self.yt_video.id}/like/', {})
        self.assertFalse(res_like2.data['liked'])
        self.assertEqual(res_like2.data['likes_count'], 0)

        # Post comment with HTML stripped
        res_comment = self.client.post(f'/api/content/videos/{self.yt_video.id}/comments/', {
            'body': '<script>alert(1)</script>Great lecture!'
        })
        self.assertEqual(res_comment.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_comment.data['body'], 'alert(1)Great lecture!')
        comment_id = res_comment.data['id']

        # Reply to comment
        res_reply = self.client.post(f'/api/content/videos/{self.yt_video.id}/comments/', {
            'body': 'Thanks!',
            'parent_id': comment_id,
        })
        self.assertEqual(res_reply.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_reply.data['parent_id'], comment_id)

        # Admin can moderate, non-author student cannot delete
        other_enrolled = User.objects.create_user(
            username='p2_other', email='p2other@example.com', password='Password123!', role=User.Role.STUDENT
        )
        Enrollment.objects.create(user=other_enrolled, course=self.course, status='ACTIVE')
        self.client.force_authenticate(user=other_enrolled)
        self.assertEqual(self.client.delete(f'/api/content/comments/{comment_id}/').status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        res_mod = self.client.patch(f'/api/content/comments/{comment_id}/', {'is_moderated': True})
        self.assertEqual(res_mod.status_code, status.HTTP_200_OK)
        self.assertEqual(res_mod.data['body'], '[Comment removed by moderator]')

        # Author can soft-delete
        self.client.force_authenticate(user=self.enrolled_student)
        res_del = self.client.delete(f'/api/content/comments/{comment_id}/')
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertTrue(VideoComment.objects.get(id=comment_id).is_deleted)
