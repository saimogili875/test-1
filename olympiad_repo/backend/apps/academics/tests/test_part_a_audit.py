from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import (
    Chapter,
    Course,
    CourseChapter,
    Enrollment,
    Lecture,
    Subject,
    get_or_create_academic_class,
)
from apps.content.models import Video
from apps.coursecontent.models import Asset, ContentItem, CourseSection
from apps.questions.models import DPP, DPPQuestion, Question

User = get_user_model()


class PartAAuditFixesTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='audit_admin',
            email='audit_admin@example.com',
            password='Password123!',
            role=User.Role.ADMIN,
        )
        self.cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        self.subj = Subject.objects.create(academic_class=self.cls11, name='Audit Physics', slug='audit-physics')
        self.chap = Chapter.objects.create(subject=self.subj, name='Audit Kinematics', slug='audit-kinematics')

        self.src_course = Course.objects.create(title='Audit Source Course', slug='audit-src', price=100, is_published=True)
        self.src_course.classes.add(self.cls11)
        self.src_course.subjects.add(self.subj)
        CourseChapter.objects.create(course=self.src_course, chapter=self.chap, order=1)

        self.tgt_course = Course.objects.create(title='Audit Target Course', slug='audit-tgt', price=100, is_published=True)
        self.tgt_course.classes.add(self.cls11)
        self.tgt_course.subjects.add(self.subj)
        CourseChapter.objects.create(course=self.tgt_course, chapter=self.chap, order=1)

        self.pdf_asset = Asset.objects.create(
            kind=Asset.Kind.PDF,
            r2_key='courses/modules/audit.pdf',
            original_filename='audit.pdf',
            size_bytes=1024,
            content_type='application/pdf',
            sha256='7' * 64,
        )
        mod_sec = CourseSection.objects.create(course=self.src_course, section_type='MODULES', title='Modules', is_published=True)
        self.src_item = ContentItem.objects.create(
            course=self.src_course,
            section=mod_sec,
            subject=self.subj,
            chapter=self.chap,
            title='Shared Module PDF',
            pdf_asset=self.pdf_asset,
            is_published=True,
        )
        self.video = Video.objects.create(
            title='Kinematics Video',
            video_source_type=Video.VideoSourceType.YOUTUBE,
            youtube_video_id='dQw4w9WgXcQ',
            status=Video.Status.READY,
            is_published=True,
        )
        self.src_lec = Lecture.objects.create(
            course=self.src_course, chapter=self.chap, lecture_number=1, title='Kinematics L1', video=self.video, is_published=True
        )
        q = Question.objects.create(subject=self.subj, chapter=self.chap, question_text='Sample?', difficulty='EASY')
        self.src_dpp = DPP.objects.create(course=self.src_course, chapter=self.chap, dpp_number=1, title='Kinematics DPP', is_published=True)
        DPPQuestion.objects.create(dpp=self.src_dpp, question=q, order=1)

    def test_reuse_content_across_courses_without_file_duplication(self):
        self.client.force_authenticate(user=self.admin)

        res_mod = self.client.post(
            f'/api/admin-panel/courses/{self.tgt_course.id}/reuse-content/',
            {
                'kind': 'MODULES',
                'source_id': str(self.src_item.id),
                'target_chapter_id': str(self.chap.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(res_mod.status_code, status.HTTP_201_CREATED)
        cloned_item = ContentItem.objects.get(id=res_mod.data['id'])
        self.assertEqual(cloned_item.pdf_asset_id, self.pdf_asset.id)
        self.assertEqual(cloned_item.source_item_id, self.src_item.id)
        self.assertEqual(Asset.objects.filter(r2_key='courses/modules/audit.pdf').count(), 1)

        res_lec = self.client.post(
            f'/api/admin-panel/courses/{self.tgt_course.id}/reuse-content/',
            {
                'kind': 'LECTURES',
                'source_id': str(self.src_lec.id),
                'target_chapter_id': str(self.chap.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(res_lec.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Lecture.objects.get(id=res_lec.data['id']).video_id, self.video.id)

        res_dpp = self.client.post(
            f'/api/admin-panel/courses/{self.tgt_course.id}/reuse-content/',
            {
                'kind': 'DPP',
                'source_id': str(self.src_dpp.id),
                'target_chapter_id': str(self.chap.id),
                'mode': 'COPY',
            },
            format='json',
        )
        self.assertEqual(res_dpp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(DPP.objects.get(id=res_dpp.data['id']).dpp_questions.count(), 1)

    def test_constant_query_counts_across_audit_endpoints(self):
        self.client.force_authenticate(user=self.admin)

        for idx in range(5):
            st = User.objects.create_user(
                username=f'n1_stu_{idx}', email=f'n1_stu_{idx}@example.com', password='Password123!', role=User.Role.STUDENT
            )
            Enrollment.objects.create(user=st, course=self.src_course, status='ACTIVE')
            Question.objects.create(subject=self.subj, chapter=self.chap, question_text=f'Q {idx}', difficulty='EASY')

        # 1. Admin Students List stays constant (subqueries + prefetch, zero N+1)
        with CaptureQueriesContext(connection) as ctx_students:
            res_s = self.client.get('/api/admin-panel/students/')
        self.assertEqual(res_s.status_code, status.HTTP_200_OK)
        self.assertLessEqual(len(ctx_students), 8)

        # 2. Course List stays constant
        with CaptureQueriesContext(connection) as ctx_courses:
            res_c = self.client.get('/api/courses/')
        self.assertEqual(res_c.status_code, status.HTTP_200_OK)
        self.assertLessEqual(len(ctx_courses), 12)

        # 3. Course Tree stays constant
        with CaptureQueriesContext(connection) as ctx_tree:
            res_t = self.client.get(f'/api/admin-panel/courses/{self.src_course.id}/tree/')
        self.assertEqual(res_t.status_code, status.HTTP_200_OK)
        self.assertLessEqual(len(ctx_tree), 12)

        # 4. Question Bank stays constant
        with CaptureQueriesContext(connection) as ctx_q:
            res_q = self.client.get('/api/admin-panel/questions/')
        self.assertEqual(res_q.status_code, status.HTTP_200_OK)
        self.assertLessEqual(len(ctx_q), 10)


class ReuseSearchAndSafetyTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='reuse_admin',
            email='reuse_admin@example.com',
            password='Password123!',
            role=User.Role.ADMIN,
        )
        self.cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        self.cls12, _ = get_or_create_academic_class('Class 12', slug='class-12', code='12')
        self.subj_phys = Subject.objects.create(academic_class=self.cls11, name='Physics Reuse', slug='physics-reuse')
        self.subj_chem = Subject.objects.create(academic_class=self.cls12, name='Chemistry Reuse', slug='chemistry-reuse')
        self.chap_rot = Chapter.objects.create(subject=self.subj_phys, name='Rotational Motion', slug='rotational-motion')
        self.chap_elec = Chapter.objects.create(subject=self.subj_chem, name='Electrostatics', slug='electrostatics')
        self.chap_target = Chapter.objects.create(subject=self.subj_chem, name='Target Chapter', slug='target-chapter')

        self.course_a = Course.objects.create(title='Course Alpha', slug='course-alpha', is_published=True)
        self.course_b = Course.objects.create(title='Course Beta', slug='course-beta', is_published=True)
        self.course_tgt = Course.objects.create(title='Target Course', slug='target-course', is_published=True)

        self.sec_a_mod = CourseSection.objects.create(course=self.course_a, title='Modules', section_type='MODULES', order=1, is_published=True)
        self.sec_b_mod = CourseSection.objects.create(course=self.course_b, title='Modules', section_type='MODULES', order=1, is_published=True)
        self.sec_a_sn = CourseSection.objects.create(course=self.course_a, title='Notes', section_type='SHORT_NOTES', order=2, is_published=True)
        self.sec_tgt_mod = CourseSection.objects.create(course=self.course_tgt, title='Modules', section_type='MODULES', order=1, is_published=True)

        self.asset_a = Asset.objects.create(kind='PDF', r2_key='assets/pdf/rot.pdf', original_filename='rot.pdf', size_bytes=100, content_type='application/pdf')
        self.asset_b = Asset.objects.create(kind='PDF', r2_key='assets/pdf/elec.pdf', original_filename='elec.pdf', size_bytes=100, content_type='application/pdf')

        self.item_a = ContentItem.objects.create(
            course=self.course_a, section=self.sec_a_mod, subject=self.subj_phys, chapter=self.chap_rot,
            title='Torque Formulas', order=1, is_published=True, pdf_asset=self.asset_a, viewer_mode='STANDARD',
        )
        self.item_b = ContentItem.objects.create(
            course=self.course_b, section=self.sec_b_mod, subject=self.subj_chem, chapter=self.chap_elec,
            title='Gauss Law Notes', order=1, is_published=True, pdf_asset=self.asset_b,
        )
        self.item_tgt = ContentItem.objects.create(
            course=self.course_tgt, section=self.sec_tgt_mod, subject=self.subj_chem, chapter=self.chap_target,
            title='Own Target Item', order=1, is_published=True, pdf_asset=self.asset_b,
        )
        self.item_unpub = ContentItem.objects.create(
            course=self.course_a, section=self.sec_a_mod, subject=self.subj_phys, chapter=self.chap_rot,
            title='Draft Hidden', order=2, is_published=False, pdf_asset=self.asset_a,
        )
        self.item_sn = ContentItem.objects.create(
            course=self.course_a, section=self.sec_a_sn, subject=self.subj_phys, chapter=self.chap_rot,
            title='Quick Short Note', order=1, is_published=True, pdf_asset=self.asset_a,
        )

    def test_reusable_library_search_filter_pagination_and_exclusion(self):
        self.client.force_authenticate(user=self.admin)
        base_url = f'/api/admin-panel/courses/{self.course_tgt.id}/reusable-library/'

        # Target course items and unpublished items excluded; returns metadata fields
        res = self.client.get(f'{base_url}?kind=MODULES')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['count'], 2)
        self.assertFalse(res.data['has_more'])
        ids = {r['id'] for r in res.data['results']}
        self.assertEqual(ids, {str(self.item_a.id), str(self.item_b.id)})
        row_a = next(r for r in res.data['results'] if r['id'] == str(self.item_a.id))
        self.assertEqual(row_a['source_course_title'], 'Course Alpha')
        self.assertEqual(row_a['class_name'], 'Class 11')
        self.assertEqual(row_a['subject_name'], 'Physics Reuse')
        self.assertEqual(row_a['chapter_name'], 'Rotational Motion')

        # Search by title, chapter, subject, and course title
        for term, expected_id in [
            ('Torque', str(self.item_a.id)),
            ('Rotational', str(self.item_a.id)),
            ('Physics Reuse', str(self.item_a.id)),
            ('Course Beta', str(self.item_b.id)),
        ]:
            r = self.client.get(f'{base_url}?kind=MODULES&q={term}')
            self.assertEqual(r.status_code, status.HTTP_200_OK)
            self.assertEqual([x['id'] for x in r.data['results']], [expected_id])

        # Filter by source_course
        r_course = self.client.get(f'{base_url}?kind=MODULES&source_course={self.course_b.id}')
        self.assertEqual(r_course.status_code, status.HTTP_200_OK)
        self.assertEqual(r_course.data['count'], 1)
        self.assertEqual(r_course.data['results'][0]['id'], str(self.item_b.id))

        # Pagination: limit=1, offset=0 -> has_more=True; offset=1 -> has_more=False
        p1 = self.client.get(f'{base_url}?kind=MODULES&limit=1&offset=0')
        self.assertEqual(p1.status_code, status.HTTP_200_OK)
        self.assertEqual(p1.data['count'], 2)
        self.assertTrue(p1.data['has_more'])
        self.assertEqual(len(p1.data['results']), 1)

        p2 = self.client.get(f'{base_url}?kind=MODULES&limit=1&offset=1')
        self.assertEqual(p2.status_code, status.HTTP_200_OK)
        self.assertEqual(p2.data['count'], 2)
        self.assertFalse(p2.data['has_more'])
        self.assertEqual(len(p2.data['results']), 1)
        self.assertNotEqual(p1.data['results'][0]['id'], p2.data['results'][0]['id'])

    def test_reuse_atomicity_validation_duplicate_and_root_link(self):
        self.client.force_authenticate(user=self.admin)
        reuse_url = f'/api/admin-panel/courses/{self.course_tgt.id}/reuse-content/'

        # 1. 404 on bad source leaves NO CourseChapter/subject/class side effects
        bad_res = self.client.post(
            reuse_url,
            {
                'kind': 'MODULES',
                'source_id': '00000000-0000-0000-0000-000000000000',
                'target_chapter_id': str(self.chap_rot.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(bad_res.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(CourseChapter.objects.filter(course=self.course_tgt, chapter=self.chap_rot).exists())
        self.assertFalse(self.course_tgt.subjects.filter(id=self.subj_phys.id).exists())

        # 2. Kind mismatch (SHORT_NOTES item requested as MODULES) -> 400
        mismatch = self.client.post(
            reuse_url,
            {
                'kind': 'MODULES',
                'source_id': str(self.item_sn.id),
                'target_chapter_id': str(self.chap_target.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(mismatch.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Unpublished source -> 400
        unpub = self.client.post(
            reuse_url,
            {
                'kind': 'MODULES',
                'source_id': str(self.item_unpub.id),
                'target_chapter_id': str(self.chap_target.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(unpub.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Link item_a into course_b, copies viewer_mode ('STANDARD')
        res_link1 = self.client.post(
            f'/api/admin-panel/courses/{self.course_b.id}/reuse-content/',
            {
                'kind': 'MODULES',
                'source_id': str(self.item_a.id),
                'target_chapter_id': str(self.chap_elec.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(res_link1.status_code, status.HTTP_201_CREATED)
        linked_in_b = ContentItem.objects.get(id=res_link1.data['id'])
        self.assertEqual(linked_in_b.viewer_mode, 'STANDARD')
        self.assertEqual(linked_in_b.source_item_id, self.item_a.id)

        # 5. LINK of a linked item resolves to root source (item_a, NOT linked_in_b)
        res_link2 = self.client.post(
            reuse_url,
            {
                'kind': 'MODULES',
                'source_id': str(linked_in_b.id),
                'target_chapter_id': str(self.chap_target.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(res_link2.status_code, status.HTTP_201_CREATED)
        linked_in_tgt = ContentItem.objects.get(id=res_link2.data['id'])
        self.assertEqual(linked_in_tgt.source_item_id, self.item_a.id)

        # 6. Duplicate link (via item_a or linked_in_b) returns 409
        dup_res = self.client.post(
            reuse_url,
            {
                'kind': 'MODULES',
                'source_id': str(self.item_a.id),
                'target_chapter_id': str(self.chap_target.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(dup_res.status_code, status.HTTP_409_CONFLICT)

    def test_deleting_source_preserves_linked_item_and_shared_asset(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            f'/api/admin-panel/courses/{self.course_tgt.id}/reuse-content/',
            {
                'kind': 'MODULES',
                'source_id': str(self.item_a.id),
                'target_chapter_id': str(self.chap_target.id),
                'mode': 'LINK',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        linked_id = res.data['id']

        # Delete source ContentItem
        del_src = self.client.delete(f'/api/course-content/admin/items/{self.item_a.id}/')
        self.assertEqual(del_src.status_code, status.HTTP_204_NO_CONTENT)

        # Linked item remains functional and keeps its asset even with source_item=NULL
        linked_item = ContentItem.objects.get(id=linked_id)
        self.assertIsNone(linked_item.source_item_id)
        self.assertEqual(linked_item.pdf_asset_id, self.asset_a.id)
        self.assertEqual(linked_item.effective_pdf_asset.id, self.asset_a.id)

        # Shared Asset cannot be deleted while linked_item still references it
        del_asset = self.client.delete(f'/api/admin-panel/assets/{self.asset_a.id}/')
        self.assertEqual(del_asset.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(Asset.objects.filter(id=self.asset_a.id).exists())

        # Student enrolled ONLY in target course (not source course) can open viewer pages
        student = User.objects.create_user(
            username='tgt_stu', email='tgt_stu@example.com', password='Password123!', role=User.Role.STUDENT
        )
        Enrollment.objects.create(user=student, course=self.course_tgt, status='ACTIVE')
        self.client.force_authenticate(user=student)
        pages_res = self.client.get(f'/api/course-content/items/{linked_id}/pages/')
        self.assertEqual(pages_res.status_code, status.HTTP_200_OK)

    def test_reusable_library_constant_query_count(self):
        self.client.force_authenticate(user=self.admin)
        base_url = f'/api/admin-panel/courses/{self.course_tgt.id}/reusable-library/'

        with CaptureQueriesContext(connection) as ctx_small:
            r1 = self.client.get(f'{base_url}?kind=MODULES')
        self.assertEqual(r1.status_code, status.HTTP_200_OK)

        for idx in range(15):
            ContentItem.objects.create(
                course=self.course_a, section=self.sec_a_mod, subject=self.subj_phys, chapter=self.chap_rot,
                title=f'Extra Module {idx}', order=idx + 10, is_published=True, pdf_asset=self.asset_a,
            )

        with CaptureQueriesContext(connection) as ctx_large:
            r2 = self.client.get(f'{base_url}?kind=MODULES')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertEqual(len(ctx_small), len(ctx_large))
