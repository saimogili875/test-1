from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from apps.academics.management.commands.migrate_academic_hierarchy import run_hierarchy_migration


class AcademicHierarchyDataMigrationTestCase(TransactionTestCase):
    """
    Regression test verifying that forward_hierarchy_migration correctly splits
    subjects across distinct academic classes using historical models, and preserves
    associations across chapters, questions, study materials, schedule events, and content items.
    """

    def tearDown(self):
        # Restore database to latest migrations state so other tests are not affected
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def _get_apps_for_academics_migration(self, executor, target_migration_name):
        nodes = [
            ('academics', target_migration_name),
            ('accounts', '0007_studentprofile_is_flagged_bulk_viewing'),
            ('books', '0004_bookproduct_book_type_bookproduct_exam_board_and_more'),
            ('content', '0010_scheduleevent_live_platform_and_more'),
            ('coursecontent', '0004_contentitem_share_mode_coursesection_share_mode_and_more'),
            ('materials', '0003_studymaterial_asset_and_more'),
            ('payments', '0006_update_payment_entitlement_for_course_only'),
            ('questions', '0005_question_question_image_question_question_image_url_and_more'),
            ('tests', '0005_testseries_and_gating_fields'),
        ]
        for app in executor.loader.migrated_apps:
            if app not in {'academics', 'accounts', 'books', 'content', 'coursecontent', 'materials', 'payments', 'questions', 'tests'}:
                app_leaves = [n for n in executor.loader.graph.leaf_nodes() if n[0] == app]
                if app_leaves:
                    nodes.append(app_leaves[0])
        return executor.loader.project_state(nodes).apps

    def test_hierarchy_migration_splits_subjects_and_repoints_relations(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()

        # Step 1: Migrate backwards cleanly to pre-0010 academics + pre-Phase1 leaves
        old_target = [
            ('academics', '0009_check_duplicate_course_titles'),
            ('accounts', '0007_studentprofile_is_flagged_bulk_viewing'),
            ('books', '0004_bookproduct_book_type_bookproduct_exam_board_and_more'),
            ('content', '0010_scheduleevent_live_platform_and_more'),
            ('coursecontent', '0004_contentitem_share_mode_coursesection_share_mode_and_more'),
            ('materials', '0003_studymaterial_asset_and_more'),
            ('payments', '0006_update_payment_entitlement_for_course_only'),
            ('questions', '0005_question_question_image_question_question_image_url_and_more'),
            ('tests', '0005_testseries_and_gating_fields'),
        ]
        executor.migrate(old_target)
        executor.loader.build_graph()
        old_apps = self._get_apps_for_academics_migration(executor, '0009_check_duplicate_course_titles')

        # Retrieve historical models at migration 0009 state
        AcademicClass = old_apps.get_model('academics', 'AcademicClass')
        Subject = old_apps.get_model('academics', 'Subject')
        Category = old_apps.get_model('academics', 'Category')
        Chapter = old_apps.get_model('academics', 'Chapter')
        Course = old_apps.get_model('academics', 'Course')

        Question = old_apps.get_model('questions', 'Question')
        StudyMaterial = old_apps.get_model('materials', 'StudyMaterial')
        ScheduleEvent = old_apps.get_model('content', 'ScheduleEvent')
        CourseSection = old_apps.get_model('coursecontent', 'CourseSection')
        ContentItem = old_apps.get_model('coursecontent', 'ContentItem')

        # Step 2: Build legacy data
        # Use get_or_create for classes because earlier migrations seed class11/class12
        class11, _ = AcademicClass.objects.get_or_create(
            code='class11',
            defaults={'name': 'Class 11', 'slug': 'class-11', 'order': 1}
        )
        class12, _ = AcademicClass.objects.get_or_create(
            code='class12',
            defaults={'name': 'Class 12', 'slug': 'class-12', 'order': 2}
        )

        # Create one Subject "Physics" with one Category
        physics = Subject.objects.create(
            name='Physics',
            slug='physics',
            order=1
        )
        physics_category = Category.objects.create(
            subject=physics,
            name='Physics Mechanics & Fields',
            slug='physics-mechanics-fields'
        )

        # Chapter Kinematics under Class 11
        kinematics = Chapter.objects.create(
            name='Kinematics',
            slug='kinematics',
            category=physics_category,
            academic_class=class11,
            order=1
        )

        # Chapter Electrostatics under Class 12
        electrostatics = Chapter.objects.create(
            name='Electrostatics',
            slug='electrostatics',
            category=physics_category,
            academic_class=class12,
            order=2
        )

        # Create Course teaching Class 12 with Physics subject
        course = Course.objects.create(
            title='JEE 12th Masterclass',
            slug='jee-12th-masterclass',
            exam_type='JEE_ADVANCED',
            is_published=True
        )
        course.classes.add(class12)
        course.subjects.add(physics)

        # Attach Question to Electrostatics
        q = Question.objects.create(
            question_text='What is Coulomb constant in SI units?',
            chapter=electrostatics,
            subject=physics
        )

        # Attach StudyMaterial to Electrostatics
        m = StudyMaterial.objects.create(
            title='Electrostatics Comprehensive Notes',
            chapter=electrostatics,
            subject=physics
        )

        # Attach ScheduleEvent to Electrostatics
        s = ScheduleEvent.objects.create(
            course=course,
            title='Electrostatics Live Problem Solving',
            chapter=electrostatics,
            subject=physics,
            start_time=timezone.now()
        )

        # Attach ContentItem to Electrostatics
        section = CourseSection.objects.create(
            course=course,
            title='Physics Class 12 Module 1',
            order=1
        )
        c = ContentItem.objects.create(
            section=section,
            title='Electrostatics Theory PDF',
            chapter=electrostatics,
            subject=physics
        )

        # Create a Subject with no chapters (should be assigned to first class)
        pe_sub = Subject.objects.create(
            name='Physical Education',
            slug='physical-education',
            order=99
        )

        # Step 3: Migrate forward to 0012_academic_hierarchy_constraints
        new_target = [('academics', '0012_academic_hierarchy_constraints')]
        executor.migrate(new_target)
        executor.loader.build_graph()
        new_apps = self._get_apps_for_academics_migration(executor, '0012_academic_hierarchy_constraints')

        NewSubject = new_apps.get_model('academics', 'Subject')
        NewChapter = new_apps.get_model('academics', 'Chapter')
        NewCourse = new_apps.get_model('academics', 'Course')
        NewQuestion = new_apps.get_model('questions', 'Question')
        NewStudyMaterial = new_apps.get_model('materials', 'StudyMaterial')
        NewScheduleEvent = new_apps.get_model('content', 'ScheduleEvent')
        NewContentItem = new_apps.get_model('coursecontent', 'ContentItem')

        # Step 4: Verify that Physics was split into two subjects (one per class)
        physics_subjects = NewSubject.objects.filter(name='Physics')
        self.assertEqual(
            physics_subjects.count(),
            2,
            f"Expected 2 Physics subjects (Class 11 & Class 12), found: {list(physics_subjects.values('id', 'name', 'academic_class__name'))}"
        )

        p_class11 = physics_subjects.get(academic_class__code='class11')
        p_class12 = physics_subjects.get(academic_class__code='class12')
        self.assertNotEqual(p_class11.id, p_class12.id)

        # Step 5: Verify Kinematics is under Class 11 Physics
        kinematics_updated = NewChapter.objects.get(id=kinematics.id)
        self.assertEqual(kinematics_updated.subject_id, p_class11.id)

        # Step 6: Verify Electrostatics is under Class 12 Physics
        electrostatics_updated = NewChapter.objects.get(id=electrostatics.id)
        self.assertEqual(electrostatics_updated.subject_id, p_class12.id)

        # Step 7: Verify Question, StudyMaterial, ScheduleEvent, ContentItem repointed to Class 12 Physics
        q_updated = NewQuestion.objects.get(id=q.id)
        self.assertEqual(q_updated.subject_id, p_class12.id)

        m_updated = NewStudyMaterial.objects.get(id=m.id)
        self.assertEqual(m_updated.subject_id, p_class12.id)

        s_updated = NewScheduleEvent.objects.get(id=s.id)
        self.assertEqual(s_updated.subject_id, p_class12.id)

        c_updated = NewContentItem.objects.get(id=c.id)
        self.assertEqual(c_updated.subject_id, p_class12.id)

        # Step 8: Verify Course teaching Class 12 got the cloned Class 12 Physics subject added
        course_updated = NewCourse.objects.get(id=course.id)
        self.assertTrue(
            course_updated.subjects.filter(id=p_class12.id).exists(),
            "Expected Course to have cloned Class 12 Physics subject in its subjects M2M."
        )

        # Step 9: Verify Subject with no chapters got assigned to an academic_class
        pe_sub_updated = NewSubject.objects.get(id=pe_sub.id)
        self.assertIsNotNone(pe_sub_updated.academic_class_id)

        # Step 10: Idempotency test — running run_hierarchy_migration again changes nothing
        subj_count_before = NewSubject.objects.count()
        chap_count_before = NewChapter.objects.count()
        run_hierarchy_migration(stdout=None, dry_run=False, get_model=new_apps.get_model)
        self.assertEqual(NewSubject.objects.count(), subj_count_before)
        self.assertEqual(NewChapter.objects.count(), chap_count_before)
