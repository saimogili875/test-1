from unittest.mock import patch
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import (
    AcademicClass,
    Chapter,
    Course,
    CourseChapter,
    Enrollment,
    Subject,
    get_or_create_academic_class,
)
from apps.coursecontent.models import Asset
from apps.materials.models import StudyMaterial

User = get_user_model()


class StudyMaterialPhase2SecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.student_enrolled = User.objects.create_user(
            username='mat_enrolled',
            email='mat_enrolled@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.student_other = User.objects.create_user(
            username='mat_other',
            email='mat_other@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.admin = User.objects.create_superuser(
            username='mat_admin',
            email='mat_admin@example.com',
            password='Password123!',
        )

        self.cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        self.subject = Subject.objects.create(academic_class=self.cls11, name='Mat Physics', slug='mat-physics')
        self.chapter = Chapter.objects.create(subject=self.subject, name='Mat Vectors', slug='mat-vectors')
        self.course = Course.objects.create(title='Mat Course', slug='mat-course', price=999, is_published=True)
        self.course.classes.add(self.cls11)
        self.course.subjects.add(self.subject)
        CourseChapter.objects.create(course=self.course, chapter=self.chapter, order=1)

        Enrollment.objects.create(user=self.student_enrolled, course=self.course, status='ACTIVE')

        self.asset = Asset.objects.create(
            kind='PDF',
            r2_key='materials/notes_asset_123.pdf',
            original_filename='notes_asset_123.pdf',
            size_bytes=12345,
            content_type='application/pdf',
            sha256='f' * 64,
        )
        self.mat_asset = StudyMaterial.objects.create(
            title='Physics Notes (Asset)',
            asset=self.asset,
            subject=self.subject,
            chapter=self.chapter,
            is_published=True,
        )
        self.mat_legacy = StudyMaterial.objects.create(
            title='Legacy Notes (Key)',
            r2_object_key='materials/legacy_123.pdf',
            is_published=True,
        )
        self.mat_empty = StudyMaterial.objects.create(
            title='Empty Draft Reference',
            is_published=True,
        )

    @patch('storage.service.storage_service.get_material_download_url')
    def test_direct_r2_download_urls_are_blocked_and_viewer_is_strong(self, mock_get_url):
        mock_get_url.return_value = 'https://r2.example.com/should-not-leak.pdf'
        self.client.force_authenticate(user=self.student_enrolled)

        res = self.client.get('/api/materials/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        items = res.data.get('results', res.data) if isinstance(res.data, dict) else res.data
        by_id = {str(item['id']): item for item in items}

        for mat in (self.mat_asset, self.mat_legacy):
            data = by_id[str(mat.id)]
            self.assertEqual(data['download_url'], '')
            self.assertEqual(data['viewer_url'], f'/api/materials/{mat.id}/pages/')
            self.assertEqual(data['viewer_mode'], 'STRONG')
            self.assertFalse(data['is_downloadable'])

        empty_data = by_id[str(self.mat_empty.id)]
        self.assertEqual(empty_data['download_url'], '')
        self.assertIsNone(empty_data['viewer_url'])
        mock_get_url.assert_not_called()

    def test_anonymous_cannot_list_or_view_materials(self):
        self.assertEqual(self.client.get('/api/materials/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            self.client.get(f'/api/materials/{self.mat_asset.id}/pages/').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_course_linked_material_requires_enrollment_for_strong_viewer(self):
        # Unenrolled student gets 403 on metadata and page render
        self.client.force_authenticate(user=self.student_other)
        res_forbidden = self.client.get(f'/api/materials/{self.mat_asset.id}/pages/')
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Enrolled student gets 200 STRONG metadata and watermarked JPEG page
        self.client.force_authenticate(user=self.student_enrolled)
        res_meta = self.client.get(f'/api/materials/{self.mat_asset.id}/pages/')
        self.assertEqual(res_meta.status_code, status.HTTP_200_OK)
        self.assertEqual(res_meta.data['viewer_mode'], 'STRONG')
        self.assertFalse(res_meta.data['is_downloadable'])
        page_url = res_meta.data['pages'][0]['url']

        # Using enrolled student's token as another user must fail with 403
        self.client.force_authenticate(user=self.student_other)
        self.assertEqual(self.client.get(page_url).status_code, status.HTTP_403_FORBIDDEN)

        # Enrolled student renders inline no-store watermarked JPEG
        self.client.force_authenticate(user=self.student_enrolled)
        res_img = self.client.get(page_url)
        self.assertEqual(res_img.status_code, status.HTTP_200_OK)
        self.assertEqual(res_img['Content-Type'], 'image/jpeg')
        self.assertIn('no-store', res_img['Cache-Control'])

        # Admin can always view
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(
            self.client.get(f'/api/materials/{self.mat_asset.id}/pages/').status_code,
            status.HTTP_200_OK,
        )
