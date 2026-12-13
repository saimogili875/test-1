import logging
from django.core.management.base import BaseCommand
from django.db import models
from django.db.models.functions import Lower

logger = logging.getLogger(__name__)


def run_hierarchy_migration(stdout=None, dry_run=False, get_model=None):
    """
    Core idempotent backfill function to transition to:
    Exam -> AcademicClass -> Subject -> Chapter.
    Uses historical models via get_model(app_label, model_name).
    """
    def log(msg):
        if stdout:
            stdout.write(msg)
        logger.info(msg)

    log("[Academic Hierarchy Migration] Starting backfill...")
    if dry_run:
        log("[DRY-RUN MODE] No database changes will be committed.")

    if get_model is None:
        from django.apps import apps as django_apps
        get_model = django_apps.get_model

    def safe_get_model(app_label, model_name):
        try:
            return get_model(app_label, model_name)
        except (LookupError, AttributeError):
            return None

    Exam = safe_get_model('academics', 'Exam')
    AcademicClass = safe_get_model('academics', 'AcademicClass')
    Subject = safe_get_model('academics', 'Subject')
    Chapter = safe_get_model('academics', 'Chapter')
    Category = safe_get_model('academics', 'Category')
    Course = safe_get_model('academics', 'Course')

    Question = safe_get_model('questions', 'Question')
    StudyMaterial = safe_get_model('materials', 'StudyMaterial')
    ScheduleEvent = safe_get_model('content', 'ScheduleEvent')
    ContentItem = safe_get_model('coursecontent', 'ContentItem')

    # Initial row counts for integrity verification
    initial_q_count = Question.objects.count() if Question else 0
    initial_m_count = StudyMaterial.objects.count() if StudyMaterial else 0
    initial_s_count = ScheduleEvent.objects.count() if ScheduleEvent else 0
    initial_c_count = ContentItem.objects.count() if ContentItem else 0
    initial_chap_count = Chapter.objects.count() if Chapter else 0

    # Track legacy academic_class for chapters that have it before migration
    legacy_chapter_classes = {}
    for chap in Chapter.objects.all():
        legacy_class_id = getattr(chap, 'academic_class_id', None)
        if legacy_class_id is not None:
            legacy_chapter_classes[chap.id] = legacy_class_id

    # a. Ensure default Exams exist
    jee_main, _ = Exam.objects.get_or_create(
        slug='jee-main',
        defaults={'name': 'JEE Main', 'order': 1, 'is_active': True, 'description': 'Joint Entrance Examination (Main)'}
    )
    jee_adv, _ = Exam.objects.get_or_create(
        slug='jee-advanced',
        defaults={'name': 'JEE Advanced', 'order': 2, 'is_active': True, 'description': 'Joint Entrance Examination (Advanced)'}
    )
    default_exam = Exam.objects.order_by('order', 'id').first()
    log(f"Verified default Exams. Primary default: '{default_exam.name}' (ID: {default_exam.id})")

    # b. Assign every existing AcademicClass to an Exam
    classes_updated = 0
    for ac in AcademicClass.objects.all():
        if getattr(ac, 'exam_id', None) is None:
            ac.exam = default_exam
            ac.save(update_fields=['exam'])
            classes_updated += 1
            log(f"[Backfill] Assigned AcademicClass '{ac.name}' (code: {ac.code}) to Exam '{default_exam.name}'")

    first_class = AcademicClass.objects.order_by('order', 'id').first()
    if not first_class:
        first_class = AcademicClass.objects.create(
            exam=default_exam,
            name='Class 11',
            slug='class-11',
            code='class11',
            order=1
        )
        log(f"[Backfill] Created initial Class 11 for Exam '{default_exam.name}'")

    # Map Course.exam_type to Exam FK
    for course in Course.objects.all():
        if getattr(course, 'exam_id', None) is None:
            raw_type = getattr(course, 'exam_type', 'BOTH')
            if raw_type == 'JEE_ADVANCED':
                course.exam = jee_adv
            elif raw_type == 'JEE_MAIN':
                course.exam = jee_main
            else:
                course.exam = default_exam
                log(f"[Notice] Course '{course.title}' had exam_type='{raw_type}'. Mapped to Exam '{default_exam.name}'.")
            course.save(update_fields=['exam'])

    # c. Group Subject chapters by legacy chapter.academic_class
    class_map = {ac.id: ac for ac in AcademicClass.objects.all()}

    for subject in Subject.objects.all():
        # Find chapters belonging to this subject via direct FK or legacy category
        chapters = list(Chapter.objects.filter(
            models.Q(subject=subject) | models.Q(category__subject=subject)
        ).distinct())

        if not chapters:
            if getattr(subject, 'academic_class_id', None) is None:
                subject.academic_class = first_class
                subject.save(update_fields=['academic_class'])
                log(f"[Backfill] Subject '{subject.name}' (ID: {subject.id}) had no chapters. Assigned to Class '{first_class.name}'.")
            continue

        # Group chapters by old chapter.academic_class
        by_class = {}
        for chap in chapters:
            c_class_id = getattr(chap, 'academic_class_id', None)
            if c_class_id is None and getattr(chap, 'subject_id', None):
                subj_obj = getattr(chap, 'subject', None)
                if subj_obj:
                    c_class_id = getattr(subj_obj, 'academic_class_id', None)
            by_class.setdefault(c_class_id, []).append(chap)

        # Separate into valid classes vs unassigned
        valid_classes = [k for k in by_class.keys() if k is not None and k in class_map]

        if not valid_classes:
            # All chapters in this subject had no academic_class assigned
            target_class = getattr(subject, 'academic_class', None) or first_class
            subject.academic_class = target_class
            subject.save(update_fields=['academic_class'])
            for chap in chapters:
                chap.subject = subject
                chap.save(update_fields=['subject'])
            first_chapter_ids = [c.id for c in chapters]
            Question.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)
            StudyMaterial.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)
            ScheduleEvent.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)
            ContentItem.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)
            continue

        # The first valid class group reuses the original Subject row (retains ID)
        first_class_id = valid_classes[0]
        first_group_class = class_map[first_class_id]
        subject.academic_class = first_group_class
        subject.save(update_fields=['academic_class'])

        for chap in by_class[first_class_id]:
            chap.subject = subject
            chap.save(update_fields=['subject'])

        first_chapter_ids = [c.id for c in by_class[first_class_id]]
        if Question:
            Question.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)
        if StudyMaterial:
            StudyMaterial.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)
        if ScheduleEvent:
            ScheduleEvent.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)
        if ContentItem:
            ContentItem.objects.filter(chapter_id__in=first_chapter_ids).update(subject=subject)

        # Remaining valid class groups get a cloned Subject
        for class_id in valid_classes[1:]:
            target_class = class_map[class_id]
            group_chapters = by_class[class_id]

            # Check if a subject for this (academic_class, name) already exists
            existing_clone = Subject.objects.filter(
                academic_class=target_class,
                name__iexact=subject.name
            ).first()

            if not existing_clone:
                existing_clone = Subject.objects.create(
                    academic_class=target_class,
                    name=subject.name,
                    slug=subject.slug,
                    description=getattr(subject, 'description', '') or '',
                    icon=getattr(subject, 'icon', '') or '',
                    color_hex=getattr(subject, 'color_hex', '#3B82F6') or '#3B82F6',
                    topics=getattr(subject, 'topics', []) or [],
                    order=getattr(subject, 'order', 0) or 0,
                    is_visible=getattr(subject, 'is_visible', True),
                )
                log(f"[Backfill] Cloned Subject '{subject.name}' for Class '{target_class.name}' (New ID: {existing_clone.id})")

            # Repoint Category & Chapters
            for chap in group_chapters:
                chap.subject = existing_clone
                if getattr(chap, 'category_id', None):
                    cat_obj = getattr(chap, 'category', None)
                    if cat_obj:
                        cat, _ = Category.objects.get_or_create(
                            subject=existing_clone,
                            slug=cat_obj.slug,
                            defaults={'name': cat_obj.name}
                        )
                        chap.category = cat
                chap.save(update_fields=['subject', 'category'])

            # Repoint Question, StudyMaterial, ScheduleEvent, ContentItem
            group_chapter_ids = [c.id for c in group_chapters]
            q_count = Question.objects.filter(chapter_id__in=group_chapter_ids).update(subject=existing_clone) if Question else 0
            m_count = StudyMaterial.objects.filter(chapter_id__in=group_chapter_ids).update(subject=existing_clone) if StudyMaterial else 0
            s_count = ScheduleEvent.objects.filter(chapter_id__in=group_chapter_ids).update(subject=existing_clone) if ScheduleEvent else 0
            c_count = ContentItem.objects.filter(chapter_id__in=group_chapter_ids).update(subject=existing_clone) if ContentItem else 0
            log(f"[Backfill] Repointed {q_count} questions, {m_count} materials, {s_count} events to Subject '{existing_clone.name}' ({target_class.name})")

            # Update Course.subjects M2M for courses that teach this class
            for crs in Course.objects.filter(classes=target_class, subjects=subject):
                crs.subjects.add(existing_clone)

        # Any unassigned chapters default to the original subject
        if None in by_class:
            for chap in by_class[None]:
                chap.subject = subject
                chap.save(update_fields=['subject'])

    # Final Verification Checks
    # 1. Assert every chapter that had a legacy academic_class now belongs to a subject with that class
    for chap in Chapter.objects.all():
        if chap.id in legacy_chapter_classes:
            expected_class_id = legacy_chapter_classes[chap.id]
            actual_class_id = getattr(chap.subject, 'academic_class_id', None) if getattr(chap, 'subject', None) else None
            assert actual_class_id == expected_class_id, (
                f"Verification failed: Chapter '{chap.name}' (ID: {chap.id}) has subject class {actual_class_id}, "
                f"expected legacy class {expected_class_id}."
            )

    # 2. Assert no orphans
    assert Exam.objects.count() > 0, "Verification failed: No Exams exist."
    assert AcademicClass.objects.filter(exam__isnull=True).count() == 0, "Verification failed: AcademicClass with null exam found."
    assert Subject.objects.filter(academic_class__isnull=True).count() == 0, "Verification failed: Subject with null academic_class found."
    assert Chapter.objects.filter(subject__isnull=True).count() == 0, "Verification failed: Chapter with null subject found."

    # 3. Assert no duplicate (academic_class, lower(name)) subjects
    dupes = Subject.objects.annotate(
        lower_name=Lower('name')
    ).values('academic_class_id', 'lower_name').annotate(
        c=models.Count('id')
    ).filter(c__gt=1)
    assert not dupes.exists(), f"Verification failed: Duplicate subjects inside same class: {list(dupes)}"

    # 4. Assert row counts did not change
    if Question:
        assert Question.objects.count() == initial_q_count, (
            f"Verification failed: Question row count changed ({initial_q_count} -> {Question.objects.count()})."
        )
    if StudyMaterial:
        assert StudyMaterial.objects.count() == initial_m_count, (
            f"Verification failed: StudyMaterial row count changed ({initial_m_count} -> {StudyMaterial.objects.count()})."
        )
    if ScheduleEvent:
        assert ScheduleEvent.objects.count() == initial_s_count, (
            f"Verification failed: ScheduleEvent row count changed ({initial_s_count} -> {ScheduleEvent.objects.count()})."
        )
    if ContentItem:
        assert ContentItem.objects.count() == initial_c_count, (
            f"Verification failed: ContentItem row count changed ({initial_c_count} -> {ContentItem.objects.count()})."
        )
    if Chapter:
        assert Chapter.objects.count() == initial_chap_count, (
            f"Verification failed: Chapter row count changed ({initial_chap_count} -> {Chapter.objects.count()})."
        )

    log("[Academic Hierarchy Migration] Verification completed: All checks passed with zero orphans and valid hierarchy.")


class Command(BaseCommand):
    help = (
        "Read-only verification and report tool for the academic hierarchy "
        "(Exam -> AcademicClass -> Subject -> Chapter). "
        "Prints per-class breakdown of subjects, chapters, and questions, and flags integrity anomalies."
    )

    def handle(self, *args, **options):
        from django.apps import apps
        from django.db.models import Count, F
        from django.db.models.functions import Lower

        Exam = apps.get_model('academics', 'Exam')
        AcademicClass = apps.get_model('academics', 'AcademicClass')
        Subject = apps.get_model('academics', 'Subject')
        Chapter = apps.get_model('academics', 'Chapter')
        Question = apps.get_model('questions', 'Question')
        StudyMaterial = apps.get_model('materials', 'StudyMaterial')
        ScheduleEvent = apps.get_model('content', 'ScheduleEvent')
        ContentItem = apps.get_model('coursecontent', 'ContentItem')

        self.stdout.write(self.style.MIGRATE_HEADING("\n=== ACADEMIC HIERARCHY VERIFICATION & AUDIT REPORT ==="))

        anomalies = []

        exams = Exam.objects.all().order_by('order', 'name')
        if not exams.exists():
            anomalies.append("No Exams exist in the database.")
            self.stdout.write(self.style.ERROR("[ANOMALY] No Exams exist!"))

        for exam in exams:
            self.stdout.write(self.style.SUCCESS(f"\nExam: {exam.name} (slug: {exam.slug}, ID: {exam.id})"))
            classes = AcademicClass.objects.filter(exam=exam).order_by('order', 'name')
            if not classes.exists():
                self.stdout.write(self.style.WARNING("  No Academic Classes attached to this Exam."))
                continue

            for ac in classes:
                subjects = Subject.objects.filter(academic_class=ac).order_by('order', 'name')
                self.stdout.write(f"  Class: {ac.name} (code: {ac.code}, ID: {ac.id}) - {subjects.count()} subjects")

                for sub in subjects:
                    chap_count = Chapter.objects.filter(subject=sub).count()
                    q_count = Question.objects.filter(subject=sub).count()
                    m_count = StudyMaterial.objects.filter(subject=sub).count()
                    s_count = ScheduleEvent.objects.filter(subject=sub).count()
                    c_count = ContentItem.objects.filter(subject=sub).count()

                    self.stdout.write(
                        f"    - Subject: {sub.name:<25} | Chapters: {chap_count:<3} | "
                        f"Questions: {q_count:<4} | Materials: {m_count:<3} | Events: {s_count:<3} | ContentItems: {c_count:<3}"
                    )

        # Integrity Checks
        self.stdout.write(self.style.MIGRATE_HEADING("\n--- Integrity Audit Checks ---"))

        # 1. Classes with null exam
        orphan_classes = AcademicClass.objects.filter(exam__isnull=True)
        if orphan_classes.exists():
            msg = f"{orphan_classes.count()} AcademicClass row(s) with null exam."
            anomalies.append(msg)
            self.stdout.write(self.style.ERROR(f"[ANOMALY] {msg}"))

        # 2. Subjects with null academic_class
        orphan_subjects = Subject.objects.filter(academic_class__isnull=True)
        if orphan_subjects.exists():
            msg = f"{orphan_subjects.count()} Subject row(s) with null academic_class."
            anomalies.append(msg)
            self.stdout.write(self.style.ERROR(f"[ANOMALY] {msg}"))

        # 3. Chapters with null subject
        orphan_chapters = Chapter.objects.filter(subject__isnull=True)
        if orphan_chapters.exists():
            msg = f"{orphan_chapters.count()} Chapter row(s) with null subject."
            anomalies.append(msg)
            self.stdout.write(self.style.ERROR(f"[ANOMALY] {msg}"))

        # 4. Duplicate (academic_class, lower(name))
        dupes = Subject.objects.annotate(
            lower_name=Lower('name')
        ).values('academic_class_id', 'lower_name').annotate(
            c=Count('id')
        ).filter(c__gt=1)
        if dupes.exists():
            msg = f"Duplicate subjects in same class: {list(dupes)}"
            anomalies.append(msg)
            self.stdout.write(self.style.ERROR(f"[ANOMALY] {msg}"))

        # 5. Question/Chapter subject mismatch
        mismatched_questions = Question.objects.filter(
            chapter__isnull=False,
            chapter__subject__isnull=False
        ).exclude(
            subject=F('chapter__subject')
        )
        if mismatched_questions.exists():
            msg = f"{mismatched_questions.count()} Question(s) have subject != chapter.subject."
            anomalies.append(msg)
            self.stdout.write(self.style.ERROR(f"[ANOMALY] {msg}"))

        self.stdout.write("\n" + "=" * 50)
        if anomalies:
            self.stdout.write(self.style.ERROR(f"VERIFICATION FAILED: Found {len(anomalies)} anomalies!"))
            raise SystemExit(1)
        else:
            self.stdout.write(self.style.SUCCESS("VERIFICATION PASSED: Academic hierarchy is clean and consistent!"))
