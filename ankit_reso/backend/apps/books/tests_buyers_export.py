import csv
import io
from decimal import Decimal
from unittest.mock import MagicMock, patch
from openpyxl import load_workbook
from rest_framework import status
from rest_framework.test import APITestCase

from apps.academics.models import AcademicClass
from apps.accounts.models import ActivityEvent, StudentProfile, User
from apps.books.buyer_export import BOOK_BUYER_EXPORT_COLUMNS
from apps.books.models import BookOrder, BookProduct


class BookBuyersExportAndGuestActivityTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='buyer_admin',
            email='buyer_admin@example.com',
            password='pass',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.student = User.objects.create_user(
            username='buyer_student',
            email='samebuyer@example.com',
            password='pass',
            full_name='Riya Kapoor',
            phone='9876543210',
            role=User.Role.STUDENT,
        )
        self.profile, _ = StudentProfile.objects.update_or_create(
            user=self.student,
            defaults={'academic_class': '10'},
        )
        self.class10 = AcademicClass.objects.create(name='Class 10', slug='class-10', code='c10', order=5)
        self.book = BookProduct.objects.create(
            slug='buyer-test-book',
            title='Class 10 Maths Guide',
            digital_price=Decimal('299.00'),
            hardcopy_price=Decimal('399.00'),
            pdf_key='books/pdfs/buyer-test.pdf',
            is_published=True,
        )

    @patch('apps.books.views.get_razorpay_client')
    @patch('apps.books.views.get_razorpay_keys', return_value=('rzp_test_id', 'rzp_test_secret'))
    def test_checkout_requires_class_normalizes_and_links_guest_visitor(self, mock_keys, mock_rzp):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_cls_1'}
        mock_rzp.return_value = mock_client

        # 1. Missing academic_class_id fails validation
        bad_res = self.client.post(
            '/api/books/orders/',
            {
                'product_slug': 'buyer-test-book',
                'format': 'DIGITAL',
                'buyer_name': 'Guest User',
                'buyer_phone': '9876543210',
                'buyer_email': 'Guest@Example.com',
            },
            format='json',
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('academic_class_id', bad_res.data)

        # 2. Guest logs anonymous page views with visitor_id cookie
        guest_res = self.client.post(
            '/api/auth/activity/guest-batch/',
            {
                'visitor_id': 'vis-abc-123',
                'events': [
                    {'event_type': 'BOOK_VIEW', 'path': '/books/buyer-test-book?utm=test', 'entity_type': 'book', 'entity_id': 'buyer-test-book'}
                ],
            },
            format='json',
            HTTP_USER_AGENT='Mozilla/5.0',
        )
        self.assertEqual(guest_res.status_code, status.HTTP_201_CREATED)

        # 3. Checkout with academic_class_id + visitor_id saves buyer_class & links visitor events
        ok_res = self.client.post(
            '/api/books/orders/',
            {
                'product_slug': 'buyer-test-book',
                'academic_class_id': str(self.class10.id),
                'visitor_id': 'vis-abc-123',
                'format': 'DIGITAL',
                'buyer_name': 'Riya Kapoor',
                'buyer_phone': '09876543210',
                'buyer_email': '  SameBuyer@Example.com ',
            },
            format='json',
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED, ok_res.data)

        order = BookOrder.objects.get(public_id=ok_res.data['order_public_id'])
        self.assertEqual(order.academic_class_id, self.class10.id)
        self.assertEqual(order.buyer_class, 'Class 10')
        self.assertEqual(order.buyer_phone, '+919876543210')
        self.assertEqual(order.buyer_email, 'samebuyer@example.com')

        ev = ActivityEvent.objects.get(visitor_id='vis-abc-123')
        self.assertEqual(ev.order_public_id, order.public_id)
        self.assertEqual(ev.path, '/books/buyer-test-book')

        # 4. Linked guest event shows up in student's admin Activity timeline
        self.client.force_authenticate(user=self.admin)
        tl_res = self.client.get(f'/api/admin-panel/activity/students/{self.student.id}/timeline/')
        self.assertEqual(tl_res.status_code, status.HTTP_200_OK)
        self.assertTrue(any(item['detail'] == '/books/buyer-test-book' for item in tl_res.data['timeline']))

    def test_buyers_export_preview_parity_xlsx_csv_unified_and_legacy_orders(self):
        # Legacy order with academic_class=None
        BookOrder.objects.create(
            product=self.book,
            format=BookOrder.Format.HARDCOPY,
            buyer_name='=SUM(1,2) Legacy Guest',
            buyer_phone='+919876543210',
            buyer_email='samebuyer@example.com',
            shipping_address='12 MG Road',
            city='Jaipur',
            state='RJ',
            pincode='011001',
            base_amount=Decimal('399.00'),
            gst_amount=Decimal('71.82'),
            total_amount_paise=47082,
            razorpay_order_id='rzp_legacy_1',
            status=BookOrder.Status.PAID,
        )
        # New logged-in student order with same phone/email & Class 10
        BookOrder.objects.create(
            product=self.book,
            user=self.student,
            academic_class=self.class10,
            buyer_class='Class 10',
            format=BookOrder.Format.DIGITAL,
            buyer_name='Riya Kapoor',
            buyer_phone='+919876543210',
            buyer_email='samebuyer@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            razorpay_order_id='rzp_new_2',
            status=BookOrder.Status.PAID,
        )

        self.client.force_authenticate(user=self.admin)

        # Preview columns == export columns
        prev_res = self.client.get('/api/admin/books/orders/buyers-preview/')
        self.assertEqual(prev_res.status_code, status.HTTP_200_OK)
        self.assertEqual(prev_res.data['count'], 2)
        self.assertEqual(len(prev_res.data['columns']), len(BOOK_BUYER_EXPORT_COLUMNS))

        # Excel export opens cleanly with phones/pincodes as TEXT & formula neutralized
        xlsx_res = self.client.get('/api/admin/books/orders/buyers-export/?file_format=xlsx')
        self.assertEqual(xlsx_res.status_code, status.HTTP_200_OK)
        wb = load_workbook(io.BytesIO(xlsx_res.content))
        ws = wb['Book Buyers']
        self.assertEqual(ws.freeze_panes, 'A2')
        self.assertEqual(ws.page_setup.orientation, ws.ORIENTATION_LANDSCAPE)

        phone_idx = next(i for i, (k, _, _) in enumerate(BOOK_BUYER_EXPORT_COLUMNS, start=1) if k == 'buyer_phone')
        pin_idx = next(i for i, (k, _, _) in enumerate(BOOK_BUYER_EXPORT_COLUMNS, start=1) if k == 'pincode')
        self.assertEqual(ws.cell(row=2, column=phone_idx).number_format, '@')
        self.assertEqual(ws.cell(row=3, column=pin_idx).number_format, '@')
        self.assertEqual(ws.cell(row=3, column=pin_idx).value, '011001')
        self.assertTrue(str(ws.cell(row=3, column=1).value).startswith("'="))

        # CSV utf-8-sig
        csv_res = self.client.get('/api/admin/books/orders/buyers-export/?file_format=csv')
        raw = b''.join(csv_res.streaming_content)
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
        csv_rows = list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
        self.assertEqual(len(csv_rows), 3)

        # Unified buyers merges guest + logged-in orders into 1 buyer
        uni_res = self.client.get('/api/admin/books/orders/unified-buyers/')
        self.assertEqual(uni_res.status_code, status.HTTP_200_OK)
        self.assertEqual(uni_res.data['count'], 1)
        buyer = uni_res.data['results'][0]
        self.assertEqual(buyer['total_orders'], 2)
        self.assertEqual(buyer['account_type'], 'Student')
        self.assertEqual(buyer['student_code'], self.profile.student_code)
