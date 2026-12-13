from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from apps.academics.models import Course, Enrollment, get_or_create_academic_class
from apps.payments.models import Payment

User = get_user_model()

class AcademicsEnrollmentTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.student = User.objects.create_user(
            username='academic_student',
            email='acad_student@example.com',
            password='Password123!',
            role=User.Role.STUDENT
        )

        self.admin = User.objects.create_user(
            username='academic_admin',
            email='acad_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True
        )

        self.free_course = Course.objects.create(
            title='Free Foundation Course',
            slug='free-foundation',
            price=Decimal('0.00'),
            is_free=True,
            is_published=True,
            allow_self_enrollment=True
        )

        self.paid_course = Course.objects.create(
            title='Paid Comprehensive Course',
            slug='paid-comprehensive',
            price=Decimal('2999.00'),
            is_free=False,
            is_published=True,
            allow_self_enrollment=True
        )

    def test_free_course_enrollment_succeeds(self):
        self.client.force_authenticate(user=self.student)
        response = self.client.post('/api/enrollment/enroll/', {
            'course_id': str(self.free_course.id)
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            Enrollment.objects.filter(user=self.student, course=self.free_course, status='ACTIVE').exists()
        )

    def test_paid_course_enrollment_without_payment_returns_402(self):
        self.client.force_authenticate(user=self.student)
        response = self.client.post('/api/enrollment/enroll/', {
            'course_id': str(self.paid_course.id)
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_402_PAYMENT_REQUIRED)
        self.assertTrue(response.data.get('payment_required'))
        self.assertFalse(
            Enrollment.objects.filter(user=self.student, course=self.paid_course).exists()
        )

    def test_paid_course_enrollment_with_paid_payment_succeeds(self):
        # Create a paid Payment record
        Payment.objects.create(
            user=self.student,
            course=self.paid_course,
            amount_paise=299900,
            currency='INR',
            razorpay_order_id='order_paid_check_1',
            razorpay_payment_id='pay_paid_check_1',
            status=Payment.Status.PAID
        )

        self.client.force_authenticate(user=self.student)
        response = self.client.post('/api/enrollment/enroll/', {
            'course_id': str(self.paid_course.id)
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            Enrollment.objects.filter(user=self.student, course=self.paid_course, status='ACTIVE').exists()
        )

    def test_admin_can_bypass_paid_course_restriction(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post('/api/enrollment/enroll/', {
            'course_id': str(self.paid_course.id)
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            Enrollment.objects.filter(user=self.admin, course=self.paid_course).exists()
        )
from decimal import Decimal
from django.test import TestCase
from django.core.management import call_command
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework import status
from apps.academics.models import CourseCategory, Course, CourseFeature, CourseAddon, AcademicClass
from apps.academics.pricing_views import clear_pricing_cache


class PricingSystemTests(TestCase):
    def setUp(self):
        clear_pricing_cache()
        self.client = APIClient()

    def test_seed_pricing_is_idempotent(self):
        """
        Verify that running seed_pricing multiple times produces identical results
        without throwing IntegrityErrors or creating duplicate records.
        """
        call_command('seed_pricing')
        categories_count_1 = CourseCategory.objects.count()
        courses_count_1 = Course.objects.count()
        addons_count_1 = CourseAddon.objects.count()
        features_count_1 = CourseFeature.objects.count()

        self.assertEqual(categories_count_1, 3)
        self.assertGreaterEqual(courses_count_1, 8)
        self.assertGreater(addons_count_1, 0)
        self.assertGreater(features_count_1, 0)

        # Run second time
        call_command('seed_pricing')
        self.assertEqual(CourseCategory.objects.count(), categories_count_1)
        self.assertEqual(Course.objects.count(), courses_count_1)
        self.assertEqual(CourseAddon.objects.count(), addons_count_1)
        self.assertEqual(CourseFeature.objects.count(), features_count_1)

    def test_public_api_hides_unpublished_categories_and_courses(self):
        """
        Verify that unpublished categories and courses are excluded from public API responses.
        """
        category = CourseCategory.objects.create(
            slug='school',
            name='School Courses',
            is_published=True,
            order=1
        )
        pub_course = Course.objects.create(
            category=category,
            title='Published Course',
            slug='published-course',
            price=Decimal('2000.00'),
            is_published=True,
            display_order=1
        )
        draft_course = Course.objects.create(
            category=category,
            title='Draft Course',
            slug='draft-course',
            price=Decimal('5000.00'),
            is_published=False,
            display_order=2
        )

        clear_pricing_cache()
        res = self.client.get('/api/pricing/categories/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        
        # Only pub_course should be nested in category
        cat_data = res.json()[0]
        course_slugs = [c['slug'] for c in cat_data['courses']]
        self.assertIn('published-course', course_slugs)
        self.assertNotIn('draft-course', course_slugs)

        # Direct slug lookup for draft course should return 404 for unauthenticated/students
        draft_res = self.client.get('/api/pricing/courses/draft-course/')
        self.assertEqual(draft_res.status_code, status.HTTP_404_NOT_FOUND)

        pub_res = self.client.get('/api/pricing/courses/published-course/')
        self.assertEqual(pub_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_res.json()['title'], 'Published Course')

    def test_pricing_categories_endpoint(self):
        """
        Verify /api/pricing/categories/<key>/ returns published courses.
        """
        call_command('seed_pricing')
        clear_pricing_cache()

        res = self.client.get('/api/pricing/categories/school/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(data['category']['slug'], 'school')
        self.assertGreaterEqual(len(data['courses']), 5)

    def test_admin_crud_course_categories_and_addons(self):
        """
        Verify admin can perform CRUD on course categories, features, and addons.
        """
        admin_user = User.objects.create_superuser(
            username='admin_pricing',
            email='admin_pricing@example.com',
            password='Password123!',
            role=User.Role.ADMIN
        )
        self.client.force_authenticate(user=admin_user)

        # 1. Create Category
        cat_res = self.client.post('/api/admin/course-categories/', {
            'name': 'Olympiad Specials',
            'slug': 'olympiad-specials',
            'order': 4,
            'is_published': True,
        }, format='json')
        self.assertEqual(cat_res.status_code, status.HTTP_201_CREATED)
        cat_id = cat_res.json()['id']

        # 2. Create Course in Category
        cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        course_res = self.client.post('/api/admin/courses/', {
            'title': 'RMO Olympiad Accelerator',
            'slug': 'rmo-olympiad-accelerator',
            'category': cat_id,
            'classes': [str(cls11.id)],
            'price': '3500.00',
            'is_published': True,
        }, format='json')
        self.assertEqual(course_res.status_code, status.HTTP_201_CREATED)
        course_id = course_res.json()['id']

        # 3. Add Feature to Course
        feat_res = self.client.post('/api/admin/course-features/', {
            'course': course_id,
            'text': 'Personalized Olympiad Mentorship',
            'order': 1,
        }, format='json')
        self.assertEqual(feat_res.status_code, status.HTTP_201_CREATED)

        # 4. Add Addon to Course
        addon_res = self.client.post('/api/admin/course-addons/', {
            'course': course_id,
            'title': 'Olympiad 15-Year Archive Book',
            'addon_type': CourseAddon.AddonType.ADVANCED_BOOK_DIGITAL,
            'price': '800.00',
            'is_published': True,
        }, format='json')
        self.assertEqual(addon_res.status_code, status.HTTP_201_CREATED)


class AcademicHierarchyIntegrationTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Users
        self.admin = User.objects.create_user(
            username='admin_hierarchy',
            email='admin_hierarchy@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.student = User.objects.create_user(
            username='student_hierarchy',
            email='student_hierarchy@example.com',
            password='StudentPassword123!',
            role=User.Role.STUDENT,
        )

        from apps.academics.models import Exam, AcademicClass, Subject, Chapter, get_or_create_academic_class
        # Exam tags (plain labels) & standalone AcademicClass hierarchy
        self.exam_jee = Exam.objects.create(name='JEE Main Integration', slug='jee-main-integration', order=1)
        self.exam_neet = Exam.objects.create(name='NEET Integration', slug='neet-integration', order=2)

        self.class_jee_11, _ = get_or_create_academic_class('Class 11', code='11', slug='class-11', order=1)
        self.subj_jee_11_physics = Subject.objects.create(
            academic_class=self.class_jee_11,
            name='Physics',
            slug='physics',
            order=1
        )
        self.chap_kinematics = Chapter.objects.create(
            subject=self.subj_jee_11_physics,
            name='Kinematics',
            slug='kinematics',
            order=1
        )

        # Class 12 -> Physics -> Electrostatics (same Subject name under separate AcademicClass)
        self.class_jee_12, _ = get_or_create_academic_class('Class 12', code='12', slug='class-12', order=2)
        self.subj_jee_12_physics = Subject.objects.create(
            academic_class=self.class_jee_12,
            name='Physics',
            slug='physics',
            order=1
        )
        self.chap_electrostatics = Chapter.objects.create(
            subject=self.subj_jee_12_physics,
            name='Electrostatics',
            slug='electrostatics',
            order=1
        )
        self.subj_neet_11_physics = Subject.objects.create(
            academic_class=self.class_jee_11,
            name='Biology',
            slug='biology',
            order=2
        )

    def test_composite_uniqueness_allows_same_names_across_parents(self):
        """Subjects under different classes can share names/slugs, while AcademicClass is shared."""
        self.assertEqual(self.subj_jee_11_physics.name, self.subj_jee_12_physics.name)
        self.assertEqual(self.subj_jee_11_physics.slug, self.subj_jee_12_physics.slug)
        self.assertNotEqual(self.subj_jee_11_physics.academic_class, self.subj_jee_12_physics.academic_class)

    def test_composite_uniqueness_blocks_duplicates_under_same_parent(self):
        """Cannot create duplicate standalone AcademicClass or duplicate Subject under same class."""
        from django.db import IntegrityError, transaction
        from apps.academics.models import AcademicClass, Subject
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AcademicClass.objects.create(
                    name='Class 11 Duplicate',
                    slug='class-11',
                    code='11-dup'
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Subject.objects.create(
                    academic_class=self.class_jee_11,
                    name='Physics Duplicate',
                    slug='physics'
                )

    def test_subjects_in_different_classes_are_completely_isolated(self):
        """Chapters in Class 11 Physics never leak into Class 12 Physics."""
        from apps.academics.models import Chapter
        jee_11_chaps = Chapter.objects.filter(subject=self.subj_jee_11_physics)
        jee_12_chaps = Chapter.objects.filter(subject=self.subj_jee_12_physics)

        self.assertEqual(list(jee_11_chaps), [self.chap_kinematics])
        self.assertEqual(list(jee_12_chaps), [self.chap_electrostatics])
        self.assertFalse(jee_11_chaps.filter(name='Electrostatics').exists())
        self.assertFalse(jee_12_chaps.filter(name='Kinematics').exists())

    def test_student_class_subjects_endpoint(self):
        """GET /api/academics/classes/<id>/subjects/ returns only subjects for that class."""
        self.client.force_authenticate(user=self.student)
        res = self.client.get(f'/api/academics/classes/{self.class_jee_11.id}/subjects/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_ids = [str(s['id']) for s in res.data]
        self.assertIn(str(self.subj_jee_11_physics.id), returned_ids)
        self.assertIn(str(self.subj_neet_11_physics.id), returned_ids)
        self.assertNotIn(str(self.subj_jee_12_physics.id), returned_ids)

    def test_student_subject_chapters_endpoint_by_id(self):
        """GET /api/academics/subjects/<id>/chapters/ returns only chapters belonging to that subject."""
        self.client.force_authenticate(user=self.student)
        res = self.client.get(f'/api/academics/subjects/{self.subj_jee_11_physics.id}/chapters/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_names = [c['name'] for c in res.data]
        self.assertEqual(returned_names, ['Kinematics'])
        self.assertNotIn('Electrostatics', returned_names)

    def test_admin_cascade_info_endpoint(self):
        """GET /api/admin-panel/classes/<id>/cascade_info/ returns count of subjects and chapters."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f'/api/admin-panel/classes/{self.class_jee_11.id}/cascade_info/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['subjects_count'], 2)
        self.assertEqual(res.data['chapters_count'], 1)

    def test_admin_deletion_safeguard_requires_confirm_true(self):
        """DELETE /api/admin-panel/classes/<id>/ without confirm=true returns 400."""
        from apps.academics.models import AcademicClass
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f'/api/admin-panel/classes/{self.class_jee_11.id}/')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('confirm=true', res.data.get('error', ''))
        self.assertTrue(AcademicClass.objects.filter(id=self.class_jee_11.id).exists())

        res_confirmed = self.client.delete(f'/api/admin-panel/classes/{self.class_jee_11.id}/?confirm=true')
        self.assertIn(res_confirmed.status_code, [status.HTTP_200_OK, status.HTTP_204_NO_CONTENT])
        self.assertFalse(AcademicClass.objects.filter(id=self.class_jee_11.id).exists())

    def test_draft_course_hidden_from_students(self):
        """Unpublished courses must not be visible or enrollable by students/public."""
        draft_course = Course.objects.create(
            title='Draft Secret Course',
            slug='draft-secret-course',
            exam=self.exam_jee,
            price=999,
            is_published=False
        )

        # 1. Anonymous gets 404 (hidden) & Student gets 404
        self.client.logout()
        res_anon = self.client.get(f'/api/academics/courses/{draft_course.slug}/')
        self.assertEqual(res_anon.status_code, status.HTTP_404_NOT_FOUND)

        res_anon_list = self.client.get('/api/courses/?page_size=100')
        self.assertEqual(res_anon_list.status_code, status.HTTP_200_OK)
        anon_slugs = [c['slug'] for c in (res_anon_list.data.get('results') or [])]
        self.assertNotIn(draft_course.slug, anon_slugs)

        self.client.force_authenticate(user=self.student)
        res_stud = self.client.get(f'/api/academics/courses/{draft_course.slug}/')
        self.assertEqual(res_stud.status_code, status.HTTP_404_NOT_FOUND)

        # 2. Admin can view draft course
        self.client.force_authenticate(user=self.admin)
        res_admin = self.client.get(f'/api/academics/courses/{draft_course.slug}/')
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)

        # 3. Student cannot access classes of unpublished course
        self.client.force_authenticate(user=self.student)
        res_classes = self.client.get(f'/api/academics/courses/{draft_course.slug}/classes/')
        self.assertEqual(res_classes.status_code, status.HTTP_404_NOT_FOUND)

        # 4. Student cannot self-enroll in draft course
        res_enroll = self.client.post('/api/academics/enroll/', {'course_id': str(draft_course.id)})
        self.assertEqual(res_enroll.status_code, status.HTTP_404_NOT_FOUND)

    def test_student_subject_list_course_scoping_and_permissions(self):
        """SubjectListView with ?course=<id> enforces active enrollment."""
        # Course with physics only
        course = Course.objects.create(
            title='Physics Only Course',
            slug='physics-only-course',
            exam=self.exam_jee,
            price=0,
            is_published=True
        )
        course.classes.set([self.class_jee_11])
        course.subjects.set([self.subj_jee_11_physics])

        # 1. Anonymous -> 401
        self.client.logout()
        res_anon = self.client.get(f'/api/academics/subjects/?course={course.id}')
        self.assertEqual(res_anon.status_code, status.HTTP_401_UNAUTHORIZED)

        # 2. Student not enrolled -> 403 Forbidden
        self.client.force_authenticate(user=self.student)
        res_forbidden = self.client.get(f'/api/academics/subjects/?course={course.id}')
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Student actively enrolled -> 200 with course subjects and subject_label
        Enrollment.objects.create(user=self.student, course=course, status='ACTIVE')
        res_enrolled = self.client.get(f'/api/academics/subjects/?course={course.id}')
        self.assertEqual(res_enrolled.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_enrolled.data), 1)
        subj_data = res_enrolled.data[0]
        self.assertEqual(str(subj_data['id']), str(self.subj_jee_11_physics.id))
        self.assertEqual(subj_data['subject_label'], f"{self.class_jee_11.name} · {self.subj_jee_11_physics.name}")
        self.assertEqual(subj_data['class_name'], self.class_jee_11.name)

    def test_course_list_view_query_count_and_pagination(self):
        """CourseListView returns paginated/unpaginated results with small constant query count and max_page_size=100."""
        from apps.academics.models import CourseFeature, CourseAddon

        # Create 25 published courses with features and addons
        courses = []
        for i in range(25):
            c = Course.objects.create(
                title=f'Performance Course {i:02d}',
                slug=f'perf-course-{i:02d}',
                exam=self.exam_jee,
                price=i * 100,
                is_published=True,
                display_order=i,
            )
            CourseFeature.objects.create(course=c, text=f'Feature for course {i}', order=1)
            CourseAddon.objects.create(course=c, title=f'Addon for course {i}', addon_type='MENTORSHIP', price=500, order=1, is_published=True)
            courses.append(c)

        # Enroll student in 5 courses
        for c in courses[:5]:
            Enrollment.objects.create(user=self.student, course=c, status='ACTIVE')

        self.client.force_authenticate(user=self.student)

        # 1. Query count check for 25 courses with ?page_size=100
        # Exactly 7 queries: count, courses (with joins), classes, subjects, features, addons, user enrollments
        with self.assertNumQueries(7):
            res = self.client.get('/api/courses/?page_size=100')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            results = res.data['results'] if isinstance(res.data, dict) and 'results' in res.data else res.data
            self.assertGreaterEqual(len(results), 25)

        # 2. Check all courses reachable via pagination
        res_default = self.client.get('/api/courses/')
        self.assertEqual(res_default.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_default.data['results']), 20)
        self.assertIsNotNone(res_default.data['next'])

        res_p2 = self.client.get(res_default.data['next'])
        self.assertEqual(res_p2.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res_p2.data['results']), 5)

        # 3. Check is_enrolled accuracy without per-course queries
        res_all = self.client.get('/api/courses/?page_size=100')
        all_results = res_all.data['results']
        enrolled_ids = {str(c.id) for c in courses[:5]}
        for item in all_results:
            if item['id'] in enrolled_ids:
                self.assertTrue(item['is_enrolled'])
            elif item['slug'].startswith('perf-course-'):
                self.assertFalse(item['is_enrolled'])


class Phase0CourseVisibilityAndAccessTests(TestCase):
    """
    Phase 0 verification:
    - Course uses `is_published` as single source of truth (no `status` field).
    - Published courses are visible to guests and non-enrolled students.
    - Unpublished courses are hidden from guests and students.
    - Free + allow_self_enrollment -> one-tap enrol; Paid -> requires PAID payment.
    - Admin manual enrollment works for paid/restricted courses.
    - Content endpoints return 403 for non-enrolled students and 200 for enrolled students.
    """

    def setUp(self):
        from apps.academics.models import Exam, AcademicClass, Subject, Chapter, Lecture
        from apps.content.models import Video
        from apps.coursecontent.models import CourseSection, ContentItem

        self.client = APIClient()
        self.student = User.objects.create_user(
            username='phase0_student',
            email='phase0_student@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.admin = User.objects.create_superuser(
            username='phase0_admin',
            email='phase0_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
        )

        self.exam = Exam.objects.create(name='Phase0 JEE', slug='phase0-jee', order=1)
        self.cls = AcademicClass.objects.create(name='Class 11 P0', slug='class-11-p0', code='P0-11', order=1)
        self.subject = Subject.objects.create(academic_class=self.cls, name='Physics P0', slug='physics-p0', order=1)
        self.chapter = Chapter.objects.create(subject=self.subject, name='Kinematics P0', slug='kinematics-p0', order=1)
        self.lecture = Lecture.objects.create(
            chapter=self.chapter,
            lecture_number=1,
            title='Lecture 1 P0',
            slug='lecture-1-p0',
            duration_seconds=600,
        )
        self.video = Video.objects.create(
            title='Video 1 P0',
            video_source_type=Video.VideoSourceType.YOUTUBE,
            youtube_video_id='dQw4w9WgXcQ',
            duration_seconds=600,
            is_free_preview=False,
        )
        self.lecture.video = self.video
        self.lecture.save(update_fields=['video'])

        self.published_course = Course.objects.create(
            title='Published Free Program',
            slug='published-free-program',
            exam=self.exam,
            price=Decimal('0.00'),
            is_free=True,
            is_published=True,
            allow_self_enrollment=True,
        )
        self.published_course.classes.add(self.cls)
        self.published_course.subjects.add(self.subject)

        self.restricted_paid_course = Course.objects.create(
            title='Restricted Paid Program',
            slug='restricted-paid-program',
            exam=self.exam,
            price=Decimal('4999.00'),
            is_free=False,
            is_published=True,
            allow_self_enrollment=False,
        )

        self.draft_course = Course.objects.create(
            title='Unpublished Hidden Program',
            slug='unpublished-hidden-program',
            exam=self.exam,
            price=Decimal('0.00'),
            is_free=True,
            is_published=False,
            allow_self_enrollment=True,
        )

        from apps.coursecontent.models import Asset
        self.asset = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key='courses/modules/p0.pdf',
            original_filename='p0.pdf',
            size_bytes=1024,
            content_type='application/pdf',
        )
        self.section = CourseSection.objects.create(
            course=self.published_course,
            section_type='MODULES',
            title='Module Section P0',
            is_published=True,
        )
        self.content_item = ContentItem.objects.create(
            course=self.published_course,
            section=self.section,
            title='Paid Module PDF P0',
            pdf_asset=self.asset,
            is_published=True,
            is_free_preview=False,
        )

    def test_course_single_source_of_truth_is_published(self):
        self.assertFalse(hasattr(Course, 'Status'))
        field_names = [f.name for f in Course._meta.fields]
        self.assertIn('is_published', field_names)
        self.assertNotIn('status', field_names)

    def test_published_course_visible_to_guest_and_non_enrolled_student_while_draft_hidden(self):
        # 1. Guest sees published courses, never unpublished
        res_guest = self.client.get('/api/courses/?page_size=100')
        self.assertEqual(res_guest.status_code, status.HTTP_200_OK)
        guest_slugs = [c['slug'] for c in res_guest.data['results']]
        self.assertIn(self.published_course.slug, guest_slugs)
        self.assertIn(self.restricted_paid_course.slug, guest_slugs)
        self.assertNotIn(self.draft_course.slug, guest_slugs)

        # Guest detail on published -> 200; on draft -> 404
        self.assertEqual(
            self.client.get(f'/api/courses/{self.published_course.slug}/').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f'/api/courses/{self.draft_course.slug}/').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # 2. Non-enrolled logged-in student sees published courses (with is_enrolled=False), never draft
        self.client.force_authenticate(user=self.student)
        res_stud = self.client.get('/api/courses/?page_size=100')
        self.assertEqual(res_stud.status_code, status.HTTP_200_OK)
        stud_map = {c['slug']: c for c in res_stud.data['results']}
        self.assertIn(self.published_course.slug, stud_map)
        self.assertFalse(stud_map[self.published_course.slug]['is_enrolled'])
        self.assertNotIn(self.draft_course.slug, stud_map)

    def test_content_endpoints_return_403_for_non_enrolled_and_200_for_enrolled(self):
        self.client.force_authenticate(user=self.student)

        # Before enrollment -> 403 on subjects, lecture video, lecture playback, and item pages
        self.assertEqual(
            self.client.get(f'/api/academics/subjects/?course={self.published_course.id}').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f'/api/content/lectures/{self.lecture.id}/video/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f'/api/content/lectures/{self.lecture.id}/playback/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f'/api/course-content/items/{self.content_item.id}/pages/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # One-tap free enrollment
        res_enrol = self.client.post('/api/enrollment/enroll/', {
            'course_id': str(self.published_course.id),
        }, format='json')
        self.assertEqual(res_enrol.status_code, status.HTTP_201_CREATED)

        # After enrollment -> my-courses includes course & content endpoints return 200
        res_my = self.client.get('/api/enrollment/my-courses/')
        self.assertEqual(res_my.status_code, status.HTTP_200_OK)
        my_slugs = [c['slug'] for c in res_my.data]
        self.assertIn(self.published_course.slug, my_slugs)

        self.assertEqual(
            self.client.get(f'/api/academics/subjects/?course={self.published_course.id}').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f'/api/content/lectures/{self.lecture.id}/video/').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f'/api/content/lectures/{self.lecture.id}/playback/').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f'/api/course-content/items/{self.content_item.id}/pages/').status_code,
            status.HTTP_200_OK,
        )

    def test_self_enrollment_rules_and_admin_manual_enrollment(self):
        # Student blocked from self-enrolling when allow_self_enrollment=False -> 403
        self.client.force_authenticate(user=self.student)
        res_blocked = self.client.post('/api/enrollment/enroll/', {
            'course_id': str(self.restricted_paid_course.id),
        }, format='json')
        self.assertEqual(res_blocked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('Direct self-enrollment is disabled', res_blocked.data.get('error', ''))

        # Admin can manually enroll the student via CourseViewSet action
        self.client.force_authenticate(user=self.admin)
        res_manual = self.client.post(
            f'/api/admin-panel/courses/{self.restricted_paid_course.id}/enroll-student/',
            {'user_id': str(self.student.id)},
            format='json',
        )
        self.assertEqual(res_manual.status_code, status.HTTP_200_OK)
        self.assertTrue(
            Enrollment.objects.filter(
                user=self.student,
                course=self.restricted_paid_course,
                status='ACTIVE',
            ).exists()
        )




