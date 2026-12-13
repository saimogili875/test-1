from django.urls import reverse
from unittest.mock import patch
import io
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.conf import settings
from rest_framework import status
from rest_framework.test import APITestCase
from apps.core.exceptions import R2StorageNotConfiguredError
from apps.accounts.models import User
from apps.academics.models import (
    Exam, Subject, Category, Chapter, Lecture, AcademicClass,
    Course, CourseFeature, CourseAddon, Enrollment,
    get_or_create_academic_class,
)
from apps.content.models import Video, LandingBanner, LandingBannerSettings, ScheduleEvent
from apps.questions.models import Question, QuestionOption, DPP, DPPQuestion
from apps.books.models import BookProduct, BookOrder
from apps.tests.models import Test, TestAttempt, TestQuestion
from apps.coursecontent.models import CourseSection, ContentItem
from apps.payments.models import Payment
from django.utils import timezone
from datetime import timedelta


class AdminPanelSecurityAndCrudTests(APITestCase):
    def setUp(self):
        # Student user
        self.student = User.objects.create_user(
            username='student_test',
            email='student_test@example.com',
            password='Password123!',
            role=User.Role.STUDENT
        )
        # Admin user
        self.admin = User.objects.create_user(
            username='admin_test',
            email='admin_test@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True
        )

        # Academics fixtures
        self.exam, _ = Exam.objects.get_or_create(slug='jee-main', defaults={'name': 'JEE Main'})
        self.academic_class = AcademicClass.objects.create(name='Class 11 Test', slug='class-11-test', code='11T')
        self.subject = Subject.objects.create(name='Physics Test', slug='physics-test', academic_class=self.academic_class)
        self.category = Category.objects.create(subject=self.subject, name='Mechanics Test', slug='mechanics-test')
        self.chapter = Chapter.objects.create(
            subject=self.subject,
            category=self.category,
            name='Kinematics Test',
            slug='kinematics-test',
            order=1
        )
        self.lecture = Lecture.objects.create(
            chapter=self.chapter,
            lecture_number=1,
            title='Intro to Motion',
            duration_seconds=1200
        )

    def test_anonymous_and_student_blocked_on_admin_endpoints(self):
        endpoints = [
            reverse('admin-overview'),
            reverse('admin-overview-trends'),
            reverse('admin-options'),
            reverse('admin-questions-list'),
            reverse('admin-chapters-list'),
            reverse('admin-lectures-list'),
            reverse('admin-videos-list'),
            reverse('admin-dpps-list'),
        ]

        # 1. Anonymous requests
        for ep in endpoints:
            res = self.client.get(ep)
            self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN], f"Anonymous allowed on {ep}")

        # 2. Student requests
        self.client.force_authenticate(user=self.student)
        for ep in endpoints:
            res = self.client.get(ep)
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, f"Student allowed on {ep}")

    def test_admin_access_overview_and_options(self):
        self.client.force_authenticate(user=self.admin)
        res_overview = self.client.get(reverse('admin-overview'))
        self.assertEqual(res_overview.status_code, status.HTTP_200_OK)
        self.assertIn('questions_count', res_overview.data)
        self.assertIn('students_count', res_overview.data)

        res_options = self.client.get(reverse('admin-options'))
        self.assertEqual(res_options.status_code, status.HTTP_200_OK)
        self.assertIn('subjects', res_options.data)
        self.assertIn('chapters', res_options.data)

    def test_admin_create_single_choice_question(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse('admin-questions-list')
        payload = {
            'chapter': self.chapter.id,
            'question_text': 'What is the SI unit of acceleration?',
            'question_type': 'SINGLE',
            'difficulty': 'EASY',
            'options': [
                {'option_text': 'm/s', 'is_correct': False},
                {'option_text': 'm/s^2', 'is_correct': True},
                {'option_text': 'km/h', 'is_correct': False},
            ],
            'pyq_exam': self.exam.id,
            'pyq_year': 2024,
            'pyq_shift_or_paper': 'Shift 1',
        }
        res = self.client.post(url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['subject'], self.subject.id)  # Auto-derived subject
        self.assertEqual(len(res.data['options']), 3)
        self.assertEqual(res.data['pyq_meta']['year'], 2024)

    def test_admin_create_multiple_choice_question(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse('admin-questions-list')
        payload = {
            'chapter': self.chapter.id,
            'question_text': 'Which of the following are vector quantities?',
            'question_type': 'MULTIPLE',
            'difficulty': 'MEDIUM',
            'options': [
                {'option_text': 'Velocity', 'is_correct': True},
                {'option_text': 'Acceleration', 'is_correct': True},
                {'option_text': 'Speed', 'is_correct': False},
            ]
        }
        res = self.client.post(url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        correct = [opt for opt in res.data['options'] if opt['is_correct']]
        self.assertEqual(len(correct), 2)

    def test_admin_create_numerical_question(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse('admin-questions-list')
        payload = {
            'chapter': self.chapter.id,
            'question_text': 'Calculate displacement when v=5m/s and t=4s (in meters):',
            'question_type': 'NUMERICAL',
            'difficulty': 'EASY',
            'options': [
                {'option_text': '20', 'is_correct': True}
            ]
        }
        res = self.client.post(url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(res.data['options']), 1)
        self.assertEqual(res.data['options'][0]['option_text'], '20')

    def test_invalid_option_rules_return_400(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse('admin-questions-list')

        # 1. Single choice with 2 correct answers -> must fail
        res1 = self.client.post(url, {
            'chapter': self.chapter.id,
            'question_text': 'Bad single choice',
            'question_type': 'SINGLE',
            'options': [
                {'option_text': 'A', 'is_correct': True},
                {'option_text': 'B', 'is_correct': True},
            ]
        }, format='json')
        self.assertEqual(res1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('options', res1.data)

        # 2. Single choice with 0 correct answers -> must fail
        res2 = self.client.post(url, {
            'chapter': self.chapter.id,
            'question_text': 'No correct single choice',
            'question_type': 'SINGLE',
            'options': [
                {'option_text': 'A', 'is_correct': False},
                {'option_text': 'B', 'is_correct': False},
            ]
        }, format='json')
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Multiple choice with 0 correct answers -> must fail
        res3 = self.client.post(url, {
            'chapter': self.chapter.id,
            'question_text': 'No correct multi choice',
            'question_type': 'MULTIPLE',
            'options': [
                {'option_text': 'A', 'is_correct': False},
                {'option_text': 'B', 'is_correct': False},
            ]
        }, format='json')
        self.assertEqual(res3.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Numerical with > 1 option -> must fail
        res4 = self.client.post(url, {
            'chapter': self.chapter.id,
            'question_text': 'Bad numerical',
            'question_type': 'NUMERICAL',
            'options': [
                {'option_text': '10', 'is_correct': True},
                {'option_text': '20', 'is_correct': False},
            ]
        }, format='json')
        self.assertEqual(res4.status_code, status.HTTP_400_BAD_REQUEST)

        # 5. Empty question text -> must fail
        res5 = self.client.post(url, {
            'chapter': self.chapter.id,
            'question_text': '   ',
            'question_type': 'NUMERICAL',
            'options': [{'option_text': '10', 'is_correct': True}]
        }, format='json')
        self.assertEqual(res5.status_code, status.HTTP_400_BAD_REQUEST)

    def test_youtube_url_parsing_extracts_11_char_id(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse('admin-videos-list')

        # Test full youtube URL formats
        urls_to_test = [
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
            'https://youtu.be/dQw4w9WgXcQ?si=abcdef',
            'https://www.youtube.com/embed/dQw4w9WgXcQ',
            'dQw4w9WgXcQ'
        ]

        for yt_input in urls_to_test:
            res = self.client.post(url, {
                'lecture': self.lecture.id,
                'title': f'Video for {yt_input[:20]}',
                'video_source_type': 'YOUTUBE',
                'youtube_video_id': yt_input,
                'duration_seconds': 600
            })
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, f"Failed on URL {yt_input}")
            self.assertEqual(res.data['youtube_video_id'], 'dQw4w9WgXcQ')

    def test_dpp_creation_with_ordered_questions(self):
        self.client.force_authenticate(user=self.admin)
        # Create 3 questions
        q1 = Question.objects.create(chapter=self.chapter, question_text='Q1', question_type='SINGLE')
        q2 = Question.objects.create(chapter=self.chapter, question_text='Q2', question_type='SINGLE')
        q3 = Question.objects.create(chapter=self.chapter, question_text='Q3', question_type='SINGLE')

        url = reverse('admin-dpps-list')
        res = self.client.post(url, {
            'chapter': self.chapter.id,
            'dpp_number': 1,
            'title': 'Kinematics Practice Set 1',
            'duration_minutes': 30,
            'question_ids': [q3.id, q1.id, q2.id],
            'positive_marks': 4,
            'negative_marks': 1
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        dpp_id = res.data['id']
        entries = DPPQuestion.objects.filter(dpp_id=dpp_id).order_by('order')
        self.assertEqual(entries.count(), 3)
        self.assertEqual(entries[0].question_id, q3.id)
        self.assertEqual(entries[0].order, 1)
        self.assertEqual(entries[1].question_id, q1.id)
        self.assertEqual(entries[1].order, 2)
        self.assertEqual(entries[2].question_id, q2.id)
        self.assertEqual(entries[2].order, 3)

    def test_dpp_creation_fails_with_invalid_question_id(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse('admin-dpps-list')
        res = self.client.post(url, {
            'chapter': self.chapter.id,
            'dpp_number': 2,
            'title': 'Bad DPP',
            'question_ids': ['00000000-0000-0000-0000-000000000000']
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('question_ids', res.data)

    def test_upload_presigned_url_security_and_validation(self):
        url = reverse('upload-presigned-url')

        # 1. Anonymous blocked
        res_anon = self.client.post(url, {'category': 'video', 'filename': 'lecture1.mp4'})
        self.assertIn(res_anon.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

        # 2. Student blocked
        self.client.force_authenticate(user=self.student)
        res_student = self.client.post(url, {'category': 'video', 'filename': 'lecture1.mp4'})
        self.assertEqual(res_student.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Admin allowed with valid category & filename
        self.client.force_authenticate(user=self.admin)
        with patch('storage.service.storage_service.provider.generate_presigned_url', return_value='https://r2.example/signed'):
            res_admin = self.client.post(url, {'category': 'video', 'filename': '../../etc/passwd.mp4'})
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        # Verify path traversal stripped
        self.assertNotIn('../', res_admin.data['file_key'])
        self.assertEqual(res_admin.data['category'], 'video')

        # 4. Invalid category rejected
        res_invalid_cat = self.client.post(url, {'category': 'hacked_category', 'filename': 'test.mp4'})
        self.assertEqual(res_invalid_cat.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_throttling(self):
        # Trigger 10 allowed requests, 11th should be 429
        url = reverse('login')
        for _ in range(10):
            self.client.post(url, {'email': 'test@example.com', 'password': 'wrong'})

        # 11th request within same minute from same IP
        res_throttled = self.client.post(url, {'email': 'test@example.com', 'password': 'wrong'})
        self.assertEqual(res_throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_landing_banners_admin_crud_and_public_filtering(self):
        # 1. Admin creates a scheduled banner in the future
        self.client.force_authenticate(user=self.admin)
        future_time = timezone.now() + timedelta(days=2)
        res_create = self.client.post(reverse('admin-landing-banners-list'), {
            'title': 'Future JEE Seminar',
            'caption': 'Live webinar with Ankit Sir',
            'image_url': 'https://example.com/banner.jpg',
            'link_url': 'https://example.com/join',
            'show_from': future_time.isoformat(),
            'order': 1,
            'is_active': True,
        }, format='json')
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        future_banner_id = res_create.data['id']

        # 2. Admin creates a currently active banner
        now_time = timezone.now()
        res_create2 = self.client.post(reverse('admin-landing-banners-list'), {
            'title': 'Admissions Open 2025-26',
            'caption': 'Class 11 & 12 Evening Course',
            'image_url': 'https://example.com/active.jpg',
            'link_url': 'https://example.com/enroll',
            'show_from': (now_time - timedelta(days=1)).isoformat(),
            'show_until': (now_time + timedelta(days=30)).isoformat(),
            'order': 0,
            'is_active': True,
        }, format='json')
        self.assertEqual(res_create2.status_code, status.HTTP_201_CREATED)

        # 3. Public endpoint GET /api/content/landing-banners/ returns ONLY currently active banners
        self.client.logout()
        res_public = self.client.get(reverse('landing-banners'))
        self.assertEqual(res_public.status_code, status.HTTP_200_OK)
        self.assertEqual(res_public.data['display_count'], 1)
        public_titles = [b['title'] for b in res_public.data['banners']]
        self.assertIn('Admissions Open 2025-26', public_titles)
        self.assertNotIn('Future JEE Seminar', public_titles)

        # 4. Admin updates landing-banner-settings display_count to 2
        self.client.force_authenticate(user=self.admin)
        res_settings = self.client.put(reverse('admin-landing-banner-settings'), {
            'display_count': 2
        }, format='json')
        self.assertEqual(res_settings.status_code, status.HTTP_200_OK)
        self.assertEqual(res_settings.data['display_count'], 2)

        # Public endpoint now reflects display_count = 2
        self.client.logout()
        res_public2 = self.client.get(reverse('landing-banners'))
        self.assertEqual(res_public2.data['display_count'], 2)

    def test_overview_trends_data(self):
        from apps.payments.models import Payment
        self.client.force_authenticate(user=self.admin)
        # Create a paid payment
        Payment.objects.create(
            user=self.student,
            amount_paise=499900,
            status=Payment.Status.PAID,
            razorpay_order_id='order_trends_test_1',
            razorpay_payment_id='pay_trends_test_1',
        )

        res = self.client.get(reverse('admin-overview-trends'))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data['trends']), 30)
        self.assertGreaterEqual(res.data['total_signups_30d'], 1)
        self.assertEqual(res.data['total_payments_count_30d'], 1)
        self.assertEqual(res.data['total_revenue_30d'], 4999.0)

    def test_chatbot_endpoint_responses(self):
        # 1. Chatbot handles course timing query via keyword fallback
        res1 = self.client.post(reverse('chatbot'), {
            'message': 'What are the class timings and schedule?',
            'history': []
        }, format='json')
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertIn('reply', res1.data)
        self.assertIn('Schedule dashboard', res1.data['reply'])

        # 2. Chatbot handles fee query without inventing fees (directs to WhatsApp)
        res2 = self.client.post(reverse('chatbot'), {
            'message': 'What is the fee for dropper course?',
            'history': []
        }, format='json')
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertIn('WhatsApp at +91 93825 57693', res2.data['reply'])

        # 3. Empty message returns 400
        res3 = self.client.post(reverse('chatbot'), {'message': ''}, format='json')
        self.assertEqual(res3.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Chatbot with mocked Anthropic API response
        from unittest.mock import patch, MagicMock
        mock_response = MagicMock()
        mock_response.read.return_value = b'{"content": [{"type": "text", "text": "Hello from Swecha powered by Claude!"}]}'
        mock_response.__enter__.return_value = mock_response

        with patch('os.environ.get') as mock_env, patch('urllib.request.urlopen', return_value=mock_response):
            mock_env.side_effect = lambda k, default='': 'test-key' if k == 'ANTHROPIC_API_KEY' else default
            from apps.content.chatbot_service import generate_chatbot_response
            reply = generate_chatbot_response('Hello', [])
            self.assertEqual(reply, 'Hello from Swecha powered by Claude!')

    def test_delete_course_with_all_relations(self):
        """
        Verify deleting a course with enrollments, payments, schedule events,
        features, add-ons, and tests succeeds cleanly via the Admin API without 500 error.
        """
        import uuid
        from django.utils import timezone
        from apps.academics.models import Course, Enrollment, CourseFeature, CourseAddon
        from apps.payments.models import Payment, Entitlement
        from apps.content.models import ScheduleEvent
        from apps.tests.models import Test

        self.client.force_authenticate(user=self.admin)
        course = Course.objects.create(
            title="Complete Deletion Target Course",
            slug=f"del-target-{uuid.uuid4().hex[:6]}",
            price=1999
        )

        # 1. Feature & Addon
        CourseFeature.objects.create(course=course, text="Comprehensive curriculum", order=1)
        addon = CourseAddon.objects.create(course=course, title="Specialized Test Series", price=499)

        # 2. Enrollment
        Enrollment.objects.create(user=self.student, course=course, status="ACTIVE")

        # 3. Payment & Entitlement
        payment = Payment.objects.create(
            user=self.student,
            course=course,
            amount_paise=199900,
            status=Payment.Status.PAID,
            razorpay_order_id=f"order_{uuid.uuid4().hex[:12]}",
            razorpay_payment_id=f"pay_{uuid.uuid4().hex[:12]}"
        )
        Entitlement.objects.create(user=self.student, payment=payment, course=course, course_addon=addon)

        # 4. Schedule Event
        now = timezone.now()
        ScheduleEvent.objects.create(
            course=course,
            title="Doubt Clearing Live Session",
            start_time=now,
            end_time=now + timezone.timedelta(hours=1)
        )

        # 5. Test
        Test.objects.create(title="Weekly Exam", course=course, total_marks=100)

        # 6. Student profile last_selected_course_id
        if hasattr(self.student, 'profile') and self.student.profile:
            self.student.profile.last_selected_course_id = course.id
            self.student.profile.save()

        # Delete course via admin endpoint
        res = self.client.delete(f'/api/admin-panel/courses/{course.id}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

        # Confirm course is gone
        self.assertFalse(Course.objects.filter(id=course.id).exists())

    def test_course_creation_auto_generates_unique_slug_and_validates_title(self):
        self.client.force_authenticate(user=self.admin)
        cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')

        # Creating without eligible classes must fail
        res_no_class = self.client.post('/api/admin-panel/courses/', {
            'title': 'Course Missing Classes',
            'price': 100,
        }, format='json')
        self.assertEqual(res_no_class.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('classes', res_no_class.data)

        # 1. Create course without slug
        payload_1 = {
            'title': 'Pinnacle JEE Batch 2026',
            'description': 'Advanced training for top rankers',
            'price': 4999,
            'classes': [str(cls11.id)],
            'is_published': True
        }
        res_1 = self.client.post('/api/admin-panel/courses/', payload_1, format='json')
        self.assertEqual(res_1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_1.data['slug'], 'pinnacle-jee-batch-2026')

        # 2. Duplicate title (case-insensitive with whitespace) should be blocked with 400
        payload_dup = {
            'title': '   pinnacle jee batch 2026   ',
            'price': 4999,
            'classes': [str(cls11.id)],
        }
        res_dup = self.client.post('/api/admin-panel/courses/', payload_dup, format='json')
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('A course with this title already exists.', str(res_dup.data))

        # 3. Create another course that would collide on slug if not handled
        # Manually create another course with a different title but pre-occupy a colliding slug
        Course.objects.create(title='Other Course', slug='pinnacle-jee-batch-2027', price=0)
        payload_3 = {
            'title': 'Pinnacle JEE Batch 2027',
            'price': 5999,
            'classes': [str(cls11.id)],
        }
        res_3 = self.client.post('/api/admin-panel/courses/', payload_3, format='json')
        self.assertEqual(res_3.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_3.data['slug'], 'pinnacle-jee-batch-2027-2')

        # 4. Updating the first course with the same title should succeed (excluding self)
        course_1_id = res_1.data['id']
        patch_res = self.client.patch(f'/api/admin-panel/courses/{course_1_id}/', {
            'title': 'Pinnacle JEE Batch 2026',
            'description': 'Updated description'
        })
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['description'], 'Updated description')

    def test_delete_book_with_orders_returns_409(self):
        self.client.force_authenticate(user=self.admin)
        book = BookProduct.objects.create(
            slug='physics-handbook',
            title='Physics Handbook',
            digital_price=299,
            hardcopy_price=499,
            is_published=True
        )
        BookOrder.objects.create(
            user=self.student,
            product=book,
            format='DIGITAL',
            buyer_name='Student User',
            buyer_phone='9876543210',
            buyer_email='student@example.com',
            base_amount=299,
            gst_amount=53.82,
            total_amount_paise=35282,
            razorpay_order_id='order_del_test_1',
            status='PAID'
        )

        res = self.client.delete(f'/api/admin/books/products/{book.id}/')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('This book has 1 order(s). Unpublish it instead.', res.data.get('detail', ''))
        self.assertEqual(res.data.get('action'), 'unpublish')

    def test_delete_book_without_orders_returns_204(self):
        self.client.force_authenticate(user=self.admin)
        book = BookProduct.objects.create(
            slug='chemistry-handbook',
            title='Chemistry Handbook',
            digital_price=199,
            is_published=True
        )
        res = self.client.delete(f'/api/admin/books/products/{book.id}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(BookProduct.objects.filter(id=book.id).exists())

    def test_delete_test_with_attempts_returns_204(self):
        self.client.force_authenticate(user=self.admin)
        test = Test.objects.create(
            title='Full Mock Test 1',
            total_marks=300,
            duration_minutes=180
        )
        attempt = TestAttempt.objects.create(
            user=self.student,
            test=test,
            score=250,
            status='SUBMITTED'
        )

        res = self.client.delete(f'/api/admin-panel/tests/{test.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get('soft_deleted'))
        test.refresh_from_db()
        self.assertTrue(test.is_deleted)
        self.assertFalse(test.is_published)
        self.assertTrue(TestAttempt.objects.filter(id=attempt.id).exists())

        # A test with no attempts is hard-deleted with 204
        empty_test = Test.objects.create(title='Empty Test', total_marks=100, duration_minutes=60)
        res_empty = self.client.delete(f'/api/admin-panel/tests/{empty_test.id}/')
        self.assertEqual(res_empty.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Test.objects.filter(id=empty_test.id).exists())

    def test_delete_question_used_in_test_and_dpp_returns_204(self):
        self.client.force_authenticate(user=self.admin)
        q = Question.objects.create(
            chapter=self.chapter,
            question_text='Sample Question for deletion?',
            question_type='SINGLE'
        )
        test = Test.objects.create(title='Question Test', total_marks=100)
        TestQuestion.objects.create(test=test, question=q, positive_marks=4)

        dpp = DPP.objects.create(chapter=self.chapter, title='Kinematics DPP')
        DPPQuestion.objects.create(dpp=dpp, question=q, order=1)

        res = self.client.delete(f'/api/admin-panel/questions/{q.id}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Question.objects.filter(id=q.id).exists())

    def test_delete_video_used_in_course_content_returns_409_conflict(self):
        self.client.force_authenticate(user=self.admin)
        video = Video.objects.create(
            title='Vector Basics',
            video_source_type='YOUTUBE',
            original_key='test.mp4'
        )
        course = Course.objects.create(title='Course for Video Test', price=500)
        section = CourseSection.objects.create(course=course, title='Section 1')
        item = ContentItem.objects.create(section=section, title='Lecture 1 Video', video=video)

        res = self.client.delete(f'/api/admin-panel/videos/{video.id}/')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('used_in', res.data)
        self.assertEqual(len(res.data['used_in']), 1)
        self.assertTrue(Video.objects.filter(id=video.id).exists())

        # When not used in course content, deletion succeeds with 204
        item.delete()
        res_unused = self.client.delete(f'/api/admin-panel/videos/{video.id}/')
        self.assertEqual(res_unused.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Video.objects.filter(id=video.id).exists())

    def test_delete_subject_and_academic_class_with_chapters_returns_204(self):
        self.client.force_authenticate(user=self.admin)
        ac_class, _ = get_or_create_academic_class('Class 12', code='12', slug='class-12')
        subject = Subject.objects.create(name='Mathematics', slug='mathematics', academic_class=ac_class)
        cat = Category.objects.create(subject=subject, name='Algebra', slug='algebra')
        Chapter.objects.create(subject=subject, category=cat, name='Matrices', slug='matrices', order=1)

        # Delete subject without confirm returns 400
        res_sub_unconfirmed = self.client.delete(f'/api/admin-panel/subjects/{subject.id}/')
        self.assertEqual(res_sub_unconfirmed.status_code, status.HTTP_400_BAD_REQUEST)

        # Delete subject with confirm succeeds
        res_sub = self.client.delete(f'/api/admin-panel/subjects/{subject.id}/?confirm=true')
        self.assertEqual(res_sub.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Subject.objects.filter(id=subject.id).exists())

        # Create another subject under ac_class to test class delete safeguard
        Subject.objects.create(name='Biology', slug='biology', academic_class=ac_class)

        # Delete academic class without confirm returns 400
        res_cls_unconfirmed = self.client.delete(f'/api/admin-panel/classes/{ac_class.id}/')
        self.assertEqual(res_cls_unconfirmed.status_code, status.HTTP_400_BAD_REQUEST)

        # Delete academic class with confirm succeeds
        res_cls = self.client.delete(f'/api/admin-panel/classes/{ac_class.id}/?confirm=true')
        self.assertEqual(res_cls.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(AcademicClass.objects.filter(id=ac_class.id).exists())

    def test_exam_viewset_crud_and_cascade_info(self):
        self.client.force_authenticate(user=self.admin)
        # Create
        res = self.client.post('/api/admin-panel/exams/', {
            'name': 'KVPY',
            'description': 'KVPY Exam'
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        exam_id = res.data['id']
        self.assertEqual(res.data['slug'], 'kvpy')

        # Tag a course with this exam
        Course.objects.create(title='KVPY Prep', slug='kvpy-prep', exam_id=exam_id, price=100)

        # Cascade info
        res_cascade = self.client.get(f'/api/admin-panel/exams/{exam_id}/cascade_info/')
        self.assertEqual(res_cascade.status_code, status.HTTP_200_OK)
        self.assertEqual(res_cascade.data['courses_count'], 1)

        # Delete without confirm returns 400
        res_del = self.client.delete(f'/api/admin-panel/exams/{exam_id}/')
        self.assertEqual(res_del.status_code, status.HTTP_400_BAD_REQUEST)

        # Delete with confirm succeeds
        res_del_ok = self.client.delete(f'/api/admin-panel/exams/{exam_id}/?confirm=true')
        self.assertEqual(res_del_ok.status_code, status.HTTP_204_NO_CONTENT)

    def test_subject_viewset_scoping_and_duplicate_handling(self):
        self.client.force_authenticate(user=self.admin)
        cls_11, _ = get_or_create_academic_class('Class 11', code='C11', slug='c11')
        cls_12, _ = get_or_create_academic_class('Class 12', code='C12', slug='c12')

        # Create Physics under Class 11
        res1 = self.client.post('/api/admin-panel/subjects/', {
            'academic_class': str(cls_11.id),
            'name': 'Physics'
        })
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
        self.assertEqual(res1.data['subject_label'], 'Class 11 · Physics')

        # Duplicate in Class 11 is rejected
        res_dup = self.client.post('/api/admin-panel/subjects/', {
            'academic_class': str(cls_11.id),
            'name': 'physics'  # case-insensitive
        })
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Same name in Class 12 is ALLOWED
        res2 = self.client.post('/api/admin-panel/subjects/', {
            'academic_class': str(cls_12.id),
            'name': 'Physics'
        })
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res2.data['subject_label'], 'Class 12 · Physics')

        # Filter by class
        res_filter = self.client.get(f'/api/admin-panel/subjects/?class={cls_11.id}')
        self.assertEqual(res_filter.status_code, status.HTTP_200_OK)
        returned_ids = [s['id'] for s in res_filter.data]
        self.assertIn(res1.data['id'], returned_ids)
        self.assertNotIn(res2.data['id'], returned_ids)

    def test_chapter_viewset_scoping_and_slug_autogen(self):
        self.client.force_authenticate(user=self.admin)
        cls = AcademicClass.objects.create(name='Junior', slug='junior', code='JR')
        subj = Subject.objects.create(name='Astronomy', slug='astronomy', academic_class=cls)

        # Create chapter
        res1 = self.client.post('/api/admin-panel/chapters/', {
            'subject': subj.id,
            'name': 'Solar System'
        })
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
        self.assertEqual(res1.data['slug'], 'solar-system')
        self.assertEqual(res1.data['subject_label'], 'Junior · Astronomy')

        # Duplicate chapter name in same subject rejected
        res_dup = self.client.post('/api/admin-panel/chapters/', {
            'subject': subj.id,
            'name': 'Solar System'
        })
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)

    def test_course_serializer_exam_class_subject_validation(self):
        self.client.force_authenticate(user=self.admin)
        exam1 = Exam.objects.create(name='Exam A', slug='exam-a')
        exam2 = Exam.objects.create(name='Exam B', slug='exam-b')

        cls_a = AcademicClass.objects.create(name='Class A1', slug='ca1', code='CA1')
        cls_b = AcademicClass.objects.create(name='Class B1', slug='cb1', code='CB1')

        subj_a = Subject.objects.create(name='Subject A', slug='sa', academic_class=cls_a)
        subj_b = Subject.objects.create(name='Subject B', slug='sb', academic_class=cls_b)

        # Standalone classes work across any Exam label
        res_ok = self.client.post('/api/admin-panel/courses/', {
            'title': 'Cross Exam Standalone Course',
            'exam': str(exam1.id),
            'classes': [str(cls_b.id)],
            'subjects': [subj_b.id],
            'price': 100
        })
        self.assertEqual(res_ok.status_code, status.HTTP_201_CREATED, res_ok.data)

        # Mismatch: subject does not belong to selected classes
        res_subj_mismatch = self.client.post('/api/admin-panel/courses/', {
            'title': 'Invalid Subject Course',
            'exam': str(exam2.id),
            'classes': [str(cls_a.id)],
            'subjects': [subj_b.id],
            'price': 100
        })
        self.assertEqual(res_subj_mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('subjects', res_subj_mismatch.data)

    def test_options_view_hierarchy_tree(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get('/api/admin-panel/options/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('exams', res.data)
        self.assertIn('classes', res.data)
        self.assertIn('subjects', res.data)
        self.assertIn('categories', res.data)
        self.assertIn('chapters', res.data)
        self.assertIn('topics', res.data)
        self.assertIn('tree', res.data)
        self.assertIsInstance(res.data['tree'], list)

    def test_admin_test_serializer_test_type_mapping(self):
        """AdminTestSerializer maps legacy FULL to MOCK and SUBJECT to SECTIONAL."""
        from apps.adminpanel.serializers import AdminTestSerializer

        # Test FULL -> MOCK
        data_full = {
            'title': 'Test Full Mock',
            'test_type': 'FULL',
            'duration_minutes': 180,
            'total_marks': 300,
            'exam': self.exam.id,
            'classes': [self.academic_class.id],
            'subjects': [self.subject.id],
        }
        ser_full = AdminTestSerializer(data=data_full)
        self.assertTrue(ser_full.is_valid(), ser_full.errors)
        self.assertEqual(ser_full.validated_data['test_type'], 'MOCK')

        # Test SUBJECT -> SECTIONAL
        data_subj = {
            'title': 'Test Sectional',
            'test_type': 'SUBJECT',
            'duration_minutes': 60,
            'total_marks': 100,
            'exam': self.exam.id,
            'classes': [self.academic_class.id],
            'subjects': [self.subject.id],
        }
        ser_subj = AdminTestSerializer(data=data_subj)
        self.assertTrue(ser_subj.is_valid(), ser_subj.errors)
        self.assertEqual(ser_subj.validated_data['test_type'], 'SECTIONAL')

        # Test invalid type returns validation error with allowed choices
        data_invalid = {
            'title': 'Invalid Type Test',
            'test_type': 'RANDOM_TYPE',
            'duration_minutes': 60,
            'total_marks': 100,
            'exam': self.exam.id,
        }
        ser_invalid = AdminTestSerializer(data=data_invalid)
        self.assertFalse(ser_invalid.is_valid())
        self.assertIn('test_type', ser_invalid.errors)

    def test_question_subject_forced_from_chapter_and_mismatch_rejected(self):
        """When a chapter is set, question subject must match chapter.subject."""
        from apps.questions.models import Question
        from apps.adminpanel.serializers import AdminQuestionSerializer

        # 1. Model save automatically derives subject from chapter if missing
        q = Question.objects.create(
            chapter=self.chapter,
            question_text="What is displacement?",
            difficulty=Question.Difficulty.EASY
        )
        self.assertEqual(q.subject, self.chapter.subject)

        # 2. Serializer validation rejects mismatch
        other_subj = Subject.objects.create(name='Other Subject', slug='other-sub', academic_class=self.academic_class)
        data = {
            'chapter': self.chapter.id,
            'subject': other_subj.id,
            'question_text': 'Mismatched question',
            'difficulty': 'EASY',
            'question_type': 'SINGLE',
            'options': [
                {'option_text': 'A', 'is_correct': True},
                {'option_text': 'B', 'is_correct': False},
            ]
        }
        ser = AdminQuestionSerializer(data=data)
        self.assertFalse(ser.is_valid())
        self.assertIn('chapter', ser.errors)

    def test_course_sync_features_and_addons_differential(self):
        """sync_features and sync_addons preserve existing row IDs and do not delete-all-recreate."""
        self.client.force_authenticate(user=self.admin)
        course = Course.objects.create(title='Sync Test Course', slug='sync-test-course', exam=self.exam, price=100)
        f1 = CourseFeature.objects.create(course=course, text='Original Feature 1', order=1)
        f2 = CourseFeature.objects.create(course=course, text='Original Feature 2', order=2)

        # Sync features: update f1 text, omit f2 (deleted), add new f3
        res = self.client.post(f'/api/admin-panel/courses/{course.id}/sync-features/', {
            'features': [
                {'id': f1.id, 'text': 'Updated Feature 1', 'order': 1},
                {'text': 'New Feature 3', 'order': 2}
            ]
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # f1 still exists with same PK
        f1.refresh_from_db()
        self.assertEqual(f1.text, 'Updated Feature 1')
        self.assertFalse(CourseFeature.objects.filter(id=f2.id).exists())
        self.assertTrue(CourseFeature.objects.filter(course=course, text='New Feature 3').exists())

        # Sync addons: differential update
        a1 = CourseAddon.objects.create(course=course, title='Addon 1', price=50, order=1)
        a2 = CourseAddon.objects.create(course=course, title='Addon 2', price=75, order=2)

        res_a = self.client.post(f'/api/admin-panel/courses/{course.id}/sync-addons/', {
            'addons': [
                {'id': a1.id, 'title': 'Updated Addon 1', 'price': 60, 'order': 1},
                {'title': 'New Addon 3', 'price': 90, 'order': 2}
            ]
        }, format='json')
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        a1.refresh_from_db()
        self.assertEqual(a1.title, 'Updated Addon 1')
        self.assertEqual(a1.price, 60)
        self.assertFalse(CourseAddon.objects.filter(id=a2.id).exists())
        self.assertTrue(CourseAddon.objects.filter(course=course, title='New Addon 3').exists())

    def test_unenroll_student_sets_status_inactive(self):
        """Unenrolling a student sets Enrollment.status to INACTIVE instead of deleting."""
        self.client.force_authenticate(user=self.admin)
        course = Course.objects.create(title='Unenroll Test Course', slug='unenroll-test-course', exam=self.exam, price=100)
        enrollment = Enrollment.objects.create(user=self.student, course=course, status='ACTIVE')

        res = self.client.post(f'/api/admin-panel/courses/{course.id}/unenroll-student/', {
            'user_id': self.student.id
        })
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, 'INACTIVE')

    def test_admin_viewsets_course_filtering_and_lens_validation(self):
        """Viewsets filter by ?course=<id> and enforce course lens constraints."""
        self.client.force_authenticate(user=self.admin)

        lecture_a = Lecture.objects.create(chapter=self.chapter, title='Physics Intro', lecture_number=1)
        dpp_a = DPP.objects.create(chapter=self.chapter, title='Physics DPP 1', dpp_number=1)

        class_b = AcademicClass.objects.create(name='Class 12 Scope', slug='class-12-scope', code='12S')
        subject_b = Subject.objects.create(name='Chemistry Scope', slug='chem-scope', academic_class=class_b)
        chapter_b = Chapter.objects.create(subject=subject_b, name='Organic Chem Scope', slug='organic-chem-scope', order=1)
        lecture_b = Lecture.objects.create(chapter=chapter_b, title='Organic Intro', lecture_number=1)
        dpp_b = DPP.objects.create(chapter=chapter_b, title='Organic DPP 1', dpp_number=1)

        course_a = Course.objects.create(title='Course A Scoped', slug='course-a-scoped', exam=self.exam, price=100)
        course_a.classes.add(self.academic_class)
        course_a.subjects.add(self.subject)

        course_b = Course.objects.create(title='Course B Scoped', slug='course-b-scoped', exam=self.exam, price=200)
        course_b.classes.add(class_b)
        course_b.subjects.add(subject_b)

        # 1. Chapters scoped by course A
        res_ch = self.client.get(f'/api/admin-panel/chapters/?course={course_a.id}')
        self.assertEqual(res_ch.status_code, status.HTTP_200_OK)
        ch_names = [c['name'] for c in res_ch.data.get('results', res_ch.data)]
        self.assertIn(self.chapter.name, ch_names)
        self.assertNotIn(chapter_b.name, ch_names)

        # 2. Lectures scoped by course A
        res_lec = self.client.get(f'/api/admin-panel/lectures/?course={course_a.id}')
        self.assertEqual(res_lec.status_code, status.HTTP_200_OK)
        lec_titles = [l['title'] for l in res_lec.data.get('results', res_lec.data)]
        self.assertIn(lecture_a.title, lec_titles)
        self.assertNotIn(lecture_b.title, lec_titles)

        # 3. DPPs scoped by course B
        res_dpp = self.client.get(f'/api/admin-panel/dpps/?course={course_b.id}')
        self.assertEqual(res_dpp.status_code, status.HTTP_200_OK)
        dpp_titles = [d['title'] for d in res_dpp.data.get('results', res_dpp.data)]
        self.assertIn(dpp_b.title, dpp_titles)
        self.assertNotIn(dpp_a.title, dpp_titles)

        # 4. Lens creation validation: creating chapter in course A lens with subject B fails
        res_post = self.client.post(f'/api/admin-panel/chapters/?course={course_a.id}', {
            'subject': subject_b.id,
            'name': 'Invalid Scope Chapter',
            'order': 10
        })
        self.assertEqual(res_post.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('subject', str(res_post.data))

    def test_schedule_event_course_required_and_filtering(self):
        """ScheduleEvent requires a course and can be filtered by ?course=<id>."""
        self.client.force_authenticate(user=self.admin)
        course_1 = Course.objects.create(title='Schedule Course 1', slug='sched-course-1', exam=self.exam, price=100)
        course_2 = Course.objects.create(title='Schedule Course 2', slug='sched-course-2', exam=self.exam, price=100)

        now = timezone.now()
        event_1 = ScheduleEvent.objects.create(
            course=course_1,
            title='Course 1 Live Class',
            start_time=now + timedelta(days=1),
            event_type='RECORDED_CLASS'
        )
        event_2 = ScheduleEvent.objects.create(
            course=course_2,
            title='Course 2 Mock Test',
            start_time=now + timedelta(days=2),
            event_type='EXAM'
        )

        # Filter by course 1
        res1 = self.client.get(f'/api/admin-panel/schedule/?course={course_1.id}')
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        titles1 = [e['title'] for e in res1.data.get('results', res1.data)]
        self.assertIn('Course 1 Live Class', titles1)
        self.assertNotIn('Course 2 Mock Test', titles1)

        # Filter by course 2
        res2 = self.client.get(f'/api/admin-panel/schedule/?course={course_2.id}')
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        titles2 = [e['title'] for e in res2.data.get('results', res2.data)]
        self.assertIn('Course 2 Mock Test', titles2)
        self.assertNotIn('Course 1 Live Class', titles2)

        # Creation without course must fail with 400
        res_no_course = self.client.post('/api/admin-panel/schedule/', {
            'title': 'Orphan Event',
            'start_time': now.isoformat(),
            'event_type': 'OTHER'
        })
        self.assertEqual(res_no_course.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('course', str(res_no_course.data))

    def test_course_creation_with_uuid_classes_and_subjects(self):
        """Course creation accepts UUID classes and subjects, verifies M2M links, and returns readable 400 on invalid UUID."""
        self.client.force_authenticate(user=self.admin)

        # 1. Valid UUIDs
        payload = {
            'title': 'UUID Test Course',
            'slug': 'uuid-test-course',
            'price': 4999,
            'original_price': 8999,
            'is_free': False,
            'exam': str(self.exam.id),
            'classes': [str(self.academic_class.id)],
            'subjects': [str(self.subject.id)],
            'features': ['Topicwise Practice'],
        }
        res_valid = self.client.post('/api/admin-panel/courses/', payload, format='json')
        self.assertEqual(res_valid.status_code, status.HTTP_201_CREATED, res_valid.data)

        course = Course.objects.get(id=res_valid.data['id'])
        self.assertTrue(course.classes.filter(id=self.academic_class.id).exists())
        self.assertTrue(course.subjects.filter(id=self.subject.id).exists())

        # 2. Invalid UUID
        invalid_payload = {
            'title': 'Invalid UUID Course',
            'slug': 'invalid-uuid-course',
            'price': 0,
            'classes': ['00000000-0000-0000-0000-000000000000'],
            'subjects': ['non-existent-uuid'],
        }
        res_invalid = self.client.post('/api/admin-panel/courses/', invalid_payload, format='json')
        self.assertEqual(res_invalid.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue('classes' in res_invalid.data or 'subjects' in res_invalid.data)
        error_str = str(res_invalid.data)
        self.assertTrue('does not exist' in error_str or 'Invalid' in error_str)

    def test_course_image_upload_standalone(self):
        """Course image upload standalone endpoint requires admin, validates input, and returns image_url."""
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile

        url = '/api/admin-panel/courses/upload-image/'

        # 1. Unauthenticated / student blocked
        res_anon = self.client.post(url, {})
        self.assertIn(res_anon.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

        self.client.force_authenticate(user=self.student)
        res_student = self.client.post(url, {})
        self.assertEqual(res_student.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Admin missing file
        self.client.force_authenticate(user=self.admin)
        res_no_file = self.client.post(url, {})
        self.assertEqual(res_no_file.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('No image file provided', str(res_no_file.data))

        # 3. Admin valid file (mocked storage)
        dummy_file = SimpleUploadedFile('test.jpg', b'dummyimagecontent', content_type='image/jpeg')
        with patch('apps.adminpanel.views.process_and_upload_course_image') as mock_upload:
            mock_upload.return_value = ('https://pub-r2.example.com/images/courses/test.webp', 'images/courses/test.webp')
            res_upload = self.client.post(url, {'image': dummy_file}, format='multipart')
            self.assertEqual(res_upload.status_code, status.HTTP_200_OK)
            self.assertEqual(res_upload.data['image_url'], 'https://pub-r2.example.com/images/courses/test.webp')
            self.assertTrue(mock_upload.called)

    def test_admin_create_academic_class_auto_generates_code(self):
        """Creating an academic class with only name succeeds and automatically generates unique code."""
        self.client.force_authenticate(user=self.admin)
        url = '/api/admin-panel/classes/'

        # 1. Create with only name
        res1 = self.client.post(url, {
            'name': 'Class 9',
        })
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
        self.assertEqual(res1.data['name'], 'Class 9')
        self.assertEqual(res1.data['code'], 'class9')
        self.assertEqual(res1.data['slug'], 'class-9')

        # 2. Create another with same base code name should fail on code duplicate
        res2 = self.client.post(url, {
            'name': 'Class 10',
            'code': 'class9',
        })
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already exists', str(res2.data))

        # 3. Create another with identical name should be blocked by case-insensitive name validation
        res3 = self.client.post(url, {
            'name': '   class 9   ',
        })
        self.assertEqual(res3.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Another class whose base code clashes gets unique suffix automatically
        res4 = self.client.post(url, {
            'name': 'Class 8',
            'code': 'class7',
        })
        self.assertEqual(res4.status_code, status.HTTP_201_CREATED, res4.data)

        # Now create Class 7 without code whose slugified base matches 'class7'
        res5 = self.client.post(url, {
            'name': 'Class 7',
        })
        self.assertEqual(res5.status_code, status.HTTP_201_CREATED, res5.data)
        self.assertEqual(res5.data['code'], 'class7-2')

    def test_admin_question_creation_with_image_and_maths(self):
        """Admin can create a question with LaTeX math notation and associated image URLs."""
        self.client.force_authenticate(user=self.admin)
        url = '/api/admin-panel/questions/'
        payload = {
            'chapter': str(self.chapter.id),
            'subject': self.subject.id,
            'question_text': r'Evaluate $\int_0^{\pi/2} \sin(x) dx$',
            'question_image_url': 'https://pub-cdn.adepteduverse.com/assets/images/integral_graph.webp',
            'solution_text': r'$$\left[-\cos(x)\right]_0^{\pi/2} = -0 - (-1) = 1$$',
            'solution_image_url': 'https://pub-cdn.adepteduverse.com/assets/images/integral_sol.webp',
            'difficulty': 'MEDIUM',
            'question_type': 'SINGLE',
            'options': [
                {
                    'option_text': r'$1$',
                    'image_url': 'https://pub-cdn.adepteduverse.com/assets/images/opt_one.webp',
                    'is_correct': True,
                },
                {
                    'option_text': r'$0$',
                    'image_url': '',
                    'is_correct': False,
                },
            ]
        }
        res = self.client.post(url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        q_id = res.data['id']
        q = Question.objects.get(id=q_id)
        self.assertEqual(q.question_text, r'Evaluate $\int_0^{\pi/2} \sin(x) dx$')
        self.assertEqual(q.question_image_url, 'https://pub-cdn.adepteduverse.com/assets/images/integral_graph.webp')
        self.assertEqual(q.solution_text, r'$$\left[-\cos(x)\right]_0^{\pi/2} = -0 - (-1) = 1$$')
        self.assertEqual(q.solution_image_url, 'https://pub-cdn.adepteduverse.com/assets/images/integral_sol.webp')
        opts = list(q.options.all().order_by('created_at'))
        self.assertEqual(len(opts), 2)
        self.assertTrue(opts[0].is_correct)
        self.assertEqual(opts[0].option_text, r'$1$')
        self.assertEqual(opts[0].image_url, 'https://pub-cdn.adepteduverse.com/assets/images/opt_one.webp')

    def test_admin_question_upload_image_magic_bytes(self):
        """Image upload verifies magic bytes (rejects fake files) and uploads valid images."""
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_authenticate(user=self.admin)
        url = '/api/admin-panel/questions/upload-image/'

        # 1. Reject file with invalid magic bytes (e.g. plain text masquerading as PNG)
        fake_file = SimpleUploadedFile('fake.png', b'This is not an image at all', content_type='image/png')
        res_fake = self.client.post(url, {'file': fake_file}, format='multipart')
        self.assertEqual(res_fake.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('magic bytes', res_fake.data['error'])

        # 2. Accept valid PNG with genuine magic bytes
        from unittest.mock import patch
        img = Image.new('RGB', (100, 100), color='blue')
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        valid_file = SimpleUploadedFile('valid_diagram.png', buf.getvalue(), content_type='image/png')
        with patch('apps.adminpanel.views.process_and_upload_course_image') as mock_upload:
            mock_upload.return_value = ('https://pub-r2.example.com/images/questions/valid.webp', 'images/questions/valid.webp')
            res_valid = self.client.post(url, {'file': valid_file}, format='multipart')
            self.assertEqual(res_valid.status_code, status.HTTP_200_OK, res_valid.data)
            self.assertEqual(res_valid.data['image_url'], 'https://pub-r2.example.com/images/questions/valid.webp')
            self.assertIn('asset_id', res_valid.data)

    def test_hero_slide_upload_image_standalone(self):
        """
        Verify POST /api/admin-panel/hero-slides/upload-image/ validates magic bytes and size,
        and returns image_url for staging new hero slides.
        """
        self.client.force_authenticate(user=self.admin)
        url = '/api/admin-panel/hero-slides/upload-image/'

        # 1. Reject invalid magic bytes
        fake_file = SimpleUploadedFile('fake.png', b'not a real image header', content_type='image/png')
        res_fake = self.client.post(url, {'image': fake_file}, format='multipart')
        self.assertEqual(res_fake.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('magic bytes', res_fake.data['error'])

        # 2. Reject missing image
        res_empty = self.client.post(url, {}, format='multipart')
        self.assertEqual(res_empty.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Accept valid PNG with genuine magic bytes
        from unittest.mock import patch
        from PIL import Image
        import io
        img = Image.new('RGB', (200, 100), color='purple')
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        valid_file = SimpleUploadedFile('slide_banner.png', buf.getvalue(), content_type='image/png')

        with patch('apps.banners.services.process_and_upload_banner_image') as mock_banner_upload:
            mock_banner_upload.return_value = ('https://pub-r2.example.com/images/banners/slide1.webp', 'images/banners/slide1.webp')
            res = self.client.post(url, {'image': valid_file}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data['image_url'], 'https://pub-r2.example.com/images/banners/slide1.webp')
            self.assertTrue(res.data['success'])

    def test_hero_slide_upload_image_detail(self):
        """
        Verify POST /api/admin-panel/hero-slides/{id}/upload-image/ updates slide.image_url directly.
        """
        from apps.content.models import HeroSlide
        self.client.force_authenticate(user=self.admin)
        slide = HeroSlide.objects.create(
            title='JEE 2026 Crash Course',
            subtitle='Ace JEE with ANKIT sir',
            image_url='/images/hero/slide-1.jpg',
            order=1
        )
        url = f'/api/admin-panel/hero-slides/{slide.id}/upload-image/'

        # 1. Reject invalid magic bytes
        fake_file = SimpleUploadedFile('fake.jpg', b'corrupted data', content_type='image/jpeg')
        res_fake = self.client.post(url, {'image': fake_file}, format='multipart')
        self.assertEqual(res_fake.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Accept valid JPEG and verify slide image_url update
        from unittest.mock import patch
        from PIL import Image
        import io
        img = Image.new('RGB', (300, 150), color='green')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        valid_file = SimpleUploadedFile('banner.jpg', buf.getvalue(), content_type='image/jpeg')

        with patch('apps.banners.services.process_and_upload_banner_image') as mock_banner_upload:
            mock_banner_upload.return_value = ('https://pub-r2.example.com/images/banners/hero_updated.webp', 'images/banners/hero_updated.webp')
            res = self.client.post(url, {'image': valid_file}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data['image_url'], 'https://pub-r2.example.com/images/banners/hero_updated.webp')
            self.assertTrue(res.data['success'])

            slide.refresh_from_db()
            self.assertEqual(slide.image_url, 'https://pub-r2.example.com/images/banners/hero_updated.webp')

    def test_admin_student_results_crud_and_security(self):
        """
        Verify:
        1. Non-admin student cannot access /api/admin-panel/results/ (403 Forbidden).
        2. Admin can create, list, patch (toggle is_published, ordering), and delete a StudentResult.
        3. Public /api/content/results/ only serves entries where is_published=True AND consent_flag=True.
        """
        from apps.content.models import StudentResult
        url = '/api/admin-panel/results/'

        # 1. Non-admin forbidden
        self.client.force_authenticate(user=self.student)
        res_forbidden = self.client.get(url)
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Admin CRUD
        self.client.force_authenticate(user=self.admin)

        # Create
        create_payload = {
            'name': 'Rahul Verma',
            'exam': 'JEE Advanced',
            'rank': 'AIR 45',
            'year': 2025,
            'photo': 'https://pub-r2.example.com/images/toppers/rahul.webp',
            'consent_flag': True,
            'is_published': False,
            'display_order': 1,
            'notes': 'Consent letter verified on file'
        }
        res_create = self.client.post(url, create_payload, format='json')
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.data)
        item_id = res_create.data['id']
        self.assertEqual(res_create.data['name'], 'Rahul Verma')
        self.assertFalse(res_create.data['is_published'])

        # List
        res_list = self.client.get(url)
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertTrue(any(r['id'] == item_id for r in res_list.data))

        # Check public endpoint: since is_published=False, must NOT be returned publicly
        self.client.force_authenticate(user=None)
        pub_res = self.client.get('/api/content/results/')
        self.assertEqual(pub_res.status_code, status.HTTP_200_OK)
        pub_items = pub_res.data.get('results', pub_res.data) if isinstance(pub_res.data, dict) else pub_res.data
        self.assertFalse(any(str(r['id']) == str(item_id) for r in pub_items))

        # Patch: toggle is_published to True
        self.client.force_authenticate(user=self.admin)
        res_patch = self.client.patch(f'{url}{item_id}/', {'is_published': True, 'display_order': 5}, format='json')
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertTrue(res_patch.data['is_published'])
        self.assertEqual(res_patch.data['display_order'], 5)

        # Now public endpoint should return it
        self.client.force_authenticate(user=None)
        pub_res_after = self.client.get('/api/content/results/')
        self.assertEqual(pub_res_after.status_code, status.HTTP_200_OK)
        pub_items_after = pub_res_after.data.get('results', pub_res_after.data) if isinstance(pub_res_after.data, dict) else pub_res_after.data
        self.assertTrue(any(str(r['id']) == str(item_id) for r in pub_items_after))

        # Delete
        self.client.force_authenticate(user=self.admin)
        res_del = self.client.delete(f'{url}{item_id}/')
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(StudentResult.objects.filter(id=item_id).exists())

    def test_admin_student_results_photo_upload(self):
        """
        Verify photo upload on /api/admin-panel/results/upload-photo/ (staging and detail).
        Validates magic bytes and size limit.
        """
        from apps.content.models import StudentResult
        self.client.force_authenticate(user=self.admin)

        # Staging upload
        url_staging = '/api/admin-panel/results/upload-photo/'

        # Reject corrupted magic bytes
        fake_file = SimpleUploadedFile('fake.png', b'not an image', content_type='image/png')
        res_fake = self.client.post(url_staging, {'photo': fake_file}, format='multipart')
        self.assertEqual(res_fake.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid image upload
        from unittest.mock import patch
        from PIL import Image
        import io
        img = Image.new('RGB', (150, 150), color='blue')
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        valid_file = SimpleUploadedFile('topper.png', buf.getvalue(), content_type='image/png')

        with patch('apps.academics.services.process_and_upload_course_image') as mock_upload:
            mock_upload.return_value = ('https://pub-r2.example.com/images/toppers/t1.webp', 'images/toppers/t1.webp')
            res = self.client.post(url_staging, {'image': valid_file}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data['image_url'], 'https://pub-r2.example.com/images/toppers/t1.webp')

        # Detail upload
        topper = StudentResult.objects.create(
            name='Sneha Patel',
            exam='JEE Main',
            rank='99.9%ile',
            year=2025,
            consent_flag=True
        )
        url_detail = f'/api/admin-panel/results/{topper.id}/upload-photo/'
        buf.seek(0)
        valid_file2 = SimpleUploadedFile('topper2.png', buf.getvalue(), content_type='image/png')

        with patch('apps.academics.services.process_and_upload_course_image') as mock_upload:
            mock_upload.return_value = ('https://pub-r2.example.com/images/toppers/t2.webp', 'images/toppers/t2.webp')
            res_det = self.client.post(url_detail, {'photo': valid_file2}, format='multipart')
            self.assertEqual(res_det.status_code, status.HTTP_200_OK)
            self.assertEqual(res_det.data['image_url'], 'https://pub-r2.example.com/images/toppers/t2.webp')
            topper.refresh_from_db()
            self.assertEqual(topper.photo, 'https://pub-r2.example.com/images/toppers/t2.webp')








class AdminCourseCreationAndImageUploadTests(APITestCase):
    def setUp(self):
        from rest_framework.test import APIClient
        self.admin = User.objects.create_user(
            username='course_admin',
            email='course_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True
        )
        self.student = User.objects.create_user(
            username='course_student',
            email='course_student@example.com',
            password='StudentPassword123!',
            role=User.Role.STUDENT
        )
        self.exam = Exam.objects.create(name='Upload Test Exam', slug='upload-test-exam')
        self.academic_class, _ = get_or_create_academic_class('Class 11', code='11', slug='class-11')
        self.subject = Subject.objects.create(academic_class=self.academic_class, name='Physics', slug='physics')

    def _create_sample_image(self, format='PNG'):
        file_obj = io.BytesIO()
        img = Image.new('RGB', (100, 100), color=(73, 109, 137))
        img.save(file_obj, format=format)
        file_obj.seek(0)
        return file_obj

    def test_course_creation_with_uuid_classes_and_subjects(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Successful course creation with valid UUIDs
        payload = {
            'title': 'JEE 2026 Ultimate Booster',
            'classes': [str(self.academic_class.id)],
            'subjects': [str(self.subject.id)],
            'price': 4999,
            'original_price': 9999,
            'exam_type': 'BOTH',
            'thumbnail_url': '/images/hero/slide-1.jpg'
        }
        res = self.client.post('/api/admin-panel/courses/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        created_course = Course.objects.get(id=res.data['id'])
        self.assertEqual(list(created_course.classes.all()), [self.academic_class])
        self.assertEqual(list(created_course.subjects.all()), [self.subject])

        # 2. Invalid UUID returns 400 with a readable field message
        bad_payload = {
            'title': 'Course with Invalid UUIDs',
            'classes': ['not-a-valid-uuid'],
            'subjects': [str(self.subject.id)],
        }
        res_bad = self.client.post('/api/admin-panel/courses/', bad_payload, format='json')
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('classes', res_bad.data)
        classes_err = str(res_bad.data['classes'])
        self.assertTrue('Classes: please select valid classes' in classes_err or 'not a valid UUID' in classes_err or 'object does not exist' in classes_err)

    def test_course_image_upload_standalone_endpoint(self):
        url = '/api/admin-panel/courses/upload-image/'

        # 1. Anonymous -> 401
        res_anon = self.client.post(url, {})
        self.assertEqual(res_anon.status_code, status.HTTP_401_UNAUTHORIZED)

        # 2. Student -> 403
        self.client.force_authenticate(user=self.student)
        res_stud = self.client.post(url, {})
        self.assertEqual(res_stud.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Admin with no file -> 400
        self.client.force_authenticate(user=self.admin)
        res_nofile = self.client.post(url, {})
        self.assertEqual(res_nofile.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('No image file provided', res_nofile.data.get('error', ''))

        # 4. Valid PNG image upload -> 200 with image_url (mock R2)
        sample_img = self._create_sample_image('PNG')
        uploaded = SimpleUploadedFile('test.png', sample_img.read(), content_type='image/png')
        with patch('apps.adminpanel.views.process_and_upload_course_image') as mock_upload:
            mock_upload.return_value = ('https://pub-r2.test/images/courses/test.webp', 'images/courses/test.webp')
            res_success = self.client.post(url, {'image': uploaded}, format='multipart')
            self.assertEqual(res_success.status_code, status.HTTP_200_OK)
            self.assertTrue(res_success.data.get('success'))
            self.assertEqual(res_success.data.get('image_url'), 'https://pub-r2.test/images/courses/test.webp')

        # 5. Non-image file (e.g. text/pdf) -> 400
        bad_file = SimpleUploadedFile('sample.pdf', b'%PDF-1.4 sample content', content_type='application/pdf')
        res_bad = self.client.post(url, {'image': bad_file}, format='multipart')
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # 6. File > 5 MB -> 400
        large_content = b'A' * (5 * 1024 * 1024 + 1024)
        large_uploaded = SimpleUploadedFile('large.jpg', large_content, content_type='image/jpeg')
        res_large = self.client.post(url, {'image': large_uploaded}, format='multipart')
        self.assertEqual(res_large.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('5 MB', res_large.data.get('error', ''))

        # 7. R2 not configured -> 503
        sample_img = self._create_sample_image('PNG')
        uploaded_r2_err = SimpleUploadedFile('test2.png', sample_img.read(), content_type='image/png')
        with patch('apps.adminpanel.views.process_and_upload_course_image', side_effect=R2StorageNotConfiguredError("Missing R2")):
            res_r2_err = self.client.post(url, {'image': uploaded_r2_err}, format='multipart')
            self.assertEqual(res_r2_err.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
            self.assertIn('File storage (R2) is not configured', res_r2_err.data.get('error', ''))

    def test_course_thumbnail_url_validation_and_sync(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Insecure URLs rejected
        insecure_urls = [
            'javascript:alert(1)',
            'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAUA',
            'http://insecure.example.com/banner.jpg',
            'ftp://files.example.com/image.png'
        ]
        for bad_url in insecure_urls:
            payload = {'title': f'Bad URL Course {bad_url[:10]}', 'thumbnail_url': bad_url, 'classes': [str(self.academic_class.id)]}
            res = self.client.post('/api/admin-panel/courses/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('thumbnail_url', res.data)

        # 2. Accepted URLs
        r2_base = getattr(settings, 'R2_PUBLIC_URL', 'https://pub-r2.test').rstrip('/')
        good_urls = [
            '/images/hero/slide-1.jpg',
            'https://images.unsplash.com/photo-sample.jpg',
            f"{r2_base}/images/courses/sample.webp"
        ]
        for idx, good_url in enumerate(good_urls):
            payload = {'title': f'Good URL Course {idx}', 'thumbnail_url': good_url, 'classes': [str(self.academic_class.id)]}
            res = self.client.post('/api/admin-panel/courses/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            # Image should stay in sync with thumbnail_url
            c = Course.objects.get(id=res.data['id'])
            self.assertEqual(c.thumbnail_url, good_url)
            self.assertEqual(c.image, good_url)

    def test_course_detail_upload_image_action_still_works(self):
        self.client.force_authenticate(user=self.admin)
        course = Course.objects.create(title='Existing Course for Upload', price=1000)

        sample_img = self._create_sample_image('PNG')
        uploaded = SimpleUploadedFile('cover.png', sample_img.read(), content_type='image/png')

        with patch('apps.adminpanel.views.process_and_upload_course_image') as mock_upload:
            mock_upload.return_value = ('https://pub-r2.test/images/courses/detail.webp', 'images/courses/detail.webp')
            res = self.client.post(f'/api/admin-panel/courses/{course.id}/upload-image/', {'image': uploaded}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data.get('image_url'), 'https://pub-r2.test/images/courses/detail.webp')

            course.refresh_from_db()
            self.assertEqual(course.image, 'https://pub-r2.test/images/courses/detail.webp')
            self.assertEqual(course.thumbnail_url, 'https://pub-r2.test/images/courses/detail.webp')


class CourseUploadCSRFTests(APITestCase):
    def setUp(self):
        from rest_framework.test import APIClient
        self.admin = User.objects.create_user(
            username='csrf_admin',
            email='csrf_admin@example.com',
            password='password123',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.csrf_client = APIClient(enforce_csrf_checks=True)
        self.csrf_client.force_login(self.admin)

    def _create_sample_png(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        import io
        buf = io.BytesIO()
        img = Image.new('RGB', (10, 10), color='blue')
        img.save(buf, format='PNG')
        buf.seek(0)
        return SimpleUploadedFile('cover.png', buf.read(), content_type='image/png')

    def test_session_upload_requires_csrf_token_and_succeeds_with_token(self):
        from unittest.mock import patch
        url = '/api/admin-panel/courses/upload-image/'

        # 1. Missing X-CSRFToken must be rejected with 403 CSRF Failed
        res_missing = self.csrf_client.post(
            url,
            {'image': self._create_sample_png()},
            format='multipart',
        )
        self.assertEqual(res_missing.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('csrf', str(res_missing.data).lower())

        # 2. Fetch CSRF token from /api/auth/csrf/ and send X-CSRFToken header
        csrf_res = self.csrf_client.get('/api/auth/csrf/')
        self.assertEqual(csrf_res.status_code, status.HTTP_200_OK)
        csrf_token = csrf_res.data['csrfToken']
        self.assertTrue(csrf_token)

        with patch('apps.adminpanel.views.process_and_upload_course_image') as mock_upload:
            mock_upload.return_value = (
                'https://pub-r2.test/images/courses/csrf-ok.webp',
                'images/courses/csrf-ok.webp',
            )
            res_ok = self.csrf_client.post(
                url,
                {'image': self._create_sample_png()},
                format='multipart',
                HTTP_X_CSRFTOKEN=csrf_token,
            )
            self.assertEqual(res_ok.status_code, status.HTTP_200_OK, f'Unexpected {res_ok.status_code}: {res_ok.data}')
            self.assertEqual(res_ok.data.get('image_url'), 'https://pub-r2.test/images/courses/csrf-ok.webp')
            self.assertTrue(mock_upload.called)

    def test_admin_course_serializer_validates_price_discount_dates_and_active_enrolled_count(self):
        from datetime import date, timedelta
        from decimal import Decimal
        from apps.academics.models import AcademicClass, Course, Enrollment
        from apps.adminpanel.serializers import AdminCourseSerializer

        cls11, _ = AcademicClass.objects.get_or_create(name='Class 11', defaults={'slug': 'class-11', 'code': '11'})
        bad_price = AdminCourseSerializer(data={'title': 'Neg Price', 'price': '-10.00', 'classes': [cls11.id]})
        self.assertFalse(bad_price.is_valid())
        self.assertIn('price', bad_price.errors)

        bad_orig = AdminCourseSerializer(data={
            'title': 'Bad Discount',
            'price': '500.00',
            'original_price': '400.00',
            'classes': [cls11.id],
        })
        self.assertFalse(bad_orig.is_valid())
        self.assertIn('original_price', bad_orig.errors)

        bad_dates = AdminCourseSerializer(data={
            'title': 'Bad Dates',
            'price': '500.00',
            'start_date': date.today().isoformat(),
            'end_date': (date.today() - timedelta(days=1)).isoformat(),
            'classes': [cls11.id],
        })
        self.assertFalse(bad_dates.is_valid())
        self.assertIn('end_date', bad_dates.errors)

        course = Course.objects.create(title='Count Check Course', slug='count-check-course', price=Decimal('100.00'))
        course.classes.add(cls11)
        u1 = User.objects.create_user(email='active_e@example.com', username='active_e', password='Pass123!')
        u2 = User.objects.create_user(email='inactive_e@example.com', username='inactive_e', password='Pass123!')
        Enrollment.objects.create(user=u1, course=course, status='ACTIVE')
        Enrollment.objects.create(user=u2, course=course, status='INACTIVE')
        ser = AdminCourseSerializer(course)
        self.assertEqual(ser.data['enrolled_count'], 1)

    def test_admin_test_m2m_audience_and_question_option_image_validation(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.academics.models import AcademicClass, Course, Exam
        from apps.adminpanel.serializers import AdminTestSerializer, AdminQuestionSerializer
        from apps.questions.models import Question

        cls11, _ = AcademicClass.objects.get_or_create(name='Class 11', defaults={'slug': 'class-11', 'code': '11'})
        exam = Exam.objects.create(name='JEE Main Reg', slug='jee-main-reg')
        course = Course.objects.create(title='Test Audience Course', slug='test-audience-course', price=0)
        course.classes.add(cls11)

        # Creating Test with SELECTED_COURSES + audience_courses should succeed (not crash on M2M)
        t_ser = AdminTestSerializer(data={
            'title': 'Course Scoped Mock',
            'exam': exam.id,
            'test_type': 'MOCK',
            'duration_minutes': 60,
            'total_marks': 100,
            'audience': 'SELECTED_COURSES',
            'audience_courses': [course.id],
            'audience_students': [],
        })
        self.assertTrue(t_ser.is_valid(), t_ser.errors)
        test_obj = t_ser.save()
        self.assertEqual(list(test_obj.audience_courses.values_list('id', flat=True)), [course.id])

        # Updating Test with audience_courses should also succeed
        u_ser = AdminTestSerializer(test_obj, data={'audience_courses': [course.id]}, partial=True)
        self.assertTrue(u_ser.is_valid(), u_ser.errors)
        u_ser.save()

        # Invalid end_time <= start_time rejected
        now = timezone.now()
        bad_time = AdminTestSerializer(data={
            'title': 'Bad Window',
            'exam': exam.id,
            'duration_minutes': 60,
            'total_marks': 100,
            'start_time': now.isoformat(),
            'end_time': (now - timedelta(hours=1)).isoformat(),
        })
        self.assertFalse(bad_time.is_valid())
        self.assertIn('end_time', bad_time.errors)

        # Image-only MCQ option accepted
        q_ser = AdminQuestionSerializer(data={
            'question_text': 'Pick the correct graph',
            'question_type': Question.QuestionType.SINGLE_CHOICE,
            'options': [
                {'option_text': '', 'image_url': 'https://cdn.example.com/a.webp', 'is_correct': True},
                {'option_text': '', 'image_url': 'https://cdn.example.com/b.webp', 'is_correct': False},
            ],
        })
        self.assertTrue(q_ser.is_valid(), q_ser.errors)


class AcademicClassManagementTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email='classadmin@adepteduverse.com',
            username='classadmin',
            password='Password123!',
            role=User.Role.ADMIN,
        )
        self.client.force_authenticate(user=self.admin)

    def test_create_custom_class_normalization_and_validation(self):
        # Create custom class with only { name }
        r_ok = self.client.post('/api/admin-panel/classes/', {'name': 'Foundation'}, format='json')
        self.assertEqual(r_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r_ok.data['name'], 'Foundation')
        self.assertTrue(r_ok.data['slug'])

        # Duplicate in any casing rejected
        for dup in ('foundation', 'FOUNDATION', '  Foundation  '):
            r_dup = self.client.post('/api/admin-panel/classes/', {'name': dup}, format='json')
            self.assertEqual(r_dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Empty and 51-char rejected
        r_empty = self.client.post('/api/admin-panel/classes/', {'name': '   '}, format='json')
        self.assertEqual(r_empty.status_code, status.HTTP_400_BAD_REQUEST)
        r_long = self.client.post('/api/admin-panel/classes/', {'name': 'X' * 51}, format='json')
        self.assertEqual(r_long.status_code, status.HTTP_400_BAD_REQUEST)

        # 'class 7' normalized to 'Class 7' (or rejected if Class 7 already exists)
        AcademicClass.objects.filter(name__iexact='Class 7').delete()
        r_c7 = self.client.post('/api/admin-panel/classes/', {'name': '  class   7  '}, format='json')
        self.assertEqual(r_c7.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r_c7.data['name'], 'Class 7')

    def test_rename_keeps_slug_and_partial_patch_preserves_fields(self):
        cls = AcademicClass.objects.create(name='Custom 9', slug='custom-9', code='custom9', order=9)
        subj = Subject.objects.create(
            academic_class=cls,
            name='Physics',
            slug='physics',
            description='Mechanics & Waves',
            icon='atom',
        )
        chap = Chapter.objects.create(subject=subj, name='Kinematics', slug='kinematics', description='1D motion')

        # Rename class
        r_cls = self.client.patch(f'/api/admin-panel/classes/{cls.id}/', {'name': 'Foundation 9'}, format='json')
        self.assertEqual(r_cls.status_code, status.HTTP_200_OK)
        cls.refresh_from_db()
        self.assertEqual(cls.name, 'Foundation 9')
        self.assertEqual(cls.slug, 'custom-9')
        self.assertEqual(cls.code, 'custom9')
        self.assertEqual(cls.order, 9)

        # Rename subject
        r_subj = self.client.patch(f'/api/admin-panel/subjects/{subj.id}/', {'name': 'Applied Physics'}, format='json')
        self.assertEqual(r_subj.status_code, status.HTTP_200_OK)
        subj.refresh_from_db()
        self.assertEqual(subj.name, 'Applied Physics')
        self.assertEqual(subj.slug, 'physics')
        self.assertEqual(subj.description, 'Mechanics & Waves')
        self.assertEqual(subj.icon, 'atom')

        # Rename chapter
        r_chap = self.client.patch(f'/api/admin-panel/chapters/{chap.id}/', {'name': 'Motion in 1D'}, format='json')
        self.assertEqual(r_chap.status_code, status.HTTP_200_OK)
        chap.refresh_from_db()
        self.assertEqual(chap.name, 'Motion in 1D')
        self.assertEqual(chap.slug, 'kinematics')
        self.assertEqual(chap.description, '1D motion')

    def test_safe_merge_preview_execute_collision_and_rollback(self):
        from unittest.mock import patch

        src = AcademicClass.objects.create(name='11th', slug='11th-src', code='11thsrc')
        tgt, _ = AcademicClass.objects.get_or_create(
            name='Class 11', defaults={'slug': 'class-11-tgt', 'code': 'class11tgt'}
        )

        # Collision subject: 'mathematics' -> 'Mathematics'
        src_math = Subject.objects.create(academic_class=src, name='mathematics', slug='mathematics')
        tgt_math = Subject.objects.create(academic_class=tgt, name='Mathematics', slug='mathematics')
        src_chap = Chapter.objects.create(subject=src_math, name='Algebra', slug='algebra')
        tgt_chap = Chapter.objects.create(subject=tgt_math, name='Algebra', slug='algebra')
        # Non-colliding subject
        src_bio = Subject.objects.create(academic_class=src, name='Biology', slug='biology')
        src_bio_chap = Chapter.objects.create(subject=src_bio, name='Cells', slug='cells')

        q1 = Question.objects.create(subject=src_math, chapter=src_chap, question_text='Q1 math')
        q2 = Question.objects.create(subject=src_bio, chapter=src_bio_chap, question_text='Q2 bio')

        # 1. Source == target rejected
        r_same = self.client.post(
            f'/api/admin-panel/classes/{src.id}/merge/',
            {'into': str(src.id), 'confirm': False},
            format='json',
        )
        self.assertEqual(r_same.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Preview changes nothing
        r_prev = self.client.post(
            f'/api/admin-panel/classes/{src.id}/merge/',
            {'into': str(tgt.id), 'confirm': False},
            format='json',
        )
        self.assertEqual(r_prev.status_code, status.HTTP_200_OK)
        self.assertTrue(r_prev.data['preview'])
        self.assertEqual(r_prev.data['counts']['subjects'], 2)
        self.assertEqual(r_prev.data['counts']['questions'], 2)
        self.assertEqual(len(r_prev.data['collisions']), 1)
        self.assertTrue(AcademicClass.objects.filter(id=src.id).exists())

        # 3. Rollback on failure inside transaction.atomic
        with patch.object(AcademicClass, 'delete', side_effect=RuntimeError('Simulated DB failure')):
            r_fail = self.client.post(
                f'/api/admin-panel/classes/{src.id}/merge/',
                {'into': str(tgt.id), 'confirm': True},
                format='json',
            )
            self.assertEqual(r_fail.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertTrue(AcademicClass.objects.filter(id=src.id).exists())
        q1.refresh_from_db()
        self.assertEqual(q1.subject_id, src_math.id)

        # 4. Execute merge (confirm=True)
        r_merge = self.client.post(
            f'/api/admin-panel/classes/{src.id}/merge/',
            {'into': str(tgt.id), 'confirm': True},
            format='json',
        )
        self.assertEqual(r_merge.status_code, status.HTTP_200_OK)
        self.assertTrue(r_merge.data['merged'])
        self.assertFalse(AcademicClass.objects.filter(id=src.id).exists())

        q1.refresh_from_db()
        q2.refresh_from_db()
        self.assertEqual(q1.subject_id, tgt_math.id)
        self.assertEqual(q1.chapter_id, tgt_chap.id)
        src_bio.refresh_from_db()
        self.assertEqual(src_bio.academic_class_id, tgt.id)
        self.assertEqual(q2.subject_id, src_bio.id)
        self.assertEqual(Question.objects.filter(id__in=[q1.id, q2.id]).count(), 2)







