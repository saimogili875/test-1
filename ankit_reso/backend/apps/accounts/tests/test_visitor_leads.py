import csv
import io
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework import status
from rest_framework.test import APITestCase

from apps.academics.models import AcademicClass
from apps.accounts.models import ActivityEvent, VisitorLead, VisitorLeadSettings
from apps.books.models import BookOrder, BookProduct


class VisitorLeadTests(APITestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='lead_admin', email='lead_admin@example.com', password='pw', role='ADMIN', is_staff=True
        )
        self.student = User.objects.create_user(
            username='lead_student', email='lead_student@example.com', password='pw', role='STUDENT'
        )
        self.cls10 = AcademicClass.objects.create(name='Class 10', slug='class-10', code='class10', order=1)

    def test_validation_honeypot_and_dedupe(self):
        # Invalid phone -> 400
        bad_phone = self.client.post(
            '/api/leads/',
            {
                'name': 'Riya',
                'phone': '12345',
                'email': 'riya@example.com',
                'consent_given': True,
            },
            format='json',
        )
        self.assertEqual(bad_phone.status_code, status.HTTP_400_BAD_REQUEST)

        # Missing consent -> 400
        no_consent = self.client.post(
            '/api/leads/',
            {
                'name': 'Riya',
                'phone': '9876543210',
                'email': 'riya@example.com',
                'consent_given': False,
            },
            format='json',
        )
        self.assertEqual(no_consent.status_code, status.HTTP_400_BAD_REQUEST)

        # Honeypot filled -> accepted silently, nothing stored
        hp = self.client.post(
            '/api/leads/',
            {
                'name': 'Bot',
                'phone': '9876543210',
                'email': 'bot@example.com',
                'consent_given': True,
                'website': 'https://spam.example.com',
            },
            format='json',
        )
        self.assertEqual(hp.status_code, status.HTTP_201_CREATED)
        self.assertFalse(hp.data['captured'])
        self.assertEqual(VisitorLead.objects.count(), 0)

        # Valid submission with +91 prefix -> normalized & saved
        ok = self.client.post(
            '/api/leads/',
            {
                'name': 'Riya Sharma',
                'phone': '+91 98765-43210',
                'email': 'RIYA@Example.com',
                'academic_class_id': str(self.cls10.id),
                'city': 'Kolkata',
                'interest': 'Courses',
                'consent_given': True,
                'visitor_id': 'vid-riya-1',
                'source_page': '/courses',
                'utm_source': 'google',
            },
            format='json',
        )
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED, ok.data)
        self.assertTrue(ok.data['captured'])
        self.assertFalse(ok.data['deduped'])
        self.assertEqual(VisitorLead.objects.count(), 1)
        lead = VisitorLead.objects.first()
        self.assertEqual(lead.phone, '9876543210')
        self.assertEqual(lead.email, 'riya@example.com')
        self.assertIsNotNone(lead.consent_at)

        # Dedupe by same phone/email updates existing lead
        dedupe = self.client.post(
            '/api/leads/',
            {
                'name': 'Riya S.',
                'phone': '9876543210',
                'email': 'riya@example.com',
                'city': 'Delhi',
                'interest': 'Both',
                'consent_given': True,
                'visitor_id': 'vid-riya-1',
            },
            format='json',
        )
        self.assertEqual(dedupe.status_code, status.HTTP_201_CREATED)
        self.assertTrue(dedupe.data['deduped'])
        self.assertEqual(VisitorLead.objects.count(), 1)
        lead.refresh_from_db()
        self.assertEqual(lead.city, 'Delhi')
        self.assertEqual(lead.interest, 'Both')

    def test_throttle_per_visitor(self):
        for i in range(5):
            res = self.client.post(
                '/api/leads/',
                {
                    'name': f'Lead {i}',
                    'phone': f'987654321{i}',
                    'email': f'lead{i}@example.com',
                    'consent_given': True,
                    'visitor_id': 'vid-spammer',
                },
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # 6th request within 1 minute for same visitor_id -> 429
        throttled = self.client.post(
            '/api/leads/',
            {
                'name': 'Lead 6',
                'phone': '9876543219',
                'email': 'lead6@example.com',
                'consent_given': True,
                'visitor_id': 'vid-spammer',
            },
            format='json',
        )
        self.assertEqual(throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_linking_to_user_book_order_and_activity_timeline(self):
        lead = VisitorLead.objects.create(
            name='Aarav',
            phone='9811122233',
            email='aarav.lead@example.com',
            city='Mumbai',
            interest='Books',
            consent_given=True,
            consent_at=timezone.now(),
            visitor_id='vid-aarav-99',
        )
        ActivityEvent.objects.create(
            visitor_id='vid-aarav-99',
            event_type=ActivityEvent.EventType.BOOK_VIEW,
            path='/books/math-10',
        )

        # 1) User signs up / saves with matching email -> links converted_user
        User = get_user_model()
        new_user = User.objects.create_user(
            username='aarav_new',
            email='aarav.lead@example.com',
            password='pw',
            role='STUDENT',
        )
        lead.refresh_from_db()
        self.assertEqual(lead.converted_user_id, new_user.id)

        # 2) BookOrder created with matching phone -> links converted_order
        book = BookProduct.objects.create(
            slug='lead-book', title='Lead Book', digital_price=Decimal('299.00'), is_published=True
        )
        order = BookOrder.objects.create(
            product=book,
            format=BookOrder.Format.DIGITAL,
            buyer_name='Aarav',
            buyer_phone='9811122233',
            buyer_email='aarav.lead@example.com',
            base_amount=Decimal('299.00'),
            gst_amount=Decimal('53.82'),
            total_amount_paise=35282,
            visitor_id='vid-aarav-99',
        )
        lead.refresh_from_db()
        self.assertEqual(lead.converted_order_id, order.id)

        # 3) Admin detail returns linked timeline
        self.client.force_authenticate(user=self.admin)
        detail = self.client.get(f'/api/admin-panel/leads/{lead.id}/')
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(len(detail.data['timeline']), 1)
        self.assertEqual(detail.data['timeline'][0]['path'], '/books/math-10')

    def test_admin_permissions_export_equals_preview_and_privacy_deletion(self):
        # Student cannot access admin leads
        self.client.force_authenticate(user=self.student)
        self.assertEqual(self.client.get('/api/admin-panel/leads/').status_code, status.HTTP_403_FORBIDDEN)

        lead = VisitorLead.objects.create(
            name='=cmd|calc',
            phone='9822233344',
            email='formula@example.com',
            city='Pune',
            interest='Books',
            consent_given=True,
            consent_at=timezone.now(),
        )

        self.client.force_authenticate(user=self.admin)
        preview = self.client.get('/api/admin-panel/leads/?interest=Books')
        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(len(preview.data['results']), 1)

        csv_resp = self.client.get('/api/admin-panel/leads/export/?interest=Books&export_format=csv')
        self.assertEqual(csv_resp.status_code, status.HTTP_200_OK)
        text = csv_resp.content.decode('utf-8-sig')
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "'=cmd|calc")
        self.assertEqual(rows[1][1], '9822233344')

        xlsx_resp = self.client.get('/api/admin-panel/leads/export/?interest=Books&export_format=xlsx')
        self.assertEqual(xlsx_resp.status_code, status.HTTP_200_OK)
        wb = load_workbook(io.BytesIO(xlsx_resp.content))
        ws = wb.active
        self.assertEqual(ws.max_row, 2)
        self.assertEqual(ws.cell(row=2, column=1).value, "'=cmd|calc")
        self.assertEqual(ws.cell(row=2, column=2).number_format, '@')

        # Privacy deletion by phone
        self.client.force_authenticate(user=None)
        del_req = self.client.post('/api/leads/delete-request/', {'phone': '9822233344'}, format='json')
        self.assertEqual(del_req.status_code, status.HTTP_200_OK)
        self.assertEqual(del_req.data['deleted'], 1)
        self.assertEqual(VisitorLead.objects.count(), 0)

        # Retention purge
        old_lead = VisitorLead.objects.create(
            name='Old Lead',
            phone='9833344455',
            email='old@example.com',
            consent_given=True,
            last_seen=timezone.now() - timedelta(days=400),
        )
        self.assertTrue(VisitorLead.objects.filter(id=old_lead.id).exists())
        self.client.force_authenticate(user=self.admin)
        purge = self.client.post('/api/admin-panel/leads/purge-expired/', {}, format='json')
        self.assertEqual(purge.status_code, status.HTTP_200_OK)
        self.assertEqual(purge.data['deleted'], 1)
