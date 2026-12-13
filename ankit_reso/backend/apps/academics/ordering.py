from typing import Dict, List, Optional
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError

from .models import Course, CourseCategory


def _clear_cache() -> None:
    from .pricing_views import clear_pricing_cache
    clear_pricing_cache()


def _renumber_categories_locked(categories: List[CourseCategory]) -> List[CourseCategory]:
    to_update: List[CourseCategory] = []
    for idx, cat in enumerate(categories, start=1):
        if cat.order != idx:
            cat.order = idx
            to_update.append(cat)
    if to_update:
        CourseCategory.objects.bulk_update(to_update, ['order'])
    return categories


def _renumber_courses_locked(courses: List[Course]) -> List[Course]:
    to_update: List[Course] = []
    for idx, course in enumerate(courses, start=1):
        if course.display_order != idx:
            course.display_order = idx
            to_update.append(course)
    if to_update:
        Course.objects.bulk_update(to_update, ['display_order'])
    return courses


def renumber_all_categories() -> List[CourseCategory]:
    with transaction.atomic():
        cats = list(CourseCategory.objects.select_for_update().order_by('order', 'created_at', 'id'))
        _renumber_categories_locked(cats)
    _clear_cache()
    return cats


def renumber_courses_for_category(category_id) -> List[Course]:
    with transaction.atomic():
        courses = list(
            Course.objects.select_for_update()
            .filter(category_id=category_id)
            .order_by('display_order', 'created_at', 'id')
        )
        _renumber_courses_locked(courses)
    _clear_cache()
    return courses


def move_category(category_id: str, target_position: int) -> List[CourseCategory]:
    if not isinstance(target_position, int):
        raise DRFValidationError({'position': 'Position must be an integer.'})

    with transaction.atomic():
        cats = list(CourseCategory.objects.select_for_update().order_by('order', 'created_at', 'id'))
        total = len(cats)
        if total == 0:
            raise NotFound('Category not found.')
        if target_position < 1 or target_position > total:
            raise DRFValidationError({'position': f'Position must be between 1 and {total}.'})

        idx = next((i for i, c in enumerate(cats) if str(c.id) == str(category_id)), None)
        if idx is None:
            raise NotFound('Category not found.')

        if idx != target_position - 1:
            cat = cats.pop(idx)
            cats.insert(target_position - 1, cat)
        _renumber_categories_locked(cats)

    _clear_cache()
    return cats


def move_course(
    course_id: str,
    target_position: Optional[int] = None,
    target_category_id: Optional[str] = None,
) -> List[Course]:
    with transaction.atomic():
        try:
            course = Course.objects.select_for_update().get(id=course_id)
        except Course.DoesNotExist:
            raise NotFound('Course not found.')

        old_cat_id = course.category_id
        if target_category_id is not None:
            if target_category_id == '':
                new_cat_id = None
            else:
                try:
                    new_cat = CourseCategory.objects.get(id=target_category_id)
                except CourseCategory.DoesNotExist:
                    raise NotFound('Target category not found.')
                new_cat_id = new_cat.id
        else:
            new_cat_id = old_cat_id

        if str(new_cat_id) != str(old_cat_id):
            old_siblings = list(
                Course.objects.select_for_update()
                .filter(category_id=old_cat_id)
                .exclude(id=course.id)
                .order_by('display_order', 'created_at', 'id')
            )
            _renumber_courses_locked(old_siblings)

            new_siblings = list(
                Course.objects.select_for_update()
                .filter(category_id=new_cat_id)
                .exclude(id=course.id)
                .order_by('display_order', 'created_at', 'id')
            )
            total_new = len(new_siblings) + 1
            if target_position is None:
                pos = total_new
            else:
                if not isinstance(target_position, int) or target_position < 1 or target_position > total_new:
                    raise DRFValidationError({'position': f'Position must be between 1 and {total_new}.'})
                pos = target_position

            course.category_id = new_cat_id
            course.save(update_fields=['category'])
            new_siblings.insert(pos - 1, course)
            _renumber_courses_locked(new_siblings)
            result = new_siblings
        else:
            siblings = list(
                Course.objects.select_for_update()
                .filter(category_id=new_cat_id)
                .order_by('display_order', 'created_at', 'id')
            )
            total = len(siblings)
            if total == 0:
                raise NotFound('Course not found.')
            if target_position is None:
                pos = total
            else:
                if not isinstance(target_position, int) or target_position < 1 or target_position > total:
                    raise DRFValidationError({'position': f'Position must be between 1 and {total}.'})
                pos = target_position

            idx = next((i for i, c in enumerate(siblings) if str(c.id) == str(course.id)), None)
            if idx is None:
                raise NotFound('Course not found.')
            if idx != pos - 1:
                moved = siblings.pop(idx)
                siblings.insert(pos - 1, moved)
            _renumber_courses_locked(siblings)
            result = siblings

    _clear_cache()
    return result


def find_empty_categories_before_last(
    ordered_categories: List[CourseCategory],
    courses_by_category: Optional[Dict[str, List[str]]] = None,
) -> List[dict]:
    """
    Checks positions 1..n-1: every category before the last must have at least one published course.
    """
    if len(ordered_categories) <= 1:
        return []

    published_ids = set(
        str(cid) for cid in Course.objects.filter(is_published=True).values_list('id', flat=True)
    )

    empty: List[dict] = []
    for pos, cat in enumerate(ordered_categories[:-1], start=1):
        cat_id_str = str(cat.id)
        if courses_by_category is not None and cat_id_str in courses_by_category:
            has_pub = any(str(cid) in published_ids for cid in courses_by_category[cat_id_str])
        else:
            has_pub = Course.objects.filter(category_id=cat.id, is_published=True).exists()

        if not has_pub:
            empty.append({
                'id': cat_id_str,
                'name': cat.name,
                'slug': cat.slug,
                'position': pos,
            })
    return empty


def reorder_all(
    category_ids: List[str],
    courses_by_category: Optional[Dict[str, List[str]]] = None,
    confirm_empty: bool = False,
) -> List[CourseCategory]:
    if not isinstance(category_ids, list):
        raise DRFValidationError({'category_ids': 'category_ids must be a list.'})

    str_cat_ids = [str(cid) for cid in category_ids]
    if len(str_cat_ids) != len(set(str_cat_ids)):
        raise DRFValidationError({'category_ids': 'Duplicate category IDs are not allowed.'})

    normalized_courses_map: Optional[Dict[str, List[str]]] = None
    if courses_by_category is not None:
        if not isinstance(courses_by_category, dict):
            raise DRFValidationError({'courses_by_category': 'courses_by_category must be an object.'})
        normalized_courses_map = {}
        seen_course_ids = set()
        for cat_key, c_ids in courses_by_category.items():
            if not isinstance(c_ids, list):
                raise DRFValidationError({'courses_by_category': f'Course list for {cat_key} must be a list.'})
            str_c_ids = [str(x) for x in c_ids]
            if len(str_c_ids) != len(set(str_c_ids)):
                raise DRFValidationError({'courses_by_category': 'Duplicate course IDs are not allowed.'})
            overlap = seen_course_ids.intersection(str_c_ids)
            if overlap:
                raise DRFValidationError({'courses_by_category': 'A course cannot appear in multiple categories.'})
            seen_course_ids.update(str_c_ids)
            normalized_courses_map[str(cat_key)] = str_c_ids

    with transaction.atomic():
        cats = list(CourseCategory.objects.select_for_update().order_by('order', 'created_at', 'id'))
        cats_by_id = {str(c.id): c for c in cats}
        if set(str_cat_ids) != set(cats_by_id.keys()):
            raise DRFValidationError({'category_ids': 'category_ids must include every category exactly once.'})

        ordered_cats = [cats_by_id[cid] for cid in str_cat_ids]

        empty_cats = find_empty_categories_before_last(ordered_cats, normalized_courses_map)
        if empty_cats and not confirm_empty:
            raise DRFValidationError({
                'requires_confirmation': True,
                'empty_categories': empty_cats,
                'detail': 'One or more categories in positions 1..n-1 have no published courses and will be hidden from students.',
            })

        _renumber_categories_locked(ordered_cats)

        if normalized_courses_map is not None:
            all_courses = list(Course.objects.select_for_update().order_by('display_order', 'created_at', 'id'))
            courses_by_id = {str(c.id): c for c in all_courses}

            for cat_key, c_ids in normalized_courses_map.items():
                if cat_key not in cats_by_id:
                    raise DRFValidationError({'courses_by_category': f'Unknown category ID: {cat_key}'})
                target_cat = cats_by_id[cat_key]
                to_update: List[Course] = []
                for pos, cid in enumerate(c_ids, start=1):
                    course = courses_by_id.get(cid)
                    if course is None:
                        raise DRFValidationError({'courses_by_category': f'Unknown course ID: {cid}'})
                    if str(course.category_id) != str(target_cat.id) or course.display_order != pos:
                        course.category = target_cat
                        course.display_order = pos
                        to_update.append(course)
                if to_update:
                    Course.objects.bulk_update(to_update, ['category', 'display_order'])

    _clear_cache()
    return ordered_cats
