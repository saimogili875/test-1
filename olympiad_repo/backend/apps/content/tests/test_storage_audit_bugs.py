from datetime import timedelta
import re
from unittest.mock import MagicMock, patch
from botocore.exceptions import ClientError

from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import User
from apps.content.models import OrphanedStorageKey, Video
from apps.content.tasks import cleanup_orphan_uploads, retry_orphaned_storage_keys
from apps.core.apps import check_r2_public_url_in_production
from apps.coursecontent.models import Asset
from storage.service import storage_service


class StorageAuditBugTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username='audit_admin',
            email='audit_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.client.force_authenticate(user=self.admin)

    def test_bug001_multipart_initiate_part_complete_uses_same_key_and_502_on_failure(self):
        # 1. Initiate failure -> 502 and no Video row created
        with patch.object(storage_service.provider, 'create_multipart_upload', return_value=None):
            fail_resp = self.client.post(
                '/api/content/videos/upload/initiate/',
                {'filename': 'lecture.mp4', 'file_size': 1024 * 1024, 'title': 'Failed Video'},
                format='json',
            )
        self.assertEqual(fail_resp.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(Video.objects.count(), 0)

        # 2. Successful initiate -> part -> complete uses the exact same key
        with (
            patch.object(storage_service.provider, 'create_multipart_upload', return_value='up_123') as mock_init,
            patch.object(storage_service.provider, 'generate_presigned_part_url', return_value='https://r2.example/part1') as mock_part,
            patch.object(storage_service.provider, 'complete_multipart_upload', return_value={'Location': 'ok'}) as mock_complete,
            patch('apps.content.tasks.transcode_video_hls_task.delay') as mock_delay,
        ):
            init_resp = self.client.post(
                '/api/content/videos/upload/initiate/',
                {'filename': 'Kinematics Lecture 1.mp4', 'file_size': 20 * 1024 * 1024, 'title': 'Kinematics'},
                format='json',
            )
            self.assertEqual(init_resp.status_code, status.HTTP_200_OK)
            returned_key = init_resp.data['key']
            video_id = init_resp.data['video_id']
            self.assertRegex(returned_key, r'^originals/[0-9a-f]{32}_Kinematics_Lecture_1\.mp4$')

            init_called_key = mock_init.call_args[0][0]
            self.assertEqual(init_called_key, returned_key)

            video = Video.objects.get(id=video_id)
            self.assertEqual(video.original_key, returned_key)

            part_resp = self.client.post(
                '/api/content/videos/upload/part-url/',
                {'key': returned_key, 'upload_id': 'up_123', 'part_number': 1},
                format='json',
            )
            self.assertEqual(part_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(mock_part.call_args[0][0], returned_key)

            comp_resp = self.client.post(
                '/api/content/videos/upload/complete/',
                {
                    'video_id': video_id,
                    'key': returned_key,
                    'upload_id': 'up_123',
                    'parts': [{'PartNumber': 1, 'ETag': '"etag1"'}],
                },
                format='json',
            )
            self.assertEqual(comp_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(mock_complete.call_args[0][0], returned_key)
            mock_delay.assert_called_once_with(video_id)

    def test_bug002_presigned_upload_returns_signed_uuid_key_and_unique_per_call(self):
        with patch.object(
            storage_service.provider,
            'generate_presigned_url',
            side_effect=lambda key, **kw: f"https://r2.example/{key}?sig=1",
        ) as mock_presign:
            r1 = self.client.post(
                '/api/content/upload-presigned-url/',
                {'category': 'video', 'filename': 'same_lecture.mp4'},
                format='json',
            )
            r2 = self.client.post(
                '/api/content/upload-presigned-url/',
                {'category': 'video', 'filename': 'same_lecture.mp4'},
                format='json',
            )

        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        k1 = r1.data['file_key']
        k2 = r2.data['file_key']
        self.assertRegex(k1, r'^videos/[0-9a-f]{32}_same_lecture\.mp4$')
        self.assertRegex(k2, r'^videos/[0-9a-f]{32}_same_lecture\.mp4$')
        self.assertNotEqual(k1, k2)
        self.assertEqual(r1.data['upload_url'], f"https://r2.example/{k1}?sig=1")
        self.assertEqual(r2.data['upload_url'], f"https://r2.example/{k2}?sig=1")
        self.assertEqual(mock_presign.call_args_list[0][0][0], k1)
        self.assertEqual(mock_presign.call_args_list[1][0][0], k2)

    def test_bug003_video_delete_records_orphaned_keys_on_partial_errors_and_client_error(self):
        vid = Video.objects.create(
            title='Orphan Test Video',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.READY,
            original_key='originals/uuid_orphan.mp4',
        )

        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_paginator.paginate.return_value = [
            {'Contents': [{'Key': f'videos/{vid.id}/master.m3u8'}, {'Key': f'videos/{vid.id}/seg0.ts'}]}
        ]
        mock_client.get_paginator.return_value = mock_paginator
        # Partial Errors response from delete_objects
        mock_client.delete_objects.return_value = {
            'Deleted': [{'Key': f'videos/{vid.id}/master.m3u8'}],
            'Errors': [{'Key': f'videos/{vid.id}/seg0.ts', 'Code': 'InternalError'}],
        }
        # ClientError on original_key delete_object
        mock_client.delete_object.side_effect = ClientError(
            {'Error': {'Code': '503', 'Message': 'R2 unavailable'}}, 'DeleteObject'
        )

        with patch.object(storage_service.provider, '_get_client', return_value=mock_client):
            resp = self.client.delete(f'/api/content/videos/{vid.id}/delete/')

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['status'], 'deleted_with_warnings')
        self.assertIn('2 files queued for cleanup', resp.data['warning'])
        self.assertNotIn('deleted successfully', str(resp.data).lower())
        self.assertFalse(Video.objects.filter(id=vid.id).exists())

        orphans = set(OrphanedStorageKey.objects.filter(resolved=False).values_list('key', flat=True))
        self.assertEqual(orphans, {f'videos/{vid.id}/seg0.ts', 'originals/uuid_orphan.mp4'})

        # Retry task resolves when R2 succeeds
        mock_client.delete_object.side_effect = None
        mock_client.delete_object.return_value = {}
        with patch.object(storage_service.provider, '_get_client', return_value=mock_client):
            retry_orphaned_storage_keys()

        self.assertEqual(OrphanedStorageKey.objects.filter(resolved=False).count(), 0)
        self.assertEqual(OrphanedStorageKey.objects.filter(resolved=True, attempts=1).count(), 2)

    def test_bug004_abort_refuses_committed_asset_and_enforces_owner(self):
        sha = 'a' * 64
        committed = Asset.objects.create(
            kind='PDF',
            r2_key='assets/pdf/committed_live.pdf',
            original_filename='committed_live.pdf',
            size_bytes=1024,
            content_type='application/pdf',
            sha256=sha,
            uploaded_by=self.admin,
        )
        with patch.object(storage_service, 'delete_object') as mock_del:
            resp_409 = self.client.post(
                '/api/admin-panel/assets/abort/',
                {'key': committed.r2_key},
                format='json',
            )
        self.assertEqual(resp_409.status_code, status.HTTP_409_CONFLICT)
        mock_del.assert_not_called()

        # Init an uncommitted upload as self.admin
        init_resp = self.client.post(
            '/api/admin-panel/assets/init/',
            {
                'filename': 'temp.pdf',
                'content_type': 'application/pdf',
                'size_bytes': 2048,
                'kind': 'PDF',
                'sha256': 'b' * 64,
            },
            format='json',
        )
        self.assertEqual(init_resp.status_code, status.HTTP_200_OK)
        temp_key = init_resp.data['key']

        # Another admin cannot abort self.admin's upload
        other_admin = User.objects.create_user(
            username='other_admin',
            email='other_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        other_client = APIClient()
        other_client.force_authenticate(user=other_admin)
        with patch.object(storage_service, 'delete_object') as mock_del:
            resp_403 = other_client.post('/api/admin-panel/assets/abort/', {'key': temp_key}, format='json')
        self.assertEqual(resp_403.status_code, status.HTTP_403_FORBIDDEN)
        mock_del.assert_not_called()

        # Original admin can abort
        with patch.object(storage_service, 'delete_object', return_value={'deleted': 1, 'failed': []}) as mock_del:
            resp_ok = self.client.post('/api/admin-panel/assets/abort/', {'key': temp_key}, format='json')
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)
        mock_del.assert_called_once()

    def test_bug005_rejects_svg_gif_heic_and_no_mock_url_in_debug_and_finalize_checks_head(self):
        for bad_name, bad_mime in [
            ('vector.svg', 'image/svg+xml'),
            ('anim.gif', 'image/gif'),
            ('photo.heic', 'image/heic'),
            ('evil.svg', 'image/jpeg'),  # mismatched extension
        ]:
            resp = self.client.post(
                '/api/admin-panel/assets/init/',
                {
                    'filename': bad_name,
                    'content_type': bad_mime,
                    'size_bytes': 1024,
                    'kind': 'IMAGE',
                    'sha256': 'c' * 64,
                },
                format='json',
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, f"Should reject {bad_name}")

        # DEBUG=True with TESTING=False must NOT return mock-r2.adepteduverse.local
        with override_settings(DEBUG=True, TESTING=False, R2_ACCESS_KEY_ID='', R2_SECRET_ACCESS_KEY=''):
            with patch.object(storage_service.provider, 'generate_presigned_url', return_value=None):
                resp_debug = self.client.post(
                    '/api/admin-panel/assets/init/',
                    {
                        'filename': 'cover.png',
                        'content_type': 'image/png',
                        'size_bytes': 1024,
                        'kind': 'IMAGE',
                        'sha256': 'd' * 64,
                    },
                    format='json',
                )
        self.assertEqual(resp_debug.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

        # Finalize check deletes & rejects 400 when head_object ContentType mismatches
        with override_settings(TESTING=False):
            with (
                patch.object(storage_service.provider, 'head_object', return_value={'ContentLength': 1024, 'ContentType': 'image/svg+xml'}),
                patch.object(storage_service, 'delete_object', return_value={'deleted': 1, 'failed': []}) as mock_del,
            ):
                comp_resp = self.client.post(
                    '/api/admin-panel/assets/complete/',
                    {
                        'key': 'assets/image/abc_cover.png',
                        'original_filename': 'cover.png',
                        'content_type': 'image/png',
                        'size_bytes': 1024,
                        'kind': 'IMAGE',
                        'sha256': 'e' * 64,
                    },
                    format='json',
                )
        self.assertEqual(comp_resp.status_code, status.HTTP_400_BAD_REQUEST)
        mock_del.assert_called_once()
        self.assertFalse(Asset.objects.filter(sha256='e' * 64).exists())

    def test_bug006_multipart_input_validation_and_key_mismatch_rejected(self):
        # Bad part_number (0, 10001, non-int) -> 400 (never 500)
        for bad_part in (0, 10001, 'notanint'):
            r = self.client.post(
                '/api/content/videos/upload/part-url/',
                {'key': 'originals/a.mp4', 'upload_id': 'u1', 'part_number': bad_part},
                format='json',
            )
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

        # Invalid video_id UUID -> 400
        r_bad_uuid = self.client.post(
            '/api/content/videos/upload/complete/',
            {
                'video_id': 'not-a-uuid',
                'key': 'originals/a.mp4',
                'upload_id': 'u1',
                'parts': [{'PartNumber': 1, 'ETag': '"e1"'}],
            },
            format='json',
        )
        self.assertEqual(r_bad_uuid.status_code, status.HTTP_400_BAD_REQUEST)

        # Missing video_id -> 404
        import uuid as _uuid
        r_404 = self.client.post(
            '/api/content/videos/upload/complete/',
            {
                'video_id': str(_uuid.uuid4()),
                'key': 'originals/a.mp4',
                'upload_id': 'u1',
                'parts': [{'PartNumber': 1, 'ETag': '"e1"'}],
            },
            format='json',
        )
        self.assertEqual(r_404.status_code, status.HTTP_404_NOT_FOUND)

        # Mismatched key on complete -> 400 and original_key untouched
        vid = Video.objects.create(
            title='Key Match',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.UPLOADED,
            original_key='originals/expected.mp4',
        )
        r_mismatch = self.client.post(
            '/api/content/videos/upload/complete/',
            {
                'video_id': str(vid.id),
                'key': 'originals/tampered.mp4',
                'upload_id': 'u1',
                'parts': [{'PartNumber': 1, 'ETag': '"e1"'}],
            },
            format='json',
        )
        self.assertEqual(r_mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        vid.refresh_from_db()
        self.assertEqual(vid.original_key, 'originals/expected.mp4')

    def test_multipart_abort_cleans_up_r2_and_video(self):
        self.client.force_authenticate(user=self.admin)
        vid = Video.objects.create(
            title='Abort Target',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.UPLOADED,
            original_key='originals/abort_test.mp4',
            multipart_upload_id='up_abort_1',
        )
        with patch.object(storage_service, 'abort_multipart_upload', return_value=True) as mock_abort:
            res = self.client.post(
                '/api/content/videos/upload/abort/',
                {
                    'video_id': str(vid.id),
                    'key': 'originals/abort_test.mp4',
                    'upload_id': 'up_abort_1',
                },
                format='json',
            )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        mock_abort.assert_called_once_with('originals/abort_test.mp4', 'up_abort_1')
        self.assertFalse(Video.objects.filter(id=vid.id).exists())

    def test_bug007_cleanup_orphan_uploads_aborts_and_removes_stale_uploaded_videos(self):
        old_vid = Video.objects.create(
            title='Abandoned 25h',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.UPLOADED,
            original_key='originals/old.mp4',
            multipart_upload_id='up_old_1',
        )
        fresh_vid = Video.objects.create(
            title='Fresh 1h',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.UPLOADED,
            original_key='originals/fresh.mp4',
            multipart_upload_id='up_fresh_1',
        )
        Video.objects.filter(id=old_vid.id).update(created_at=timezone.now() - timedelta(hours=25))

        with (
            patch.object(storage_service, 'abort_multipart_upload', return_value=True) as mock_abort,
            patch.object(storage_service, 'delete_object', return_value={'deleted': 1, 'failed': []}),
            patch.object(storage_service, 'delete_prefix', return_value={'deleted': 0, 'failed': []}),
        ):
            res = cleanup_orphan_uploads()

        self.assertIn('1 abandoned upload', res)
        mock_abort.assert_called_once_with('originals/old.mp4', 'up_old_1')
        self.assertFalse(Video.objects.filter(id=old_vid.id).exists())
        self.assertTrue(Video.objects.filter(id=fresh_vid.id).exists())

    def test_bug008_public_url_system_check_and_no_private_s3_fallback(self):
        with override_settings(DEBUG=False, TESTING=False, R2_PUBLIC_URL=''):
            errors = check_r2_public_url_in_production(None)
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0].id, 'storage.E001')
            with self.assertRaises(ImproperlyConfigured):
                storage_service.get_public_url('images/test.webp')

        with override_settings(DEBUG=True, TESTING=False, R2_PUBLIC_URL=''):
            placeholder = storage_service.get_public_url('images/test.webp')
            self.assertNotIn('r2.cloudflarestorage.com', placeholder)
            self.assertEqual(placeholder, '/media/placeholder/images/test.webp')

    def test_r2_client_logs_error_once_when_public_url_empty_in_prod(self):
        import storage.r2 as r2_mod
        r2_mod._missing_public_url_logged = False
        with override_settings(DEBUG=False, TESTING=False, R2_PUBLIC_URL=''):
            with self.assertLogs('storage.r2', level='ERROR') as cm:
                r2_mod.R2StorageClient()
                r2_mod.R2StorageClient()
            self.assertEqual(len(cm.output), 1)
            self.assertIn('R2_PUBLIC_URL is empty while DEBUG=False', cm.output[0])

    def test_video_links_on_complete_not_initiate_and_abort_preserves_previous(self):
        from apps.academics.models import Course, AcademicClass, Subject, Chapter, Exam
        from apps.content.models import Lecture
        from apps.adminpanel.serializers import AdminLectureSerializer

        exam = Exam.objects.create(name='JEE Task1', slug='jee-task1')
        cls, _ = AcademicClass.objects.get_or_create(
            name='Class 11',
            defaults={'slug': 'class-11-t1', 'code': '11t1'},
        )
        subj = Subject.objects.create(academic_class=cls, name='Physics T1', slug='phy-t1')
        chap = Chapter.objects.create(subject=subj, name='Kinematics T1', slug='kin-t1', order=1)
        course = Course.objects.create(title='Course T1', slug='course-t1', exam=exam)
        prev_vid = Video.objects.create(
            title='Prev Ready',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.READY,
            original_key='originals/prev.mp4',
        )
        lecture = Lecture.objects.create(
            course=course,
            chapter=chap,
            title='Lec T1',
            slug='lec-t1',
            lecture_number=1,
            video=prev_vid,
        )

        # 1. Initiate does NOT overwrite lecture.video
        with patch.object(
            storage_service,
            'initiate_multipart_upload',
            return_value=('up_t1_1', 'originals/new_t1.mp4'),
        ):
            r_init = self.client.post(
                '/api/content/videos/upload/initiate/',
                {
                    'filename': 'new.mp4',
                    'file_size': 1024,
                    'title': 'New Vid',
                    'lecture_id': str(lecture.id),
                },
                format='json',
            )
        self.assertEqual(r_init.status_code, status.HTTP_200_OK)
        lecture.refresh_from_db()
        self.assertEqual(lecture.video_id, prev_vid.id)

        # 2. Abort deletes the UPLOADED video and leaves lecture pointing at prev_vid
        new_vid_id = r_init.data['video_id']
        with patch.object(storage_service, 'abort_multipart_upload', return_value=True):
            r_abort = self.client.post(
                '/api/content/videos/upload/abort/',
                {'video_id': new_vid_id, 'key': 'originals/new_t1.mp4', 'upload_id': 'up_t1_1'},
                format='json',
            )
        self.assertEqual(r_abort.status_code, status.HTTP_200_OK)
        lecture.refresh_from_db()
        self.assertEqual(lecture.video_id, prev_vid.id)
        self.assertFalse(Video.objects.filter(id=new_vid_id).exists())

        # 3. Initiate + Complete links lecture.video and handles broker failure gracefully
        with patch.object(
            storage_service,
            'initiate_multipart_upload',
            return_value=('up_t1_2', 'originals/new_t2.mp4'),
        ):
            r_init2 = self.client.post(
                '/api/content/videos/upload/initiate/',
                {'filename': 'new2.mp4', 'file_size': 1024, 'title': 'New Vid 2', 'lecture_id': str(lecture.id)},
                format='json',
            )
        self.assertEqual(r_init2.status_code, status.HTTP_200_OK)
        vid2_id = r_init2.data['video_id']

        with (
            patch.object(storage_service, 'complete_multipart_upload', return_value={'Key': 'originals/new_t2.mp4'}),
            patch('apps.content.tasks.transcode_video_hls_task.delay', side_effect=RuntimeError('Broker down')),
        ):
            r_comp = self.client.post(
                '/api/content/videos/upload/complete/',
                {
                    'video_id': vid2_id,
                    'key': 'originals/new_t2.mp4',
                    'upload_id': 'up_t1_2',
                    'parts': [{'PartNumber': 1, 'ETag': 'etag1'}],
                    'lecture_id': str(lecture.id),
                },
                format='json',
            )
        self.assertEqual(r_comp.status_code, status.HTTP_200_OK)
        self.assertEqual(r_comp.data['status'], 'QUEUED')
        self.assertIn('Could not enqueue transcoding job', r_comp.data['warning'])
        lecture.refresh_from_db()
        self.assertEqual(str(lecture.video_id), vid2_id)
        vid2_obj = Video.objects.get(id=vid2_id)
        self.assertEqual(
            vid2_obj.error_message,
            'Could not enqueue transcoding job; use Reprocess once the worker is running.',
        )

        # 4. AdminLectureSerializer.get_video includes status, processing_progress, error_message, hls_ready
        ser_video = AdminLectureSerializer(lecture).data['video']
        self.assertEqual(ser_video['status'], Video.Status.QUEUED)
        self.assertIn('processing_progress', ser_video)
        self.assertIn('error_message', ser_video)
        self.assertFalse(ser_video['hls_ready'])

        # 5. Playback returns 'processing' when not READY, and 'streaming_not_configured' when HLS without domain
        from apps.content.streaming import build_playback_urls
        vid2 = Video.objects.get(id=vid2_id)
        pb_proc = build_playback_urls(vid2, self.admin)
        self.assertIsNone(pb_proc['manifest_url'])
        self.assertEqual(pb_proc['playback_state'], 'processing')

        vid2.status = Video.Status.READY
        vid2.hls_manifest_key = f'videos/{vid2.id}/master.m3u8'
        vid2.save()
        with override_settings(VIDEO_STREAMING_DOMAIN=''):
            pb_nocfg = build_playback_urls(vid2, self.admin)
        self.assertIsNone(pb_nocfg['manifest_url'])
        self.assertEqual(pb_nocfg['playback_state'], 'streaming_not_configured')

    def test_student_lecture_playback_access_and_ready_states(self):
        from apps.academics.models import Course, AcademicClass, Subject, Chapter, Exam, Enrollment
        from apps.content.models import Lecture
        from django.contrib.auth import get_user_model

        User = get_user_model()
        enrolled_student = User.objects.create_user(
            email='enrolled.vid@adepteduverse.com',
            username='enrolledvid',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        outsider_student = User.objects.create_user(
            email='outsider.vid@adepteduverse.com',
            username='outsidervid',
            password='Password123!',
            role=User.Role.STUDENT,
        )

        exam = Exam.objects.create(name='JEE Vid E2E', slug='jee-vid-e2e')
        cls, _ = AcademicClass.objects.get_or_create(
            name='Class 11',
            defaults={'slug': 'class-11-vid-e2e', 'code': '11ve2e'},
        )
        subj = Subject.objects.create(academic_class=cls, name='Chemistry E2E', slug='chem-e2e')
        chap = Chapter.objects.create(subject=subj, name='Atomic E2E', slug='atomic-e2e', order=1)
        course = Course.objects.create(title='Course Vid E2E', slug='course-vid-e2e', exam=exam, is_published=True)
        Enrollment.objects.create(user=enrolled_student, course=course, status='ACTIVE')

        vid = Video.objects.create(
            title='E2E Lecture Video',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.QUEUED,
            original_key='originals/e2e_lec.mp4',
        )
        lecture = Lecture.objects.create(
            course=course,
            chapter=chap,
            title='E2E Lecture',
            slug='e2e-lecture',
            lecture_number=1,
            video=vid,
            is_published=True,
        )

        # 1. Unenrolled student gets 403
        self.client.force_authenticate(user=outsider_student)
        r_out = self.client.get(f'/api/content/lectures/{lecture.id}/playback/')
        self.assertEqual(r_out.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Enrolled student sees processing state while QUEUED, and fallback_url is None (even for .mp4 or .mkv)
        self.client.force_authenticate(user=enrolled_student)
        r_proc = self.client.get(f'/api/content/lectures/{lecture.id}/playback/')
        self.assertEqual(r_proc.status_code, status.HTTP_200_OK)
        self.assertEqual(r_proc.data['playback_state'], 'processing')
        self.assertIsNone(r_proc.data['manifest_url'])
        self.assertIsNone(r_proc.data['fallback_url'])

        # 2b. QUEUED .mkv also returns fallback_url is None
        vid.original_key = 'originals/e2e_lec.mkv'
        vid.save()
        r_mkv_queued = self.client.get(f'/api/content/lectures/{lecture.id}/playback/')
        self.assertEqual(r_mkv_queued.status_code, status.HTTP_200_OK)
        self.assertEqual(r_mkv_queued.data['playback_state'], 'processing')
        self.assertIsNone(r_mkv_queued.data['fallback_url'])

        # 2c. READY .mkv without HLS must still return fallback_url is None
        vid.status = Video.Status.READY
        vid.save()
        r_mkv_ready = self.client.get(f'/api/content/lectures/{lecture.id}/playback/')
        self.assertEqual(r_mkv_ready.status_code, status.HTTP_200_OK)
        self.assertIsNone(r_mkv_ready.data['fallback_url'])

        # Restore .mp4 for remaining checks
        vid.original_key = 'originals/e2e_lec.mp4'
        vid.save()

        # 3. READY with HLS + VIDEO_STREAMING_DOMAIN -> ready + master.m3u8
        vid.status = Video.Status.READY
        vid.hls_manifest_key = f'videos/{vid.id}/master.m3u8'
        vid.save()
        with override_settings(VIDEO_STREAMING_DOMAIN='video.adepteduverse.com'):
            r_hls = self.client.get(f'/api/content/lectures/{lecture.id}/playback/')
        self.assertEqual(r_hls.status_code, status.HTTP_200_OK)
        self.assertEqual(r_hls.data['playback_state'], 'ready')
        self.assertIn('/master.m3u8', r_hls.data['manifest_url'])

        # 4. READY with direct MP4 fallback (no HLS manifest yet)
        vid.hls_manifest_key = ''
        vid.save()
        with patch.object(storage_service, 'get_secure_video_url', return_value='https://r2.example.com/signed.mp4'):
            r_mp4 = self.client.get(f'/api/content/lectures/{lecture.id}/playback/')
        self.assertEqual(r_mp4.status_code, status.HTTP_200_OK)
        self.assertEqual(r_mp4.data['playback_state'], 'ready')
        self.assertEqual(r_mp4.data['manifest_url'], 'https://r2.example.com/signed.mp4')

        # 5. Abort on READY video must NOT delete it
        self.client.force_authenticate(user=self.admin)
        with patch.object(storage_service, 'abort_multipart_upload', return_value=True):
            r_abort_ready = self.client.post(
                '/api/content/videos/upload/abort/',
                {'video_id': str(vid.id), 'key': vid.original_key, 'upload_id': 'any'},
                format='json',
            )
        self.assertEqual(r_abort_ready.status_code, status.HTTP_200_OK)
        self.assertTrue(Video.objects.filter(id=vid.id).exists())

    def test_long_r2_upload_id_over_255_chars_succeeds_end_to_end(self):
        self.client.force_authenticate(user=self.admin)
        long_upload_id = 'r2_' + ('A' * 360)

        with patch.object(
            storage_service,
            'initiate_multipart_upload',
            return_value=(long_upload_id, 'originals/long_uid.mp4'),
        ):
            r_init = self.client.post(
                '/api/content/videos/upload/initiate/',
                {'filename': 'long.mp4', 'file_size': 2048, 'title': 'Long UploadId'},
                format='json',
            )
        self.assertEqual(r_init.status_code, status.HTTP_200_OK, r_init.data)
        self.assertEqual(r_init.data['upload_id'], long_upload_id)

        with patch.object(
            storage_service,
            'get_multipart_part_presigned_url',
            return_value='https://r2.example.com/part1',
        ):
            r_part = self.client.post(
                '/api/content/videos/upload/part-url/',
                {'key': 'originals/long_uid.mp4', 'upload_id': long_upload_id, 'part_number': 1},
                format='json',
            )
        self.assertEqual(r_part.status_code, status.HTTP_200_OK, r_part.data)

        with (
            patch.object(storage_service, 'complete_multipart_upload', return_value={'Key': 'originals/long_uid.mp4'}),
            patch('apps.content.tasks.transcode_video_hls_task.delay'),
        ):
            r_comp = self.client.post(
                '/api/content/videos/upload/complete/',
                {
                    'video_id': r_init.data['video_id'],
                    'key': 'originals/long_uid.mp4',
                    'upload_id': long_upload_id,
                    'parts': [{'PartNumber': 1, 'ETag': 'etag_long'}],
                },
                format='json',
            )
        self.assertEqual(r_comp.status_code, status.HTTP_200_OK, r_comp.data)

    def test_reap_stuck_video_processing_jobs_matches_null_hls_and_excludes_null_original(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.content.tasks import reap_stuck_video_processing_jobs

        old_time = timezone.now() - timedelta(minutes=45)
        stuck_null_hls = Video.objects.create(
            title='Stuck Null HLS',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.QUEUED,
            original_key='originals/stuck.mkv',
            hls_manifest_key=None,
        )
        stuck_no_orig = Video.objects.create(
            title='Stuck No Orig',
            video_source_type=Video.VideoSourceType.CLOUD,
            status=Video.Status.QUEUED,
            original_key=None,
            hls_manifest_key=None,
        )
        Video.objects.filter(id__in=[stuck_null_hls.id, stuck_no_orig.id]).update(updated_at=old_time)

        with patch('apps.content.tasks.transcode_video_hls_task.delay') as mock_delay:
            res = reap_stuck_video_processing_jobs()

        self.assertIn('Reaped 1 stuck video jobs', res)
        mock_delay.assert_called_once_with(str(stuck_null_hls.id))
        stuck_null_hls.refresh_from_db()
        self.assertEqual(stuck_null_hls.error_message, 'Automatically recovered after processing timeout.')
