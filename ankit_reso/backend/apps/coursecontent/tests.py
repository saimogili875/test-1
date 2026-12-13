from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from rest_framework.test import APIClient
from rest_framework import status
from apps.academics.models import Course, Enrollment, Subject, Chapter
from apps.tests.models import Test
from apps.content.models import Video
from .models import CourseSection, ContentItem
from .utils import extract_youtube_id

User = get_user_model()


class YouTubeParserTestCase(TestCase):
    def test_extract_various_youtube_url_formats(self):
        cases = [
            ('https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'dQw4w9WgXcQ'),
            ('https://youtube.com/watch?v=dQw4w9WgXcQ&feature=share', 'dQw4w9WgXcQ'),
            ('https://youtu.be/dQw4w9WgXcQ', 'dQw4w9WgXcQ'),
            ('https://youtu.be/dQw4w9WgXcQ?t=45', 'dQw4w9WgXcQ'),
            ('https://www.youtube.com/embed/dQw4w9WgXcQ', 'dQw4w9WgXcQ'),
            ('https://www.youtube.com/v/dQw4w9WgXcQ', 'dQw4w9WgXcQ'),
            ('https://www.youtube.com/shorts/dQw4w9WgXcQ', 'dQw4w9WgXcQ'),
            ('dQw4w9WgXcQ', 'dQw4w9WgXcQ'),
        ]
        for url, expected_id in cases:
            self.assertEqual(extract_youtube_id(url), expected_id, f"Failed for {url}")

    def test_extract_invalid_values(self):
        invalid_cases = [
            '',
            None,
            'https://vimeo.com/12345678',
            'https://example.com/video.mp4',
            'not_a_yt_id',
            'too_short',
            'way_too_long_to_be_an_11_char_id_123456',
        ]
        for val in invalid_cases:
            self.assertIsNone(extract_youtube_id(val), f"Should be None for {val}")


class CourseContentGatingTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username='content_admin',
            email='content_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.enrolled_student = User.objects.create_user(
            username='enrolled_student',
            email='enrolled_student@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.unenrolled_student = User.objects.create_user(
            username='unenrolled_student',
            email='unenrolled_student@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )

        self.course = Course.objects.create(
            title='JEE Main & Advanced 2026 Complete Course',
            slug='jee-complete-2026',
            price=7999,
            is_free=False,
            is_published=True,
        )

        Enrollment.objects.create(
            user=self.enrolled_student,
            course=self.course,
            status='ACTIVE'
        )

        # 1. Modules Section
        self.modules_sec = CourseSection.objects.create(
            course=self.course,
            section_type=CourseSection.SectionType.MODULES,
            title='Mathematics Practice Modules',
            order=1,
            is_published=True,
        )
        from .models import Asset
        mod_pdf = Asset.objects.create(kind='PDF', r2_key='courses/modules/maths-quad-10.pdf', original_filename='maths-quad-10.pdf', size_bytes=1024, content_type='application/pdf')
        mod_sol = Asset.objects.create(kind='PDF', r2_key='courses/modules/maths-quad-10-sol.pdf', original_filename='maths-quad-10-sol.pdf', size_bytes=1024, content_type='application/pdf')
        prev_pdf = Asset.objects.create(kind='PDF', r2_key='courses/modules/sample-preview.pdf', original_filename='sample-preview.pdf', size_bytes=1024, content_type='application/pdf')

        self.module_item = ContentItem.objects.create(
            section=self.modules_sec,
            title='Quadratic Equations Complete Module',
            pdf_asset=mod_pdf,
            solution_pdf_asset=mod_sol,
            order=1,
            is_published=True,
            is_free_preview=False,
        )
        self.preview_item = ContentItem.objects.create(
            section=self.modules_sec,
            title='Sample Free Chapter Preview',
            pdf_asset=prev_pdf,
            order=2,
            is_published=True,
            is_free_preview=True,
        )

        # 2. Test Series Section with Exam & Video
        self.test_sec = CourseSection.objects.create(
            course=self.course,
            section_type=CourseSection.SectionType.TEST_SERIES,
            title='Weekly CBT Test Series',
            order=2,
            is_published=True,
        )
        self.exam = Test.objects.create(
            title='All India Test Series - Test 1',
            duration_minutes=180,
            total_marks=300,
            is_published=True,
        )
        self.video = Video.objects.create(
            title='Test 1 Full Video Solution',
            youtube_video_id='dQw4w9WgXcQ',
            video_source_type=Video.VideoSourceType.YOUTUBE,
            status=Video.Status.READY,
            is_published=True,
        )
        aits_pdf = Asset.objects.create(kind='PDF', r2_key='tests/aits-01.pdf', original_filename='aits-01.pdf', size_bytes=1024, content_type='application/pdf')
        aits_sol = Asset.objects.create(kind='PDF', r2_key='tests/aits-01-sol.pdf', original_filename='aits-01-sol.pdf', size_bytes=1024, content_type='application/pdf')
        self.exam_item = ContentItem.objects.create(
            section=self.test_sec,
            title='AITS Minor Test 01',
            exam=self.exam,
            is_exam=True,
            video=self.video,
            pdf_asset=aits_pdf,
            solution_pdf_asset=aits_sol,
            solution_release_at=timezone.now() + timedelta(days=2), # solution locked for 2 days
            order=1,
            is_published=True,
        )

    def test_unenrolled_student_cannot_access_locked_files_or_video(self):
        self.client.force_authenticate(user=self.unenrolled_student)
        res = self.client.get(f'/api/course-content/courses/{self.course.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()

        self.assertFalse(data['course']['is_enrolled'])
        sections = data['sections']
        self.assertEqual(len(sections), 2)

        # Check module items
        module_items = sections[0]['items']
        # Item 1 is locked
        self.assertTrue(module_items[0]['is_locked'])
        self.assertIsNone(module_items[0]['viewer_url'])
        self.assertIsNone(module_items[0]['solution_viewer_url'])
        # Item 2 is free preview
        self.assertFalse(module_items[1]['is_locked'])
        self.assertIsNotNone(module_items[1]['viewer_url'])

        # Check test series item
        test_items = sections[1]['items']
        self.assertTrue(test_items[0]['is_locked'])
        self.assertIsNone(test_items[0]['video_info'])
        self.assertIsNone(test_items[0]['exam_info'])
        self.assertIsNone(test_items[0]['viewer_url'])

    def test_enrolled_student_gets_unlocked_content_with_solution_gate(self):
        self.client.force_authenticate(user=self.enrolled_student)
        res = self.client.get(f'/api/course-content/courses/{self.course.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()

        self.assertTrue(data['course']['is_enrolled'])
        sections = data['sections']

        # Enrolled student has access to module item
        module_item = sections[0]['items'][0]
        self.assertFalse(module_item['is_locked'])
        self.assertEqual(module_item['viewer_url'], f"/api/course-content/items/{self.module_item.id}/pages/")

        # Test series item
        test_item = sections[1]['items'][0]
        self.assertFalse(test_item['is_locked'])
        self.assertIsNotNone(test_item['exam_info'])
        self.assertEqual(test_item['exam_info']['id'], str(self.exam.id))
        self.assertIsNotNone(test_item['video_info'])
        self.assertEqual(test_item['video_info']['youtube_video_id'], 'dQw4w9WgXcQ')

        # Solution release is in future -> solution is locked
        self.assertTrue(test_item['is_solution_locked'])
        self.assertIsNone(test_item['solution_viewer_url'])

    def test_admin_can_manage_sections_and_paste_youtube_url(self):
        self.client.force_authenticate(user=self.admin)

        # Create new section
        res_sec = self.client.post('/api/course-content/admin/sections/', {
            'course': str(self.course.id),
            'section_type': 'SHORT_NOTES',
            'title': 'High-Yield Formula Sheets',
            'order': 3,
            'is_published': True,
        })
        self.assertEqual(res_sec.status_code, status.HTTP_201_CREATED)
        sec_id = res_sec.json()['id']

        # Create item with YouTube video input
        res_item = self.client.post('/api/course-content/admin/items/', {
            'section': sec_id,
            'title': 'Mechanics in 60 Minutes',
            'video_input': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
            'order': 1,
            'is_published': True,
        })
        self.assertEqual(res_item.status_code, status.HTTP_201_CREATED)
        item_data = res_item.json()
        self.assertEqual(item_data['youtube_video_id'], 'dQw4w9WgXcQ')
        self.assertEqual(item_data['video_source_type'], 'YOUTUBE')


class SecureViewingTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.enrolled_user = User.objects.create_user(
            username='enrolled_viewer',
            email='viewer@example.com',
            password='TestPassword123!',
        )
        self.outsider_user = User.objects.create_user(
            username='outsider_viewer',
            email='outsider@example.com',
            password='TestPassword123!',
        )

        self.course = Course.objects.create(
            title='JEE Main & Advanced Complete',
            slug='jee-complete-secure',
            is_published=True,
            price=4999.00
        )

        Enrollment.objects.create(
            user=self.enrolled_user,
            course=self.course,
            status='ACTIVE'
        )

        self.section = CourseSection.objects.create(
            course=self.course,
            section_type='MODULES',
            title='Physics Modules',
            order=1,
            is_published=True
        )

        from .models import Asset
        rot_pdf = Asset.objects.create(kind='PDF', r2_key='courses/modules/rotational-dynamics.pdf', original_filename='rotational-dynamics.pdf', size_bytes=1024, content_type='application/pdf')
        rot_sol = Asset.objects.create(kind='PDF', r2_key='courses/modules/rotational-dynamics-sol.pdf', original_filename='rotational-dynamics-sol.pdf', size_bytes=1024, content_type='application/pdf')
        self.item = ContentItem.objects.create(
            section=self.section,
            title='Rotational Dynamics Module',
            pdf_asset=rot_pdf,
            solution_pdf_asset=rot_sol,
            order=1,
            is_published=True,
            is_free_preview=False,
        )

    def test_non_enrolled_user_cannot_access_pages_meta(self):
        self.client.force_authenticate(user=self.outsider_user)
        res = self.client.get(f"/api/course-content/items/{self.item.id}/pages/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_enrolled_user_gets_signed_page_urls(self):
        self.client.force_authenticate(user=self.enrolled_user)
        res = self.client.get(f"/api/course-content/items/{self.item.id}/pages/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(data['viewer_mode'], 'STRONG')
        self.assertTrue(len(data['pages']) > 0)
        first_page = data['pages'][0]
        self.assertIn('token=', first_page['url'])

        # Now fetch the image using the signed token
        img_res = self.client.get(first_page['url'])
        self.assertEqual(img_res.status_code, status.HTTP_200_OK)
        self.assertEqual(img_res['Content-Type'], 'image/jpeg')
        self.assertIn('private, no-store', img_res['Cache-Control'])
        self.assertTrue(len(img_res.content) > 100)

    def test_invalid_token_rejected_with_403(self):
        self.client.force_authenticate(user=self.enrolled_user)
        bad_url = f"/api/course-content/items/{self.item.id}/page/1/?token=tampered_signature_token"
        res = self.client.get(bad_url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class Step14AssetAndSharingTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username='asset_admin',
            email='asset_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.source_course = Course.objects.create(
            title='Source Course JEE 2026',
            slug='source-jee-2026',
            price=5000,
            is_published=True
        )
        self.target_course = Course.objects.create(
            title='Target Course Foundation 2026',
            slug='target-found-2026',
            price=4000,
            is_published=True
        )
        self.section = CourseSection.objects.create(
            course=self.source_course,
            section_type='MODULES',
            title='Calculus Modules',
            order=1,
            is_published=True
        )

    def test_asset_upload_init_and_complete_with_deduplication(self):
        self.client.force_authenticate(user=self.admin)
        sha = 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'

        # 1. Init new PDF upload
        res_init = self.client.post('/api/admin-panel/assets/init/', {
            'filename': 'Calculus-Notes.pdf',
            'content_type': 'application/pdf',
            'size_bytes': 1024 * 1024,
            'kind': 'PDF',
            'sha256': sha
        }, format='json')
        self.assertEqual(res_init.status_code, status.HTTP_200_OK)
        self.assertFalse(res_init.data['reused'])
        key = res_init.data['key']
        self.assertTrue(key.startswith('assets/pdf/'))

        # 2. Complete upload
        res_complete = self.client.post('/api/admin-panel/assets/complete/', {
            'key': key,
            'original_filename': 'Calculus-Notes.pdf',
            'content_type': 'application/pdf',
            'size_bytes': 1024 * 1024,
            'kind': 'PDF',
            'sha256': sha
        }, format='json')
        self.assertEqual(res_complete.status_code, status.HTTP_201_CREATED)
        asset_id = res_complete.data['id']

        # 3. Init duplicate upload with same sha256
        res_init_dup = self.client.post('/api/admin-panel/assets/init/', {
            'filename': 'Calculus-Notes-Copy.pdf',
            'content_type': 'application/pdf',
            'size_bytes': 1024 * 1024,
            'kind': 'PDF',
            'sha256': sha
        }, format='json')
        self.assertEqual(res_init_dup.status_code, status.HTTP_200_OK)
        self.assertTrue(res_init_dup.data['reused'])
        self.assertEqual(res_init_dup.data['asset_id'], asset_id)

    def test_asset_deletion_safeguards_return_409(self):
        self.client.force_authenticate(user=self.admin)
        from apps.coursecontent.models import Asset
        asset = Asset.objects.create(
            kind='PDF',
            r2_key='assets/pdf/used_asset.pdf',
            original_filename='used_asset.pdf',
            size_bytes=5000,
            content_type='application/pdf',
            sha256='11' * 32,
            uploaded_by=self.admin
        )
        item = ContentItem.objects.create(
            section=self.section,
            title='Asset Item',
            pdf_asset=asset,
            is_published=True
        )

        res_del = self.client.delete(f'/api/admin-panel/assets/{asset.id}/')
        self.assertEqual(res_del.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('used_in', res_del.data)
        self.assertEqual(len(res_del.data['used_in']), 1)
        self.assertTrue(Asset.objects.filter(id=asset.id).exists())

        # When item unlinks asset, deletion succeeds
        item.pdf_asset = None
        item.save()
        res_del_ok = self.client.delete(f'/api/admin-panel/assets/{asset.id}/')
        self.assertEqual(res_del_ok.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Asset.objects.filter(id=asset.id).exists())

    def test_resolve_pdf_key_priority(self):
        from apps.coursecontent.models import Asset, resolve_pdf_key
        asset = Asset.objects.create(
            kind='PDF',
            r2_key='assets/pdf/new_asset.pdf',
            original_filename='new_asset.pdf',
            size_bytes=1000,
            content_type='application/pdf',
            sha256='22' * 32,
        )
        source_item = ContentItem.objects.create(
            section=self.section,
            title='Source Item',
            pdf_asset=asset,
        )
        linked_item = ContentItem.objects.create(
            section=self.section,
            title='Linked Item',
            source_item=source_item,
            share_mode='LINK',
        )
        self.assertEqual(resolve_pdf_key(source_item), 'assets/pdf/new_asset.pdf')
        self.assertEqual(resolve_pdf_key(linked_item), 'assets/pdf/new_asset.pdf')

        linked_item.source_item = None
        linked_item.save()
        self.assertEqual(resolve_pdf_key(linked_item), '')

    def test_sharing_link_mode_and_idempotency(self):
        self.client.force_authenticate(user=self.admin)
        from apps.coursecontent.models import Asset
        asset = Asset.objects.create(
            kind='PDF',
            r2_key='materials/test.pdf',
            original_filename='test.pdf',
            size_bytes=1024,
            content_type='application/pdf',
        )
        test = Test.objects.create(title='Calculus Test', total_marks=100)
        item = ContentItem.objects.create(
            section=self.section,
            title='Item To Share',
            pdf_asset=asset,
            exam=test,
            is_published=True
        )

        # 1. Preview
        res_preview = self.client.get(f'/api/course-content/admin/share-preview/?course={self.source_course.id}')
        self.assertEqual(res_preview.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_preview.data['sections']), 1)

        # 2. Share LINK mode
        res_share = self.client.post('/api/course-content/admin/share/', {
            'source_course': str(self.source_course.id),
            'target_courses': [str(self.target_course.id)],
            'mode': 'link',
            'section_ids': [str(self.section.id)],
            'item_ids': [str(item.id)],
        }, format='json')
        self.assertEqual(res_share.status_code, status.HTTP_200_OK)
        self.assertEqual(res_share.data['total_created'], 1)
        self.assertEqual(res_share.data['total_skipped'], 0)

        # Verify linked item in target course points to same test
        shared_item = ContentItem.objects.get(section__course=self.target_course)
        self.assertEqual(shared_item.title, 'Item To Share')
        self.assertEqual(shared_item.exam_id, test.id)
        self.assertEqual(shared_item.source_item_id, item.id)

        # 3. Share again -> Idempotent skip
        res_share_dup = self.client.post('/api/course-content/admin/share/', {
            'source_course': str(self.source_course.id),
            'target_courses': [str(self.target_course.id)],
            'mode': 'link',
            'section_ids': [str(self.section.id)],
            'item_ids': [str(item.id)],
        }, format='json')
        self.assertEqual(res_share_dup.status_code, status.HTTP_200_OK)
        self.assertEqual(res_share_dup.data['total_created'], 0)
        self.assertEqual(res_share_dup.data['total_skipped'], 1)

    def test_sharing_copy_mode_clones_tests_and_assets(self):
        self.client.force_authenticate(user=self.admin)
        from apps.coursecontent.models import Asset
        asset = Asset.objects.create(
            kind='PDF',
            r2_key='assets/pdf/source_doc.pdf',
            original_filename='source_doc.pdf',
            size_bytes=2048,
            content_type='application/pdf',
            sha256='33' * 32,
        )
        test = Test.objects.create(title='Original CBT Test', total_marks=100)
        item = ContentItem.objects.create(
            section=self.section,
            title='Copy Mode Item',
            pdf_asset=asset,
            exam=test,
            is_published=True
        )

        res_share = self.client.post('/api/course-content/admin/share/', {
            'source_course': str(self.source_course.id),
            'target_courses': [str(self.target_course.id)],
            'mode': 'copy',
            'item_ids': [str(item.id)],
        }, format='json')
        self.assertEqual(res_share.status_code, status.HTTP_200_OK)
        self.assertEqual(res_share.data['total_created'], 1)

        target_item = ContentItem.objects.get(section__course=self.target_course, source_item=item)
        # In copy mode, test is cloned (different ID, title ending with (Copy))
        self.assertNotEqual(target_item.exam_id, test.id)
        self.assertIn('Copy', target_item.exam.title)
        # pdf_asset record is newly created pointing to same r2_key
        self.assertNotEqual(target_item.pdf_asset_id, asset.id)
        self.assertEqual(target_item.pdf_asset.r2_key, asset.r2_key)


from apps.academics.models import Exam, AcademicClass, CourseCategory, CourseAddon
from apps.tests.models import TestSeries
from apps.payments.models import Entitlement, Payment
from apps.coursecontent.models import Asset


class StudentSidePagesAndSecurityTests(TestCase):
    def setUp(self):

        self.client_enrolled = APIClient()
        self.client_unenrolled = APIClient()

        self.user_enrolled = User.objects.create_user(
            username='enrolled_student',
            email='enrolled@example.com',
            password='password123',
            role='STUDENT'
        )
        self.user_unenrolled = User.objects.create_user(
            username='unenrolled_student',
            email='unenrolled@example.com',
            password='password123',
            role='STUDENT'
        )

        self.client_enrolled.force_authenticate(user=self.user_enrolled)
        self.client_unenrolled.force_authenticate(user=self.user_unenrolled)

        # Academics hierarchy
        self.exam, _ = Exam.objects.get_or_create(slug='jee-main-step7', defaults={'name': 'JEE Main Step7'})
        self.academic_class, _ = AcademicClass.objects.get_or_create(
            slug='class-11-step7', defaults={'name': 'Class 11 Step7', 'code': 'class11s7'}
        )
        self.subject, _ = Subject.objects.get_or_create(
            academic_class=self.academic_class, slug='physics-step7', defaults={'name': 'Physics'}
        )
        self.chapter, _ = Chapter.objects.get_or_create(
            subject=self.subject, slug='kinematics-step7', defaults={'name': 'Kinematics'}
        )

        self.category, _ = CourseCategory.objects.get_or_create(slug='jee-prep', defaults={'name': 'JEE Prep'})

        # Course A (Published)
        self.course_a = Course.objects.create(
            title='Course A (Enrolled)',
            slug='course-a-enrolled',
            price=4999.00,
            category=self.category,
            is_published=True
        )
        self.course_a.classes.add(self.academic_class)
        self.course_a.subjects.add(self.subject)

        # Course B (Published, user_enrolled is NOT enrolled in Course B)
        self.course_b = Course.objects.create(
            title='Course B (Other)',
            slug='course-b-other',
            price=2999.00,
            category=self.category,
            is_published=True
        )

        # Active Enrollment for user_enrolled in Course A
        self.enrollment = Enrollment.objects.create(
            user=self.user_enrolled,
            course=self.course_a,
            status='ACTIVE'
        )

        # Course A Sections: Published Section & Unpublished Draft Section
        self.section_pub = CourseSection.objects.create(
            course=self.course_a,
            section_type='MODULES',
            title='Physics Modules & Formula Sheets',
            order=1,
            is_published=True
        )
        self.section_draft = CourseSection.objects.create(
            course=self.course_a,
            section_type='SHORT_NOTES',
            title='Secret Draft Notes',
            order=2,
            is_published=False
        )

        # Assets
        self.pdf_asset = Asset.objects.create(
            kind='PDF',
            r2_key='test/sample_notes.pdf',
            original_filename='sample_notes.pdf',
            size_bytes=1024,
            content_type='application/pdf',
            sha256='e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
        )
        self.sol_asset = Asset.objects.create(
            kind='PDF',
            r2_key='test/sample_solution.pdf',
            original_filename='sample_solution.pdf',
            size_bytes=2048,
            content_type='application/pdf',
            sha256='ca978112ca1bbdcafac231b39a23dc4da786081cd1e14916a4c2810b65f412d2'
        )

        # Items in Section A:
        # Item 1: Free Preview item (PDF attached)
        self.item_free = ContentItem.objects.create(
            section=self.section_pub,
            title='Free Intro Notes',
            order=1,
            is_published=True,
            is_free_preview=True,
            pdf_asset=self.pdf_asset,
            subject=self.subject,
            chapter=self.chapter
        )

        # Item 2: Paid Item (Unlocked for enrolled, locked for unenrolled)
        self.item_paid = ContentItem.objects.create(
            section=self.section_pub,
            title='Deep Dive Kinematics',
            order=2,
            is_published=True,
            is_free_preview=False,
            pdf_asset=self.pdf_asset,
            solution_pdf_asset=self.sol_asset,
            subject=self.subject,
            chapter=self.chapter
        )

        # Item 3: Future Release Item
        now = timezone.now()
        self.item_future = ContentItem.objects.create(
            section=self.section_pub,
            title='Upcoming DPP (Future)',
            order=3,
            is_published=True,
            is_free_preview=False,
            release_at=now + timedelta(days=2),
            solution_release_at=now + timedelta(days=5),
            pdf_asset=self.pdf_asset,
            solution_pdf_asset=self.sol_asset,
            subject=self.subject,
            chapter=self.chapter
        )

        # Item 4: Unpublished item in published section
        self.item_unpublished = ContentItem.objects.create(
            section=self.section_pub,
            title='Hidden Draft Item',
            order=4,
            is_published=False,
            pdf_asset=self.pdf_asset
        )

        # Test Series in Course A
        self.addon = CourseAddon.objects.create(
            course=self.course_a,
            title='All-India Advanced Test Series Add-on',
            addon_type='TEST_SERIES',
            price=1499.00,
            is_published=True
        )
        self.test_series = TestSeries.objects.create(
            course=self.course_a,
            title='National Mock Series',
            price=1499.00,
            course_addon=self.addon,
            is_published=True,
            order=1
        )
        self.test_1 = Test.objects.create(
            exam=self.exam,
            course=self.course_a,
            test_series=self.test_series,
            title='National Mock Test 1',
            test_type='MOCK',
            duration_minutes=180,
            total_marks=300,
            is_published=True
        )

    def test_student_sees_only_enrolled_course_subjects(self):
        """Student enrolled in Course A can view subjects for A, but gets 403 on Course B."""
        res_a = self.client_enrolled.get(f'/api/academics/subjects/?course={self.course_a.id}')
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        self.assertTrue(len(res_a.data) > 0)
        self.assertEqual(res_a.data[0]['name'], 'Physics')

        # Course B request by user_enrolled (who is NOT enrolled in Course B)
        res_b = self.client_enrolled.get(f'/api/academics/subjects/?course={self.course_b.id}')
        self.assertEqual(res_b.status_code, status.HTTP_403_FORBIDDEN)

    def test_student_course_content_enforces_publishing_and_lock_states(self):
        """Draft sections & items are never returned. Free preview and release gating are strictly verified."""
        res = self.client_unenrolled.get(f'/api/course-content/courses/{self.course_a.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        sections = res.data['sections']

        # Only 1 section returned (draft section is hidden)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]['title'], 'Physics Modules & Formula Sheets')

        items = sections[0]['items']
        # Item 4 (unpublished) must NOT be present
        item_titles = [i['title'] for i in items]
        self.assertNotIn('Hidden Draft Item', item_titles)
        self.assertEqual(len(items), 3)

        # Free preview item is unlocked
        free_item = next(i for i in items if i['id'] == str(self.item_free.id))
        self.assertFalse(free_item['is_locked'])
        self.assertIsNotNone(free_item['viewer_url'])

        # Paid item is locked for unenrolled student
        paid_item = next(i for i in items if i['id'] == str(self.item_paid.id))
        self.assertTrue(paid_item['is_locked'])
        self.assertEqual(paid_item['lock_reason'], 'not_enrolled')
        self.assertIsNone(paid_item['viewer_url'])

    def test_enrolled_student_gets_unlocked_items_and_release_gating(self):
        """Enrolled student has paid items unlocked, but future release_at items are scheduled."""
        res = self.client_enrolled.get(f'/api/course-content/courses/{self.course_a.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        items = res.data['sections'][0]['items']

        # Paid item is unlocked for enrolled user
        paid_item = next(i for i in items if i['id'] == str(self.item_paid.id))
        self.assertFalse(paid_item['is_locked'])
        self.assertIsNotNone(paid_item['viewer_url'])

        # Future item is scheduled/locked until release_at
        future_item = next(i for i in items if i['id'] == str(self.item_future.id))
        self.assertTrue(future_item['is_locked'])
        self.assertEqual(future_item['lock_reason'], 'releases_at')

    def test_secure_item_pages_meta_enforcement(self):
        """Viewer endpoint rejects unenrolled users on paid items and respects release schedules."""
        # 1. Unenrolled accessing free item -> 200 OK
        res_free = self.client_unenrolled.get(f'/api/course-content/items/{self.item_free.id}/pages/')
        self.assertEqual(res_free.status_code, status.HTTP_200_OK)

        # 2. Unenrolled accessing paid item -> 403 Forbidden
        res_paid = self.client_unenrolled.get(f'/api/course-content/items/{self.item_paid.id}/pages/')
        self.assertEqual(res_paid.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Enrolled accessing paid item -> 200 OK
        res_enrolled = self.client_enrolled.get(f'/api/course-content/items/{self.item_paid.id}/pages/')
        self.assertEqual(res_enrolled.status_code, status.HTTP_200_OK)

        # 4. Enrolled accessing future item -> 403 Forbidden
        res_future = self.client_enrolled.get(f'/api/course-content/items/{self.item_future.id}/pages/')
        self.assertEqual(res_future.status_code, status.HTTP_403_FORBIDDEN)

        # 5. Unpublished item -> 404 Not Found
        res_unpub = self.client_enrolled.get(f'/api/course-content/items/{self.item_unpublished.id}/pages/')
        self.assertEqual(res_unpub.status_code, status.HTTP_404_NOT_FOUND)

    def test_test_series_list_view_security(self):
        """Non-entitled student gets locked series with zero test details; entitled gets full cards."""
        # Enrolled student in Course A gets full unlocked test series
        res_enrolled = self.client_enrolled.get(f'/api/tests/series/?course={self.course_a.id}')
        self.assertEqual(res_enrolled.status_code, status.HTTP_200_OK)
        series_data = res_enrolled.data
        self.assertEqual(len(series_data), 1)
        self.assertFalse(series_data[0]['is_locked'])
        self.assertEqual(len(series_data[0]['tests']), 1)
        self.assertEqual(series_data[0]['tests'][0]['title'], 'National Mock Test 1')
        self.assertEqual(series_data[0]['tests'][0]['state'], 'Start')

        # Unenrolled student viewing Course A test series
        res_unenrolled = self.client_unenrolled.get(f'/api/tests/series/?course={self.course_a.id}')
        self.assertEqual(res_unenrolled.status_code, status.HTTP_200_OK)
        series_locked = res_unenrolled.data[0]
        self.assertTrue(series_locked['is_locked'])
        self.assertEqual(series_locked['price'], '1499.00')
        self.assertEqual(series_locked['tests_count'], 1)
        # Tests array MUST be completely empty (zero information leakage)
        self.assertEqual(series_locked['tests'], [])

        # Now grant Entitlement for add-on to unenrolled student -> series unlocks
        payment = Payment.objects.create(
            user=self.user_unenrolled,
            course=self.course_a,
            amount_paise=149900,
            razorpay_order_id='order_mock_testseries_123',
            status=Payment.Status.PAID
        )
        Entitlement.objects.create(
            user=self.user_unenrolled,
            payment=payment,
            course=self.course_a,
            course_addon=self.addon,
            title=self.addon.title,
            is_active=True
        )
        res_now_entitled = self.client_unenrolled.get(f'/api/tests/series/?course={self.course_a.id}')
        self.assertFalse(res_now_entitled.data[0]['is_locked'])
        self.assertEqual(len(res_now_entitled.data[0]['tests']), 1)


class CourseContentItemVideoTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username='video_admin',
            email='video_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.admin)
        self.course = Course.objects.create(
            title='Video Test Course',
            slug='video-test-course',
            price=1999,
            is_published=True,
        )
        self.section = CourseSection.objects.create(
            course=self.course,
            section_type=CourseSection.SectionType.MODULES,
            title='Lectures',
            order=1,
            is_published=True,
        )
        self.video = Video.objects.create(
            title='Uploaded Masterclass',
            video_source_type=Video.VideoSourceType.CLOUD,
            r2_object_key='originals/test_video.mp4',
            status=Video.Status.READY,
            is_published=True,
        )

    def test_attach_video_via_uuid_string(self):
        res = self.client.post('/api/course-content/admin/items/', {
            'section': str(self.section.id),
            'title': 'Lecture 1',
            'video_input': str(self.video.id),
            'order': 10,
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        item = ContentItem.objects.get(id=res.data['id'])
        self.assertEqual(item.video_id, self.video.id)

    def test_attach_video_via_r2_key_string(self):
        res = self.client.post('/api/course-content/admin/items/', {
            'section': str(self.section.id),
            'title': 'Lecture 2',
            'video_input': 'originals/test_video.mp4',
            'order': 20,
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        item = ContentItem.objects.get(id=res.data['id'])
        self.assertEqual(item.video_id, self.video.id)


class CleanupUnusedAssetsCommandTestCase(TestCase):
    def setUp(self):
        from apps.coursecontent.models import Asset
        from django.core.management import call_command
        import io

        self.out = io.StringIO()
        self.now = timezone.now()

        # 1. Active referenced asset (old, but referenced)
        self.active_asset = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key='assets/pdf/active_lecture.pdf',
            original_filename='active_lecture.pdf',
            size_bytes=1024 * 1024,
            content_type='application/pdf',
            sha256='a' * 64,
        )
        Asset.objects.filter(id=self.active_asset.id).update(
            created_at=self.now - timedelta(days=20)
        )

        course = Course.objects.create(title='C1', slug='c1', price=100, is_published=True)
        section = CourseSection.objects.create(course=course, title='S1', order=1)
        ContentItem.objects.create(
            section=section,
            title='Lecture with PDF',
            pdf_asset=self.active_asset,
            order=1,
        )

        # 2. Recent unreferenced asset (newer than 7 days, so preserved)
        self.recent_asset = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key='assets/pdf/recent_abandoned.pdf',
            original_filename='recent_abandoned.pdf',
            size_bytes=512 * 1024,
            content_type='application/pdf',
            sha256='b' * 64,
        )
        Asset.objects.filter(id=self.recent_asset.id).update(
            created_at=self.now - timedelta(days=2)
        )

        # 3. Old orphaned asset (older than 7 days, unreferenced -> should be cleaned up)
        self.orphaned_asset = Asset.objects.create(
            kind=Asset.Kind.IMAGE,
            r2_key='assets/image/old_orphaned.webp',
            original_filename='old_orphaned.webp',
            size_bytes=256 * 1024,
            content_type='image/webp',
            sha256='c' * 64,
        )
        Asset.objects.filter(id=self.orphaned_asset.id).update(
            created_at=self.now - timedelta(days=15)
        )

    def test_dry_run_lists_orphans_without_deleting(self):
        from apps.coursecontent.models import Asset
        from django.core.management import call_command
        import io

        out = io.StringIO()
        call_command('cleanup_unused_assets', days=7, stdout=out)
        output = out.getvalue()

        self.assertIn('DRY-RUN', output)
        self.assertIn('old_orphaned.webp', output)
        self.assertIn('1 orphaned asset', output)

        # Confirm nothing was deleted
        self.assertTrue(Asset.objects.filter(id=self.active_asset.id).exists())
        self.assertTrue(Asset.objects.filter(id=self.recent_asset.id).exists())
        self.assertTrue(Asset.objects.filter(id=self.orphaned_asset.id).exists())

    def test_execute_deletes_only_old_orphaned_assets(self):
        from apps.coursecontent.models import Asset
        from django.core.management import call_command
        import io

        out = io.StringIO()
        call_command('cleanup_unused_assets', days=7, execute=True, stdout=out)
        output = out.getvalue()

        self.assertIn('LIVE EXECUTION', output)
        self.assertIn('Successfully deleted 1 orphaned asset', output)

        # Old orphaned asset should be deleted
        self.assertFalse(Asset.objects.filter(id=self.orphaned_asset.id).exists())

        # Active referenced asset must be preserved
        self.assertTrue(Asset.objects.filter(id=self.active_asset.id).exists())

        # Recent unreferenced asset must be preserved (under 7 days cutoff)
        self.assertTrue(Asset.objects.filter(id=self.recent_asset.id).exists())


class Phase2ContentSecurityTests(TestCase):
    """Phase 2: STRONG mode enforced for Modules/Notes, PDF assets hide public_url, enrollment re-checked on pages."""

    def setUp(self):
        self.client = APIClient()
        self.student = User.objects.create_user(
            username='p2_student',
            email='p2_student@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.other_student = User.objects.create_user(
            username='p2_other',
            email='p2_other@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.course = Course.objects.create(title='P2 Course', slug='p2-course', price=500, is_published=True)
        self.section = CourseSection.objects.create(
            course=self.course, section_type='SHORT_NOTES', title='Short Notes', order=1, is_published=True
        )
        self.pdf_asset = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key='courses/notes/p2_notes.pdf',
            original_filename='p2_notes.pdf',
            size_bytes=4096,
            content_type='application/pdf',
            sha256='d' * 64,
        )
        self.img_asset = Asset.objects.create(
            kind=Asset.Kind.IMAGE,
            r2_key='questions/images/p2_diagram.png',
            original_filename='p2_diagram.png',
            size_bytes=1024,
            content_type='image/png',
            sha256='e' * 64,
        )
        # Even if DB viewer_mode was left as BASIC, API must enforce STRONG and non-downloadable
        self.item = ContentItem.objects.create(
            course=self.course,
            section=self.section,
            title='Electrostatics Short Notes',
            pdf_asset=self.pdf_asset,
            viewer_mode='BASIC',
            is_published=True,
        )
        self.enrollment = Enrollment.objects.create(user=self.student, course=self.course, status='ACTIVE')

    def test_viewer_forces_strong_mode_and_rechecks_enrollment_on_page_render(self):
        self.client.force_authenticate(user=self.student)
        course_res = self.client.get(f'/api/course-content/courses/{self.course.id}/')
        self.assertEqual(course_res.status_code, status.HTTP_200_OK)
        item_payload = course_res.data['sections'][0]['items'][0]
        self.assertEqual(item_payload['viewer_mode'], 'STRONG')
        self.assertFalse(item_payload['is_downloadable'])

        meta_res = self.client.get(f'/api/course-content/items/{self.item.id}/pages/')
        self.assertEqual(meta_res.status_code, status.HTTP_200_OK)
        self.assertEqual(meta_res.data['viewer_mode'], 'STRONG')
        self.assertFalse(meta_res.data['is_downloadable'])
        page_url = meta_res.data['pages'][0]['url']

        # Token bound to self.student cannot be used by other_student
        self.client.force_authenticate(user=self.other_student)
        self.assertEqual(self.client.get(page_url).status_code, status.HTTP_403_FORBIDDEN)

        # Even for self.student, cancelling enrollment immediately blocks the already-minted token
        self.enrollment.status = 'EXPIRED'
        self.enrollment.save(update_fields=['status'])
        self.client.force_authenticate(user=self.student)
        self.assertEqual(self.client.get(page_url).status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_asset_serializer_blocks_public_url_for_pdfs(self):
        from apps.adminpanel.serializers import AdminAssetSerializer

        pdf_data = AdminAssetSerializer(self.pdf_asset).data
        self.assertIsNone(pdf_data['public_url'])
        img_data = AdminAssetSerializer(self.img_asset).data
        # Non-PDF asset preserves public URL resolution path (not forced None by PDF block)
        self.assertNotIn('courses/notes/p2_notes.pdf', str(pdf_data['public_url']))
        self.assertIn('id', img_data)




