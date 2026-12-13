from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from apps.academics.home_courses_services import (
    clear_home_courses_cache,
    seed_home_courses_from_current,
)
from apps.academics.models import (
    AcademicClass,
    Course,
    CourseAddon,
    CourseFeature,
    HomeCourse,
    HomeCourseClass,
    HomeCoursesSettings,
)


class HomeCoursesTests(APITestCase):
    def setUp(self):
        cache.clear()
        clear_home_courses_cache()
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='hc_admin', email='hc_admin@example.com', password='pw', role='ADMIN', is_staff=True
        )
        self.student = User.objects.create_user(
            username='hc_student', email='hc_student@example.com', password='pw', role='STUDENT'
        )
        self.cls6 = AcademicClass.objects.create(name='Class 6 HC', slug='class-6-hc', code='cls6hc', order=1)
        self.cls7 = AcademicClass.objects.create(name='Class 7 HC', slug='class-7-hc', code='cls7hc', order=2)
        self.cls8 = AcademicClass.objects.create(name='Class 8 HC', slug='class-8-hc', code='cls8hc', order=3)

        self.c1 = Course.objects.create(
            title='Foundation 6', slug='found-6', price=Decimal('2000.00'), original_price=Decimal('4000.00'), is_published=True
        )
        self.c1.classes.add(self.cls6, self.cls7)
        CourseAddon.objects.create(
            course=self.c1, title='SP Module', addon_type=CourseAddon.AddonType.SP, price=Decimal('1500.00'), is_published=True
        )
        CourseAddon.objects.create(
            course=self.c1, title='PYQ Module', addon_type=CourseAddon.AddonType.PYQ, price=Decimal('1000.00'), is_published=True
        )
        CourseAddon.objects.create(
            course=self.c1, title='Digital Book Addon', addon_type=CourseAddon.AddonType.ADVANCED_BOOK_DIGITAL, price=Decimal('299.00'), is_published=True
        )
        CourseFeature.objects.create(course=self.c1, text='24/7 Access', order=1)

        self.c2 = Course.objects.create(
            title='Foundation 7', slug='found-7', price=Decimal('2500.00'), original_price=Decimal('5000.00'), is_published=True
        )
        self.c2.classes.add(self.cls7)

        self.c_unpub = Course.objects.create(
            title='Draft Course', slug='draft-hc', price=Decimal('1000.00'), is_published=False
        )
        self.c_unpub.classes.add(self.cls8)

    def test_admin_permissions_enforced(self):
        self.assertEqual(self.client.get('/api/admin-panel/home-courses/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(user=self.student)
        self.assertEqual(self.client.get('/api/admin-panel/home-courses/').status_code, status.HTTP_403_FORBIDDEN)

    def test_auto_n_move_same_course_in_two_classes_and_cache_refresh(self):
        self.client.force_authenticate(user=self.admin)

        r6 = self.client.post('/api/admin-panel/home-courses/classes/add/', {'academic_class_id': str(self.cls6.id)}, format='json')
        r7 = self.client.post('/api/admin-panel/home-courses/classes/add/', {'academic_class_id': str(self.cls7.id)}, format='json')
        r8 = self.client.post('/api/admin-panel/home-courses/classes/add/', {'academic_class_id': str(self.cls8.id)}, format='json')
        self.assertEqual(r6.status_code, status.HTTP_201_CREATED)
        self.assertEqual([c['position'] for c in r8.data['classes']], [1, 2, 3])

        hc6_id = r8.data['classes'][0]['id']
        hc7_id = r8.data['classes'][1]['id']
        hc8_id = r8.data['classes'][2]['id']

        # Tick same course c1 in both cls6 and cls7, plus c2 in cls7
        self.client.post('/api/admin-panel/home-courses/courses/toggle/', {'home_class_id': hc6_id, 'course_id': str(self.c1.id), 'show_on_home': True}, format='json')
        self.client.post('/api/admin-panel/home-courses/courses/toggle/', {'home_class_id': hc7_id, 'course_id': str(self.c1.id), 'show_on_home': True}, format='json')
        self.client.post('/api/admin-panel/home-courses/courses/toggle/', {'home_class_id': hc7_id, 'course_id': str(self.c2.id), 'show_on_home': True}, format='json')
        # Tick unpublished course in cls8 -> hidden automatically
        self.client.post('/api/admin-panel/home-courses/courses/toggle/', {'home_class_id': hc8_id, 'course_id': str(self.c_unpub.id), 'show_on_home': True}, format='json')

        # Move c2 (pos 2 in cls7) to pos 1 -> [c2, c1], while c1 in cls6 remains pos 1
        self.client.post('/api/admin-panel/home-courses/courses/move/', {'home_class_id': hc7_id, 'course_id': str(self.c2.id), 'position': 1}, format='json')

        # Move cls7 to pos 1 -> [cls7, cls6, cls8]
        move_cls = self.client.post('/api/admin-panel/home-courses/classes/move/', {'home_class_id': hc7_id, 'position': 1}, format='json')
        self.assertEqual([c['slug'] for c in move_cls.data['classes']], ['class-7-hc', 'class-6-hc', 'class-8-hc'])

        # Same position move -> no-op, still 1..3
        same_cls = self.client.post('/api/admin-panel/home-courses/classes/move/', {'home_class_id': hc7_id, 'position': 1}, format='json')
        self.assertEqual([c['position'] for c in same_cls.data['classes']], [1, 2, 3])

        # Public API: cls8 hidden (only unpublished course), cls7 first, c2 before c1, server-computed totals
        pub = self.client.get('/api/home-courses/')
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        self.assertEqual([c['slug'] for c in pub.data['classes']], ['class-7-hc', 'class-6-hc'])
        self.assertEqual([co['slug'] for co in pub.data['classes'][0]['courses']], ['found-7', 'found-6'])
        found6 = pub.data['classes'][1]['courses'][0]
        self.assertEqual(found6['individual_value'], '2500.00')
        self.assertEqual(found6['you_save'], '500.00')
        self.assertEqual(len(found6['modules']), 2)
        self.assertEqual(len(found6['addons']), 1)

        # Unpublish c1 -> cache clears and cls6 disappears; cls7 only has found-7
        self.c1.is_published = False
        self.c1.save()
        clear_home_courses_cache()
        pub2 = self.client.get('/api/home-courses/')
        self.assertEqual([c['slug'] for c in pub2.data['classes']], ['class-7-hc'])
        self.assertEqual([co['slug'] for co in pub2.data['classes'][0]['courses']], ['found-7'])

        # Disable settings -> classes becomes empty
        self.client.put('/api/admin-panel/home-courses/settings/', {'is_enabled': False}, format='json')
        pub3 = self.client.get('/api/home-courses/')
        self.assertFalse(pub3.data['settings']['is_enabled'])
        self.assertEqual(pub3.data['classes'], [])

    def test_seed_is_idempotent(self):
        res1 = seed_home_courses_from_current(apply=True)
        count_cls_1 = HomeCourseClass.objects.count()
        count_co_1 = HomeCourse.objects.count()
        res2 = seed_home_courses_from_current(apply=True)
        self.assertEqual(HomeCourseClass.objects.count(), count_cls_1)
        self.assertEqual(HomeCourse.objects.count(), count_co_1)
        self.assertTrue(res1['applied'] and res2['applied'])
