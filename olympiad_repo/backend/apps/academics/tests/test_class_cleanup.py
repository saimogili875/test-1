import io
import json
import tempfile
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import (
    AcademicClass,
    Chapter,
    Course,
    CourseChapter,
    Lecture,
    Subject,
    get_or_create_academic_class,
)
from apps.accounts.models import User
from apps.coursecontent.models import ContentItem, CourseSection
from apps.materials.models import StudyMaterial
from apps.questions.models import DPP, Question
from apps.tests.models import Test, TestSection


class ClassAuditAndMergeTests(TestCase):
    def setUp(self):
        self.cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='class11', order=11)
        self.junk = AcademicClass.objects.create(name='11th', slug='11th', code='11th', order=99)

        self.course = Course.objects.create(title='JEE Alpha', slug='jee-alpha', price=1000)
        self.course.classes.add(self.junk)

        # Target Physics -> Kinematics
        self.target_physics = Subject.objects.create(academic_class=self.cls11, name='Physics', slug='physics')
        self.target_kinematics = Chapter.objects.create(subject=self.target_physics, name='Kinematics', slug='kinematics')

        # Junk Physics (duplicate) -> Kinematics (duplicate) + Chemistry (unique)
        self.junk_physics = Subject.objects.create(academic_class=self.junk, name='Physics', slug='physics')
        self.junk_kinematics = Chapter.objects.create(subject=self.junk_physics, name='Kinematics', slug='kinematics')
        self.junk_chem = Subject.objects.create(academic_class=self.junk, name='Chemistry', slug='chemistry')
        self.junk_mole = Chapter.objects.create(subject=self.junk_chem, name='Mole Concept', slug='mole-concept')

        self.lecture1 = Lecture.objects.create(chapter=self.junk_kinematics, title='Vectors L1', order=1)
        self.lecture2 = Lecture.objects.create(chapter=self.junk_mole, title='Mole L1', order=1)

        self.question1 = Question.objects.create(
            subject=self.junk_physics,
            chapter=self.junk_kinematics,
            question_text='What is velocity?',
        )
        self.question2 = Question.objects.create(
            subject=self.junk_chem,
            chapter=self.junk_mole,
            question_text='What is 1 mole?',
        )

        self.dpp1 = DPP.objects.create(chapter=self.junk_kinematics, title='Kinematics DPP 1', dpp_number=1)
        self.material1 = StudyMaterial.objects.create(
            subject=self.junk_physics,
            chapter=self.junk_kinematics,
            title='Kinematics Notes',
        )
        self.section = CourseSection.objects.create(course=self.course, title='Week 1', order=1)
        self.content1 = ContentItem.objects.create(
            course=self.course,
            section=self.section,
            subject=self.junk_physics,
            chapter=self.junk_kinematics,
            title='Kinematics Sheet',
        )
        CourseChapter.objects.create(course=self.course, chapter=self.junk_kinematics, order=1)

        self.test_obj = Test.objects.create(title='Test 1', duration_minutes=60, total_marks=100)
        self.test_section = TestSection.objects.create(test=self.test_obj, subject=self.junk_physics, order=1)

    def test_audit_classes_outputs_counts_without_modifying_db(self):
        out = io.StringIO()
        call_command('audit_classes', stdout=out)
        output = out.getvalue()

        self.assertIn('Class 11', output)
        self.assertIn('11th', output)
        self.assertEqual(AcademicClass.objects.count(), 2)

    def test_merge_classes_dry_run_makes_no_changes(self):
        out = io.StringIO()
        call_command('merge_classes', '--from', str(self.junk.id), '--into', str(self.cls11.id), '--dry-run', stdout=out)
        output = out.getvalue()

        self.assertIn('[DRY RUN]', output)
        self.assertTrue(AcademicClass.objects.filter(id=self.junk.id).exists())
        self.assertEqual(self.junk.subjects.count(), 2)
        self.assertEqual(self.cls11.subjects.count(), 1)
        self.assertEqual(self.course.classes.count(), 1)

    def test_merge_classes_repoints_all_links_and_writes_json_log(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / 'merge_log.json'
            out = io.StringIO()
            call_command(
                'merge_classes',
                '--from', str(self.junk.id),
                '--into', str(self.cls11.id),
                '--log-file', str(log_path),
                stdout=out,
            )

            self.assertFalse(AcademicClass.objects.filter(id=self.junk.id).exists())
            self.assertTrue(log_path.exists())

            log_data = json.loads(log_path.read_text(encoding='utf-8'))
            self.assertEqual(log_data['source_class']['name'], '11th')
            self.assertEqual(log_data['target_class']['name'], 'Class 11')
            self.assertGreater(len(log_data['changes']), 0)

            # Course re-pointed
            self.assertEqual(list(self.course.classes.values_list('id', flat=True)), [self.cls11.id])

            # Physics merged, Chemistry moved under Class 11
            self.assertEqual(self.cls11.subjects.count(), 2)
            self.junk_chem.refresh_from_db()
            self.assertEqual(self.junk_chem.academic_class_id, self.cls11.id)

            # Lectures, Questions, DPP, Material, ContentItem, TestSection all preserved
            self.lecture1.refresh_from_db()
            self.assertEqual(self.lecture1.chapter_id, self.target_kinematics.id)
            self.lecture2.refresh_from_db()
            self.assertEqual(self.lecture2.chapter_id, self.junk_mole.id)

            self.question1.refresh_from_db()
            self.assertEqual(self.question1.subject_id, self.target_physics.id)
            self.assertEqual(self.question1.chapter_id, self.target_kinematics.id)

            self.dpp1.refresh_from_db()
            self.assertEqual(self.dpp1.chapter_id, self.target_kinematics.id)

            self.material1.refresh_from_db()
            self.assertEqual(self.material1.subject_id, self.target_physics.id)
            self.assertEqual(self.material1.chapter_id, self.target_kinematics.id)

            self.content1.refresh_from_db()
            self.assertEqual(self.content1.subject_id, self.target_physics.id)
            self.assertEqual(self.content1.chapter_id, self.target_kinematics.id)

            self.test_section.refresh_from_db()
            self.assertEqual(self.test_section.subject_id, self.target_physics.id)

    def test_merge_classes_refuses_when_dpp_number_conflicts(self):
        DPP.objects.create(chapter=self.target_kinematics, title='Target DPP 1', dpp_number=1)

        with self.assertRaises(CommandError):
            call_command('merge_classes', '--from', str(self.junk.id), '--into', str(self.cls11.id))

        # Transaction rolled back: junk class and all its data still intact
        self.assertTrue(AcademicClass.objects.filter(id=self.junk.id).exists())
        self.assertEqual(DPP.objects.count(), 2)


class AcademicClassValidationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='class_admin',
            email='class_admin@example.com',
            password='password123',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_model_full_clean_rejects_empty_and_overlength_class_names(self):
        for bad_name in ['', 'X' * 51]:
            cls = AcademicClass(name=bad_name, slug='bad', code='bad')
            with self.assertRaises(ValidationError):
                cls.full_clean()

        for good_name in ['Class 10', 'Foundation', 'Dropper']:
            slug_val = good_name.lower().replace(' ', '-')
            good = AcademicClass(name=good_name, slug=slug_val, code=slug_val.replace('-', '')[:20], order=10)
            good.full_clean()

    def test_admin_api_allows_custom_class_name_and_enforces_case_insensitive_uniqueness(self):
        res_empty = self.client.post('/api/admin-panel/classes/', {'name': '   '})
        self.assertEqual(res_empty.status_code, status.HTTP_400_BAD_REQUEST)

        res_custom = self.client.post('/api/admin-panel/classes/', {'name': 'Foundation'})
        self.assertEqual(res_custom.status_code, status.HTTP_201_CREATED, res_custom.data)

        res_ok = self.client.post('/api/admin-panel/classes/', {'name': '  class   10 '})
        self.assertEqual(res_ok.status_code, status.HTTP_201_CREATED, res_ok.data)
        self.assertEqual(res_ok.data['name'], 'Class 10')

        res_dup = self.client.post('/api/admin-panel/classes/', {'name': 'CLASS 10'})
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)
