from decimal import Decimal
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from apps.academics.chapter_ordering import (
    apply_clean_order,
    extract_title_sort_key,
    propose_clean_order,
    undo_order_backup,
)
from apps.academics.models import (
    AcademicClass,
    Chapter,
    Course,
    CourseChapter,
    Enrollment,
    Lecture,
    Subject,
)
from apps.content.models import Video
from apps.coursecontent.models import ContentItem, CourseSection
from apps.progress.models import VideoProgress
from apps.questions.models import DPP


class ChapterWiseOrderingTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='ch_admin', email='ch_admin@example.com', password='pw', role='ADMIN', is_staff=True
        )
        self.student = User.objects.create_user(
            username='ch_student', email='ch_student@example.com', password='pw', role='STUDENT'
        )
        self.cls = AcademicClass.objects.create(name='Class 11 Ordering', slug='class-11-ord', code='class11ord', order=1)
        self.subj = Subject.objects.create(name='Physics', slug='physics', academic_class=self.cls, order=1)
        self.course = Course.objects.create(
            title='Physics 11', slug='physics-11', price=Decimal('1000.00'), is_published=True
        )
        self.course.classes.add(self.cls)
        self.course.subjects.add(self.subj)
        Enrollment.objects.create(user=self.student, course=self.course, status='ACTIVE')

        self.ch1 = Chapter.objects.create(subject=self.subj, name='Units & Dimensions', slug='units')
        self.ch2 = Chapter.objects.create(subject=self.subj, name='Kinematics', slug='kinematics')
        self.ch3 = Chapter.objects.create(subject=self.subj, name='Laws of Motion', slug='lom')
        CourseChapter.objects.create(course=self.course, chapter=self.ch1)
        CourseChapter.objects.create(course=self.course, chapter=self.ch2)
        CourseChapter.objects.create(course=self.course, chapter=self.ch3)

        self.sec_mod = CourseSection.objects.create(
            course=self.course, section_type=CourseSection.SectionType.MODULES, title='Modules'
        )
        self.lec1 = Lecture.objects.create(course=self.course, chapter=self.ch1, title='Lec A', is_published=True)
        self.lec2 = Lecture.objects.create(course=self.course, chapter=self.ch1, title='Lec B', is_published=True)
        self.mod1 = ContentItem.objects.create(
            course=self.course, section=self.sec_mod, chapter=self.ch1, title='Mod 1', is_published=True
        )
        self.mod2 = ContentItem.objects.create(
            course=self.course, section=self.sec_mod, chapter=self.ch1, title='Mod 2', is_published=True
        )
        self.dpp1 = DPP.objects.create(course=self.course, chapter=self.ch1, dpp_number=1, title='DPP 1', is_published=True)
        self.dpp2 = DPP.objects.create(course=self.course, chapter=self.ch1, dpp_number=2, title='DPP 2', is_published=True)

    def test_auto_n_and_permissions(self):
        self.assertEqual([self.ch1.order, self.ch2.order, self.ch3.order], [1, 2, 3])
        self.assertEqual([self.lec1.order, self.lec2.order], [1, 2])
        self.assertEqual([self.mod1.order, self.mod2.order], [1, 2])
        self.assertEqual([self.dpp1.order, self.dpp2.order], [1, 2])

        self.assertEqual(self.client.get('/api/admin-panel/chapter-ordering/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(user=self.student)
        self.assertEqual(self.client.get('/api/admin-panel/chapter-ordering/').status_code, status.HTTP_403_FORBIDDEN)

    def test_move_up_down_same_and_student_api_order_matches(self):
        self.client.force_authenticate(user=self.admin)

        # Move ch3 (3) -> 1
        res = self.client.post(
            '/api/admin-panel/chapter-ordering/move-chapter/',
            {'chapter_id': str(self.ch3.id), 'position': 1},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([c['slug'] for c in res.data['chapters']], ['lom', 'units', 'kinematics'])
        self.assertEqual([c['order'] for c in res.data['chapters']], [1, 2, 3])

        # Move ch3 down to 2 -> [units, lom, kinematics]
        res2 = self.client.post(
            '/api/admin-panel/chapter-ordering/move-chapter/',
            {'chapter_id': str(self.ch3.id), 'position': 2},
            format='json',
        )
        self.assertEqual([c['slug'] for c in res2.data['chapters']], ['units', 'lom', 'kinematics'])

        # Move to same position -> unchanged
        res3 = self.client.post(
            '/api/admin-panel/chapter-ordering/move-chapter/',
            {'chapter_id': str(self.ch3.id), 'position': 2},
            format='json',
        )
        self.assertEqual([c['slug'] for c in res3.data['chapters']], ['units', 'lom', 'kinematics'])

        # Out of bounds -> 400
        bad = self.client.post(
            '/api/admin-panel/chapter-ordering/move-chapter/',
            {'chapter_id': str(self.ch3.id), 'position': 0},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Move lec2 to 1 & dpp2 to 1
        self.client.post(
            '/api/admin-panel/chapter-ordering/move-content/',
            {'chapter_id': str(self.ch1.id), 'kind': 'LECTURES', 'item_id': str(self.lec2.id), 'position': 1},
            format='json',
        )
        self.client.post(
            '/api/admin-panel/chapter-ordering/move-content/',
            {'chapter_id': str(self.ch1.id), 'kind': 'DPP', 'item_id': str(self.dpp2.id), 'position': 1},
            format='json',
        )

        # Student API matches admin order
        self.client.force_authenticate(user=self.student)
        stu_chaps = self.client.get(f'/api/academics/subjects/{self.subj.id}/chapters/')
        self.assertEqual([c['slug'] for c in stu_chaps.data], ['units', 'lom', 'kinematics'])
        stu_lecs = self.client.get(f'/api/academics/chapters/{self.ch1.id}/lectures/')
        stu_lecs_list = stu_lecs.data['results'] if isinstance(stu_lecs.data, dict) else stu_lecs.data
        self.assertEqual([l['title'] for l in stu_lecs_list], ['Lec B', 'Lec A'])

    def test_proposal_rules_idempotent_apply_undo_and_progress_intact(self):
        # Verify title number & Roman Part-I/II/III extraction
        self.assertEqual(extract_title_sort_key('Part-II: Optics'), (0, 2))
        self.assertEqual(extract_title_sort_key('Part III - Modern'), (0, 3))
        self.assertEqual(extract_title_sort_key('04. Thermodynamics'), (0, 4))
        self.assertEqual(extract_title_sort_key('No Number'), (1, 0))

        # Corrupt orders to 0 (ties) and attach VideoProgress to verify it stays untouched
        video = Video.objects.create(title='V1', youtube_video_id='dQw4w9WgXcQ')
        self.lec1.video = video
        self.lec1.save()
        vp = VideoProgress.objects.create(user=self.student, video=video, watched_seconds=120, completed=True)

        subj2 = Subject.objects.create(name='Chemistry', slug='chemistry', academic_class=self.cls, order=2)
        c_part2 = Chapter.objects.create(subject=subj2, name='Organic Part-II', slug='org-2', order=0)
        c_part1 = Chapter.objects.create(subject=subj2, name='Organic Part-I', slug='org-1', order=0)
        c_part3 = Chapter.objects.create(subject=subj2, name='Organic Part-III', slug='org-3', order=0)
        Chapter.objects.filter(id__in=[c_part2.id, c_part1.id, c_part3.id]).update(order=0)

        proposal = propose_clean_order()
        chem_seq = next(s for s in proposal['sequences'] if s['scope_type'] == 'CHAPTERS' and s['scope_id'] == str(subj2.id))
        self.assertFalse(chem_seq['is_clean'])
        self.assertEqual([it['title'] for it in chem_seq['items']], ['Organic Part-I', 'Organic Part-II', 'Organic Part-III'])

        snap = apply_clean_order(note='Test cleanup')
        c_part1.refresh_from_db()
        c_part2.refresh_from_db()
        c_part3.refresh_from_db()
        self.assertEqual([c_part1.order, c_part2.order, c_part3.order], [1, 2, 3])

        # Idempotent second apply
        apply_clean_order(note='Test cleanup 2')
        c_part1.refresh_from_db()
        self.assertEqual(c_part1.order, 1)

        # Progress & IDs untouched
        vp.refresh_from_db()
        self.assertTrue(vp.completed)
        self.assertEqual(vp.watched_seconds, 120)

        # Undo restores original 0s
        undo_order_backup(str(snap.id))
        c_part1.refresh_from_db()
        c_part2.refresh_from_db()
        c_part3.refresh_from_db()
        self.assertEqual([c_part1.order, c_part2.order, c_part3.order], [0, 0, 0])
