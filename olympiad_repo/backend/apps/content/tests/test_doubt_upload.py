import io
from PIL import Image
from unittest.mock import patch
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework import status
from apps.content.models import Doubt

User = get_user_model()


class StudentDoubtImageUploadTests(TestCase):
    """
    Step 6: Student Doubt Solver image upload tests.
    Validates:
    - Authentication required (401 for anonymous).
    - Size check (400 for files > 5 MB).
    - Content & magic-byte check (400 for fake/corrupted images).
    - Per-user prefix isolation (images/doubts/{user.id}/...).
    - Rate limiting / throttling (429 on exceeding 10/min).
    - Doubt submission with image_url.
    """

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.student_a = User.objects.create_user(
            email='student_a@adepteduverse.com',
            username='student_a',
            password='TestPassword123!',
            role=User.Role.STUDENT,
        )
        self.student_b = User.objects.create_user(
            email='student_b@adepteduverse.com',
            username='student_b',
            password='TestPassword123!',
            role=User.Role.STUDENT,
        )
        self.upload_url = '/api/doubts/upload-image/'

    def tearDown(self):
        cache.clear()

    def _create_valid_image_file(self, filename='doubt.png', fmt='PNG', color='blue'):
        img = Image.new('RGB', (100, 100), color=color)
        buf = io.BytesIO()
        img.save(buf, format=fmt)
        buf.seek(0)
        return SimpleUploadedFile(filename, buf.getvalue(), content_type=f'image/{fmt.lower()}')

    def test_anonymous_upload_is_unauthorized(self):
        """Anonymous request returns 401 Unauthorized."""
        valid_file = self._create_valid_image_file()
        res = self.client.post(self.upload_url, {'image': valid_file}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_upload_rejects_missing_image(self):
        """Request without image file returns 400 Bad Request."""
        self.client.force_authenticate(user=self.student_a)
        res = self.client.post(self.upload_url, {}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('No image file provided', res.data.get('error', ''))

    def test_upload_rejects_fake_image_magic_bytes(self):
        """Files masquerading as images without genuine magic bytes return 400 Bad Request."""
        self.client.force_authenticate(user=self.student_a)
        fake_file = SimpleUploadedFile('fake.png', b'This is plain text not a png', content_type='image/png')
        res = self.client.post(self.upload_url, {'image': fake_file}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('magic bytes', res.data.get('error', '').lower())

    def test_upload_rejects_oversized_file(self):
        """Files exceeding 5 MB return 400 Bad Request."""
        self.client.force_authenticate(user=self.student_a)
        oversized = SimpleUploadedFile('large.jpg', b'\xff\xd8\xff' + b'0' * (5 * 1024 * 1024 + 10), content_type='image/jpeg')
        res = self.client.post(self.upload_url, {'image': oversized}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('5 MB', res.data.get('error', ''))

    def test_successful_upload_with_per_user_prefix(self):
        """
        Valid upload succeeds and stores file under per-user prefix:
        images/doubts/{student_a.id}/...
        Ensures students cannot overwrite each other's files.
        """
        self.client.force_authenticate(user=self.student_a)
        valid_file = self._create_valid_image_file('circuit_diagram.png', 'PNG')

        with patch('storage.service.storage_service.upload_public_file') as mock_upload:
            mock_upload.return_value = True
            res = self.client.post(self.upload_url, {'image': valid_file}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
            self.assertTrue(res.data.get('success'))
            image_url = res.data.get('image_url')
            self.assertIsNotNone(image_url)

            # Verify the uploaded object key contains the student's unique user ID prefix
            called_args = mock_upload.call_args[0]
            object_key = called_args[1]
            expected_prefix = f"images/doubts/{self.student_a.id}/"
            self.assertTrue(object_key.startswith(expected_prefix), f"Object key '{object_key}' does not start with '{expected_prefix}'")
            self.assertTrue(object_key.endswith('.webp'))

    def test_rate_limiting_throttle(self):
        """
        Uploading more than 10 images in a minute triggers 429 Too Many Requests.
        """
        self.client.force_authenticate(user=self.student_a)

        with patch('storage.service.storage_service.upload_public_file') as mock_upload:
            mock_upload.return_value = True

            # 10 successful requests allowed
            for i in range(10):
                valid_file = self._create_valid_image_file(f'diagram_{i}.png', 'PNG')
                res = self.client.post(self.upload_url, {'image': valid_file}, format='multipart')
                self.assertEqual(res.status_code, status.HTTP_200_OK, f"Request {i+1} failed: {res.data}")

            # 11th request must be throttled with 429
            blocked_file = self._create_valid_image_file('diagram_blocked.png', 'PNG')
            res_blocked = self.client.post(self.upload_url, {'image': blocked_file}, format='multipart')
            self.assertEqual(res_blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_create_doubt_with_uploaded_image_url(self):
        """
        Verify student can submit a Doubt record with the returned image_url.
        """
        from apps.academics.models import get_or_create_academic_class, Subject
        aclass, _ = get_or_create_academic_class('Class 11', slug='c11', code='11')
        subject = Subject.objects.create(academic_class=aclass, name='Physics Doubt', slug='phy-doubt')

        self.client.force_authenticate(user=self.student_a)
        payload = {
            'title': 'Rotational Motion Pulley Problem',
            'subject': subject.id,
            'question_text': 'Why does tension differ on two sides of a massive pulley?',
            'image_url': f'https://pub-r2.adepteduverse.com/images/doubts/{self.student_a.id}/diagram.webp'
        }
        res = self.client.post('/api/doubts/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['title'], 'Rotational Motion Pulley Problem')
        self.assertEqual(res.data['image_url'], payload['image_url'])

        # Verify in DB
        doubt = Doubt.objects.get(id=res.data['id'])
        self.assertEqual(doubt.student, self.student_a)
        self.assertEqual(doubt.image_url, payload['image_url'])
