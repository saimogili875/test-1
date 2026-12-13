from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.academics.models import AcademicClass, Course, Enrollment
from apps.accounts.models import AdminAuditLog, User


class AdminStudentWorkspacePhase6Tests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username='admin_p6',
            email='admin_p6@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.class11, _ = AcademicClass.objects.get_or_create(
            name='Class 11', defaults={'slug': 'class-11-p6', 'code': '11-p6'}
        )
        self.class12, _ = AcademicClass.objects.get_or_create(
            name='Class 12', defaults={'slug': 'class-12-p6', 'code': '12-p6'}
        )
        self.course_jee = Course.objects.create(
            title='JEE Master P6',
            slug='jee-master-p6',
            price=0,
            is_free=True,
            is_published=True,
        )
        self.course_jee.classes.add(self.class11)

        self.course_adv = Course.objects.create(
            title='JEE Adv P6',
            slug='jee-adv-p6',
            price=999,
            is_free=False,
            is_published=True,
        )
        self.course_adv.classes.add(self.class12)

    def _make_student(self, idx, **kwargs):
        defaults = {
            'username': f'stud_p6_{idx}',
            'email': f'arjun.student{idx}@example.com',
            'phone': f'98765432{idx:02d}'[-10:],
            'first_name': 'Arjun' if idx % 2 == 0 else 'Meera',
            'last_name': f'Verma{idx}',
            'password': 'StudentPassword123!',
            'role': User.Role.STUDENT,
        }
        defaults.update(kwargs)
        return User.objects.create_user(**defaults)

    def test_non_admin_gets_403_across_endpoints(self):
        student = self._make_student(1)
        other = self._make_student(2)
        self.client.force_authenticate(user=student)

        endpoints = [
            ('get', '/api/admin/students/'),
            ('get', f'/api/admin/students/{other.id}/'),
            ('get', f'/api/admin/students/{other.id}/courses/'),
            ('get', f'/api/admin/students/{other.id}/progress/'),
            ('get', f'/api/admin/students/{other.id}/exams/'),
            ('get', f'/api/admin/students/{other.id}/payments/'),
            ('get', f'/api/admin/students/{other.id}/activity/'),
            ('post', f'/api/admin/students/{other.id}/toggle-block/'),
            ('post', f'/api/admin/students/{other.id}/force-logout/'),
            ('post', f'/api/admin/students/{other.id}/enroll/'),
            ('post', f'/api/admin/students/{other.id}/unenroll/'),
        ]
        for method, url in endpoints:
            resp = getattr(self.client, method)(url, {}, format='json')
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, f"Expected 403 for {method} {url}")

    def test_pagination_25_and_search_and_filters_and_masking(self):
        students = [self._make_student(i) for i in range(28)]
        # Enroll student 0 into course_jee (Class 11) and deactivate student 1
        Enrollment.objects.create(user=students[0], course=self.course_jee, status='ACTIVE')
        students[1].is_active = False
        students[1].save(update_fields=['is_active'])

        self.client.force_authenticate(user=self.admin)

        # Page 1 has 25 items, Page 2 has 3 items
        p1 = self.client.get('/api/admin/students/')
        self.assertEqual(p1.status_code, status.HTTP_200_OK)
        self.assertEqual(p1.data['count'], 28)
        self.assertEqual(len(p1.data['results']), 25)
        self.assertIsNotNone(p1.data['next'])

        # Masking & zero password/session-token leakage in list
        first_row = p1.data['results'][0]
        self.assertIn('@example.com', first_row['email_masked'])
        self.assertIn('*', first_row['email_masked'])
        self.assertIn('arjun.student', first_row['email'])
        self.assertNotIn('arjun.student', first_row['email_masked'])
        self.assertTrue(first_row['phone_masked'].startswith('*'))
        for forbidden_key in ('password', 'active_session_key', 'active_clerk_session_id'):
            self.assertNotIn(forbidden_key, first_row)

        p2 = self.client.get('/api/admin/students/?page=2')
        self.assertEqual(p2.status_code, status.HTTP_200_OK)
        self.assertEqual(len(p2.data['results']), 3)

        # Search by student_code
        target_code = students[0].student_profile.student_code
        by_code = self.client.get(f'/api/admin/students/?search={target_code}')
        self.assertEqual(by_code.data['count'], 1)
        self.assertEqual(by_code.data['results'][0]['student_code'], target_code)

        # Search by raw email still works server-side even though output is masked
        by_email = self.client.get(f'/api/admin/students/?search={students[0].email}')
        self.assertEqual(by_email.data['count'], 1)

        # Filter by course, class, enrolled, active
        by_course = self.client.get(f'/api/admin/students/?course={self.course_jee.id}')
        self.assertEqual(by_course.data['count'], 1)

        by_class = self.client.get(f'/api/admin/students/?class={self.class11.id}')
        self.assertEqual(by_class.data['count'], 1)

        by_enrolled = self.client.get('/api/admin/students/?enrolled=true')
        self.assertEqual(by_enrolled.data['count'], 1)

        by_blocked = self.client.get('/api/admin/students/?active=false')
        self.assertEqual(by_blocked.data['count'], 1)
        self.assertEqual(str(by_blocked.data['results'][0]['id']), str(students[1].id))

    @patch('apps.adminpanel.student_services.revoke_clerk_session', return_value=True)
    def test_admin_actions_create_audit_logs_and_force_logout(self, mock_revoke):
        student = self._make_student(99)
        student.active_session_key = 'sess_xyz_99'
        student.active_clerk_session_id = 'clerk_sid_99'
        student.save(update_fields=['active_session_key', 'active_clerk_session_id'])
        code = student.student_profile.student_code

        self.client.force_authenticate(user=self.admin)

        # 1. Force logout
        r_logout = self.client.post(f'/api/admin/students/{student.id}/force-logout/', {'reason': 'Suspicious IP'})
        self.assertEqual(r_logout.status_code, status.HTTP_200_OK)
        student.refresh_from_db()
        self.assertEqual(student.active_session_key, '')
        self.assertEqual(student.active_clerk_session_id, '')
        self.assertTrue(cache.get('kicked_session_sess_xyz_99'))
        mock_revoke.assert_called_once_with('clerk_sid_99')
        self.assertTrue(
            AdminAuditLog.objects.filter(
                admin=self.admin, target_student=student, target_student_code=code, action='student_force_logout'
            ).exists()
        )

        # 2. Block & Unblock
        r_block = self.client.post(f'/api/admin/students/{student.id}/toggle-block/')
        self.assertEqual(r_block.status_code, status.HTTP_200_OK)
        self.assertFalse(r_block.data['is_active'])
        self.assertTrue(
            AdminAuditLog.objects.filter(target_student=student, action='student_blocked').exists()
        )

        r_unblock = self.client.post(f'/api/admin/students/{student.id}/toggle-block/')
        self.assertEqual(r_unblock.status_code, status.HTTP_200_OK)
        self.assertTrue(r_unblock.data['is_active'])
        self.assertTrue(
            AdminAuditLog.objects.filter(target_student=student, action='student_unblocked').exists()
        )

        # 3. Enroll & Unenroll
        r_enr = self.client.post(
            f'/api/admin/students/{student.id}/enroll/', {'course_id': str(self.course_adv.id)}, format='json'
        )
        self.assertEqual(r_enr.status_code, status.HTTP_200_OK)
        self.assertTrue(Enrollment.objects.filter(user=student, course=self.course_adv, status='ACTIVE').exists())
        self.assertTrue(
            AdminAuditLog.objects.filter(target_student=student, action='student_enrolled').exists()
        )

        r_unenr = self.client.post(
            f'/api/admin/students/{student.id}/unenroll/', {'course_id': str(self.course_adv.id)}, format='json'
        )
        self.assertEqual(r_unenr.status_code, status.HTTP_200_OK)
        self.assertTrue(Enrollment.objects.filter(user=student, course=self.course_adv, status='INACTIVE').exists())
        self.assertTrue(
            AdminAuditLog.objects.filter(target_student=student, action='student_unenrolled').exists()
        )

        # 4. Overview & Lazy Tabs contracts
        ov = self.client.get(f'/api/admin/students/{student.id}/')
        self.assertEqual(ov.status_code, status.HTTP_200_OK)
        self.assertEqual(ov.data['student_code'], code)
        self.assertEqual(ov.data['email'], student.email)
        self.assertGreaterEqual(len(ov.data['recent_audit_logs']), 5)

        courses_tab = self.client.get(f'/api/admin/students/{student.id}/courses/')
        self.assertEqual(courses_tab.status_code, status.HTTP_200_OK)
        self.assertEqual(courses_tab.data['tab'], 'courses')

        for tab in ('progress', 'exams', 'payments', 'activity'):
            t_resp = self.client.get(f'/api/admin/students/{student.id}/{tab}/')
            self.assertEqual(t_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(t_resp.data['tab'], tab)
            self.assertEqual(t_resp.data['status'], 'ready')

    def test_constant_query_count_for_student_list(self):
        self.client.force_authenticate(user=self.admin)
        self._make_student(1)

        with CaptureQueriesContext(connection) as ctx1:
            r1 = self.client.get('/api/admin/students/')
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        q_count_1 = len(ctx1.captured_queries)

        for i in range(2, 12):
            s = self._make_student(i)
            Enrollment.objects.create(user=s, course=self.course_jee, status='ACTIVE')

        with CaptureQueriesContext(connection) as ctx11:
            r11 = self.client.get('/api/admin/students/')
        self.assertEqual(r11.status_code, status.HTTP_200_OK)
        q_count_11 = len(ctx11.captured_queries)

        self.assertLessEqual(q_count_11, 8)
        self.assertEqual(q_count_1, q_count_11)
