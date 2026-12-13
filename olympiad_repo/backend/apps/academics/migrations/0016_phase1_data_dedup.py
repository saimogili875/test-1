# Generated for Phase 1 reversible data migration & duplicate hierarchy merge

import json
import logging
from django.db import migrations
from django.utils.text import slugify

logger = logging.getLogger(__name__)


def _norm_name(value: str) -> str:
    return " ".join((value or "").split()).strip().lower()


def _unique_slug(qs, desired_slug: str, max_len: int, exclude_ids=None) -> str:
    base = (desired_slug or 'item')[:max_len]
    slug = base
    counter = 2
    while True:
        check = qs.filter(slug=slug)
        if exclude_ids:
            check = check.exclude(id__in=exclude_ids)
        if not check.exists():
            return slug
        suffix = f"-{counter}"
        slug = f"{base[:max_len - len(suffix)]}{suffix}"
        counter += 1


def forwards_func(apps, schema_editor):
    AcademicClass = apps.get_model('academics', 'AcademicClass')
    Subject = apps.get_model('academics', 'Subject')
    Category = apps.get_model('academics', 'Category')
    Chapter = apps.get_model('academics', 'Chapter')
    Topic = apps.get_model('academics', 'Topic')
    Course = apps.get_model('academics', 'Course')
    CourseChapter = apps.get_model('academics', 'CourseChapter')
    Lecture = apps.get_model('academics', 'Lecture')

    Video = apps.get_model('content', 'Video')
    Doubt = apps.get_model('content', 'Doubt')
    ScheduleEvent = apps.get_model('content', 'ScheduleEvent')

    Asset = apps.get_model('coursecontent', 'Asset')
    ContentItem = apps.get_model('coursecontent', 'ContentItem')

    StudyMaterial = apps.get_model('materials', 'StudyMaterial')
    Question = apps.get_model('questions', 'Question')
    DPP = apps.get_model('questions', 'DPP')
    TestSection = apps.get_model('tests', 'TestSection')

    backup_log = {
        'academic_classes_merged': [],
        'subjects_merged': [],
        'chapters_merged': [],
    }

    # 1. Copy Course.academic_class into Course.classes M2M
    for course in Course.objects.filter(academic_class__isnull=False):
        course.classes.add(course.academic_class_id)

    # 2. Migrate Video.lecture -> Lecture.video (single direction Lecture -> Video)
    for video in Video.objects.filter(lecture__isnull=False).order_by('created_at'):
        lec = Lecture.objects.filter(id=video.lecture_id).first()
        if lec and not lec.video_id:
            lec.video_id = video.id
            lec.save(update_fields=['video'])

    # 3. Populate ContentItem.course & convert legacy ContentItem.pdf / solution_pdf -> Asset
    for item in ContentItem.objects.select_related('section').all():
        updated_fields = []
        if item.section_id and not item.course_id and item.section:
            item.course_id = item.section.course_id
            updated_fields.append('course')

        raw_pdf = (getattr(item, 'pdf', '') or '').strip()
        if raw_pdf and not item.pdf_asset_id:
            asset = Asset.objects.filter(kind='PDF', r2_key=raw_pdf).first()
            if not asset:
                filename = raw_pdf.rsplit('/', 1)[-1] or f"item_{item.id}.pdf"
                asset = Asset.objects.create(
                    kind='PDF',
                    r2_key=raw_pdf,
                    original_filename=filename[:255],
                    size_bytes=0,
                    content_type='application/pdf',
                )
            item.pdf_asset_id = asset.id
            updated_fields.append('pdf_asset')

        raw_sol = (getattr(item, 'solution_pdf', '') or '').strip()
        if raw_sol and not item.solution_pdf_asset_id:
            sol_asset = Asset.objects.filter(kind='PDF', r2_key=raw_sol).first()
            if not sol_asset:
                filename = raw_sol.rsplit('/', 1)[-1] or f"solution_{item.id}.pdf"
                sol_asset = Asset.objects.create(
                    kind='PDF',
                    r2_key=raw_sol,
                    original_filename=filename[:255],
                    size_bytes=0,
                    content_type='application/pdf',
                )
            item.solution_pdf_asset_id = sol_asset.id
            updated_fields.append('solution_pdf_asset')

        if updated_fields:
            item.save(update_fields=updated_fields)

    # 4. Deduplicate AcademicClass -> Subject -> Chapter safely
    class_groups = {}
    for cls in AcademicClass.objects.all().order_by('order', 'created_at', 'id'):
        key = _norm_name(cls.name) or _norm_name(cls.slug) or str(cls.id)
        class_groups.setdefault(key, []).append(cls)

    class_survivor_map = {}
    dup_class_ids = []
    for key, cls_list in class_groups.items():
        survivor_cls = cls_list[0]
        class_survivor_map[survivor_cls.id] = survivor_cls
        if len(cls_list) > 1:
            merged_records = []
            for dup_cls in cls_list[1:]:
                class_survivor_map[dup_cls.id] = survivor_cls
                dup_class_ids.append(dup_cls.id)
                merged_records.append({
                    'id': str(dup_cls.id),
                    'name': dup_cls.name,
                    'slug': dup_cls.slug,
                    'code': dup_cls.code,
                    'old_exam_id': str(dup_cls.exam_id) if dup_cls.exam_id else None,
                })
                # Repoint Course M2M & Course.academic_class
                for course in Course.objects.filter(classes=dup_cls):
                    course.classes.add(survivor_cls)
                    course.classes.remove(dup_cls)
                Course.objects.filter(academic_class=dup_cls).update(academic_class=survivor_cls)

            backup_log['academic_classes_merged'].append({
                'survivor': {
                    'id': str(survivor_cls.id),
                    'name': survivor_cls.name,
                    'slug': survivor_cls.slug,
                    'code': survivor_cls.code,
                },
                'duplicates': merged_records,
            })

    # Group all Subjects by target survivor_class_id + normalized subject name
    subject_groups = {}
    for subj in Subject.objects.all().order_by('order', 'created_at', 'id'):
        target_cls = class_survivor_map.get(subj.academic_class_id)
        target_cls_id = target_cls.id if target_cls else subj.academic_class_id
        s_key = (target_cls_id, _norm_name(subj.name) or _norm_name(subj.slug) or str(subj.id))
        subject_groups.setdefault(s_key, []).append(subj)

    for (target_cls_id, _), subj_list in subject_groups.items():
        survivor_subj = subj_list[0]
        dup_subjs = subj_list[1:]
        all_group_subjs = [survivor_subj] + dup_subjs
        all_subj_ids = [s.id for s in all_group_subjs]

        if dup_subjs:
            backup_log['subjects_merged'].append({
                'target_class_id': str(target_cls_id),
                'survivor': {'id': survivor_subj.id, 'name': survivor_subj.name, 'slug': survivor_subj.slug},
                'duplicates': [
                    {
                        'id': d.id,
                        'name': d.name,
                        'slug': d.slug,
                        'old_academic_class_id': str(d.academic_class_id),
                    }
                    for d in dup_subjs
                ],
            })

        # Merge duplicate Chapters inside this combined Subject group BEFORE deleting dup_subjs
        chapter_groups = {}
        for chap in Chapter.objects.filter(subject_id__in=all_subj_ids).order_by('order', 'created_at', 'id'):
            c_key = _norm_name(chap.name) or _norm_name(chap.slug) or str(chap.id)
            chapter_groups.setdefault(c_key, []).append(chap)

        used_chapter_slugs = set()
        for _, chap_list in chapter_groups.items():
            survivor_chap = chap_list[0]
            dup_chaps = chap_list[1:]

            if dup_chaps:
                backup_log['chapters_merged'].append({
                    'target_subject_id': survivor_subj.id,
                    'survivor': {'id': str(survivor_chap.id), 'name': survivor_chap.name, 'slug': survivor_chap.slug},
                    'duplicates': [
                        {
                            'id': str(dc.id),
                            'name': dc.name,
                            'slug': dc.slug,
                            'old_subject_id': dc.subject_id,
                        }
                        for dc in dup_chaps
                    ],
                })

            # Ensure survivor_chap belongs to survivor_subj and has a unique slug within survivor_subj
            if survivor_chap.subject_id != survivor_subj.id or survivor_chap.slug in used_chapter_slugs:
                base_slug = survivor_chap.slug or slugify(survivor_chap.name) or 'chapter'
                candidate = base_slug[:200]
                counter = 2
                while candidate in used_chapter_slugs or Chapter.objects.filter(
                    subject=survivor_subj, slug=candidate
                ).exclude(id__in=[c.id for c in chap_list]).exists():
                    suffix = f"-{counter}"
                    candidate = f"{base_slug[:200 - len(suffix)]}{suffix}"
                    counter += 1
                survivor_chap.subject_id = survivor_subj.id
                survivor_chap.slug = candidate
                survivor_chap.save(update_fields=['subject', 'slug'])
            used_chapter_slugs.add(survivor_chap.slug)

            if dup_chaps:
                dup_chap_ids = [dc.id for dc in dup_chaps]
                Topic.objects.filter(chapter_id__in=dup_chap_ids).update(chapter=survivor_chap)
                Lecture.objects.filter(chapter_id__in=dup_chap_ids).update(chapter=survivor_chap)
                Chapter.objects.filter(source_chapter_id__in=dup_chap_ids).update(source_chapter=survivor_chap)
                ScheduleEvent.objects.filter(chapter_id__in=dup_chap_ids).update(chapter=survivor_chap)
                ContentItem.objects.filter(chapter_id__in=dup_chap_ids).update(chapter=survivor_chap)
                StudyMaterial.objects.filter(chapter_id__in=dup_chap_ids).update(chapter=survivor_chap)
                Question.objects.filter(chapter_id__in=dup_chap_ids).update(chapter=survivor_chap)

                # Repoint CourseChapter avoiding duplicates
                existing_cc_courses = set(
                    CourseChapter.objects.filter(chapter=survivor_chap).values_list('course_id', flat=True)
                )
                for cc in CourseChapter.objects.filter(chapter_id__in=dup_chap_ids):
                    if cc.course_id in existing_cc_courses:
                        cc.delete()
                    else:
                        cc.chapter = survivor_chap
                        cc.save(update_fields=['chapter'])
                        existing_cc_courses.add(cc.course_id)

                # Repoint DPP handling (course, chapter, dpp_number) uniqueness
                for dpp in DPP.objects.filter(chapter_id__in=dup_chap_ids).order_by('dpp_number', 'created_at'):
                    conflict_qs = DPP.objects.filter(chapter=survivor_chap, dpp_number=dpp.dpp_number)
                    if dpp.course_id:
                        conflict_qs = conflict_qs.filter(course_id=dpp.course_id)
                    else:
                        conflict_qs = conflict_qs.filter(course__isnull=True)
                    if conflict_qs.exists():
                        existing_nums = set(
                            DPP.objects.filter(chapter=survivor_chap, course_id=dpp.course_id)
                            .values_list('dpp_number', flat=True)
                        )
                        next_num = (max(existing_nums) + 1) if existing_nums else dpp.dpp_number
                        dpp.dpp_number = next_num
                    dpp.chapter = survivor_chap
                    dpp.save(update_fields=['chapter', 'dpp_number'])

                Chapter.objects.filter(id__in=dup_chap_ids).delete()

        # Repoint Category & direct Subject references from dup_subjs -> survivor_subj
        if dup_subjs:
            dup_subj_ids = [d.id for d in dup_subjs]
            for dup_s in dup_subjs:
                for course in Course.objects.filter(subjects=dup_s):
                    course.subjects.add(survivor_subj)
                    course.subjects.remove(dup_s)

            # Merge Category avoiding (subject, slug) collision
            existing_cats = {c.slug: c for c in Category.objects.filter(subject=survivor_subj)}
            for cat in Category.objects.filter(subject_id__in=dup_subj_ids):
                if cat.slug in existing_cats:
                    Chapter.objects.filter(category=cat).update(category=existing_cats[cat.slug])
                    cat.delete()
                else:
                    cat.subject = survivor_subj
                    cat.save(update_fields=['subject'])
                    existing_cats[cat.slug] = cat

            Doubt.objects.filter(subject_id__in=dup_subj_ids).update(subject=survivor_subj)
            ScheduleEvent.objects.filter(subject_id__in=dup_subj_ids).update(subject=survivor_subj)
            ContentItem.objects.filter(subject_id__in=dup_subj_ids).update(subject=survivor_subj)
            StudyMaterial.objects.filter(subject_id__in=dup_subj_ids).update(subject=survivor_subj)
            Question.objects.filter(subject_id__in=dup_subj_ids).update(subject=survivor_subj)
            TestSection.objects.filter(subject_id__in=dup_subj_ids).update(subject=survivor_subj)

            Subject.objects.filter(id__in=dup_subj_ids).delete()

        # Move survivor_subj to survivor AcademicClass if it came from a duplicate class
        if survivor_subj.academic_class_id != target_cls_id:
            target_cls = AcademicClass.objects.get(id=target_cls_id)
            safe_slug = _unique_slug(
                Subject.objects.filter(academic_class=target_cls),
                survivor_subj.slug or slugify(survivor_subj.name) or 'subject',
                100,
                exclude_ids=[survivor_subj.id],
            )
            survivor_subj.academic_class = target_cls
            survivor_subj.slug = safe_slug
            survivor_subj.save(update_fields=['academic_class', 'slug'])

    # Log backup before deleting duplicate AcademicClass rows
    if any(backup_log.values()):
        logger.info("Phase 1 duplicate hierarchy merge backup: %s", json.dumps(backup_log, default=str))

    if dup_class_ids:
        AcademicClass.objects.filter(id__in=dup_class_ids).delete()

    # 5. Backfill CourseChapter links for existing courses
    for course in Course.objects.all():
        chap_ids = set()
        chap_ids.update(
            ContentItem.objects.filter(course=course, chapter__isnull=False)
            .values_list('chapter_id', flat=True)
        )
        chap_ids.update(
            Lecture.objects.filter(course=course).values_list('chapter_id', flat=True)
        )
        chap_ids.update(
            DPP.objects.filter(course=course).values_list('chapter_id', flat=True)
        )
        subj_ids = list(course.subjects.values_list('id', flat=True))
        if subj_ids:
            chap_ids.update(Chapter.objects.filter(subject_id__in=subj_ids).values_list('id', flat=True))
        else:
            cls_ids = list(course.classes.values_list('id', flat=True))
            if cls_ids:
                chap_ids.update(
                    Chapter.objects.filter(subject__academic_class_id__in=cls_ids)
                    .values_list('id', flat=True)
                )

        existing = set(CourseChapter.objects.filter(course=course).values_list('chapter_id', flat=True))
        to_create = [
            CourseChapter(course=course, chapter_id=cid, order=idx)
            for idx, cid in enumerate(sorted(chap_ids, key=str))
            if cid not in existing
        ]
        if to_create:
            CourseChapter.objects.bulk_create(to_create, ignore_conflicts=True)


def backwards_func(apps, schema_editor):
    Exam = apps.get_model('academics', 'Exam')
    AcademicClass = apps.get_model('academics', 'AcademicClass')
    Course = apps.get_model('academics', 'Course')
    Lecture = apps.get_model('academics', 'Lecture')
    Video = apps.get_model('content', 'Video')
    ContentItem = apps.get_model('coursecontent', 'ContentItem')

    # Ensure every AcademicClass has a non-null Exam before 0015 reverses AlterField
    if hasattr(AcademicClass, 'exam') and AcademicClass.objects.filter(exam__isnull=True).exists():
        default_exam = Exam.objects.first()
        if not default_exam:
            default_exam = Exam.objects.create(name='JEE Main', slug='jee-main', order=1, is_active=True)
        AcademicClass.objects.filter(exam__isnull=True).update(exam=default_exam)

    # Restore Course.academic_class from Course.classes if field exists
    if hasattr(Course, 'academic_class'):
        for course in Course.objects.filter(academic_class__isnull=True):
            first_cls = course.classes.order_by('order', 'created_at').first()
            if first_cls:
                course.academic_class = first_cls
                course.save(update_fields=['academic_class'])

    # Restore Video.lecture from Lecture.video if field exists
    if hasattr(Video, 'lecture'):
        for lec in Lecture.objects.filter(video__isnull=False):
            vid = Video.objects.filter(id=lec.video_id).first()
            if vid and not vid.lecture_id:
                vid.lecture_id = lec.id
                vid.save(update_fields=['lecture'])

    # Restore ContentItem.pdf & solution_pdf from assets if fields exist
    if hasattr(ContentItem, 'pdf'):
        for item in ContentItem.objects.select_related('pdf_asset', 'solution_pdf_asset').all():
            updated = []
            if item.pdf_asset_id and not (item.pdf or ''):
                item.pdf = item.pdf_asset.r2_key
                updated.append('pdf')
            if item.solution_pdf_asset_id and not (item.solution_pdf or ''):
                item.solution_pdf = item.solution_pdf_asset.r2_key
                updated.append('solution_pdf')
            if updated:
                item.save(update_fields=updated)


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0015_phase1_hierarchy_prep'),
        ('content', '0011_phase1_schedule_student'),
        ('coursecontent', '0005_phase1_course_scope'),
        ('materials', '0003_studymaterial_asset_and_more'),
        ('questions', '0006_phase1_dpp_course_scope'),
        ('tests', '0006_phase1_test_audience'),
    ]

    operations = [
        migrations.RunPython(forwards_func, backwards_func),
    ]
