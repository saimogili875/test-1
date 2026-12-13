import csv
import io
from datetime import date, timedelta
from openpyxl import load_workbook
from django.core.management import call_command
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import ActivityEvent, StudentProfile, User
from apps.adminpanel.student_export import STUDENT_EXPORT_COLUMNS


class StudentExportAndActivityTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='exp_admin',
            email='exp_admin@example.com',
            password='pass',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.student1 = User.objects.create_user(
            username='stu1',
            email='stu1@example.com',
            password='pass',
            full_name='=CMD() Aarav',
            first_name='Aarav',
            last_name='Sharma',
            phone='9876543210',
            role=User.Role.STUDENT,
        )
        self.profile1, _ = StudentProfile.objects.update_or_create(
            user=self.student1,
            defaults={
                'academic_class': '10',
                'pincode': '011001',
                'date_of_birth': date(2010, 5, 15),
                'parent_name': 'Raj Sharma',
                'parent_phone': '9811112222',
                'consent_analytics': True,
                'hear_about_us': 'YouTube',
            },
        )

        self.student2 = User.objects.create_user(
            username='stu2',
            email='stu2@example.com',
            password='pass',
            full_name='Diya Verma',
            phone='9876500001',
            role=User.Role.STUDENT,
        )
        self.profile2, _ = StudentProfile.objects.update_or_create(
            user=self.student2,
            defaults={
                'academic_class': '12',
                'pincode': '400001',
                'consent_analytics': False,
            },
        )

    def test_permissions_non_admin_forbidden(self):
        self.client.force_authenticate(user=self.student1)
        self.assertEqual(self.client.get('/api/admin/students/export/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/api/admin/students/export-preview/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/api/admin/activity/students/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/api/admin/activity/shortcuts/?kind=books').status_code, status.HTTP_403_FORBIDDEN)

    def test_xlsx_and_csv_export_formatting_and_preview_parity(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Preview matches export columns & class filter
        prev_res = self.client.get('/api/admin/students/export-preview/?class=10')
        self.assertEqual(prev_res.status_code, status.HTTP_200_OK)
        self.assertEqual(prev_res.data['count'], 1)
        self.assertEqual(len(prev_res.data['columns']), len(STUDENT_EXPORT_COLUMNS))
        preview_row = prev_res.data['results'][0]
        self.assertEqual(preview_row['student_code'], self.profile1.student_code)
        self.assertEqual(preview_row['pincode'], '011001')

        # 2. Download Excel and open with openpyxl to verify formatting
        xlsx_res = self.client.get('/api/admin/students/export/?file_format=xlsx&class=10')
        self.assertEqual(xlsx_res.status_code, status.HTTP_200_OK)
        wb = load_workbook(io.BytesIO(xlsx_res.content))
        ws = wb['Students']

        self.assertEqual(ws.freeze_panes, 'A2')
        self.assertTrue(ws.cell(row=1, column=1).font.bold)
        self.assertEqual(ws.page_setup.orientation, ws.ORIENTATION_LANDSCAPE)
        self.assertEqual(ws.page_setup.fitToWidth, 1)
        self.assertTrue(ws.sheet_properties.pageSetUpPr.fitToPage)
        self.assertIsNotNone(ws.auto_filter.ref)

        headers = [ws.cell(row=1, column=i).value for i in range(1, len(STUDENT_EXPORT_COLUMNS) + 1)]
        self.assertEqual(headers, [label for _, label, _ in STUDENT_EXPORT_COLUMNS])

        # Check student_code (col 1), full_name (col 2, formula neutralized), pincode (col 18, TEXT keeping leading 0), DOB (col 19, date)
        code_cell = ws.cell(row=2, column=1)
        self.assertEqual(code_cell.number_format, '@')
        self.assertEqual(code_cell.value, self.profile1.student_code)

        name_cell = ws.cell(row=2, column=2)
        self.assertTrue(str(name_cell.value).startswith("'="))

        pin_idx = next(i for i, (k, _, _) in enumerate(STUDENT_EXPORT_COLUMNS, start=1) if k == 'pincode')
        pin_cell = ws.cell(row=2, column=pin_idx)
        self.assertEqual(pin_cell.number_format, '@')
        self.assertEqual(pin_cell.value, '011001')

        dob_idx = next(i for i, (k, _, _) in enumerate(STUDENT_EXPORT_COLUMNS, start=1) if k == 'date_of_birth')
        dob_cell = ws.cell(row=2, column=dob_idx)
        self.assertEqual(dob_cell.value.date() if hasattr(dob_cell.value, 'date') else dob_cell.value, date(2010, 5, 15))

        # 3. Group by class creates one sheet per class
        grouped_res = self.client.get('/api/admin/students/export/?file_format=xlsx&group_by_class=1')
        self.assertEqual(grouped_res.status_code, status.HTTP_200_OK)
        wb_grouped = load_workbook(io.BytesIO(grouped_res.content))
        self.assertIn('Class 10', wb_grouped.sheetnames)
        self.assertIn('Class 12', wb_grouped.sheetnames)

        # 4. CSV uses utf-8-sig BOM and neutralizes formula injection
        csv_res = self.client.get('/api/admin/students/export/?file_format=csv&class=10')
        self.assertEqual(csv_res.status_code, status.HTTP_200_OK)
        raw_bytes = b''.join(csv_res.streaming_content)
        self.assertTrue(raw_bytes.startswith(b'\xef\xbb\xbf'))
        rows = list(csv.reader(io.StringIO(raw_bytes.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[1][1].startswith("'="))

    def test_activity_ingest_consent_ordering_shortcuts_and_retention(self):
        # 1. Student1 with consent=True ingests events; query string & email stripped
        self.client.force_authenticate(user=self.student1)
        res = self.client.post(
            '/api/auth/activity/batch/',
            {
                'events': [
                    {'event_type': 'BOOK_VIEW', 'path': '/books/class-10?token=secret&email=a@b.com', 'entity_type': 'book', 'entity_id': 'class-10'},
                    {'event_type': 'COURSE_VIEW', 'path': '/courses/jee-2026', 'entity_type': 'course', 'entity_id': 'jee-2026'},
                    {'event_type': 'TEST_START', 'path': '/tests/1', 'entity_type': 'test', 'entity_id': '1'},
                    {'event_type': 'PURCHASE', 'path': '/orders/ord-1', 'entity_type': 'order', 'entity_id': 'ord-1'},
                ]
            },
            format='json',
            HTTP_USER_AGENT='Mozilla/5.0',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['accepted'], 4)
        book_ev = ActivityEvent.objects.get(user=self.student1, event_type='BOOK_VIEW')
        self.assertEqual(book_ev.path, '/books/class-10')

        # 2. Bot UA ignored
        bot_res = self.client.post(
            '/api/auth/activity/batch/',
            {'events': [{'event_type': 'PAGE_VIEW', 'path': '/books'}]},
            format='json',
            HTTP_USER_AGENT='Googlebot/2.1',
        )
        self.assertEqual(bot_res.status_code, status.HTTP_200_OK)
        self.assertEqual(bot_res.data['ignored'], 'bot')

        # 3. Student2 with consent_analytics=False ignored
        self.client.force_authenticate(user=self.student2)
        no_consent = self.client.post(
            '/api/auth/activity/batch/',
            {'events': [{'event_type': 'PAGE_VIEW', 'path': '/books'}]},
            format='json',
            HTTP_USER_AGENT='Mozilla/5.0',
        )
        self.assertEqual(no_consent.status_code, status.HTTP_200_OK)
        self.assertEqual(no_consent.data['ignored'], 'no_consent')

        # 4. Admin ignored
        self.client.force_authenticate(user=self.admin)
        admin_res = self.client.post(
            '/api/auth/activity/batch/',
            {'events': [{'event_type': 'PAGE_VIEW', 'path': '/books'}]},
            format='json',
            HTTP_USER_AGENT='Mozilla/5.0',
        )
        self.assertEqual(admin_res.data['ignored'], 'non_student')

        # 5. Admin student list ordered by student_code ascending
        list_res = self.client.get('/api/admin-panel/activity/students/')
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        codes = [r['student_code'] for r in list_res.data['results']]
        self.assertEqual(codes, sorted(codes))

        # 6. Shortcuts (books, courses, tests, purchases)
        for kind in ('books', 'courses', 'tests', 'purchases'):
            sc_res = self.client.get(f'/api/admin-panel/activity/shortcuts/?kind={kind}')
            self.assertEqual(sc_res.status_code, status.HTTP_200_OK)
            self.assertEqual(len(sc_res.data['results']), 1)
            self.assertEqual(sc_res.data['results'][0]['id'], str(self.student1.id))
            self.assertEqual(sc_res.data['results'][0]['visit_count'], 1)

        # 7. Timeline + Excel export
        tl_res = self.client.get(f'/api/admin-panel/activity/students/{self.student1.id}/timeline/')
        self.assertEqual(tl_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(tl_res.data['timeline']), 4)

        tl_xlsx = self.client.get(f'/api/admin-panel/activity/students/{self.student1.id}/timeline/?export=xlsx')
        self.assertEqual(tl_xlsx.status_code, status.HTTP_200_OK)
        wb_tl = load_workbook(io.BytesIO(tl_xlsx.content))
        self.assertIn('Timeline', wb_tl.sheetnames)

        # 8. Retention command deletes >12-month-old events only
        old_ev = ActivityEvent.objects.create(
            user=self.student1,
            event_type=ActivityEvent.EventType.PAGE_VIEW,
            path='/old',
        )
        ActivityEvent.objects.filter(id=old_ev.id).update(created_at=timezone.now() - timedelta(days=400))
        out = io.StringIO()
        call_command('prune_activity_events', months=12, stdout=out)
        self.assertFalse(ActivityEvent.objects.filter(id=old_ev.id).exists())
        self.assertTrue(ActivityEvent.objects.filter(user=self.student1).exists())
