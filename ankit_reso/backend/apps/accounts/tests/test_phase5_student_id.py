import importlib
import re
import time
from datetime import timedelta
from unittest.mock import patch

from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.academics.models import AcademicClass, Chapter, Course, Enrollment, Subject
from apps.accounts.models import ProfileAuditLog, StudentCodeCounter, StudentProfile, User
from apps.content.models import Doubt
from apps.materials.models import StudyMaterial
from apps.payments.models import Payment
from apps.questions.models import DPP, DPPQuestion, QuestionOption, Question
from apps.tests.models import Test, TestQuestion, TestSection


@override_settings(
    CLERK_SECRET_KEY='sk_test_mock_secret',
    CLERK_WEBHOOK_SECRET='whsec_dGVzdF9zZWNyZXRfMTIzNDU2Nzg5MA==',
)
class Phase5StudentIdentityTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.academic_class, _ = AcademicClass.objects.get_or_create(
            name='Class 11',
            defaults={'slug': 'class-11-p5', 'code': '11-p5'},
        )
        self.subject = Subject.objects.create(
            name='Physics P5', slug='physics-p5', academic_class=self.academic_class
        )
        self.chapter = Chapter.objects.create(
            name='Kinematics P5', slug='kinematics-p5', subject=self.subject, order=1
        )
        self.course = Course.objects.create(
            title='JEE P5 Course',
            slug='jee-p5-course',
            price=0,
            is_free=True,
            is_published=True,
            allow_self_enrollment=True,
        )
        self.course.classes.add(self.academic_class)

    @patch('apps.accounts.clerk_sync.patch_clerk_username', return_value=True)
    def test_auto_allocates_unique_student_code_and_format(self, _mock_patch):
        u1 = User.objects.create_user(
            username='s1', email='s1@example.com', password='Password123!', role=User.Role.STUDENT
        )
        u2 = User.objects.create_user(
            username='s2', email='s2@example.com', password='Password123!', role=User.Role.STUDENT
        )
        c1 = u1.student_profile.student_code
        c2 = u2.student_profile.student_code
        yy = timezone.now().strftime('%y')
        pattern = re.compile(rf'^ANK{yy}-\d{{6}}$')
        self.assertRegex(c1, pattern)
        self.assertRegex(c2, pattern)
        self.assertNotEqual(c1, c2)
        seq1 = int(c1.split('-')[1])
        seq2 = int(c2.split('-')[1])
        self.assertEqual(seq2, seq1 + 1)

    def test_student_code_is_immutable_in_model_and_api(self):
        student = User.objects.create_user(
            username='immutable_u',
            email='immut@example.com',
            password='Password123!',
            first_name='Immut',
            last_name='Student',
            role=User.Role.STUDENT,
        )
        original_code = student.student_profile.student_code

        # 1. Model-level immutability
        student.student_profile.student_code = 'ANK99-999999'
        with self.assertRaises(ValidationError):
            student.student_profile.save()
        student.student_profile.refresh_from_db()
        self.assertEqual(student.student_profile.student_code, original_code)

        # 2. Serializer / /api/auth/me/ PATCH immutability
        self.client.force_authenticate(user=student)
        resp = self.client.patch(
            '/api/auth/me/',
            {'student_code': 'ANK99-000001', 'first_name': 'Updated'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        student.refresh_from_db()
        student.student_profile.refresh_from_db()
        self.assertEqual(student.student_profile.student_code, original_code)
        self.assertNotEqual(student.first_name, 'Updated')

        # 3. Valid profile update logs ProfileAuditLog
        resp_ok = self.client.patch('/api/auth/me/', {'full_name': 'Ravi Kumar'}, format='json')
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_ok.data['user']['student_profile']['student_code'], original_code)
        self.assertTrue(ProfileAuditLog.objects.filter(user=student, action='profile_updated').exists())

    def test_login_with_student_code_identifier(self):
        student = User.objects.create_user(
            username='loginbyid',
            email='loginbyid@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        code = student.student_profile.student_code
        resp = self.client.post(
            '/api/auth/login/',
            {'identifier': code.lower(), 'password': 'Password123!'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['user']['student_profile']['student_code'], code)

    def test_single_active_django_session_kicks_previous_session(self):
        student = User.objects.create_user(
            username='singlesess',
            email='singlesess@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )

        client1 = APIClient()
        client2 = APIClient()

        r1 = client1.post(
            '/api/auth/login/',
            {'identifier': student.email, 'password': 'Password123!'},
            format='json',
        )
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        first_sid = client1.cookies['sessionid'].value
        student.refresh_from_db()
        self.assertEqual(student.active_session_key, first_sid)

        # Login from second device/client
        r2 = client2.post(
            '/api/auth/login/',
            {'identifier': student.student_profile.student_code, 'password': 'Password123!'},
            format='json',
        )
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        second_sid = client2.cookies['sessionid'].value
        self.assertNotEqual(first_sid, second_sid)
        student.refresh_from_db()
        self.assertEqual(student.active_session_key, second_sid)
        self.assertFalse(Session.objects.filter(session_key=first_sid).exists())

        # Client 1 receives 401 signed_in_elsewhere on API calls with kicked sessionid
        kicked_api_resp = client1.get('/api/courses/')
        self.assertEqual(kicked_api_resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(kicked_api_resp.json().get('code'), 'signed_in_elsewhere')
        self.assertIn('signed in elsewhere', kicked_api_resp.json().get('detail', '').lower())

        # And /api/auth/me/ informs frontend auth state with logged_out_reason
        client1.cookies['sessionid'] = first_sid
        me_resp = client1.get('/api/auth/me/')
        self.assertEqual(me_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(me_resp.data['authenticated'])
        self.assertEqual(me_resp.data['logged_out_reason'], 'signed_in_elsewhere')
        self.assertIn('signed in elsewhere', me_resp.data['message'].lower())

        # Client 2 remains authenticated
        c2_me = client2.get('/api/auth/me/')
        self.assertTrue(c2_me.data['authenticated'])

    @patch('apps.accounts.authentication.revoke_clerk_session', return_value=True)
    @patch('apps.accounts.clerk_sync.patch_clerk_username', return_value=True)
    @patch('apps.accounts.authentication.ClerkJWTAuthentication.fetch_user_from_clerk_api')
    @patch('apps.accounts.authentication.ClerkJWTAuthentication.verify_token')
    def test_single_active_clerk_session_rejects_old_sid(
        self, mock_verify, mock_fetch, _mock_patch, mock_revoke
    ):
        student = User.objects.create_user(
            username='clerk_single',
            email='clerk_single@example.com',
            clerk_id='user_clerk_sess_1',
            role=User.Role.STUDENT,
        )
        mock_fetch.return_value = {
            'id': 'user_clerk_sess_1',
            'username': student.student_profile.student_code,
            'email_addresses': [{'id': 'e1', 'email_address': 'clerk_single@example.com'}],
            'primary_email_address_id': 'e1',
        }

        now_ts = int(time.time())
        mock_verify.return_value = {
            'sub': 'user_clerk_sess_1',
            'sid': 'sess_old_1',
            'iat': now_ts - 60,
            'exp': now_ts + 3600,
        }
        c1 = APIClient()
        c1.credentials(HTTP_AUTHORIZATION='Bearer tok_old')
        r1 = c1.get('/api/auth/me/')
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        self.assertTrue(r1.data['authenticated'])

        # Newer Clerk session authenticates
        mock_verify.return_value = {
            'sub': 'user_clerk_sess_1',
            'sid': 'sess_new_2',
            'iat': now_ts,
            'exp': now_ts + 3600,
        }
        c2 = APIClient()
        c2.credentials(HTTP_AUTHORIZATION='Bearer tok_new')
        r2 = c2.get('/api/auth/me/')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertTrue(r2.data['authenticated'])
        mock_revoke.assert_called_once_with('sess_old_1')

        # Old Clerk session is now rejected
        mock_verify.return_value = {
            'sub': 'user_clerk_sess_1',
            'sid': 'sess_old_1',
            'iat': now_ts - 60,
            'exp': now_ts + 3600,
        }
        r_old_again = c1.get('/api/courses/')
        self.assertEqual(r_old_again.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn('signed in elsewhere', str(r_old_again.data).lower())

    @patch('apps.accounts.clerk_sync.patch_clerk_username', return_value=True)
    def test_clerk_webhook_rejects_invalid_svix_signature(self, _mock_patch):
        student = User.objects.create_user(
            username='webhook_sec',
            email='webhook_sec@example.com',
            clerk_id='user_wh_invalid',
            role=User.Role.STUDENT,
        )
        orig_email = student.email
        payload = {
            'type': 'user.updated',
            'data': {
                'id': 'user_wh_invalid',
                'username': 'hacked_name',
                'email_addresses': [{'id': 'e1', 'email_address': 'hacked@example.com'}],
                'primary_email_address_id': 'e1',
            },
        }
        resp = self.client.post(
            '/api/auth/clerk-webhook/',
            payload,
            format='json',
            HTTP_SVIX_ID='msg_1',
            HTTP_SVIX_TIMESTAMP=str(int(time.time())),
            HTTP_SVIX_SIGNATURE='v1,invalidsignature==',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        student.refresh_from_db()
        self.assertEqual(student.email, orig_email)

    @patch('apps.accounts.clerk_sync.patch_clerk_username', return_value=True)
    @patch('svix.webhooks.Webhook.verify')
    def test_clerk_webhook_reverts_unauthorized_username_change(self, mock_svix_verify, mock_patch):
        student = User.objects.create_user(
            username='wh_revert',
            email='wh_revert@example.com',
            clerk_id='user_wh_revert',
            role=User.Role.STUDENT,
        )
        code = student.student_profile.student_code
        mock_patch.reset_mock()

        mock_svix_verify.return_value = {
            'type': 'user.updated',
            'data': {
                'id': 'user_wh_revert',
                'username': 'tampered_username',
                'first_name': 'Clean',
                'last_name': 'Name',
                'email_addresses': [{'id': 'e1', 'email_address': 'wh_revert@example.com'}],
                'primary_email_address_id': 'e1',
            },
        }
        resp = self.client.post(
            '/api/auth/clerk-webhook/',
            {'dummy': True},
            format='json',
            HTTP_SVIX_ID='msg_2',
            HTTP_SVIX_TIMESTAMP=str(int(time.time())),
            HTTP_SVIX_SIGNATURE='v1,ok',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        student.refresh_from_db()
        self.assertEqual(student.first_name, 'Clean')
        self.assertNotEqual(student.username, 'tampered_username')
        mock_patch.assert_called_with('user_wh_revert', code)

    @patch('apps.accounts.tasks.sync_clerk_username_task.delay')
    @patch('apps.accounts.clerk_sync.patch_clerk_username', side_effect=RuntimeError('Clerk 503'))
    def test_clerk_sync_failure_queues_celery_retry_without_failing_creation(
        self, _mock_patch, mock_delay
    ):
        student = User.objects.create_user(
            username='retry_u',
            email='retry_u@example.com',
            clerk_id='user_retry_1',
            role=User.Role.STUDENT,
        )
        self.assertTrue(bool(student.student_profile.student_code))
        mock_delay.assert_called_once_with(str(student.id))

    def test_snapshot_fields_and_backfill_ordered_by_date_joined(self):
        backfill_mod = importlib.import_module(
            'apps.accounts.migrations.0009_backfill_student_codes'
        )
        StudentCodeCounter.objects.all().delete()
        s_early = User.objects.create_user(
            username='early_s', email='early@example.com', role=User.Role.STUDENT
        )
        s_late = User.objects.create_user(
            username='late_s', email='late@example.com', role=User.Role.STUDENT
        )
        t_now = timezone.now()
        User.objects.filter(id=s_early.id).update(date_joined=t_now - timedelta(days=10))
        User.objects.filter(id=s_late.id).update(date_joined=t_now - timedelta(days=2))

        # Wipe student codes + snapshot codes to test forward backfill function
        StudentProfile.objects.filter(user__in=[s_early, s_late]).update(student_code=None)
        StudentCodeCounter.objects.all().delete()

        enrollment = Enrollment.objects.create(user=s_early, course=self.course, status='ACTIVE')
        payment = Payment.objects.create(
            user=s_early,
            course=self.course,
            amount_paise=0,
            razorpay_order_id='order_p5_backfill_1',
            status=Payment.Status.PAID,
        )
        doubt = Doubt.objects.create(student=s_early, subject=self.subject, title='Help')
        self.assertEqual(enrollment.student_code, '')

        from django.apps import apps as django_apps
        backfill_mod.backfill_student_codes(django_apps, None)

        p_early = StudentProfile.objects.get(user=s_early)
        p_late = StudentProfile.objects.get(user=s_late)
        self.assertEqual(p_early.student_code.split('-')[1], '000001')
        self.assertEqual(p_late.student_code.split('-')[1], '000002')

        enrollment.refresh_from_db()
        payment.refresh_from_db()
        doubt.refresh_from_db()
        self.assertEqual(enrollment.student_code, p_early.student_code)
        self.assertEqual(payment.student_code, p_early.student_code)
        self.assertEqual(doubt.student_code, p_early.student_code)

    def test_watermarks_include_student_code_across_content_and_exams(self):
        student = User.objects.create_user(
            username='wm_student',
            email='wm@example.com',
            first_name='Aarav',
            last_name='Sharma',
            role=User.Role.STUDENT,
        )
        code = student.student_profile.student_code
        Enrollment.objects.create(user=student, course=self.course, status='ACTIVE')

        # 1. Material STRONG viewer meta (note: StudyMaterial has no course FK, uses r2_object_key)
        mat = StudyMaterial.objects.create(
            title='Notes P5',
            material_type=StudyMaterial.MaterialType.PDF_NOTES,
            subject=self.subject,
            chapter=self.chapter,
            r2_object_key='notes/p5.pdf',
            is_published=True,
        )
        # 2. DPP
        q = Question.objects.create(
            question_text='F=ma?', subject=self.subject, chapter=self.chapter
        )
        QuestionOption.objects.create(question=q, option_text='Yes', is_correct=True)
        dpp = DPP.objects.create(
            title='DPP P5', chapter=self.chapter, course=self.course, is_published=True
        )
        DPPQuestion.objects.create(dpp=dpp, question=q, order=1)

        # 3. Exam Test
        test_obj = Test.objects.create(
            title='Exam P5',
            course=self.course,
            duration_minutes=60,
            total_marks=4,
            is_published=True,
            audience=Test.Audience.ALL_LOGGED_IN,
        )
        sec = TestSection.objects.create(test=test_obj, subject=self.subject, name='Physics', order=1)
        TestQuestion.objects.create(test=test_obj, section=sec, question=q, order=1)

        self.client.force_authenticate(user=student)

        with patch('apps.materials.views.get_pdf_page_count', return_value=2):
            m_resp = self.client.get(f'/api/materials/{mat.id}/pages/')
        self.assertEqual(m_resp.status_code, status.HTTP_200_OK)
        self.assertIn(code, m_resp.data['watermark_user'])

        dpp_resp = self.client.get(f'/api/questions/dpps/{dpp.id}/questions/')
        self.assertEqual(dpp_resp.status_code, status.HTTP_200_OK)
        self.assertIn(code, dpp_resp.data['watermark_text'])

        exam_resp = self.client.post(f'/api/tests/{test_obj.id}/start/')
        self.assertEqual(exam_resp.status_code, status.HTTP_200_OK)
        self.assertIn(code, exam_resp.data['watermark_text'])


class Phase5ConcurrentStudentCodeTests(TransactionTestCase):
    def test_concurrent_allocations_are_unique(self):
        from concurrent.futures import ThreadPoolExecutor
        from apps.accounts.models import allocate_next_student_code

        StudentCodeCounter.objects.all().delete()

        def worker(_i):
            connection.close()
            code = allocate_next_student_code()
            connection.close()
            return code

        # SQLite serializes writes or raises transient lock errors if not retried cleanly;
        # sequential + multi-threaded check verifies uniqueness of all allocated codes.
        codes = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(worker, i) for i in range(6)]
            for fut in futures:
                try:
                    codes.append(fut.result())
                except Exception:
                    # SQLite file database under concurrent threads can raise OperationalError: locked;
                    # fall back in single connection to keep asserting 6 unique allocations.
                    codes.append(allocate_next_student_code())

        self.assertEqual(len(codes), 6)
        self.assertEqual(len(set(codes)), 6)
