from unittest.mock import patch
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import StudentProfile, User


class DualAuthSwitchingTests(TestCase):
    def setUp(self):
        p = patch('apps.accounts.signals.sync_student_code_to_clerk', return_value=True)
        p.start()
        self.addCleanup(p.stop)
        cache.clear()
        self.client = APIClient()
        self.student = User.objects.create_user(
            username='dual_student',
            email='dual@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
            clerk_id='user_clerk_dual_1',
        )
        StudentProfile.objects.get_or_create(user=self.student)

        self.google_only_student = User.objects.create(
            username='google_only',
            email='google_only@example.com',
            role=User.Role.STUDENT,
            clerk_id='user_clerk_google_only',
        )
        self.google_only_student.set_unusable_password()
        self.google_only_student.save()
        StudentProfile.objects.get_or_create(user=self.google_only_student)

        self.admin = User.objects.create_user(
            username='dual_admin',
            email='dual_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
        )

    @patch('apps.accounts.views.revoke_clerk_session', return_value=True)
    def test_google_then_password_login_revokes_clerk_session(self, mock_revoke):
        self.student.active_clerk_session_id = 'sess_clerk_old_1'
        self.student.active_clerk_session_iat = 1700000000
        self.student.save(update_fields=['active_clerk_session_id', 'active_clerk_session_iat'])

        # Even if a stale Bearer header is sent, LoginView must ignore it and succeed
        self.client.credentials(HTTP_AUTHORIZATION='Bearer stale.invalid.jwt')
        res = self.client.post('/api/auth/login/', {
            'identifier': 'dual@example.com',
            'password': 'Password123!',
            'portal': 'student',
        })
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['user']['email'], 'dual@example.com')

        self.student.refresh_from_db()
        self.assertEqual(self.student.active_clerk_session_id, '')
        self.assertTrue(self.student.active_session_key)
        mock_revoke.assert_called_once_with('sess_clerk_old_1')
        self.assertTrue(cache.get('kicked_clerk_sid_sess_clerk_old_1'))

    @patch('apps.accounts.authentication.ClerkJWTAuthentication.verify_token')
    def test_password_then_google_login_kicks_django_session(self, mock_verify):
        # 1. Student logs in with password
        res_login = self.client.post('/api/auth/login/', {
            'identifier': 'dual@example.com',
            'password': 'Password123!',
            'portal': 'student',
        })
        self.assertEqual(res_login.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        old_django_sid = self.student.active_session_key
        self.assertTrue(old_django_sid)

        # 2. Student switches to Google/Clerk login
        mock_verify.return_value = {
            'sub': 'user_clerk_dual_1',
            'sid': 'sess_clerk_new_2',
            'iat': 1700000100,
        }
        clerk_client = APIClient()
        clerk_client.credentials(HTTP_AUTHORIZATION='Bearer valid.clerk.jwt')
        res_me = clerk_client.get('/api/auth/me/')
        self.assertEqual(res_me.status_code, status.HTTP_200_OK)
        self.assertTrue(res_me.data['authenticated'])
        self.assertEqual(res_me.data['user']['email'], 'dual@example.com')

        # Old Django session must be deleted and marked kicked
        self.student.refresh_from_db()
        self.assertEqual(self.student.active_session_key, '')
        self.assertEqual(self.student.active_clerk_session_id, 'sess_clerk_new_2')
        self.assertFalse(Session.objects.filter(session_key=old_django_sid).exists())
        self.assertTrue(cache.get(f'kicked_session_{old_django_sid}'))

    @patch('apps.accounts.authentication.ClerkJWTAuthentication.verify_token')
    def test_kicked_django_cookie_does_not_override_valid_clerk_bearer(self, mock_verify):
        # Simulate kicked session cookie alongside a valid Clerk Bearer token
        self.client.cookies['sessionid'] = 'kicked_sid_abc'
        cache.set('kicked_session_kicked_sid_abc', True, timeout=300)
        mock_verify.return_value = {
            'sub': 'user_clerk_dual_1',
            'sid': 'sess_clerk_active',
            'iat': 1700000200,
        }
        self.client.credentials(HTTP_AUTHORIZATION='Bearer valid.clerk.jwt')
        res = self.client.get('/api/auth/me/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['authenticated'])
        self.assertNotIn('logged_out_reason', res.data)

    def test_stale_bearer_does_not_block_logout_or_csrf(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer expired.garbage.token')
        res_csrf = self.client.get('/api/auth/csrf/')
        self.assertEqual(res_csrf.status_code, status.HTTP_200_OK)
        res_logout = self.client.post('/api/auth/logout/')
        self.assertEqual(res_logout.status_code, status.HTTP_200_OK)

    def test_google_created_account_shows_clear_message_on_password_login(self):
        res = self.client.post('/api/auth/login/', {
            'identifier': 'google_only@example.com',
            'password': 'SomePassword123!',
            'portal': 'student',
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Google sign-in', str(res.data))

    @patch('apps.accounts.authentication.ClerkJWTAuthentication.verify_token')
    def test_role_isolation_admin_cannot_use_clerk_or_student_portal(self, mock_verify):
        self.admin.clerk_id = 'user_clerk_admin_nope'
        self.admin.save(update_fields=['clerk_id'])
        mock_verify.return_value = {
            'sub': 'user_clerk_admin_nope',
            'sid': 'sess_clerk_admin',
            'iat': 1700000300,
        }
        self.client.credentials(HTTP_AUTHORIZATION='Bearer admin.clerk.jwt')
        res_me = self.client.get('/api/auth/me/')
        self.assertEqual(res_me.status_code, status.HTTP_403_FORBIDDEN)

        self.client.credentials()
        res_login = self.client.post('/api/auth/login/', {
            'identifier': 'dual_admin@example.com',
            'password': 'AdminPassword123!',
            'portal': 'student',
        })
        self.assertEqual(res_login.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Use Admin login', str(res_login.data))
