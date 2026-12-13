import io
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.academics.models import AcademicClass, Chapter, Course, Exam, Subject
from apps.content.models import Lecture, Video

User = get_user_model()


class CheckVideoPipelineTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email='diag.admin@adepteduverse.com',
            username='diagadmin',
            password='Password123!',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.student = User.objects.create_user(
            email='diag.student@adepteduverse.com',
            username='diagstudent',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        exam = Exam.objects.create(name='Diag Exam', slug='diag-exam')
        cls, _ = AcademicClass.objects.get_or_create(
            name='Class 11', defaults={'slug': 'diag-11', 'code': 'd11'}
        )
        subj = Subject.objects.create(academic_class=cls, name='Diag Physics', slug='diag-phys')
        chap = Chapter.objects.create(subject=subj, name='Diag Kinematics', slug='diag-kin', order=1)
        course = Course.objects.create(title='Diag Course', slug='diag-course', exam=exam, is_published=True)

        self.video = Video.objects.create(
            title='Diag Video',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.READY,
            original_key='originals/sample.mp4',
            hls_manifest_key='videos/00000000-0000-0000-0000-000000000001/master.m3u8',
        )
        self.lecture = Lecture.objects.create(
            course=course,
            chapter=chap,
            title='Diag Lecture',
            slug='diag-lecture',
            lecture_number=1,
            video=self.video,
            is_published=True,
        )

    @override_settings(
        VIDEO_STREAMING_DOMAIN='video.adepteduverse.com',
        VIDEO_STREAMING_SECRET='super-secret-do-not-leak-xyz',
        R2_ENDPOINT='https://acct.r2.cloudflarestorage.com',
        R2_BUCKET_NAME='adepteduverse-books',
        CELERY_BROKER_URL='redis://localhost:6379/0',
    )
    def test_all_ok_path_and_secret_redaction(self):
        out = io.StringIO()
        mock_s3 = MagicMock()
        mock_s3.list_objects_v2.return_value = {
            'Contents': [{'Key': f'videos/{self.video.id}/360p/seg_000.ts'}]
        }

        def fake_get(url, timeout=10, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            resp.headers = {'Content-Type': 'application/vnd.apple.mpegurl', 'Access-Control-Allow-Origin': '*'}
            if 'master.m3u8' in url:
                resp.text = '#EXTM3U\n360p/index.m3u8\n'
            else:
                resp.text = '#EXTM3U\nseg_000.ts\n'
            return resp

        def fake_head(url, timeout=10, **kwargs):
            resp = MagicMock()
            resp.status_code = 206 if url.endswith('.ts') else 200
            resp.headers = {'Content-Type': 'video/mp4', 'Content-Length': '1234', 'Accept-Ranges': 'bytes'}
            return resp

        with patch('apps.content.management.commands.check_video_pipeline.storage_service') as mock_ss, \
             patch('apps.content.management.commands.check_video_pipeline.requests.get', side_effect=fake_get), \
             patch('apps.content.management.commands.check_video_pipeline.requests.head', side_effect=fake_head), \
             patch('apps.content.management.commands.check_video_pipeline.socket.create_connection'), \
             patch('apps.content.management.commands.check_video_pipeline.shutil.which', return_value=None):
            mock_ss.provider.bucket_name = 'adepteduverse-books'
            mock_ss.provider.public_bucket_name = 'adepteduverse-public'
            mock_ss.provider.endpoint_url = 'https://acct.r2.cloudflarestorage.com'
            mock_ss.provider.public_url = 'https://pub.r2.dev'
            mock_ss.provider.head_object.return_value = {'ContentLength': 1024, 'ContentType': 'video/mp4'}
            mock_ss.provider._get_client.return_value = mock_s3
            mock_ss.get_secure_video_url.return_value = 'https://acct.r2.cloudflarestorage.com/originals/sample.mp4?X-Amz-Signature=secret'

            call_command('check_video_pipeline', '--lecture', str(self.lecture.id), '--json', stdout=out)

        raw = out.getvalue()
        self.assertNotIn('super-secret-do-not-leak-xyz', raw)
        self.assertNotIn('X-Amz-Signature', raw)
        data = json.loads(raw)
        self.assertEqual(data['status'], 'ALL HOPS OK')

    @override_settings(
        VIDEO_STREAMING_DOMAIN='video.adepteduverse.com',
        VIDEO_STREAMING_SECRET='super-secret-do-not-leak-xyz',
        R2_ENDPOINT='https://acct.r2.cloudflarestorage.com',
        R2_BUCKET_NAME='adepteduverse-books',
    )
    def test_worker_403_and_404_interpretations(self):
        for code, expected_phrase in [(403, 'wrangler secret put VIDEO_STREAMING_SECRET'), (404, '404 object not found')]:
            out = io.StringIO()
            resp = MagicMock(status_code=code, headers={}, text='')
            with patch('apps.content.management.commands.check_video_pipeline.storage_service') as mock_ss, \
                 patch('apps.content.management.commands.check_video_pipeline.requests.get', return_value=resp), \
                 patch('apps.content.management.commands.check_video_pipeline.requests.head', return_value=MagicMock(status_code=200, headers={})), \
                 patch('apps.content.management.commands.check_video_pipeline.shutil.which', return_value=None):
                mock_ss.provider.bucket_name = 'adepteduverse-books'
                mock_ss.provider.public_bucket_name = ''
                mock_ss.provider.endpoint_url = 'https://acct.r2.cloudflarestorage.com'
                mock_ss.provider.public_url = ''
                mock_ss.provider.head_object.return_value = {'ContentLength': 1024, 'ContentType': 'video/mp4'}
                mock_ss.provider._get_client.return_value = None
                mock_ss.get_secure_video_url.return_value = 'https://acct.r2.cloudflarestorage.com/originals/sample.mp4'

                call_command('check_video_pipeline', '--video', str(self.video.id), '--json', stdout=out)

            data = json.loads(out.getvalue())
            self.assertEqual(data['first_failing_hop'], '5. Worker E2E')
            worker_chk = next(c for c in data['checks'] if c['name'] == '5. Worker E2E')
            self.assertIn(expected_phrase, worker_chk['detail']['interpretation'])

    @override_settings(
        VIDEO_STREAMING_DOMAIN='',
        R2_ENDPOINT='https://acct.r2.cloudflarestorage.com',
        R2_BUCKET_NAME='adepteduverse-books',
    )
    def test_missing_hls_and_mkv_flagged(self):
        self.video.hls_manifest_key = ''
        self.video.original_key = 'originals/raw_recording.mkv'
        self.video.status = Video.Status.QUEUED
        self.video.save()

        out = io.StringIO()
        with patch('apps.content.management.commands.check_video_pipeline.storage_service') as mock_ss, \
             patch('apps.content.management.commands.check_video_pipeline.requests.head', return_value=MagicMock(status_code=200, headers={})), \
             patch('apps.content.management.commands.check_video_pipeline.shutil.which', return_value=None):
            mock_ss.provider.bucket_name = 'adepteduverse-books'
            mock_ss.provider.public_bucket_name = ''
            mock_ss.provider.endpoint_url = 'https://acct.r2.cloudflarestorage.com'
            mock_ss.provider.public_url = ''
            mock_ss.provider.head_object.return_value = {'ContentLength': 2048, 'ContentType': 'video/x-matroska'}
            mock_ss.get_secure_video_url.return_value = 'https://acct.r2.cloudflarestorage.com/originals/raw_recording.mkv'

            call_command('check_video_pipeline', '--video', str(self.video.id), '--json', stdout=out)

        data = json.loads(out.getvalue())
        self.assertEqual(data['first_failing_hop'], '6. Presigned Fallback')
        fb_chk = next(c for c in data['checks'] if c['name'] == '6. Presigned Fallback')
        self.assertIn('not reliably playable in Safari/Chrome; must be transcoded', fb_chk['detail']['ext_warning'])

    def test_diagnostics_endpoint_permissions(self):
        self.client.force_authenticate(user=self.student)
        res_student = self.client.get(f'/api/admin-panel/videos/{self.video.id}/diagnostics/')
        self.assertEqual(res_student.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        with patch('apps.content.management.commands.check_video_pipeline.run_video_pipeline_diagnostics', return_value={'status': 'ALL HOPS OK', 'checks': []}):
            res_admin = self.client.get(f'/api/admin-panel/videos/{self.video.id}/diagnostics/')
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        self.assertEqual(res_admin.data['status'], 'ALL HOPS OK')

    def test_video_stats_sanitizes_device_info_error_payload(self):
        from apps.content.models import VideoPlaybackStat
        self.client.force_authenticate(user=self.student)
        long_msg = 'x' * 350
        res = self.client.post(
            f'/api/content/videos/{self.video.id}/stats/',
            {
                'unknown_top_field': 'ignored',
                'device_info': {
                    'userAgent': 'Safari/605.1.15',
                    'secret_extra': 'should_be_stripped',
                    'error': {
                        'kind': 'hls',
                        'code': 'manifestLoadError',
                        'httpStatus': 403,
                        'urlHost': 'video.adepteduverse.com',
                        'urlExt': '.m3u8',
                        'message': long_msg,
                        'token': 'must_not_store',
                    },
                },
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        stat = VideoPlaybackStat.objects.get(id=res.data['id'])
        self.assertNotIn('secret_extra', stat.device_info)
        self.assertNotIn('token', stat.device_info['error'])
        self.assertEqual(len(stat.device_info['error']['message']), 200)
        self.assertEqual(stat.device_info['error']['httpStatus'], 403)
