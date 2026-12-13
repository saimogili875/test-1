import hmac
import hashlib
from decimal import Decimal
from unittest.mock import patch
from datetime import timedelta

from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework import status

from apps.books.models import BookProduct, BookOrder, InvoiceSequence
from apps.books.services import get_client_ip, finalize_book_order

User = get_user_model()

TEST_RAZORPAY_KEY_ID = "rzp_test_mockbooks123"
TEST_RAZORPAY_KEY_SECRET = "secret_mockbooks_456"
TEST_WEBHOOK_SECRET = "webhook_secret_books_789"


@override_settings(
    RAZORPAY_KEY_ID=TEST_RAZORPAY_KEY_ID,
    RAZORPAY_KEY_SECRET=TEST_RAZORPAY_KEY_SECRET,
    RAZORPAY_WEBHOOK_SECRET=TEST_WEBHOOK_SECRET,
)
class BookGuestCheckoutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        # Seed test book
        self.book = BookProduct.objects.create(
            slug='adv-math-test',
            title='Advanced Problem Book in Mathematics',
            subtitle='For Olympiad & JEE Advanced',
            description='Test book description',
            class_label='JEE / Advanced',
            digital_price=Decimal('299.00'),
            hardcopy_price=Decimal('399.00'),
            gst_percent=Decimal('18.00'),
            pdf_key='books/pdfs/secret_test_math.pdf',
            is_published=True,
            display_order=1,
            stock_hardcopy=50,
            highlights=['1000+ problems', 'Complete solutions'],
            badge='Bestseller',
        )

        # Admin user
        self.admin = User.objects.create_user(
            email='admin@adepteduverse.com',
            username='admin',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
        )

        # Student user
        self.student = User.objects.create_user(
            email='student@adepteduverse.com',
            username='student',
            password='StudentPassword123!',
            role=User.Role.STUDENT,
        )

        from apps.academics.models import AcademicClass
        self.default_class, _ = AcademicClass.objects.get_or_create(
            slug='class-10',
            defaults={'name': 'Class 10', 'code': 'c10', 'order': 5},
        )

    def test_catalog_list_excludes_pdf_key(self):
        """Public catalog must NEVER leak private pdf_key."""
        res = self.client.get('/api/books/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        payload = res.json()
        self.assertIsInstance(payload, list)
        results = payload
        self.assertGreaterEqual(len(results), 1)
        first_book = results[0]
        self.assertEqual(first_book['slug'], self.book.slug)
        self.assertNotIn('pdf_key', first_book)

    def test_catalog_detail_excludes_pdf_key(self):
        """Public book detail endpoint must NEVER leak private pdf_key."""
        res = self.client.get(f'/api/books/{self.book.slug}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(data['title'], self.book.title)
        self.assertNotIn('pdf_key', data)

    @patch('apps.books.views.get_razorpay_client')
    def test_guest_checkout_digital_computes_server_price(self, mock_get_client):
        """
        Guest checkout for digital book:
        Base: 299.00, GST 18%: 53.82, Total: 352.82 -> 35282 paise.
        """
        fake_client = mock_get_client.return_value
        fake_client.order.create.return_value = {
            'id': 'order_rzp_digital_123',
            'amount': 35282,
            'currency': 'INR',
        }

        payload = {
            'product_slug': self.book.slug,
            'academic_class_id': str(self.default_class.id),
            'format': 'DIGITAL',
            'buyer_name': 'Aarav Sharma',
            'buyer_phone': '9876543210',
            'buyer_email': 'aarav@example.com',
            'fake_client_price': '1.00',  # Attacker attempt to pass cheap price
        }

        res = self.client.post('/api/books/orders/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.json()
        self.assertEqual(data['amount_paise'], 35282)
        self.assertEqual(data['razorpay_order_id'], 'order_rzp_digital_123')

        # Check DB record
        order = BookOrder.objects.get(razorpay_order_id='order_rzp_digital_123')
        self.assertEqual(order.status, BookOrder.Status.CREATED)
        self.assertEqual(order.format, BookOrder.Format.DIGITAL)
        self.assertEqual(order.base_amount, Decimal('299.00'))
        self.assertEqual(order.gst_amount, Decimal('53.82'))
        self.assertEqual(order.total_amount_paise, 35282)
        self.assertEqual(order.buyer_phone, '+919876543210')

    @patch('apps.books.views.get_razorpay_client')
    def test_guest_checkout_hardcopy_requires_address_and_valid_pin(self, mock_get_client):
        """
        Hardcopy book requires complete address, city, state, and 6-digit Indian PIN.
        Base: 399.00, GST 18%: 71.82, Total: 470.82 -> 47082 paise.
        """
        fake_client = mock_get_client.return_value
        fake_client.order.create.return_value = {
            'id': 'order_rzp_hardcopy_456',
            'amount': 47082,
            'currency': 'INR',
        }

        # Attempt without address -> fails with 400
        bad_payload = {
            'product_slug': self.book.slug,
            'format': 'HARDCOPY',
            'buyer_name': 'Rohan Gupta',
            'buyer_phone': '9123456789',
            'buyer_email': 'rohan@example.com',
        }
        res_bad = self.client.post('/api/books/orders/', bad_payload, format='json')
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid payload
        good_payload = {
            'product_slug': self.book.slug,
            'academic_class_id': str(self.default_class.id),
            'format': 'HARDCOPY',
            'buyer_name': 'Rohan Gupta',
            'buyer_phone': '9123456789',
            'buyer_email': 'rohan@example.com',
            'shipping_address': 'Flat 402, Green Valley Apartments, MG Road',
            'city': 'Bengaluru',
            'state': 'Karnataka',
            'pincode': '560001',
        }
        res_good = self.client.post('/api/books/orders/', good_payload, format='json')
        self.assertEqual(res_good.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_good.json()['amount_paise'], 47082)

    def test_invalid_phone_rejected(self):
        """Validates phone number format strictly (10-digit Indian mobile starting with 6-9)."""
        payload = {
            'product_slug': self.book.slug,
            'academic_class_id': str(self.default_class.id),
            'format': 'DIGITAL',
            'buyer_name': 'Test User',
            'buyer_phone': '12345',  # invalid
            'buyer_email': 'test@example.com',
        }
        res = self.client.post('/api/books/orders/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    # --------------------------------------------------------------------------
    # 1. RATE LIMITS
    # --------------------------------------------------------------------------
    @patch('apps.books.views.get_razorpay_client')
    def test_rate_limit_rapid_order_creation_returns_429(self, mock_get_client):
        """The 6th rapid order creation from one IP returns 429."""
        fake_client = mock_get_client.return_value
        fake_client.order.create.side_effect = lambda data: {
            'id': f"order_rzp_{data['receipt']}",
            'amount': data['amount'],
            'currency': 'INR',
        }

        # Issue 5 orders with different phones from the same IP (192.168.1.100)
        for i in range(5):
            payload = {
                'product_slug': self.book.slug,
                'academic_class_id': str(self.default_class.id),
                'format': 'DIGITAL',
                'buyer_name': f'Buyer {i}',
                'buyer_phone': f'987654321{i}',
                'buyer_email': f'buyer{i}@example.com',
            }
            res = self.client.post(
                '/api/books/orders/',
                payload,
                format='json',
                REMOTE_ADDR='192.168.1.100',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # 6th request from the same IP -> throttled with 429
        payload_6 = {
            'product_slug': self.book.slug,
            'academic_class_id': str(self.default_class.id),
            'format': 'DIGITAL',
            'buyer_name': 'Buyer 6',
            'buyer_phone': '9876543299',
            'buyer_email': 'buyer6@example.com',
        }
        res_6 = self.client.post(
            '/api/books/orders/',
            payload_6,
            format='json',
            REMOTE_ADDR='192.168.1.100',
        )
        self.assertEqual(res_6.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @patch('apps.books.views.get_razorpay_client')
    def test_rate_limit_buyer_phone_returns_429(self, mock_get_client):
        """4th order within an hour for the same buyer_phone returns 429."""
        fake_client = mock_get_client.return_value
        fake_client.order.create.side_effect = lambda data: {
            'id': f"order_rzp_{data['receipt']}",
            'amount': data['amount'],
            'currency': 'INR',
        }

        same_phone = '9876500000'
        for i in range(3):
            payload = {
                'product_slug': self.book.slug,
                'academic_class_id': str(self.default_class.id),
                'format': 'DIGITAL',
                'buyer_name': f'Same Phone Buyer {i}',
                'buyer_phone': same_phone,
                'buyer_email': f'samephone{i}@example.com',
            }
            # Rotating IP to ensure IP throttle does not trigger
            res = self.client.post(
                '/api/books/orders/',
                payload,
                format='json',
                REMOTE_ADDR=f'10.0.0.{i+1}',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # 4th attempt with same phone -> 429
        payload_4 = {
            'product_slug': self.book.slug,
            'academic_class_id': str(self.default_class.id),
            'format': 'DIGITAL',
            'buyer_name': 'Same Phone Buyer 4',
            'buyer_phone': same_phone,
            'buyer_email': 'samephone4@example.com',
        }
        res_4 = self.client.post(
            '/api/books/orders/',
            payload_4,
            format='json',
            REMOTE_ADDR='10.0.0.99',
        )
        self.assertEqual(res_4.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    # --------------------------------------------------------------------------
    # 2. VERIFY ENDPOINT ORDER OF CHECKS
    # --------------------------------------------------------------------------
    @patch('apps.books.views.get_razorpay_client')
    def test_verify_order_marks_paid_and_issues_download_token(self, mock_get_client):
        """Verifies signature, sets status=PAID, sets SHA-256 hashed download_token."""
        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Priya Patel',
            buyer_phone='+919876543210',
            buyer_email='priya@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_verify_test_1',
            status=BookOrder.Status.CREATED,
        )

        payment_id = 'pay_verified_123'
        msg = f"{order.razorpay_order_id}|{payment_id}".encode('utf-8')
        valid_signature = hmac.new(TEST_RAZORPAY_KEY_SECRET.encode('utf-8'), msg, hashlib.sha256).hexdigest()

        fake_client = mock_get_client.return_value
        fake_client.payment.fetch.return_value = {
            'id': payment_id,
            'status': 'captured',
            'amount': 35282,
        }

        verify_payload = {
            'razorpay_order_id': order.razorpay_order_id,
            'razorpay_payment_id': payment_id,
            'razorpay_signature': valid_signature,
        }

        res = self.client.post('/api/books/orders/verify/', verify_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertTrue(data['success'])
        raw_token = data['download_token']
        self.assertIsNotNone(raw_token)
        self.assertIsNotNone(data['download_url'])

        order.refresh_from_db()
        self.assertEqual(order.status, BookOrder.Status.PAID)
        self.assertEqual(order.razorpay_payment_id, payment_id)
        self.assertIsNotNone(order.paid_at)
        # Database stores only SHA-256 hash
        self.assertEqual(order.download_token, hashlib.sha256(raw_token.encode('utf-8')).hexdigest())
        self.assertGreater(order.download_expires_at, timezone.now())

        # Test idempotency: re-calling verify with same data returns 200 with raw token from cache
        res_repeat = self.client.post('/api/books/orders/verify/', verify_payload, format='json')
        self.assertEqual(res_repeat.status_code, status.HTTP_200_OK)
        self.assertEqual(res_repeat.json()['download_token'], raw_token)

    def test_already_paid_order_with_bad_signature_returns_400_and_no_token(self):
        """An already-PAID order sent with bad signature returns 400 and no download token."""
        raw_token = 'secret_raw_token_xyz123'
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Legit Buyer',
            buyer_phone='+919876543210',
            buyer_email='legit@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_already_paid_test',
            razorpay_payment_id='pay_valid_prev',
            status=BookOrder.Status.PAID,
            download_token=token_hash,
            invoice_number='INV-BK-20261124-0010',
        )

        res = self.client.post('/api/books/orders/verify/', {
            'razorpay_order_id': order.razorpay_order_id,
            'razorpay_payment_id': 'pay_hacker_tamper',
            'razorpay_signature': 'bad_fake_signature_xyz',
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn('download_token', res.json())
        self.assertNotIn('download_url', res.json())

    def test_verify_bad_signature_does_not_mark_order_failed(self):
        """Invalid payment signature returns 400 and does NOT set order.status = FAILED."""
        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Visitor',
            buyer_phone='+919876543210',
            buyer_email='visitor@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_bad_sig_test',
            status=BookOrder.Status.CREATED,
        )

        res = self.client.post('/api/books/orders/verify/', {
            'razorpay_order_id': order.razorpay_order_id,
            'razorpay_payment_id': 'pay_fake',
            'razorpay_signature': 'invalid_signature_xyz',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        order.refresh_from_db()
        # Must NOT be marked FAILED
        self.assertEqual(order.status, BookOrder.Status.CREATED)

    # --------------------------------------------------------------------------
    # 3. SINGLE WEBHOOK FOR BOTH COURSES AND BOOKS
    # --------------------------------------------------------------------------
    def test_payments_webhook_finalizes_book_order_idempotently(self):
        """
        Signed payment.captured payload sent to /api/payments/webhook/ marks
        BookOrder PAID once, and sending it twice does not duplicate.
        """
        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Webhook Buyer',
            buyer_phone='+919876543210',
            buyer_email='webhook_buyer@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_payments_webhook_123',
            status=BookOrder.Status.CREATED,
        )

        payload_str = (
            '{"event": "payment.captured", "payload": {'
            '"payment": {"entity": {"id": "pay_hook_999", "order_id": "order_payments_webhook_123"}},'
            '"order": {"entity": {"id": "order_payments_webhook_123"}}'
            '}}'
        )
        signature = hmac.new(TEST_WEBHOOK_SECRET.encode('utf-8'), payload_str.encode('utf-8'), hashlib.sha256).hexdigest()

        # Send to /api/payments/webhook/
        res = self.client.post(
            '/api/payments/webhook/',
            payload_str,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=signature,
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        order.refresh_from_db()
        self.assertEqual(order.status, BookOrder.Status.PAID)
        self.assertEqual(order.razorpay_payment_id, 'pay_hook_999')
        self.assertTrue(order.invoice_number.startswith('INV-BK-'))
        first_invoice = order.invoice_number

        # Sending second time does not duplicate invoice or fail
        res_repeat = self.client.post(
            '/api/payments/webhook/',
            payload_str,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=signature,
        )
        self.assertEqual(res_repeat.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.invoice_number, first_invoice)

    def test_books_webhook_bad_signature_rejected(self):
        """Webhook with invalid HMAC signature returns 400."""
        res = self.client.post(
            '/api/books/webhook/',
            '{"event": "payment.captured"}',
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE='bad_webhook_sig'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    # --------------------------------------------------------------------------
    # 4. INVOICE NUMBERS
    # --------------------------------------------------------------------------
    def test_invoice_number_sequential_generation_and_uniqueness(self):
        """Sequential invoice numbers (INV-BK-YYYYMMDD-0001, 0002) and uniqueness."""
        order1 = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Buyer 1',
            buyer_phone='+919876543210',
            buyer_email='b1@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_seq_1',
            status=BookOrder.Status.CREATED,
        )
        order2 = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Buyer 2',
            buyer_phone='+919876543211',
            buyer_email='b2@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_seq_2',
            status=BookOrder.Status.CREATED,
        )

        fin1, _ = finalize_book_order(order1, 'pay_seq_1')
        fin2, _ = finalize_book_order(order2, 'pay_seq_2')

        today_str = timezone.now().strftime('%Y%m%d')
        self.assertEqual(fin1.invoice_number, f"INV-BK-{today_str}-0001")
        self.assertEqual(fin2.invoice_number, f"INV-BK-{today_str}-0002")

    # --------------------------------------------------------------------------
    # 5. ATOMIC COUNTERS AND MONEY
    # --------------------------------------------------------------------------
    def test_atomic_stock_decrement_and_out_of_stock_rejection(self):
        """Decrements stock with F() and refuses order when stock <= 0 at verify time."""
        self.book.stock_hardcopy = 1
        self.book.save(update_fields=['stock_hardcopy'])

        order1 = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.HARDCOPY,
            buyer_name='Hardcopy 1',
            buyer_phone='+919876543210',
            buyer_email='hc1@example.com',
            shipping_address='Street 1',
            city='City',
            state='State',
            pincode='560001',
            base_amount=Decimal('399.00'),
            gst_amount=Decimal('71.82'),
            total_amount_paise=47082,
            razorpay_order_id='order_stock_1',
            status=BookOrder.Status.CREATED,
        )
        order2 = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.HARDCOPY,
            buyer_name='Hardcopy 2',
            buyer_phone='+919876543211',
            buyer_email='hc2@example.com',
            shipping_address='Street 2',
            city='City',
            state='State',
            pincode='560001',
            base_amount=Decimal('399.00'),
            gst_amount=Decimal('71.82'),
            total_amount_paise=47082,
            razorpay_order_id='order_stock_2',
            status=BookOrder.Status.CREATED,
        )

        # First order finalization succeeds and decrements stock to 0
        finalize_book_order(order1, 'pay_stock_1')
        self.book.refresh_from_db()
        self.assertEqual(self.book.stock_hardcopy, 0)

        # Second order finalization is refused due to 0 stock
        with self.assertRaises(Exception):
            finalize_book_order(order2, 'pay_stock_2')

        order2.refresh_from_db()
        self.assertIn('REFUND_REQUIRED', order2.admin_note)

    # --------------------------------------------------------------------------
    # 6. CLIENT IP HELPER
    # --------------------------------------------------------------------------
    def test_client_ip_helper_uses_num_proxies(self):
        """Client IP helper extracts the Nth address from the right using NUM_PROXIES."""
        class MockRequest:
            META = {
                'HTTP_X_FORWARDED_FOR': '1.1.1.1, 203.0.113.195, 10.0.0.1',
                'REMOTE_ADDR': '127.0.0.1',
            }
        ip = get_client_ip(MockRequest())
        # With NUM_PROXIES=2, the 2nd from right in ['1.1.1.1', '203.0.113.195', '10.0.0.1'] is '203.0.113.195'
        self.assertEqual(ip, '203.0.113.195')

    # --------------------------------------------------------------------------
    # 7. DOWNLOAD TOKEN AND STATUS PAGE
    # --------------------------------------------------------------------------
    @patch('storage.service.storage_service.provider.generate_presigned_url')
    def test_download_access_controls_and_token_hashing(self, mock_presign):
        """Enforces SHA-256 hash in DB, valid token, expiry check, and download limit."""
        mock_presign.return_value = 'https://r2.example.com/books/pdfs/secret_math.pdf?token=presigned'

        raw_token = 'valid_token_1234567890abcdef'
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()

        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Student X',
            buyer_phone='+919876543210',
            buyer_email='studentx@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_download_test',
            status=BookOrder.Status.PAID,
            download_token=token_hash,  # Only hash stored in DB
            download_expires_at=timezone.now() + timedelta(days=7),
            download_count=0,
            max_downloads=5,
        )

        # 1. Invalid token -> 403
        res_bad_token = self.client.get(f'/api/books/orders/{order.public_id}/download/?token=wrong_token')
        self.assertEqual(res_bad_token.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Valid raw token -> 200 (format=json) & download_count incremented via F()
        res_valid = self.client.get(
            f'/api/books/orders/{order.public_id}/download/?token={raw_token}&format=json'
        )
        self.assertEqual(res_valid.status_code, status.HTTP_200_OK)
        self.assertIn('download_url', res_valid.json())
        order.refresh_from_db()
        self.assertEqual(order.download_count, 1)

        # 3. Exhausted download limit
        order.download_count = 5
        order.save(update_fields=['download_count'])
        res_limit = self.client.get(f'/api/books/orders/{order.public_id}/download/?token={raw_token}')
        self.assertEqual(res_limit.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # 4. Expired token
        order.download_count = 1
        order.download_expires_at = timezone.now() - timedelta(minutes=1)
        order.save(update_fields=['download_count', 'download_expires_at'])
        res_expired = self.client.get(f'/api/books/orders/{order.public_id}/download/?token={raw_token}')
        self.assertEqual(res_expired.status_code, status.HTTP_410_GONE)

    def test_public_status_endpoint_never_exposes_token_without_query_param(self):
        """Public status endpoint GET /api/books/orders/<public_id>/ returns download_url: null unless token is supplied."""
        raw_token = 'status_page_token_abc'
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()

        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Status Viewer',
            buyer_phone='+919876543210',
            buyer_email='viewer@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_status_view_test',
            status=BookOrder.Status.PAID,
            download_token=token_hash,
            download_expires_at=timezone.now() + timedelta(days=7),
            invoice_number='INV-BK-20261124-0099',
        )

        # Request without token query param
        res_no_tok = self.client.get(f'/api/books/orders/{order.public_id}/')
        self.assertEqual(res_no_tok.status_code, status.HTTP_200_OK)
        data_no_tok = res_no_tok.json()
        self.assertIsNone(data_no_tok['download_url'])
        self.assertNotIn('download_token', data_no_tok)
        self.assertEqual(data_no_tok['masked_email'], 'vi***@example.com')

        # Request with valid token query param
        res_with_tok = self.client.get(f'/api/books/orders/{order.public_id}/?token={raw_token}')
        self.assertEqual(res_with_tok.status_code, status.HTTP_200_OK)
        data_with_tok = res_with_tok.json()
        self.assertIsNotNone(data_with_tok['download_url'])
        self.assertIn(raw_token, data_with_tok['download_url'])

    @patch('storage.service.storage_service.provider.generate_presigned_url')
    def test_download_endpoint_returns_503_when_r2_not_configured(self, mock_presign):
        """When R2 is unconfigured or returns None, download returns 503 and does not increment count."""
        mock_presign.return_value = None

        raw_token = 'token_r2_down_test_123'
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='R2 Test Buyer',
            buyer_phone='+919876543210',
            buyer_email='r2buyer@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_r2_test_1',
            status=BookOrder.Status.PAID,
            download_token=token_hash,
            download_expires_at=timezone.now() + timedelta(days=7),
            download_count=0,
            max_downloads=5,
        )

        with self.assertLogs('apps.books.views', level='ERROR') as cm:
            res = self.client.get(f'/api/books/orders/{order.public_id}/download/?token={raw_token}')
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(res.json(), {'error': 'Download temporarily unavailable, contact support.'})
        order.refresh_from_db()
        self.assertEqual(order.download_count, 0)
        self.assertTrue(any("Book download failed" in msg for msg in cm.output))

    def test_download_endpoint_returns_503_when_book_has_no_pdf_key(self):
        """When BookProduct has no pdf_key, download returns 503 and logs ERROR."""
        self.book.pdf_key = ''
        self.book.save(update_fields=['pdf_key'])

        raw_token = 'token_no_pdf_key_test'
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='No Key Buyer',
            buyer_phone='+919876543210',
            buyer_email='nokey@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_no_key_test_2',
            status=BookOrder.Status.PAID,
            download_token=token_hash,
            download_expires_at=timezone.now() + timedelta(days=7),
            download_count=0,
            max_downloads=5,
        )

        with self.assertLogs('apps.books.views', level='ERROR') as cm:
            res = self.client.get(f'/api/books/orders/{order.public_id}/download/?token={raw_token}')
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(res.json(), {'error': 'Download temporarily unavailable, contact support.'})
        order.refresh_from_db()
        self.assertEqual(order.download_count, 0)
        self.assertTrue(any("Book download failed" in msg for msg in cm.output))

    @override_settings(FRONTEND_URL='https://custom.adepteduverse.com')
    def test_order_email_download_url_uses_frontend_url(self):
        """Order confirmation email download URL must use FRONTEND_URL setting."""
        from apps.books.services import send_order_confirmation_email
        from django.core import mail

        order = BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Email Test Buyer',
            buyer_phone='+919876543210',
            buyer_email='emailbuyer@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='order_email_test_3',
            status=BookOrder.Status.PAID,
            invoice_number='INV-BK-20261128-0001',
        )

        raw_token = 'secret_raw_token_email_test'
        success = send_order_confirmation_email(order, raw_download_token=raw_token)
        self.assertTrue(success)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        expected_url = f"https://custom.adepteduverse.com/books/order/{order.public_id}?token={raw_token}"
        self.assertIn(expected_url, email.body)

    # --------------------------------------------------------------------------
    # 8. ADMIN SAFETY
    # --------------------------------------------------------------------------
    def test_admin_permissions_enforced(self):
        """Student or unauthenticated access to admin endpoints must be rejected."""
        # Unauthenticated
        res_unauth = self.client.get('/api/admin/books/orders/')
        self.assertIn(res_unauth.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        # Authenticated as student
        self.client.force_authenticate(user=self.student)
        res_student = self.client.get('/api/admin/books/orders/')
        self.assertEqual(res_student.status_code, status.HTTP_403_FORBIDDEN)

        # Authenticated as admin
        self.client.force_authenticate(user=self.admin)
        res_admin = self.client.get('/api/admin/books/orders/')
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)

    def test_admin_csv_export_neutralizes_formula_injection(self):
        """CSV export prefixes cells starting with =, +, -, @ with a single quote."""
        BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.HARDCOPY,
            buyer_name='=cmd|/C calc!A0',  # Formula injection attempt
            buyer_phone='+919999999999',
            buyer_email='@dangerous_domain.com',
            shipping_address='-10% Discount Coupon Street',
            city='Delhi',
            state='Delhi',
            pincode='110001',
            base_amount=Decimal('399.00'),
            gst_amount=Decimal('71.82'),
            total_amount_paise=47082,
            razorpay_order_id='order_csv_formula_1',
            status=BookOrder.Status.PAID,
            invoice_number='INV-BK-20261124-0001',
            admin_note='@HYPERLINK("http://evil.com")',
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get('/api/admin/books/orders/export-csv/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res['Content-Type'], 'text/csv; charset=utf-8')
        content = res.content.decode('utf-8')

        # Check formulas were prepended with single quote
        self.assertIn("'=cmd|/C calc!A0", content)
        self.assertIn("'+919999999999", content)
        self.assertIn("'@dangerous_domain.com", content)
        self.assertIn("'-10% Discount Coupon Street", content)
        self.assertIn("'@HYPERLINK", content)

    # --------------------------------------------------------------------------
    # 9. STEP 1.1 COVER & PDF INDEPENDENCE & DIGITAL GATING
    # --------------------------------------------------------------------------
    def test_digital_purchase_rejected_if_no_pdf(self):
        """Digital order creation must return 400 if book has no attached PDF."""
        book_no_pdf = BookProduct.objects.create(
            slug='no-pdf-math',
            title='No PDF Math Book',
            digital_price=Decimal('150.00'),
            hardcopy_price=Decimal('350.00'),
            pdf_key='',  # No PDF
            is_published=True,
            stock_hardcopy=10,
        )

        payload = {
            'product_slug': book_no_pdf.slug,
            'academic_class_id': str(self.default_class.id),
            'format': 'DIGITAL',
            'buyer_name': 'Test Buyer',
            'buyer_phone': '+919876543210',
            'buyer_email': 'buyer@example.com',
        }
        res = self.client.post('/api/books/orders/', payload)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('PDF document is attached', str(res.data.get('error', '')))

        # But hardcopy order proceeds
        payload['format'] = 'HARDCOPY'
        payload['shipping_address'] = '123 Main St'
        payload['city'] = 'Delhi'
        payload['state'] = 'Delhi'
        payload['pincode'] = '110001'
        with patch('apps.books.views.get_razorpay_client') as mock_client:
            mock_client.return_value.order.create.return_value = {
                'id': 'order_rzp_hardcopy_123',
                'amount': 41300,
                'currency': 'INR',
            }
            res_hardcopy = self.client.post('/api/books/orders/', payload)
            self.assertEqual(res_hardcopy.status_code, status.HTTP_201_CREATED)

    def test_admin_serializer_validates_digital_publish_requires_pdf(self):
        """Cannot publish book with digital_price > 0 without PDF."""
        from apps.books.serializers import BookProductAdminSerializer
        from rest_framework.exceptions import ValidationError

        data = {
            'title': 'Test Publishing Validation',
            'slug': 'test-pub-val',
            'digital_price': '199.00',
            'hardcopy_price': '0.00',
            'is_published': True,
            'pdf_key': '',
        }
        ser = BookProductAdminSerializer(data=data)
        self.assertFalse(ser.is_valid())
        self.assertIn('pdf_key', ser.errors)
        self.assertTrue(any('Cannot publish digital-only book' in str(e) for e in ser.errors['pdf_key']))

    def test_admin_remove_cover_and_remove_pdf_endpoints(self):
        """Admin can remove cover and PDF independently without deleting the book."""
        test_book = BookProduct.objects.create(
            slug='cover-pdf-removal-test',
            title='Removal Test Book',
            digital_price=Decimal('200.00'),
            cover_image='https://example.com/cover.jpg',
            pdf_key='books/pdfs/sample.pdf',
            is_published=False,
        )

        self.client.force_authenticate(user=self.admin)

        # 1. Remove cover
        res_cov = self.client.delete(f'/api/admin/books/products/{test_book.id}/remove-cover/')
        self.assertEqual(res_cov.status_code, status.HTTP_200_OK)
        self.assertFalse(res_cov.data['has_cover'])
        test_book.refresh_from_db()
        self.assertEqual(test_book.cover_image, '')
        self.assertEqual(test_book.pdf_key, 'books/pdfs/sample.pdf')

        # 2. Remove PDF
        res_pdf = self.client.delete(f'/api/admin/books/products/{test_book.id}/remove-pdf/')
        self.assertEqual(res_pdf.status_code, status.HTTP_200_OK)
        self.assertFalse(res_pdf.data['has_pdf'])
        test_book.refresh_from_db()
        self.assertEqual(test_book.pdf_key, '')

    def test_public_serializer_normalizes_r2_cover_url_to_https_public_domain(self):
        """Public /api/books/ serializer converts internal R2 endpoint URLs to permanent HTTPS R2_PUBLIC_URL."""
        from django.test import override_settings
        from apps.books.serializers import BookProductPublicSerializer

        book = BookProduct.objects.create(
            slug='public-cover-norm-test',
            title='Public Cover Norm Book',
            digital_price=Decimal('299.00'),
            hardcopy_price=Decimal('399.00'),
            cover_image='https://ankit-reso-public.r2.cloudflarestorage.com/images/books/cover1.webp',
            pdf_key='books/pdfs/cover1.pdf',
            is_published=True,
        )
        with override_settings(
            R2_PUBLIC_URL='https://pub-961801f7adad4935b0df5a9341dfbcc0.r2.dev',
            R2_PUBLIC_BUCKET_NAME='ankit-reso-public',
        ):
            data = BookProductPublicSerializer(book).data

        self.assertEqual(
            data['cover_image'],
            'https://pub-961801f7adad4935b0df5a9341dfbcc0.r2.dev/images/books/cover1.webp',
        )
        self.assertTrue(data['has_cover'])
        self.assertNotIn('X-Amz-Signature', data['cover_image'])

    def test_zero_gst_book_charges_zero_gst(self):
        from unittest.mock import patch, MagicMock
        book = BookProduct.objects.create(
            slug='zero-gst-book',
            title='Zero GST Book',
            digital_price=Decimal('500.00'),
            hardcopy_price=Decimal('500.00'),
            gst_percent=Decimal('0.00'),
            pdf_key='books/pdfs/zero-gst.pdf',
            is_published=True,
        )
        with patch('apps.books.views.get_razorpay_client') as mock_rzp:
            mock_client = MagicMock()
            mock_client.order.create.return_value = {'id': 'order_zero_gst'}
            mock_rzp.return_value = mock_client
            res = self.client.post(
                '/api/books/orders/',
                {
                    'product_slug': book.slug,
                    'academic_class_id': str(self.default_class.id),
                    'format': 'DIGITAL',
                    'buyer_name': 'Student Zero',
                    'buyer_email': 'zero@example.com',
                    'buyer_phone': '9999999999',
                },
                format='json',
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        order = BookOrder.objects.get(razorpay_order_id='order_zero_gst')
        self.assertEqual(order.gst_amount, Decimal('0.00'))
        self.assertEqual(order.total_amount_paise, 50000)


from rest_framework.test import APITestCase as _DRFAPITestCase


class BookClassFilterTests(_DRFAPITestCase):
    def setUp(self):
        from apps.academics.models import AcademicClass
        from django.contrib.auth import get_user_model

        User = get_user_model()
        self.admin = User.objects.create_user(
            email='books.admin@adepteduverse.com',
            username='booksadmin',
            password='Password123!',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.class9, _ = AcademicClass.objects.get_or_create(
            name='Book Class 9', defaults={'slug': 'class-9-books', 'code': 'c9b', 'order': 1}
        )
        self.class10, _ = AcademicClass.objects.get_or_create(
            name='Book Class 10', defaults={'slug': 'class-10-books', 'code': 'c10b', 'order': 2}
        )
        self.class_empty, _ = AcademicClass.objects.get_or_create(
            name='Book Class 11', defaults={'slug': 'class-11-books', 'code': 'c11b', 'order': 3}
        )

        self.book_unassigned = BookProduct.objects.create(
            slug='general-book',
            title='General Book',
            class_label='All Exams',
            digital_price=Decimal('199.00'),
            hardcopy_price=Decimal('299.00'),
            pdf_key='books/pdfs/general.pdf',
            is_published=True,
        )
        self.book_c9 = BookProduct.objects.create(
            slug='class-9-book',
            title='Class 9 Book',
            digital_price=Decimal('199.00'),
            hardcopy_price=Decimal('299.00'),
            pdf_key='books/pdfs/c9.pdf',
            is_published=True,
        )
        self.book_c9.academic_classes.add(self.class9)

    def test_no_param_returns_all_published_books_including_unassigned(self):
        res = self.client.get('/api/books/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        slugs = [b['slug'] for b in res.data]
        self.assertIn('general-book', slugs)
        self.assertIn('class-9-book', slugs)

    def test_class_param_filters_books_by_academic_class_slug(self):
        res = self.client.get(f'/api/books/?class={self.class9.slug}')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        slugs = [b['slug'] for b in res.data]
        self.assertEqual(slugs, ['class-9-book'])

    def test_books_classes_endpoint_returns_only_classes_with_published_books(self):
        res = self.client.get('/api/books/classes/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        slugs = [c['slug'] for c in res.data]
        self.assertEqual(slugs, [self.class9.slug])

    def test_admin_can_create_and_update_book_academic_classes(self):
        self.client.force_authenticate(user=self.admin)
        res_create = self.client.post(
            '/api/admin/books/products/',
            {
                'slug': 'admin-c10-book',
                'title': 'Admin Class 10 Book',
                'digital_price': '299.00',
                'hardcopy_price': '399.00',
                'pdf_key': 'books/pdfs/c10.pdf',
                'is_published': True,
                'academic_classes': [str(self.class10.id)],
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.data)
        self.assertEqual([str(x) for x in res_create.data['academic_classes']], [str(self.class10.id)])

    def test_dynamic_class_13_auto_link_and_move_on_change(self):
        from apps.academics.models import AcademicClass

        class13 = AcademicClass.objects.create(name='Class 13', slug='class-13', code='c13', order=13)
        book = BookProduct.objects.create(
            slug='class-13-physics',
            title='Physics Mastery - Class XIII',
            digital_price=Decimal('299.00'),
            hardcopy_price=Decimal('399.00'),
            pdf_key='books/pdfs/c13.pdf',
            is_published=True,
        )
        # Auto-linked to Class 13 via post_save
        self.assertEqual(list(book.academic_classes.values_list('id', flat=True)), [class13.id])

        # Changing title moves auto-linked book to Class 9 and replaces old Class 13 link
        book.title = 'Physics Mastery - Class 9'
        book.save()
        self.assertEqual(list(book.academic_classes.values_list('id', flat=True)), [self.class9.id])

        # Admin changing class via API replaces old link with Class 10
        self.client.force_authenticate(user=self.admin)
        res_patch = self.client.patch(
            f'/api/admin/books/products/{book.id}/',
            {'academic_classes': [str(self.class10.id)]},
            format='json',
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK, res_patch.data)
        book.refresh_from_db()
        self.assertEqual(list(book.academic_classes.values_list('id', flat=True)), [self.class10.id])

    def test_false_positive_tokens_do_not_match_classes(self):
        from apps.academics.models import AcademicClass
        from apps.books.class_linking import match_academic_class_for_book

        # Ensure classes 1..5 exist so any accidental parse of C=100, D=500, 2, I=1 would match if unguarded
        for num in (1, 2, 3, 4, 5):
            AcademicClass.objects.get_or_create(
                slug=f'class-{num}',
                defaults={'name': f'Class {num}', 'code': f'c{num}', 'order': num},
            )

        for title in ('Plan C', 'Section D', 'Part 2', 'Vol. I', 'JEE Main 2025'):
            self.assertIsNone(
                match_academic_class_for_book(title, '', AcademicClass.objects.all()),
                f'Should not match: {title}',
            )

    def test_deliberately_unlinked_and_explicit_admin_classes(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Creating via admin API with explicit academic_classes keeps exact classes even if title says Class 9
        res_create = self.client.post(
            '/api/admin/books/products/',
            {
                'slug': 'explicit-class-override',
                'title': 'Class 9 Science Guide',
                'class_label': 'Class IX',
                'digital_price': '199.00',
                'hardcopy_price': '299.00',
                'pdf_key': 'books/pdfs/explicit.pdf',
                'is_published': True,
                'academic_classes': [str(self.class10.id)],
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.data)
        self.assertEqual([str(x) for x in res_create.data['academic_classes']], [str(self.class10.id)])

        # 2. Admin deliberately clears academic_classes -> stays empty even on subsequent save()
        book_id = res_create.data['id']
        res_clear = self.client.patch(
            f'/api/admin/books/products/{book_id}/',
            {'academic_classes': []},
            format='json',
        )
        self.assertEqual(res_clear.status_code, status.HTTP_200_OK, res_clear.data)
        book = BookProduct.objects.get(id=book_id)
        self.assertEqual(list(book.academic_classes.values_list('id', flat=True)), [])

        # Re-saving without changing title/class_label does NOT re-link
        book.is_featured = True
        book.save()
        book.refresh_from_db()
        self.assertEqual(list(book.academic_classes.values_list('id', flat=True)), [])

    def test_dry_run_book_classes_command_is_read_only(self):
        from io import StringIO
        from django.core.management import call_command

        book = BookProduct.objects.create(
            slug='unlinked-dry-run-test',
            title='Foundation Maths',
            class_label='',
            digital_price=Decimal('149.00'),
            hardcopy_price=Decimal('249.00'),
            pdf_key='books/pdfs/dryrun.pdf',
            is_published=True,
        )
        # Rename via queryset update so post_save does not auto-link, simulating a legacy unlinked row
        BookProduct.objects.filter(id=book.id).update(title='Class 10 Dry Run Book')
        book.refresh_from_db()
        self.assertEqual(book.academic_classes.count(), 0)

        out = StringIO()
        call_command('dry_run_book_classes', stdout=out)
        output = out.getvalue()
        self.assertIn('Class 10 Dry Run Book', output)
        self.assertIn('Class 10', output)

        # Must remain unlinked in DB
        book.refresh_from_db()
        self.assertEqual(book.academic_classes.count(), 0)


from rest_framework.test import APITestCase


class BookPackageTests(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.admin = User.objects.create_user(
            username='pkg_admin',
            email='pkg_admin@example.com',
            password='pass',
            role='ADMIN',
            is_staff=True,
        )
        self.student = User.objects.create_user(
            username='pkg_student',
            email='pkg_student@example.com',
            password='pass',
            role='STUDENT',
        )
        from apps.academics.models import AcademicClass
        self.class10 = AcademicClass.objects.create(name='Class 10', slug='class-10', code='c10', order=5)

        self.book1 = BookProduct.objects.create(
            slug='pkg-book-1',
            title='Class 10 Maths PYQ',
            class_label='Class 10',
            digital_price=Decimal('300.00'),
            hardcopy_price=Decimal('400.00'),
            pdf_key='books/pdfs/pkg-book-1.pdf',
            is_published=True,
        )
        self.book2 = BookProduct.objects.create(
            slug='pkg-book-2',
            title='Class 10 Science PYQ',
            class_label='Class 10',
            digital_price=Decimal('200.00'),
            hardcopy_price=Decimal('300.00'),
            pdf_key='books/pdfs/pkg-book-2.pdf',
            is_published=True,
        )
        self.unpublished_book = BookProduct.objects.create(
            slug='pkg-book-draft',
            title='Draft Book',
            class_label='Class 10',
            digital_price=Decimal('500.00'),
            pdf_key='books/pdfs/draft.pdf',
            is_published=False,
        )

    def test_package_price_math_caching_and_edge_cases(self):
        from apps.books.models import BookPackage, BookPackageItem
        pkg = BookPackage.objects.create(
            slug='class-10-combo',
            title='Class 10 Combo',
            description='All Class 10 PYQs',
            package_price=Decimal('350.00'),
            is_published=True,
            includes=['Maths PYQ', 'Science PYQ'],
        )
        BookPackageItem.objects.create(package=pkg, book=self.book1, position=0)
        BookPackageItem.objects.create(package=pkg, book=self.book2, position=1)
        BookPackageItem.objects.create(package=pkg, book=self.unpublished_book, position=2)

        res = self.client.get('/api/books/packages/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        row = res.data[0]
        # Unpublished book excluded: 300 + 200 = 500
        self.assertEqual(row['original_total'], '500.00')
        self.assertEqual(row['savings_amount'], '150.00')
        self.assertEqual(row['savings_percent'], 30)
        self.assertEqual(row['book_count'], 2)
        for b in row['books']:
            self.assertNotIn('pdf_key', b)

        # Deleting a book inside a package is blocked by PROTECT
        from django.db.models.deletion import ProtectedError
        with self.assertRaises(ProtectedError):
            self.book1.delete()

        # Publishing a second request uses cache until invalidated
        res_detail = self.client.get('/api/books/packages/class-10-combo/')
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data['book_count'], 2)

    @patch('apps.books.views.get_razorpay_client')
    @patch('apps.books.views.get_razorpay_keys', return_value=('rzp_test_id', 'rzp_test_secret'))
    @patch('apps.books.views.get_book_download_url', side_effect=lambda key, expiration_seconds=600: f'https://signed.r2/{key}')
    def test_package_order_snapshot_entitlements_and_downloads(self, mock_dl, mock_keys, mock_rzp):
        import hmac, hashlib
        from unittest.mock import MagicMock
        from apps.books.models import BookPackage, BookPackageItem, BookOrder, BookOrderEntitlement

        pkg = BookPackage.objects.create(
            slug='class-10-bundle',
            title='Class 10 Bundle',
            package_price=Decimal('400.00'),
            gst_percent=Decimal('18.00'),
            is_published=True,
        )
        BookPackageItem.objects.create(package=pkg, book=self.book1, position=0)
        BookPackageItem.objects.create(package=pkg, book=self.book2, position=1)

        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_pkg_123'}
        mock_client.payment.fetch.return_value = {'status': 'captured', 'amount': 47200}
        mock_rzp.return_value = mock_client

        # Client tries to pass bogus price; server ignores it and computes 400 + 18% GST = 472.00 = 47200 paise
        res = self.client.post(
            '/api/books/orders/',
            {
                'package_slug': 'class-10-bundle',
                'academic_class_id': str(self.class10.id),
                'format': 'DIGITAL',
                'buyer_name': 'Aarav',
                'buyer_phone': '9876543210',
                'buyer_email': 'aarav@example.com',
                'base_amount': '1.00',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['amount_paise'], 47200)

        order = BookOrder.objects.get(public_id=res.data['order_public_id'])
        self.assertEqual(order.package_price_snapshot, Decimal('400.00'))
        self.assertEqual(len(order.package_books_snapshot), 2)

        # Later admin edits package & book prices -> old order snapshot & total unchanged
        pkg.package_price = Decimal('999.00')
        pkg.save()
        self.book1.digital_price = Decimal('999.00')
        self.book1.save()
        order.refresh_from_db()
        self.assertEqual(order.package_price_snapshot, Decimal('400.00'))
        self.assertEqual(order.total_amount_paise, 47200)
        self.assertEqual(order.package_books_snapshot[0]['digital_price'], '300.00')

        # Verify payment -> grants entitlements for both books
        sig = hmac.new(b'rzp_test_secret', b'order_pkg_123|pay_pkg_123', hashlib.sha256).hexdigest()
        res_verify = self.client.post(
            '/api/books/orders/verify/',
            {
                'razorpay_order_id': 'order_pkg_123',
                'razorpay_payment_id': 'pay_pkg_123',
                'razorpay_signature': sig,
            },
            format='json',
        )
        self.assertEqual(res_verify.status_code, status.HTTP_200_OK, res_verify.data)
        token = res_verify.data['download_token']
        self.assertTrue(token)
        self.assertEqual(BookOrderEntitlement.objects.filter(order=order).count(), 2)

        # Idempotent second verify call does not duplicate entitlements
        res_verify2 = self.client.post(
            '/api/books/orders/verify/',
            {
                'razorpay_order_id': 'order_pkg_123',
                'razorpay_payment_id': 'pay_pkg_123',
                'razorpay_signature': sig,
            },
            format='json',
        )
        self.assertEqual(res_verify2.status_code, status.HTTP_200_OK)
        self.assertEqual(BookOrderEntitlement.objects.filter(order=order).count(), 2)

        # Download each book individually using ?book=<slug>
        dl1 = self.client.get(
            f"/api/books/orders/{order.public_id}/download/?token={token}&book=pkg-book-1&format=json"
        )
        self.assertEqual(dl1.status_code, status.HTTP_200_OK)
        self.assertEqual(dl1.data['download_url'], 'https://signed.r2/books/pdfs/pkg-book-1.pdf')

        dl2 = self.client.get(
            f"/api/books/orders/{order.public_id}/download/?token={token}&book=pkg-book-2&format=json"
        )
        self.assertEqual(dl2.status_code, status.HTTP_200_OK)
        self.assertEqual(dl2.data['download_url'], 'https://signed.r2/books/pdfs/pkg-book-2.pdf')

    def test_admin_package_permissions_and_inline_book_creation(self):
        # Student forbidden
        self.client.force_authenticate(user=self.student)
        res_forbidden = self.client.post('/api/admin/books/packages/', {}, format='json')
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Admin creates package + new inline book in one transaction; new book auto-links to Class 10
        self.client.force_authenticate(user=self.admin)
        res_create = self.client.post(
            '/api/admin/books/packages/',
            {
                'slug': 'inline-combo',
                'title': 'Inline Combo Pack',
                'package_price': '450.00',
                'is_published': True,
                'includes': ['Book 1', 'New Inline Book'],
                'book_ids': [str(self.book1.id)],
                'new_books': [
                    {
                        'slug': 'inline-class-10-physics',
                        'title': 'Physics Mastery - Class 10',
                        'class_label': 'Class 10',
                        'digital_price': '300.00',
                        'pdf_key': 'books/pdfs/inline-physics.pdf',
                    }
                ],
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.data)
        self.assertEqual(res_create.data['original_total'], '600.00')
        self.assertEqual(res_create.data['savings_percent'], 25)

        created_book = BookProduct.objects.get(slug='inline-class-10-physics')
        self.assertEqual(list(created_book.academic_classes.values_list('id', flat=True)), [self.class10.id])

    @override_settings(R2_PUBLIC_URL='https://pub-test.r2.dev')
    @patch('storage.service.storage_service.provider.generate_presigned_url', return_value='https://upload.r2.test/put')
    def test_presign_upload_image_returns_full_public_url(self, mock_presign):
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            '/api/admin/books/packages/presign-upload/',
            {
                'kind': 'IMAGE',
                'filename': 'package-cover.jpg',
                'content_type': 'image/jpeg',
                'size_bytes': 12345,
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(res.data['key'].startswith('images/books/'))
        self.assertTrue(res.data['public_url'].startswith('https://pub-test.r2.dev/images/books/'))
        mock_presign.assert_called_once()

    @override_settings(R2_PUBLIC_URL='https://pub-test.r2.dev')
    def test_package_serializers_normalize_bare_cover_key(self):
        from apps.books.models import BookPackage
        from apps.books.serializers import BookPackageAdminSerializer, BookPackagePublicSerializer

        pkg = BookPackage.objects.create(
            slug='cover-key-pack',
            title='Cover Key Pack',
            package_price=Decimal('399.00'),
            cover_key='images/books/pkg-cover.webp',
            is_published=True,
        )
        self.assertEqual(
            BookPackageAdminSerializer(pkg).data['cover_image'],
            'https://pub-test.r2.dev/images/books/pkg-cover.webp',
        )
        self.assertEqual(
            BookPackagePublicSerializer(pkg).data['cover_image'],
            'https://pub-test.r2.dev/images/books/pkg-cover.webp',
        )


class LandingShowcaseTests(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        from django.contrib.auth import get_user_model
        from apps.books.models import BookPackage, BookPackageItem

        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='showcase_admin', email='showcase_admin@example.com', password='pw', role='ADMIN', is_staff=True
        )
        self.student = User.objects.create_user(
            username='showcase_student', email='showcase_student@example.com', password='pw', role='STUDENT'
        )

        self.b1 = BookProduct.objects.create(
            slug='sc-book-1',
            title='Showcase Book 1',
            digital_price=Decimal('200.00'),
            pdf_key='books/pdfs/sc-1.pdf',
            is_published=True,
        )
        self.b2 = BookProduct.objects.create(
            slug='sc-book-2',
            title='Showcase Book 2',
            digital_price=Decimal('300.00'),
            pdf_key='books/pdfs/sc-2.pdf',
            is_published=True,
        )
        self.b3 = BookProduct.objects.create(
            slug='sc-book-3',
            title='Showcase Book 3',
            digital_price=Decimal('400.00'),
            pdf_key='books/pdfs/sc-3.pdf',
            is_published=True,
        )

        self.pkg1 = BookPackage.objects.create(
            slug='sc-pack-1', title='Pack 1', package_price=Decimal('180.00'), is_published=True, includes=['B1']
        )
        BookPackageItem.objects.create(package=self.pkg1, book=self.b1, position=0)

        self.pkg2 = BookPackage.objects.create(
            slug='sc-pack-2', title='Pack 2', package_price=Decimal('260.00'), is_published=True, includes=['B2']
        )
        BookPackageItem.objects.create(package=self.pkg2, book=self.b2, position=0)

        self.pkg3 = BookPackage.objects.create(
            slug='sc-pack-3', title='Pack 3', package_price=Decimal('350.00'), is_published=True, includes=['B3']
        )
        BookPackageItem.objects.create(package=self.pkg3, book=self.b3, position=0)

    def test_admin_permissions_enforced(self):
        # Unauthenticated -> 401
        self.assertEqual(
            self.client.get('/api/admin/books/landing-showcase/settings/').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        # Student -> 403
        self.client.force_authenticate(user=self.student)
        self.assertEqual(
            self.client.get('/api/admin/books/landing-showcase/settings/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post('/api/admin/books/landing-showcase/items/', {'package_id': str(self.pkg1.id)}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_empty_state_and_ordering_1_to_n(self):
        # Empty state initially
        pub_empty = self.client.get('/api/books/landing-showcase/')
        self.assertEqual(pub_empty.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_empty.data['packages'], [])

        self.client.force_authenticate(user=self.admin)
        # Adding packages auto-assigns 1, 2, 3
        r1 = self.client.post('/api/admin/books/landing-showcase/items/', {'package_id': str(self.pkg1.id)}, format='json')
        r2 = self.client.post('/api/admin/books/landing-showcase/items/', {'package_id': str(self.pkg2.id)}, format='json')
        r3 = self.client.post('/api/admin/books/landing-showcase/items/', {'package_id': str(self.pkg3.id)}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r3.status_code, status.HTTP_201_CREATED)
        self.assertEqual([it['position'] for it in r3.data['items']], [1, 2, 3])

        id1 = r1.data['item']['id']
        id2 = r2.data['item']['id']
        id3 = r3.data['item']['id']

        # Move item 3 to position 1 -> [id3, id1, id2] with positions [1, 2, 3]
        move_res = self.client.post(f'/api/admin/books/landing-showcase/items/{id3}/move/', {'position': 1}, format='json')
        self.assertEqual(move_res.status_code, status.HTTP_200_OK)
        self.assertEqual([it['id'] for it in move_res.data['items']], [id3, id1, id2])
        self.assertEqual([it['position'] for it in move_res.data['items']], [1, 2, 3])

        # Invalid out-of-bounds move -> 400
        bad_move = self.client.post(f'/api/admin/books/landing-showcase/items/{id3}/move/', {'position': 9}, format='json')
        self.assertEqual(bad_move.status_code, status.HTTP_400_BAD_REQUEST)

        # Bulk reorder -> [id2, id3, id1]
        reorder_res = self.client.post(
            '/api/admin/books/landing-showcase/items/reorder/',
            {'ordered_ids': [id2, id3, id1]},
            format='json',
        )
        self.assertEqual(reorder_res.status_code, status.HTTP_200_OK)
        self.assertEqual([it['id'] for it in reorder_res.data['items']], [id2, id3, id1])
        self.assertEqual([it['position'] for it in reorder_res.data['items']], [1, 2, 3])

        # Delete middle item -> remaining renumbered 1..2 with no gaps
        del_res = self.client.delete(f'/api/admin/books/landing-showcase/items/{id3}/')
        self.assertEqual(del_res.status_code, status.HTTP_200_OK)
        self.assertEqual([it['id'] for it in del_res.data['items']], [id2, id1])
        self.assertEqual([it['position'] for it in del_res.data['items']], [1, 2])

        # Public endpoint reflects exact admin order
        pub_res = self.client.get('/api/books/landing-showcase/')
        self.assertEqual([p['slug'] for p in pub_res.data['packages']], ['sc-pack-2', 'sc-pack-1'])

    def test_auto_hide_and_cache_refresh(self):
        self.client.force_authenticate(user=self.admin)
        self.client.post('/api/admin/books/landing-showcase/items/', {'package_id': str(self.pkg1.id)}, format='json')
        self.client.post('/api/admin/books/landing-showcase/items/', {'package_id': str(self.pkg2.id)}, format='json')

        # Warm public cache
        pub1 = self.client.get('/api/books/landing-showcase/')
        self.assertEqual([p['slug'] for p in pub1.data['packages']], ['sc-pack-1', 'sc-pack-2'])

        # Unpublish book inside pkg1 -> cache refreshes and pkg1 auto-hides
        self.b1.is_published = False
        self.b1.save()
        pub2 = self.client.get('/api/books/landing-showcase/')
        self.assertEqual([p['slug'] for p in pub2.data['packages']], ['sc-pack-2'])

        # Admin items list flags pkg1 as hidden with reason
        admin_items = self.client.get('/api/admin/books/landing-showcase/items/').data['items']
        self.assertFalse(admin_items[0]['is_visible'])
        self.assertIn('unpublished', admin_items[0]['hidden_reason'].lower())

        # Unpublish pkg2 -> public packages becomes empty
        self.pkg2.is_published = False
        self.pkg2.save()
        pub3 = self.client.get('/api/books/landing-showcase/')
        self.assertEqual(pub3.data['packages'], [])

        # Re-publish book & update settings -> cache refreshes immediately
        self.b1.is_published = True
        self.b1.save()
        self.client.put(
            '/api/admin/books/landing-showcase/settings/',
            {
                'is_enabled': True,
                'badge': 'Curated Bundles',
                'heading': 'Top Packages',
                'description': 'Best bundles',
                'cta_label': 'Explore All',
                'cta_url': '/books',
            },
            format='json',
        )
        pub4 = self.client.get('/api/books/landing-showcase/')
        self.assertEqual(pub4.data['badge'], 'Curated Bundles')
        self.assertEqual([p['slug'] for p in pub4.data['packages']], ['sc-pack-1'])



