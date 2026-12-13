import uuid
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from apps.accounts.models import User
from apps.academics.models import Exam, AcademicClass, Subject, Chapter, Lecture, Course
from apps.content.models import Video
from apps.materials.models import StudyMaterial
from apps.coursecontent.models import Asset
from apps.progress.models import VideoProgress


class CrossExamContentSharingTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='admin_user',
            email='admin@example.com',
            password='Password123!',
            first_name='Admin',
            last_name='User',
            role='ADMIN'
        )
        self.student = User.objects.create_user(
            username='student_user',
            email='student@example.com',
            password='Password123!',
            first_name='Student',
            last_name='User',
            role='STUDENT'
        )
        self.client.force_authenticate(user=self.admin)

        # 1. Hierarchy: Standalone Class 11 -> Physics (JEE track) -> Kinematics
        self.exam_jee, _ = Exam.objects.get_or_create(slug='jee-main', defaults={'name': 'JEE Main', 'order': 1})
        self.class_jee11, _ = AcademicClass.objects.get_or_create(name='Class 11', defaults={'code': 'class11', 'slug': 'class-11', 'order': 1})
        self.subj_jee_physics, _ = Subject.objects.get_or_create(academic_class=self.class_jee11, slug='physics', defaults={'name': 'Physics', 'order': 1})
        self.course_jee, _ = Course.objects.get_or_create(
            slug='jee-2026-complete',
            defaults={
                'title': 'JEE 2026 Complete Batch',
                'exam': self.exam_jee,
                'is_published': True
            }
        )
        self.course_jee.classes.add(self.class_jee11)
        self.course_jee.subjects.add(self.subj_jee_physics)

        self.chap_kinematics, _ = Chapter.objects.get_or_create(
            subject=self.subj_jee_physics,
            slug='kinematics',
            defaults={'name': 'Kinematics', 'order': 1}
        )
        self.lec1, _ = Lecture.objects.get_or_create(
            chapter=self.chap_kinematics,
            slug='vectors-1d-motion',
            defaults={
                'lecture_number': 1,
                'title': 'Vectors & 1D Motion',
                'duration_seconds': 1800,
                'order': 1
            }
        )
        self.video = Video.objects.create(
            title='Vectors Foundation',
            video_source_type=Video.VideoSourceType.YOUTUBE,
            youtube_video_id='v_jee_001',
            duration_seconds=1800,
            status=Video.Status.READY
        )
        self.lec1.video = self.video
        self.lec1.save(update_fields=['video'])

        self.asset_pdf = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key=f'documents/kinematics-notes-{uuid.uuid4().hex[:6]}.pdf',
            original_filename='kinematics-notes.pdf',
            size_bytes=102400,
            content_type='application/pdf',
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            uploaded_by=self.admin
        )
        self.material, _ = StudyMaterial.objects.get_or_create(
            subject=self.subj_jee_physics,
            chapter=self.chap_kinematics,
            title='Kinematics Formula Sheet',
            defaults={'asset': self.asset_pdf, 'is_published': True}
        )

        # 2. Target Class 12 -> NEET Physics (to test sharing across Class/Subject/Course)
        self.exam_neet, _ = Exam.objects.get_or_create(slug='neet', defaults={'name': 'NEET', 'order': 2})
        self.class_neet11, _ = AcademicClass.objects.get_or_create(name='Class 12', defaults={'code': 'class12', 'slug': 'class-12', 'order': 2})
        self.subj_neet_physics, _ = Subject.objects.get_or_create(academic_class=self.class_neet11, slug='physics', defaults={'name': 'Physics', 'order': 1})
        self.course_neet, _ = Course.objects.get_or_create(
            slug='neet-2026-target',
            defaults={
                'title': 'NEET 2026 Target Batch',
                'exam': self.exam_neet,
                'is_published': True
            }
        )
        self.course_neet.classes.add(self.class_neet11)
        self.course_neet.subjects.add(self.subj_neet_physics)

    def test_share_chapter_link_mode_and_edit_video_once(self):
        """
        Share Kinematics from JEE Class 11 to NEET Class 11 using Link mode,
        edit the video once, and check both courses show the change.
        """
        # 1. Share Chapter using LINK mode
        share_url = f'/api/admin-panel/chapters/{self.chap_kinematics.id}/share/'
        res = self.client.post(share_url, {
            'target_subject_ids': [self.subj_neet_physics.id],
            'mode': 'LINK'
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['created_count'], 1)

        # 2. Verify NEET Physics now has Chapter Kinematics
        neet_chap = Chapter.objects.filter(subject=self.subj_neet_physics, name='Kinematics').first()
        self.assertIsNotNone(neet_chap)
        self.assertEqual(neet_chap.source_chapter_id, self.chap_kinematics.id)
        self.assertEqual(neet_chap.share_mode, 'LINK')

        # 3. Verify NEET Kinematics has Lecture 1 linked to JEE Lecture 1
        neet_lec1 = neet_chap.lectures.first()
        self.assertIsNotNone(neet_lec1)
        self.assertEqual(neet_lec1.source_lecture_id, self.lec1.id)
        self.assertEqual(neet_lec1.share_mode, 'LINK')
        self.assertEqual(neet_lec1.effective_video.id, self.video.id)
        self.assertEqual(neet_lec1.effective_video.youtube_video_id, 'v_jee_001')

        # 4. Verify StudyMaterial was also shared without re-uploading
        neet_mat = StudyMaterial.objects.filter(chapter=neet_chap).first()
        self.assertIsNotNone(neet_mat)
        self.assertEqual(neet_mat.asset_id, self.asset_pdf.id)

        # 5. EDIT VIDEO ONCE
        self.video.title = 'Vectors & 1D Motion - Remastered 4K'
        self.video.youtube_video_id = 'v_updated_999'
        self.video.save()

        # 6. Verify BOTH courses resolve the updated video
        self.lec1.refresh_from_db()
        neet_lec1.refresh_from_db()
        self.assertEqual(self.lec1.effective_video.youtube_video_id, 'v_updated_999')
        self.assertEqual(neet_lec1.effective_video.youtube_video_id, 'v_updated_999')

        # Check API endpoint for video resolution on both lectures
        res_jee = self.client.get(f'/api/content/lectures/{self.lec1.id}/video/')
        self.assertEqual(res_jee.status_code, status.HTTP_200_OK)
        self.assertEqual(res_jee.data['video_url'], 'https://www.youtube.com/watch?v=v_updated_999')

        res_neet = self.client.get(f'/api/content/lectures/{neet_lec1.id}/video/')
        self.assertEqual(res_neet.status_code, status.HTTP_200_OK)
        self.assertEqual(res_neet.data['video_url'], 'https://www.youtube.com/watch?v=v_updated_999')

    def test_used_in_courses_count_and_deletion_protection(self):
        """
        Verify 'used in N courses' count and that deletion is blocked with 409 while in use.
        """
        # Share to NEET
        self.client.post(f'/api/admin-panel/chapters/{self.chap_kinematics.id}/share/', {
            'target_subject_ids': [self.subj_neet_physics.id],
            'mode': 'LINK'
        }, format='json')

        # Check video used in courses
        res_video = self.client.get(f'/api/admin-panel/videos/{self.video.id}/')
        self.assertEqual(res_video.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(res_video.data['used_in_courses_count'], 2)
        self.assertIn('course', res_video.data['used_in_courses_label'].lower())

        # Check asset used in courses
        res_asset = self.client.get(f'/api/admin-panel/assets/{self.asset_pdf.id}/')
        self.assertEqual(res_asset.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(res_asset.data['used_in_courses_count'], 2)

        # Deleting video via admin viewset should be BLOCKED (409 CONFLICT)
        del_res = self.client.delete(f'/api/admin-panel/videos/{self.video.id}/')
        self.assertEqual(del_res.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('used in', del_res.data['detail'])

        # Deleting video via content delete view should also be BLOCKED (409 CONFLICT)
        del_content_res = self.client.delete(f'/api/content/videos/{self.video.id}/delete/')
        self.assertEqual(del_content_res.status_code, status.HTTP_409_CONFLICT)

        # Deleting asset should also be BLOCKED (409 CONFLICT)
        del_asset_res = self.client.delete(f'/api/admin-panel/assets/{self.asset_pdf.id}/')
        self.assertEqual(del_asset_res.status_code, status.HTTP_409_CONFLICT)

    def test_student_progress_stays_strictly_per_course(self):
        """
        Ensure student progress in JEE does NOT leak to NEET even when sharing the same video.
        """
        self.client.post(f'/api/admin-panel/chapters/{self.chap_kinematics.id}/share/', {
            'target_subject_ids': [self.subj_neet_physics.id],
            'mode': 'LINK'
        }, format='json')

        neet_chap = Chapter.objects.get(subject=self.subj_neet_physics, name='Kinematics')
        neet_lec1 = neet_chap.lectures.first()

        # Authenticate as student
        self.client.force_authenticate(user=self.student)

        # Student watches JEE Lecture 1 to completion
        prog_res = self.client.post('/api/progress/video/', {
            'lecture_id': str(self.lec1.id),
            'video_id': self.video.id,
            'watched_seconds': 1800,
            'completed': True
        }, format='json')
        self.assertEqual(prog_res.status_code, status.HTTP_200_OK)

        # Verify progress exists for JEE lecture
        jee_progress = VideoProgress.objects.filter(user=self.student, lecture=self.lec1).first()
        self.assertIsNotNone(jee_progress)
        self.assertTrue(jee_progress.completed)

        # Verify progress does NOT exist for NEET lecture
        neet_progress = VideoProgress.objects.filter(user=self.student, lecture=neet_lec1).first()
        self.assertIsNone(neet_progress)

    def test_subject_lookup_by_id_and_scoped_slug(self):
        """
        Verify subject lookup by ID and scoped class slug prevents cross-exam collision.
        """
        # Exact ID lookup returns chapters for the correct JEE subject
        res_jee = self.client.get(f'/api/academics/subjects/{self.subj_jee_physics.id}/chapters/')
        self.assertEqual(res_jee.status_code, status.HTTP_200_OK)
        jee_chapter_names = [c['name'] for c in res_jee.data]
        self.assertIn('Kinematics', jee_chapter_names)

        # Scoped slug lookup with NEET class param returns NEET physics chapters (empty before share),
        # not JEE physics chapters!
        res_neet = self.client.get(f'/api/academics/subjects/physics/chapters/?class={self.class_neet11.id}')
        self.assertEqual(res_neet.status_code, status.HTTP_200_OK)
        neet_chapter_names = [c['name'] for c in res_neet.data]
        self.assertNotIn('Kinematics', neet_chapter_names)

        # Scoped slug lookup with JEE class param returns JEE physics chapters
        res_scoped_jee = self.client.get(f'/api/academics/subjects/physics/chapters/?class={self.class_jee11.id}')
        self.assertEqual(res_scoped_jee.status_code, status.HTTP_200_OK)
        scoped_jee_names = [c['name'] for c in res_scoped_jee.data]
        self.assertIn('Kinematics', scoped_jee_names)
