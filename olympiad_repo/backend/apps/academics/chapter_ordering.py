import re
from typing import Dict, List, Optional, Tuple
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError

from apps.coursecontent.models import ContentItem
from apps.questions.models import DPP
from .models import Chapter, CourseChapter, Lecture, OrderBackupSnapshot, Subject

ROMAN_MAP = {
    'I': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5,
    'VI': 6, 'VII': 7, 'VIII': 8, 'IX': 9, 'X': 10,
    'XI': 11, 'XII': 12,
}
PART_ROMAN_RE = re.compile(r'\bpart[\s\-_:]*([IVX]+)\b', re.IGNORECASE)
LEADING_NUM_RE = re.compile(r'^\s*(?:ch(?:apter)?|lec(?:ture)?|dpp|module|unit|part)?[\s\-_.:#]*(\d+)\b', re.IGNORECASE)
ANY_NUM_RE = re.compile(r'\b(\d+)\b')


def extract_title_sort_key(title: str) -> Tuple[int, int]:
    """
    Extracts numeric / Roman ordering hint from a title:
    1) Leading number (e.g., "02. Kinematics", "Lecture 3", "DPP 4")
    2) "Part-I / Part II / Part-III"
    3) First embedded integer
    Returns (has_no_number_flag, numeric_value) so numbered titles sort before unnumbered ones.
    """
    text = (title or '').strip()
    m_lead = LEADING_NUM_RE.match(text)
    if m_lead:
        return (0, int(m_lead.group(1)))

    m_roman = PART_ROMAN_RE.search(text)
    if m_roman:
        val = ROMAN_MAP.get(m_roman.group(1).upper())
        if val is not None:
            return (0, val)

    m_any = ANY_NUM_RE.search(text)
    if m_any:
        return (0, int(m_any.group(1)))

    return (1, 0)


def is_clean_1_to_n(values: List[int]) -> bool:
    if not values:
        return True
    return values == list(range(1, len(values) + 1))


def _sync_course_chapters_for_subject(subject_id) -> None:
    """
    Syncs CourseChapter.order to match Chapter.order for every course linked to chapters in this subject,
    keeping per-course CourseChapter.order 1..n without gaps.
    """
    course_ids = list(
        CourseChapter.objects.filter(chapter__subject_id=subject_id)
        .values_list('course_id', flat=True)
        .distinct()
    )
    for cid in course_ids:
        links = list(
            CourseChapter.objects.select_for_update()
            .filter(course_id=cid)
            .select_related('chapter')
            .order_by('chapter__order', 'chapter__name', 'id')
        )
        to_update = []
        for idx, cc in enumerate(links, start=1):
            if cc.order != idx:
                cc.order = idx
                to_update.append(cc)
        if to_update:
            CourseChapter.objects.bulk_update(to_update, ['order'])


def move_chapter(chapter_id: str, target_position: int) -> List[Chapter]:
    if not isinstance(target_position, int):
        raise DRFValidationError({'position': 'Position must be an integer.'})

    with transaction.atomic():
        try:
            target = Chapter.objects.select_for_update().get(id=chapter_id)
        except Chapter.DoesNotExist:
            raise NotFound('Chapter not found.')

        siblings = list(
            Chapter.objects.select_for_update()
            .filter(subject_id=target.subject_id)
            .order_by('order', 'created_at', 'id')
        )
        total = len(siblings)
        if target_position < 1 or target_position > total:
            raise DRFValidationError({'position': f'Position must be between 1 and {total}.'})

        idx = next((i for i, ch in enumerate(siblings) if str(ch.id) == str(target.id)), 0)
        if idx != target_position - 1:
            item = siblings.pop(idx)
            siblings.insert(target_position - 1, item)

        to_update = []
        for pos, ch in enumerate(siblings, start=1):
            if ch.order != pos:
                ch.order = pos
                to_update.append(ch)
        if to_update:
            Chapter.objects.bulk_update(to_update, ['order'])

        _sync_course_chapters_for_subject(target.subject_id)

    return siblings


def reorder_chapters(subject_id: str, ordered_ids: List[str]) -> List[Chapter]:
    if not isinstance(ordered_ids, list):
        raise DRFValidationError({'ordered_ids': 'ordered_ids must be a list.'})
    str_ids = [str(x) for x in ordered_ids]
    if len(str_ids) != len(set(str_ids)):
        raise DRFValidationError({'ordered_ids': 'Duplicate chapter IDs are not allowed.'})

    with transaction.atomic():
        siblings = list(
            Chapter.objects.select_for_update()
            .filter(subject_id=subject_id)
            .order_by('order', 'created_at', 'id')
        )
        by_id = {str(ch.id): ch for ch in siblings}
        if set(str_ids) != set(by_id.keys()):
            raise DRFValidationError({'ordered_ids': 'ordered_ids must match all chapters in this subject.'})

        reordered = [by_id[cid] for cid in str_ids]
        to_update = []
        for pos, ch in enumerate(reordered, start=1):
            if ch.order != pos:
                ch.order = pos
                to_update.append(ch)
        if to_update:
            Chapter.objects.bulk_update(to_update, ['order'])

        _sync_course_chapters_for_subject(subject_id)

    return reordered


def _get_content_queryset(chapter_id: str, kind: str):
    k = (kind or '').upper().strip()
    if k == 'LECTURES':
        return Lecture.objects.select_for_update().filter(chapter_id=chapter_id).order_by('order', 'lecture_number', 'created_at', 'id'), 'LECTURES'
    if k in ('MODULES', 'SHORT_NOTES'):
        return (
            ContentItem.objects.select_for_update()
            .filter(chapter_id=chapter_id, section__section_type=k)
            .order_by('order', 'created_at', 'id'),
            k,
        )
    if k == 'DPP':
        return DPP.objects.select_for_update().filter(chapter_id=chapter_id).order_by('order', 'dpp_number', 'created_at', 'id'), 'DPP'
    raise DRFValidationError({'kind': "kind must be one of LECTURES, MODULES, SHORT_NOTES, DPP."})


def _save_reordered_content(items, kind: str) -> None:
    to_update = []
    if kind == 'LECTURES':
        for pos, item in enumerate(items, start=1):
            if item.order != pos or item.lecture_number != pos:
                item.order = pos
                item.lecture_number = pos
                to_update.append(item)
        if to_update:
            Lecture.objects.bulk_update(to_update, ['order', 'lecture_number'])
    elif kind in ('MODULES', 'SHORT_NOTES'):
        for pos, item in enumerate(items, start=1):
            if item.order != pos:
                item.order = pos
                to_update.append(item)
        if to_update:
            ContentItem.objects.bulk_update(to_update, ['order'])
    elif kind == 'DPP':
        for pos, item in enumerate(items, start=1):
            if item.order != pos:
                item.order = pos
                to_update.append(item)
        if to_update:
            DPP.objects.bulk_update(to_update, ['order'])


def move_chapter_content(chapter_id: str, kind: str, item_id: str, target_position: int):
    if not isinstance(target_position, int):
        raise DRFValidationError({'position': 'Position must be an integer.'})

    with transaction.atomic():
        qs, norm_kind = _get_content_queryset(chapter_id, kind)
        items = list(qs)
        total = len(items)
        if total == 0:
            raise NotFound('Item not found.')
        if target_position < 1 or target_position > total:
            raise DRFValidationError({'position': f'Position must be between 1 and {total}.'})

        idx = next((i for i, it in enumerate(items) if str(it.id) == str(item_id)), None)
        if idx is None:
            raise NotFound('Item not found in this chapter.')

        if idx != target_position - 1:
            moved = items.pop(idx)
            items.insert(target_position - 1, moved)

        _save_reordered_content(items, norm_kind)
    return items


def reorder_chapter_content(chapter_id: str, kind: str, ordered_ids: List[str]):
    if not isinstance(ordered_ids, list):
        raise DRFValidationError({'ordered_ids': 'ordered_ids must be a list.'})
    str_ids = [str(x) for x in ordered_ids]
    if len(str_ids) != len(set(str_ids)):
        raise DRFValidationError({'ordered_ids': 'Duplicate item IDs are not allowed.'})

    with transaction.atomic():
        qs, norm_kind = _get_content_queryset(chapter_id, kind)
        items = list(qs)
        by_id = {str(it.id): it for it in items}
        if set(str_ids) != set(by_id.keys()):
            raise DRFValidationError({'ordered_ids': 'ordered_ids must match all items in this chapter.'})

        reordered = [by_id[iid] for iid in str_ids]
        _save_reordered_content(reordered, norm_kind)
    return reordered


def _audit_sequence(orders: List[int]) -> dict:
    seen = set()
    dups = sorted({o for o in orders if orders.count(o) > 1})
    zero_count = orders.count(0)
    expected = set(range(1, len(orders) + 1))
    gaps = sorted(expected - set(orders)) if orders else []
    return {
        'count': len(orders),
        'is_clean': is_clean_1_to_n(orders),
        'zero_ties': zero_count,
        'duplicates': dups,
        'gaps': gaps,
    }


def generate_order_report() -> dict:
    subjects_report = []
    for subj in Subject.objects.select_related('academic_class').order_by('order', 'name'):
        chapters = list(Chapter.objects.filter(subject=subj).order_by('order', 'name', 'id'))
        chap_orders = [ch.order for ch in chapters]
        chap_audit = _audit_sequence(chap_orders)

        chapter_details = []
        for ch in chapters:
            lecs = list(Lecture.objects.filter(chapter=ch).order_by('order', 'lecture_number', 'id'))
            mods = list(ContentItem.objects.filter(chapter=ch, section__section_type='MODULES').order_by('order', 'created_at', 'id'))
            notes = list(ContentItem.objects.filter(chapter=ch, section__section_type='SHORT_NOTES').order_by('order', 'created_at', 'id'))
            dpps = list(DPP.objects.filter(chapter=ch).order_by('order', 'dpp_number', 'id'))

            chapter_details.append({
                'id': str(ch.id),
                'name': ch.name,
                'order': ch.order,
                'lectures': _audit_sequence([l.order for l in lecs]),
                'modules': _audit_sequence([m.order for m in mods]),
                'short_notes': _audit_sequence([n.order for n in notes]),
                'dpps': _audit_sequence([d.order for d in dpps]),
            })

        subjects_report.append({
            'subject_id': subj.id,
            'subject_name': subj.name,
            'class_name': subj.academic_class.name if subj.academic_class else '',
            'chapters_audit': chap_audit,
            'chapters': chapter_details,
        })

    return {'subjects': subjects_report}


def create_order_backup(note: str = '') -> OrderBackupSnapshot:
    snapshot = {
        'chapters': {str(ch.id): ch.order for ch in Chapter.objects.all()},
        'course_chapters': {str(cc.id): cc.order for cc in CourseChapter.objects.all()},
        'lectures': {str(l.id): [l.order, l.lecture_number] for l in Lecture.objects.all()},
        'content_items': {str(ci.id): ci.order for ci in ContentItem.objects.all()},
        'dpps': {str(d.id): d.order for d in DPP.objects.all()},
    }
    return OrderBackupSnapshot.objects.create(note=note[:255], snapshot_data=snapshot)


def _propose_sequence(items, title_attr: str, order_attr: str = 'order') -> Tuple[bool, list]:
    orders = [getattr(it, order_attr) for it in items]
    already_clean = is_clean_1_to_n(orders)
    if already_clean:
        proposed = items
    else:
        proposed = sorted(
            items,
            key=lambda it: (extract_title_sort_key(getattr(it, title_attr, '')), it.created_at, str(it.id)),
        )
    rows = [
        {
            'id': str(it.id),
            'title': getattr(it, title_attr, ''),
            'old_order': getattr(it, order_attr),
            'proposed_order': idx,
        }
        for idx, it in enumerate(proposed, start=1)
    ]
    return already_clean, rows


def propose_clean_order() -> dict:
    sequences = []
    for subj in Subject.objects.select_related('academic_class').order_by('order', 'name'):
        chapters = list(Chapter.objects.filter(subject=subj).order_by('order', 'created_at', 'id'))
        if chapters:
            clean, rows = _propose_sequence(chapters, 'name')
            sequences.append({
                'scope_type': 'CHAPTERS',
                'scope_id': str(subj.id),
                'scope_label': f"{subj.academic_class.name + ' › ' if subj.academic_class else ''}{subj.name}",
                'is_clean': clean,
                'items': rows,
            })

        for ch in chapters:
            lecs = list(Lecture.objects.filter(chapter=ch).order_by('order', 'lecture_number', 'created_at', 'id'))
            if lecs:
                clean, rows = _propose_sequence(lecs, 'title')
                sequences.append({
                    'scope_type': 'LECTURES',
                    'scope_id': str(ch.id),
                    'scope_label': f"{subj.name} › {ch.name} › Lectures",
                    'is_clean': clean,
                    'items': rows,
                })

            mods = list(ContentItem.objects.filter(chapter=ch, section__section_type='MODULES').order_by('order', 'created_at', 'id'))
            if mods:
                clean, rows = _propose_sequence(mods, 'title')
                sequences.append({
                    'scope_type': 'MODULES',
                    'scope_id': str(ch.id),
                    'scope_label': f"{subj.name} › {ch.name} › Modules",
                    'is_clean': clean,
                    'items': rows,
                })

            notes = list(ContentItem.objects.filter(chapter=ch, section__section_type='SHORT_NOTES').order_by('order', 'created_at', 'id'))
            if notes:
                clean, rows = _propose_sequence(notes, 'title')
                sequences.append({
                    'scope_type': 'SHORT_NOTES',
                    'scope_id': str(ch.id),
                    'scope_label': f"{subj.name} › {ch.name} › Short Notes",
                    'is_clean': clean,
                    'items': rows,
                })

            dpps = list(DPP.objects.filter(chapter=ch).order_by('order', 'dpp_number', 'created_at', 'id'))
            if dpps:
                clean, rows = _propose_sequence(dpps, 'title')
                sequences.append({
                    'scope_type': 'DPP',
                    'scope_id': str(ch.id),
                    'scope_label': f"{subj.name} › {ch.name} › DPP",
                    'is_clean': clean,
                    'items': rows,
                })

    return {'sequences': sequences}


def apply_clean_order(overrides: Optional[Dict[str, List[str]]] = None, note: str = 'Cleanup apply') -> OrderBackupSnapshot:
    """
    Applies 1..n cleanup idempotently inside a transaction, creating a backup snapshot first.
    `overrides` optionally maps "<scope_type>:<scope_id>" -> [ordered_item_ids] from admin drag edits.
    Never modifies IDs, slugs, or foreign key links.
    """
    overrides = overrides or {}
    proposal = propose_clean_order()

    with transaction.atomic():
        backup = create_order_backup(note=note)

        for seq in proposal['sequences']:
            scope_type = seq['scope_type']
            scope_id = seq['scope_id']
            key = f"{scope_type}:{scope_id}"
            ordered_ids = overrides.get(key) or [row['id'] for row in seq['items']]

            if scope_type == 'CHAPTERS':
                reorder_chapters(scope_id, ordered_ids)
            else:
                reorder_chapter_content(scope_id, scope_type, ordered_ids)

        backup.applied_at = timezone.now()
        backup.save(update_fields=['applied_at'])

    return backup


def undo_order_backup(backup_id: Optional[str] = None) -> OrderBackupSnapshot:
    with transaction.atomic():
        if backup_id:
            try:
                backup = OrderBackupSnapshot.objects.select_for_update().get(id=backup_id)
            except OrderBackupSnapshot.DoesNotExist:
                raise NotFound('Order backup snapshot not found.')
        else:
            backup = (
                OrderBackupSnapshot.objects.select_for_update()
                .filter(applied_at__isnull=False, restored_at__isnull=True)
                .order_by('-applied_at', '-created_at')
                .first()
            )
            if not backup:
                raise NotFound('No applied order backup snapshot found to undo.')

        data = backup.snapshot_data or {}

        chap_map = data.get('chapters') or {}
        if chap_map:
            chaps = list(Chapter.objects.select_for_update().filter(id__in=list(chap_map.keys())))
            for ch in chaps:
                ch.order = int(chap_map[str(ch.id)])
            Chapter.objects.bulk_update(chaps, ['order'])

        cc_map = data.get('course_chapters') or {}
        if cc_map:
            ccs = list(CourseChapter.objects.select_for_update().filter(id__in=list(cc_map.keys())))
            for cc in ccs:
                cc.order = int(cc_map[str(cc.id)])
            CourseChapter.objects.bulk_update(ccs, ['order'])

        lec_map = data.get('lectures') or {}
        if lec_map:
            lecs = list(Lecture.objects.select_for_update().filter(id__in=list(lec_map.keys())))
            for l in lecs:
                vals = lec_map[str(l.id)]
                l.order = int(vals[0])
                l.lecture_number = int(vals[1])
            Lecture.objects.bulk_update(lecs, ['order', 'lecture_number'])

        ci_map = data.get('content_items') or {}
        if ci_map:
            cis = list(ContentItem.objects.select_for_update().filter(id__in=list(ci_map.keys())))
            for ci in cis:
                ci.order = int(ci_map[str(ci.id)])
            ContentItem.objects.bulk_update(cis, ['order'])

        dpp_map = data.get('dpps') or {}
        if dpp_map:
            dpps = list(DPP.objects.select_for_update().filter(id__in=list(dpp_map.keys())))
            for d in dpps:
                d.order = int(dpp_map[str(d.id)])
            DPP.objects.bulk_update(dpps, ['order'])

        backup.restored_at = timezone.now()
        backup.save(update_fields=['restored_at'])

    return backup
