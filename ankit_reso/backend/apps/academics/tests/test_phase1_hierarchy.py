import logging
import uuid
from datetime import timedelta
from django.apps import apps as django_apps
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.academics.models import (
    AcademicClass,
    Chapter,
    Course,
    CourseChapter,
    Enrollment,
    Exam,
    Lecture,
    Subject,
    get_or_create_academic_class,
    get_or_create_chapter,
    get_or_create_subject,
)
from apps.content.models import ScheduleEvent, Video
from apps.coursecontent.models import Asset, ContentItem, CourseSection
from apps.questions.models import DPP
from apps.tests.models import Test


class Phase1HierarchyAndCourseScopingTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username='p1_admin',
            email='p1_admin@example.com',
            password='AdminPassword123!',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.student_a = User.objects.create_user(
            username='p1_stud_a',
            email='p1_stud_a@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.student_b = User.objects.create_user(
            username='p1_stud_b',
            email='p1_stud_b@example.com',
            password='Password123!',
            role=User.Role.STUDENT,
        )

        self.exam_jee = Exam.objects.create(name='JEE Main Tag', slug='jee-main-tag')
        self.class_11, _ = get_or_create_academic_class('Class 11', order=11)
        self.class_12, _ = get_or_create_academic_class('Class 12', order=12)

        self.maths_11, _ = get_or_create_subject(self.class_11, 'Maths')
        self.phys_11, _ = get_or_create_subject(self.class_11, 'Physics')
        self.chap_trig, _ = get_or_create_chapter(self.maths_11, 'Trigonometry')
        self.chap_kin, _ = get_or_create_chapter(self.phys_11, 'Kinematics')

        self.course_alpha = Course.objects.create(
            title='Alpha JEE Batch',
            slug=f'alpha-{uuid.uuid4().hex[:6]}',
            exam=self.exam_jee,
            is_published=True,
        )
        self.course_alpha.classes.add(self.class_11)
        self.course_alpha.subjects.add(self.maths_11)
        CourseChapter.objects.create(course=self.course_alpha, chapter=self.chap_trig, order=1)

        self.course_beta = Course.objects.create(
            title='Beta Physics Only',
            slug=f'beta-{uuid.uuid4().hex[:6]}',
            is_published=True,
        )
        self.course_beta.classes.add(self.class_11)
        self.course_beta.subjects.add(self.phys_11)
        CourseChapter.objects.create(course=self.course_beta, chapter=self.chap_kin, order=1)

        Enrollment.objects.create(user=self.student_a, course=self.course_alpha, status='ACTIVE')

    def test_get_or_create_helpers_prevent_duplicates(self):
        c1, created1 = get_or_create_academic_class('Class 11')
        c2, created2 = get_or_create_academic_class('  class   11 ')
        self.assertFalse(created1)
        self.assertFalse(created2)
        self.assertEqual(c1.id, self.class_11.id)
        self.assertEqual(c2.id, self.class_11.id)

        s1, screated = get_or_create_subject(self.class_11, 'maths')
        self.assertFalse(screated)
        self.assertEqual(s1.id, self.maths_11.id)

        ch1, chcreated = get_or_create_chapter(self.maths_11, 'TRIGONOMETRY')
        self.assertFalse(chcreated)
        self.assertEqual(ch1.id, self.chap_trig.id)

    def test_course_workspace_tree_and_inline_creation(self):
        self.client.force_authenticate(user=self.admin)

        # Inline add existing subject ("Maths" in Class 11) via course action never duplicates
        res_subj = self.client.post(f'/api/admin-panel/courses/{self.course_alpha.id}/add-subject/', {
            'academic_class': str(self.class_11.id),
            'name': 'maths',
        }, format='json')
        self.assertEqual(res_subj.status_code, status.HTTP_200_OK)
        self.assertFalse(res_subj.data['created'])
        self.assertEqual(str(res_subj.data['id']), str(self.maths_11.id))

        # Inline add new chapter "Matrices" under Maths
        res_chap = self.client.post(f'/api/admin-panel/courses/{self.course_alpha.id}/add-chapter/', {
            'subject': self.maths_11.id,
            'name': 'Matrices',
        }, format='json')
        self.assertEqual(res_chap.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res_chap.data['created'])

        # Attach 1 Module, 1 Lecture, 1 DPP, 1 Short Note to (course_alpha, chap_trig)
        mod_sec = CourseSection.objects.create(course=self.course_alpha, section_type='MODULES', title='Modules')
        sn_sec = CourseSection.objects.create(course=self.course_alpha, section_type='SHORT_NOTES', title='Short Notes')
        pdf_asset = Asset.objects.create(kind='PDF', r2_key='assets/trig_mod.pdf', original_filename='trig_mod.pdf', size_bytes=1024, content_type='application/pdf')
        ContentItem.objects.create(course=self.course_alpha, section=mod_sec, subject=self.maths_11, chapter=self.chap_trig, title='Trig Module 1', pdf_asset=pdf_asset)
        ContentItem.objects.create(course=self.course_alpha, section=sn_sec, subject=self.maths_11, chapter=self.chap_trig, title='Trig Formula Sheet', pdf_asset=pdf_asset)
        vid = Video.objects.create(title='Trig Video', video_source_type='YOUTUBE', youtube_video_id='dQw4w9WgXcQ')
        Lecture.objects.create(course=self.course_alpha, chapter=self.chap_trig, title='Trig Lec 1', slug='trig-lec-1', video=vid)
        DPP.objects.create(course=self.course_alpha, chapter=self.chap_trig, dpp_number=1, title='Trig DPP 1')

        # Course tree shows ONLY course_alpha's subjects and chapters (not Beta's Physics/Kinematics)
        res_tree = self.client.get(f'/api/admin-panel/courses/{self.course_alpha.id}/tree/')
        self.assertEqual(res_tree.status_code, status.HTTP_200_OK)
        cls_nodes = res_tree.data['classes']
        self.assertEqual(len(cls_nodes), 1)
        subj_names = [s['name'] for s in cls_nodes[0]['subjects']]
        self.assertEqual(subj_names, ['Maths'])
        chaps = cls_nodes[0]['subjects'][0]['chapters']
        chap_names = {c['name']: c['counts'] for c in chaps}
        self.assertIn('Trigonometry', chap_names)
        self.assertIn('Matrices', chap_names)
        self.assertNotIn('Kinematics', chap_names)
        self.assertEqual(chap_names['Trigonometry'], {'modules': 1, 'lectures': 1, 'dpps': 1, 'short_notes': 1})

    def test_course_scoped_dpp_number_isolated_per_course(self):
        # Two different courses can both have DPP #1 under the same shared Chapter
        d1 = DPP.objects.create(course=self.course_alpha, chapter=self.chap_trig, dpp_number=1, title='Alpha Trig DPP 1')
        d2 = DPP.objects.create(course=self.course_beta, chapter=self.chap_trig, dpp_number=1, title='Beta Trig DPP 1')
        self.assertNotEqual(d1.id, d2.id)

    def test_test_audience_and_time_window_enforcement(self):
        now = timezone.now()
        t_all = Test.objects.create(
            title='Open All Test',
            audience=Test.Audience.ALL_LOGGED_IN,
            is_published=True,
        )
        t_course = Test.objects.create(
            title='Alpha Course Only Exam',
            audience=Test.Audience.SELECTED_COURSES,
            is_published=True,
        )
        t_course.audience_courses.add(self.course_alpha)

        t_student = Test.objects.create(
            title='Student B Private Exam',
            audience=Test.Audience.SELECTED_STUDENTS,
            is_published=True,
        )
        t_student.audience_students.add(self.student_b)

        t_future = Test.objects.create(
            title='Future Open Exam',
            audience=Test.Audience.ALL_LOGGED_IN,
            start_time=now + timedelta(days=1),
            end_time=now + timedelta(days=2),
            is_published=True,
        )

        # Student A (enrolled in Alpha) sees t_all, t_course, t_future — NOT t_student
        self.client.force_authenticate(user=self.student_a)
        res_a = self.client.get('/api/tests/exams/')
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        visible_a = {item['id'] for b in ['present', 'upcoming', 'completed'] for item in res_a.data[b]}
        self.assertIn(str(t_all.id), visible_a)
        self.assertIn(str(t_course.id), visible_a)
        self.assertIn(str(t_future.id), visible_a)
        self.assertNotIn(str(t_student.id), visible_a)

        # Student B (not enrolled anywhere, but explicitly invited to t_student) sees t_all, t_student, t_future — NOT t_course
        self.client.force_authenticate(user=self.student_b)
        res_b = self.client.get('/api/tests/exams/')
        visible_b = {item['id'] for b in ['present', 'upcoming', 'completed'] for item in res_b.data[b]}
        self.assertIn(str(t_all.id), visible_b)
        self.assertIn(str(t_student.id), visible_b)
        self.assertIn(str(t_future.id), visible_b)
        self.assertNotIn(str(t_course.id), visible_b)

        # Student B cannot start t_course (403)
        res_start_blocked = self.client.post(f'/api/tests/{t_course.id}/start/')
        self.assertEqual(res_start_blocked.status_code, status.HTTP_403_FORBIDDEN)

        # Student A cannot start t_future before start_time (403)
        self.client.force_authenticate(user=self.student_a)
        res_start_early = self.client.post(f'/api/tests/{t_future.id}/start/')
        self.assertEqual(res_start_early.status_code, status.HTTP_403_FORBIDDEN)

    def test_schedule_event_course_and_individual_student_targeting(self):
        now = timezone.now()
        self.client.force_authenticate(user=self.admin)

        # Personal schedule event for student_b (who is enrolled in NO courses)
        res_create = self.client.post('/api/admin-panel/schedule/', {
            'student': str(self.student_b.id),
            'event_type': 'LIVE_CLASS',
            'title': '1-on-1 Mentoring Session',
            'start_time': (now + timedelta(minutes=10)).isoformat(),
            'end_time': (now + timedelta(minutes=70)).isoformat(),
            'link': 'https://zoom.us/j/123456',
            'is_published': True,
        }, format='json')
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.data)

        # Student B sees their personal event + join_url
        self.client.force_authenticate(user=self.student_b)
        res_sched_b = self.client.get('/api/schedule/')
        self.assertEqual(res_sched_b.status_code, status.HTTP_200_OK)
        today_titles_b = [e['title'] for e in res_sched_b.data['today']]
        self.assertIn('1-on-1 Mentoring Session', today_titles_b)
        self.assertEqual(res_sched_b.data['today'][0]['join_url'], 'https://zoom.us/j/123456')

        # Student A must NOT see Student B's personal event
        self.client.force_authenticate(user=self.student_a)
        res_sched_a = self.client.get('/api/schedule/')
        today_titles_a = [e['title'] for e in res_sched_a.data['today']]
        self.assertNotIn('1-on-1 Mentoring Session', today_titles_a)


class Phase1DedupDataMigrationTests(TransactionTestCase):
    """
    Verifies migrations 0014 -> 0017 cleanly merge duplicate classes/subjects/chapters,
    convert legacy Video.lecture and ContentItem.pdf strings, and log backups.
    """

    def setUp(self):
        self.executor = MigrationExecutor(connection)
        self.old_apps = self.executor.loader.project_state([
            ('academics', '0015_phase1_hierarchy_prep'),
            ('content', '0011_phase1_schedule_student'),
            ('coursecontent', '0005_phase1_course_scope'),
            ('questions', '0006_phase1_dpp_course_scope'),
            ('tests', '0006_phase1_test_audience'),
        ]).apps
        self.executor.migrate([
            ('academics', '0015_phase1_hierarchy_prep'),
            ('content', '0011_phase1_schedule_student'),
            ('coursecontent', '0005_phase1_course_scope'),
            ('questions', '0006_phase1_dpp_course_scope'),
            ('tests', '0006_phase1_test_audience'),
        ])

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_duplicate_merge_and_backup_logging(self):
        ExamOld = self.old_apps.get_model('academics', 'Exam')
        ClassOld = self.old_apps.get_model('academics', 'AcademicClass')
        SubjOld = self.old_apps.get_model('academics', 'Subject')
        ChapOld = self.old_apps.get_model('academics', 'Chapter')
        CourseOld = self.old_apps.get_model('academics', 'Course')
        LecOld = self.old_apps.get_model('academics', 'Lecture')
        VidOld = self.old_apps.get_model('content', 'Video')
        SecOld = self.old_apps.get_model('coursecontent', 'CourseSection')
        ItemOld = self.old_apps.get_model('coursecontent', 'ContentItem')
        QuesOld = self.old_apps.get_model('questions', 'Question')

        ex1 = ExamOld.objects.create(name='JEE MigTest', slug='jee-main-mig')
        ex2 = ExamOld.objects.create(name='NEET MigTest', slug='neet-mig')

        # Duplicate Class 8 Mig under two exams + duplicate Organic Chemistry + duplicate Hydrocarbons
        c_jee = ClassOld.objects.create(exam=ex1, name='Class 8 Mig', slug='jee-8-mig', code='J8M', order=1)
        c_neet = ClassOld.objects.create(exam=ex2, name='Class 8 Mig', slug='neet-8-mig', code='N8M', order=1)

        s_jee = SubjOld.objects.create(academic_class=c_jee, name='Organic Chem Mig', slug='org-jee')
        s_neet = SubjOld.objects.create(academic_class=c_neet, name='Organic Chem Mig', slug='org-neet')

        ch_jee = ChapOld.objects.create(subject=s_jee, name='Hydrocarbons Mig', slug='hydrocarbons-mig')
        ch_neet = ChapOld.objects.create(subject=s_neet, name='Hydrocarbons Mig', slug='hydrocarbons-mig')

        q_neet = QuesOld.objects.create(subject=s_neet, chapter=ch_neet, question_text='Neet Q')
        lec = LecOld.objects.create(chapter=ch_jee, lecture_number=1, title='Lec 1', slug='lec-1-mig')
        vid = VidOld.objects.create(lecture=lec, title='Legacy Vid', youtube_video_id='dQw4w9WgXcQ')

        course = CourseOld.objects.create(title='Migration Course', slug='mig-course', academic_class=c_neet)
        sec = SecOld.objects.create(course=course, section_type='MODULES', title='Mods')
        item = ItemOld.objects.create(section=sec, subject=s_neet, chapter=ch_neet, title='Legacy Item', pdf='legacy/mod.pdf')

        # Run forwards through 0016 & 0017
        with self.assertLogs('apps.academics.migrations.0016_phase1_data_dedup', level=logging.INFO) as cm:
            leaf_executor = MigrationExecutor(connection)
            leaf_executor.migrate(leaf_executor.loader.graph.leaf_nodes())

        self.assertTrue(any('Phase 1 duplicate hierarchy merge backup' in m for m in cm.output))

        # Reload current models
        ClassCur = django_apps.get_model('academics', 'AcademicClass')
        SubjCur = django_apps.get_model('academics', 'Subject')
        ChapCur = django_apps.get_model('academics', 'Chapter')
        CourseCur = django_apps.get_model('academics', 'Course')
        LecCur = django_apps.get_model('academics', 'Lecture')
        ItemCur = django_apps.get_model('coursecontent', 'ContentItem')
        QuesCur = django_apps.get_model('questions', 'Question')

        self.assertEqual(ClassCur.objects.filter(name__iexact='Class 8 Mig').count(), 1)
        self.assertEqual(SubjCur.objects.filter(name__iexact='Organic Chem Mig').count(), 1)
        self.assertEqual(ChapCur.objects.filter(name__iexact='Hydrocarbons Mig').count(), 1)

        surv_cls = ClassCur.objects.get(name__iexact='Class 8 Mig')
        surv_subj = SubjCur.objects.get(name__iexact='Organic Chem Mig')
        surv_chap = ChapCur.objects.get(name__iexact='Hydrocarbons Mig')

        migrated_course = CourseCur.objects.get(id=course.id)
        self.assertIn(surv_cls, list(migrated_course.classes.all()))
        self.assertEqual(QuesCur.objects.get(id=q_neet.id).chapter_id, surv_chap.id)
        self.assertEqual(QuesCur.objects.get(id=q_neet.id).subject_id, surv_subj.id)
        self.assertEqual(LecCur.objects.get(id=lec.id).video_id, vid.id)

        migrated_item = ItemCur.objects.get(id=item.id)
        self.assertEqual(migrated_item.course_id, course.id)
        self.assertIsNotNone(migrated_item.pdf_asset_id)
        self.assertEqual(migrated_item.pdf_asset.r2_key, 'legacy/mod.pdf')
