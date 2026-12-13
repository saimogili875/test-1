import json
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from apps.academics.models import (
    AcademicClass,
    Category,
    Chapter,
    CourseChapter,
    Lecture,
    Subject,
    Topic,
    _unique_slug_for_model,
)
from apps.content.models import Doubt, ScheduleEvent
from apps.coursecontent.models import ContentItem
from apps.materials.models import StudyMaterial
from apps.questions.models import DPP, Question
from apps.tests.models import Test, TestSection


class Command(BaseCommand):
    help = (
        'Safely merge one AcademicClass (--from) into another (--into) inside a transaction, '
        're-pointing all FKs/M2Ms, logging every changed row to JSON, and deleting the empty source class.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--from', dest='from_id', required=True, help='Source AcademicClass UUID to merge from.')
        parser.add_argument('--into', dest='into_id', required=True, help='Target AcademicClass UUID to merge into.')
        parser.add_argument('--dry-run', action='store_true', help='Simulate the merge without committing changes.')
        parser.add_argument('--log-file', dest='log_file', default=None, help='Optional path for the JSON audit log.')

    def _snapshot_counts(self, cls: AcademicClass) -> dict:
        return {
            'courses': cls.courses.count(),
            'subjects': cls.subjects.count(),
            'chapters': Chapter.objects.filter(subject__academic_class=cls).count(),
            'lectures': Lecture.objects.filter(chapter__subject__academic_class=cls).count(),
            'questions': Question.objects.filter(
                Q(subject__academic_class=cls) | Q(chapter__subject__academic_class=cls)
            ).distinct().count(),
            'tests': Test.objects.filter(
                Q(sections__subject__academic_class=cls)
                | Q(course__classes=cls)
                | Q(audience_courses__classes=cls)
            ).distinct().count(),
            'dpps': DPP.objects.filter(chapter__subject__academic_class=cls).count(),
            'materials': StudyMaterial.objects.filter(
                Q(subject__academic_class=cls) | Q(chapter__subject__academic_class=cls)
            ).distinct().count(),
            'content_items': ContentItem.objects.filter(
                Q(subject__academic_class=cls) | Q(chapter__subject__academic_class=cls)
            ).distinct().count(),
            'schedule_events': ScheduleEvent.objects.filter(
                Q(subject__academic_class=cls) | Q(chapter__subject__academic_class=cls)
            ).distinct().count(),
            'doubts': Doubt.objects.filter(subject__academic_class=cls).count(),
        }

    def handle(self, *args, **options):
        from_id = str(options['from_id']).strip()
        into_id = str(options['into_id']).strip()
        dry_run = bool(options['dry_run'])

        if from_id == into_id:
            raise CommandError('--from and --into must be different AcademicClass IDs.')

        source_cls = AcademicClass.objects.filter(id=from_id).first()
        if not source_cls:
            raise CommandError(f'Source AcademicClass not found: {from_id}')

        target_cls = AcademicClass.objects.filter(id=into_id).first()
        if not target_cls:
            raise CommandError(f'Target AcademicClass not found: {into_id}')

        pre_global_lectures = Lecture.objects.count()
        pre_global_questions = Question.objects.count()
        pre_global_tests = Test.objects.count()
        pre_global_dpps = DPP.objects.count()
        pre_global_materials = StudyMaterial.objects.count()
        pre_global_content_items = ContentItem.objects.count()

        pre_source = self._snapshot_counts(source_cls)
        pre_target = self._snapshot_counts(target_cls)

        audit_log = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'dry_run': dry_run,
            'source_class': {'id': str(source_cls.id), 'name': source_cls.name, 'slug': source_cls.slug, 'code': source_cls.code},
            'target_class': {'id': str(target_cls.id), 'name': target_cls.name, 'slug': target_cls.slug, 'code': target_cls.code},
            'pre_counts': {'source': pre_source, 'target': pre_target},
            'changes': [],
        }

        with transaction.atomic():
            # 1. Re-point Course.classes M2M
            for course in source_cls.courses.all():
                already_linked = course.classes.filter(id=target_cls.id).exists()
                if not already_linked:
                    course.classes.add(target_cls)
                course.classes.remove(source_cls)
                audit_log['changes'].append({
                    'model': 'Course.classes',
                    'course_id': str(course.id),
                    'course_title': course.title,
                    'from_class_id': str(source_cls.id),
                    'into_class_id': str(target_cls.id),
                    'target_already_linked': already_linked,
                })

            # 2. Move or merge Subjects under source_cls
            for src_subj in Subject.objects.filter(academic_class=source_cls).order_by('order', 'name'):
                dst_subj = Subject.objects.filter(
                    academic_class=target_cls,
                    name__iexact=src_subj.name,
                ).first()

                if not dst_subj:
                    new_slug = _unique_slug_for_model(
                        Subject.objects.filter(academic_class=target_cls),
                        src_subj.slug,
                        100,
                    )
                    src_subj.academic_class = target_cls
                    src_subj.slug = new_slug
                    src_subj.save(update_fields=['academic_class', 'slug', 'updated_at'])
                    audit_log['changes'].append({
                        'model': 'Subject',
                        'action': 'moved',
                        'subject_id': str(src_subj.id),
                        'subject_name': src_subj.name,
                        'from_class_id': str(source_cls.id),
                        'into_class_id': str(target_cls.id),
                    })
                    continue

                # Merge src_subj into existing dst_subj
                for course in src_subj.courses.all():
                    if not course.subjects.filter(id=dst_subj.id).exists():
                        course.subjects.add(dst_subj)
                    course.subjects.remove(src_subj)
                    audit_log['changes'].append({
                        'model': 'Course.subjects',
                        'course_id': str(course.id),
                        'from_subject_id': str(src_subj.id),
                        'into_subject_id': str(dst_subj.id),
                    })

                for model_cls, field_name in [
                    (Category, 'subject'),
                    (StudyMaterial, 'subject'),
                    (TestSection, 'subject'),
                    (Doubt, 'subject'),
                    (ScheduleEvent, 'subject'),
                    (ContentItem, 'subject'),
                    (Question, 'subject'),
                ]:
                    qs = model_cls.objects.filter(**{field_name: src_subj})
                    ids = [str(pk) for pk in qs.values_list('id', flat=True)]
                    if ids:
                        qs.update(**{field_name: dst_subj})
                        audit_log['changes'].append({
                            'model': model_cls.__name__,
                            'field': field_name,
                            'action': 'repointed',
                            'ids': ids,
                            'from_subject_id': str(src_subj.id),
                            'into_subject_id': str(dst_subj.id),
                        })

                # Merge or move Chapters under src_subj
                for src_chap in Chapter.objects.filter(subject=src_subj).order_by('order', 'name'):
                    dst_chap = Chapter.objects.filter(
                        subject=dst_subj,
                        name__iexact=src_chap.name,
                    ).first()

                    if not dst_chap:
                        new_chap_slug = _unique_slug_for_model(
                            Chapter.objects.filter(subject=dst_subj),
                            src_chap.slug,
                            100,
                        )
                        src_chap.subject = dst_subj
                        src_chap.slug = new_chap_slug
                        src_chap.save(update_fields=['subject', 'slug', 'updated_at'])
                        audit_log['changes'].append({
                            'model': 'Chapter',
                            'action': 'moved',
                            'chapter_id': str(src_chap.id),
                            'chapter_name': src_chap.name,
                            'from_subject_id': str(src_subj.id),
                            'into_subject_id': str(dst_subj.id),
                        })
                        continue

                    # Re-point DPP carefully: check for (course, chapter, dpp_number) uniqueness conflict
                    for dpp in DPP.objects.filter(chapter=src_chap):
                        if DPP.objects.filter(course=dpp.course, chapter=dst_chap, dpp_number=dpp.dpp_number).exists():
                            raise CommandError(
                                f"Refusing merge: DPP #{dpp.dpp_number} already exists under target chapter "
                                f"'{dst_chap.name}' ({dst_chap.id}). Resolve DPP number conflict first."
                            )
                        dpp.chapter = dst_chap
                        dpp.save(update_fields=['chapter', 'updated_at'])
                        audit_log['changes'].append({
                            'model': 'DPP',
                            'action': 'repointed',
                            'id': str(dpp.id),
                            'from_chapter_id': str(src_chap.id),
                            'into_chapter_id': str(dst_chap.id),
                        })

                    # Re-point CourseChapter M2M through table without violating (course, chapter) uniqueness
                    for cc in CourseChapter.objects.filter(chapter=src_chap):
                        if CourseChapter.objects.filter(course=cc.course, chapter=dst_chap).exists():
                            cc.delete()
                            audit_log['changes'].append({
                                'model': 'CourseChapter',
                                'action': 'deduplicated_deleted',
                                'course_id': str(cc.course_id),
                                'from_chapter_id': str(src_chap.id),
                                'into_chapter_id': str(dst_chap.id),
                            })
                        else:
                            cc.chapter = dst_chap
                            cc.save(update_fields=['chapter', 'updated_at'])
                            audit_log['changes'].append({
                                'model': 'CourseChapter',
                                'action': 'repointed',
                                'id': str(cc.id),
                                'from_chapter_id': str(src_chap.id),
                                'into_chapter_id': str(dst_chap.id),
                            })

                    for model_cls, field_name in [
                        (Topic, 'chapter'),
                        (Lecture, 'chapter'),
                        (StudyMaterial, 'chapter'),
                        (ScheduleEvent, 'chapter'),
                        (ContentItem, 'chapter'),
                        (Question, 'chapter'),
                    ]:
                        qs = model_cls.objects.filter(**{field_name: src_chap})
                        ids = [str(pk) for pk in qs.values_list('id', flat=True)]
                        if ids:
                            qs.update(**{field_name: dst_chap})
                            audit_log['changes'].append({
                                'model': model_cls.__name__,
                                'field': field_name,
                                'action': 'repointed',
                                'ids': ids,
                                'from_chapter_id': str(src_chap.id),
                                'into_chapter_id': str(dst_chap.id),
                            })

                    # Delete empty duplicate chapter
                    src_chap.delete()
                    audit_log['changes'].append({
                        'model': 'Chapter',
                        'action': 'deleted_merged_duplicate',
                        'chapter_id': str(src_chap.id),
                        'chapter_name': src_chap.name,
                        'merged_into_chapter_id': str(dst_chap.id),
                    })

                # Verify src_subj has zero remaining references before delete
                if (
                    src_subj.chapters.exists()
                    or src_subj.questions.exists()
                    or src_subj.test_sections.exists()
                    or src_subj.materials.exists()
                    or src_subj.content_items.exists()
                ):
                    raise CommandError(
                        f"Refusing merge: Subject '{src_subj.name}' ({src_subj.id}) still has linked records."
                    )

                src_subj.delete()
                audit_log['changes'].append({
                    'model': 'Subject',
                    'action': 'deleted_merged_duplicate',
                    'subject_id': str(src_subj.id),
                    'subject_name': src_subj.name,
                    'merged_into_subject_id': str(dst_subj.id),
                })

            # 3. Verify zero remaining links on source_cls and zero global data loss
            if source_cls.subjects.exists() or source_cls.courses.exists():
                raise CommandError(
                    f"Refusing delete: source AcademicClass '{source_cls.name}' still has linked subjects or courses."
                )

            if (
                Lecture.objects.count() != pre_global_lectures
                or Question.objects.count() != pre_global_questions
                or Test.objects.count() != pre_global_tests
                or DPP.objects.count() != pre_global_dpps
                or StudyMaterial.objects.count() != pre_global_materials
                or ContentItem.objects.count() != pre_global_content_items
            ):
                raise CommandError('Refusing commit: global content counts changed unexpectedly (potential data loss).')

            post_target = self._snapshot_counts(target_cls)
            audit_log['post_counts'] = {'target': post_target}

            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write(
                    self.style.WARNING(
                        f"[DRY RUN] Would merge '{source_cls.name}' ({source_cls.id}) into '{target_cls.name}' ({target_cls.id}). "
                        f"{len(audit_log['changes'])} change(s) planned. Target post-counts: {post_target}"
                    )
                )
                return

            # Write JSON audit log before deleting source_cls
            log_path = Path(options['log_file']) if options['log_file'] else (
                Path(settings.BASE_DIR) / 'logs' / f"merge_classes_{source_cls.id}_into_{target_cls.id}.json"
            )
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(json.dumps(audit_log, indent=2), encoding='utf-8')

            source_cls.delete()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Merged '{source_cls.name}' ({source_cls.id}) into '{target_cls.name}' ({target_cls.id}). "
                    f"Audit log written to {log_path}. Target counts: {post_target}"
                )
            )
