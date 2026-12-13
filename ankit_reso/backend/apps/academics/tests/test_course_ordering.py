from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from apps.academics.models import Course, CourseCategory
from apps.academics.pricing_views import clear_pricing_cache


class CourseCategoryOrderingTests(APITestCase):
    def setUp(self):
        cache.clear()
        clear_pricing_cache()
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='ord_admin', email='ord_admin@example.com', password='pw', role='ADMIN', is_staff=True
        )
        self.student = User.objects.create_user(
            username='ord_student', email='ord_student@example.com', password='pw', role='STUDENT'
        )

        self.cat_a = CourseCategory.objects.create(name='Class A', slug='class-a', is_published=True)
        self.cat_b = CourseCategory.objects.create(name='Class B', slug='class-b', is_published=True)
        self.cat_c = CourseCategory.objects.create(name='Class C', slug='class-c', is_published=True)

        self.c1 = Course.objects.create(
            title='Course A1', slug='course-a1', category=self.cat_a, price=Decimal('1000.00'), is_published=True
        )
        self.c2 = Course.objects.create(
            title='Course A2', slug='course-a2', category=self.cat_a, price=Decimal('1500.00'), is_published=True
        )
        self.c3 = Course.objects.create(
            title='Course B1', slug='course-b1', category=self.cat_b, price=Decimal('2000.00'), is_published=True
        )
        self.c4 = Course.objects.create(
            title='Course C1', slug='course-c1', category=self.cat_c, price=Decimal('2500.00'), is_published=True
        )

    def test_admin_only_permissions(self):
        self.assertEqual(
            self.client.get('/api/admin-panel/course-ordering/').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.client.force_authenticate(user=self.student)
        self.assertEqual(
            self.client.get('/api/admin-panel/course-ordering/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                '/api/admin-panel/course-ordering/move-category/',
                {'category_id': str(self.cat_a.id), 'position': 2},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_auto_n_on_new_category_and_course(self):
        self.assertEqual([self.cat_a.order, self.cat_b.order, self.cat_c.order], [1, 2, 3])
        self.assertEqual([self.c1.display_order, self.c2.display_order], [1, 2])
        self.assertEqual(self.c3.display_order, 1)

        cat_d = CourseCategory.objects.create(name='Class D', slug='class-d', is_published=True)
        self.assertEqual(cat_d.order, 4)

        c_a3 = Course.objects.create(
            title='Course A3', slug='course-a3', category=self.cat_a, price=Decimal('1800.00'), is_published=True
        )
        self.assertEqual(c_a3.display_order, 3)

    def test_move_up_down_same_position_and_bounds(self):
        self.client.force_authenticate(user=self.admin)

        # Move cat_c (3) up to 1 -> [cat_c, cat_a, cat_b]
        res = self.client.post(
            '/api/admin-panel/course-ordering/move-category/',
            {'category_id': str(self.cat_c.id), 'position': 1},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([c['slug'] for c in res.data['categories']], ['class-c', 'class-a', 'class-b'])
        self.assertEqual([c['order'] for c in res.data['categories']], [1, 2, 3])

        # Move cat_c down to 2 -> [cat_a, cat_c, cat_b]
        res2 = self.client.post(
            '/api/admin-panel/course-ordering/move-category/',
            {'category_id': str(self.cat_c.id), 'position': 2},
            format='json',
        )
        self.assertEqual([c['slug'] for c in res2.data['categories']], ['class-a', 'class-c', 'class-b'])
        self.assertEqual([c['order'] for c in res2.data['categories']], [1, 2, 3])

        # Move to same position -> unchanged, still 1..3
        res3 = self.client.post(
            '/api/admin-panel/course-ordering/move-category/',
            {'category_id': str(self.cat_c.id), 'position': 2},
            format='json',
        )
        self.assertEqual([c['slug'] for c in res3.data['categories']], ['class-a', 'class-c', 'class-b'])

        # Out-of-bounds -> 400
        bad = self.client.post(
            '/api/admin-panel/course-ordering/move-category/',
            {'category_id': str(self.cat_c.id), 'position': 99},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_move_course_within_and_between_categories_and_gap_free_delete(self):
        self.client.force_authenticate(user=self.admin)

        # Move c2 (pos 2 in cat_a) to pos 1 -> [c2, c1]
        res1 = self.client.post(
            '/api/admin-panel/course-ordering/move-course/',
            {'course_id': str(self.c2.id), 'position': 1},
            format='json',
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        cat_a_data = next(c for c in res1.data['categories'] if c['id'] == str(self.cat_a.id))
        self.assertEqual([co['slug'] for co in cat_a_data['courses']], ['course-a2', 'course-a1'])
        self.assertEqual([co['display_order'] for co in cat_a_data['courses']], [1, 2])

        # Move c2 to cat_b (without position -> appends at n=2 of cat_b; cat_a renumbers to [1])
        res2 = self.client.post(
            '/api/admin-panel/course-ordering/move-course/',
            {'course_id': str(self.c2.id), 'target_category_id': str(self.cat_b.id)},
            format='json',
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        cat_a_after = next(c for c in res2.data['categories'] if c['id'] == str(self.cat_a.id))
        cat_b_after = next(c for c in res2.data['categories'] if c['id'] == str(self.cat_b.id))
        self.assertEqual([co['slug'] for co in cat_a_after['courses']], ['course-a1'])
        self.assertEqual([co['display_order'] for co in cat_a_after['courses']], [1])
        self.assertEqual([co['slug'] for co in cat_b_after['courses']], ['course-b1', 'course-a2'])
        self.assertEqual([co['display_order'] for co in cat_b_after['courses']], [1, 2])

    def test_student_api_matches_admin_order_and_cache_refreshes(self):
        # Warm public cache
        pub1 = self.client.get('/api/pricing/categories/')
        self.assertEqual(pub1.status_code, status.HTTP_200_OK)
        self.assertEqual([c['slug'] for c in pub1.data], ['class-a', 'class-b', 'class-c'])

        # Admin reorders categories & courses -> cache refreshes immediately
        self.client.force_authenticate(user=self.admin)
        reorder_res = self.client.post(
            '/api/admin-panel/course-ordering/reorder/',
            {
                'category_ids': [str(self.cat_c.id), str(self.cat_b.id), str(self.cat_a.id)],
                'courses_by_category': {
                    str(self.cat_a.id): [str(self.c2.id), str(self.c1.id)],
                    str(self.cat_b.id): [str(self.c3.id)],
                    str(self.cat_c.id): [str(self.c4.id)],
                },
            },
            format='json',
        )
        self.assertEqual(reorder_res.status_code, status.HTTP_200_OK)

        pub2 = self.client.get('/api/pricing/categories/')
        self.assertEqual([c['slug'] for c in pub2.data], ['class-c', 'class-b', 'class-a'])
        pub_cat_a = next(c for c in pub2.data if c['slug'] == 'class-a')
        self.assertEqual([co['slug'] for co in pub_cat_a['courses']], ['course-a2', 'course-a1'])

    def test_empty_category_in_1_to_n_minus_1_requires_confirmation(self):
        empty_cat = CourseCategory.objects.create(name='Empty Class', slug='empty-class', is_published=True)
        self.client.force_authenticate(user=self.admin)

        # Put empty_cat in position 1 (in 1..n-1) without confirm_empty -> 400 with requires_confirmation
        res = self.client.post(
            '/api/admin-panel/course-ordering/reorder/',
            {
                'category_ids': [str(empty_cat.id), str(self.cat_a.id), str(self.cat_b.id), str(self.cat_c.id)],
                'confirm_empty': False,
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(res.data.get('requires_confirmation'))
        self.assertEqual(res.data['empty_categories'][0]['slug'], 'empty-class')

        # With confirm_empty=True -> succeeds
        res_ok = self.client.post(
            '/api/admin-panel/course-ordering/reorder/',
            {
                'category_ids': [str(empty_cat.id), str(self.cat_a.id), str(self.cat_b.id), str(self.cat_c.id)],
                'confirm_empty': True,
            },
            format='json',
        )
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ok.data['categories'][0]['published_courses_count'], 0)
