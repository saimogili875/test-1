from decimal import Decimal
from typing import List
from django.core.cache import cache
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError

from .models import (
    AcademicClass,
    Course,
    CourseCategory,
    HomeCourse,
    HomeCourseClass,
    HomeCoursesSettings,
)

HOME_COURSES_PUBLIC_CACHE_KEY = 'academics:home_courses:public:v1'
HOME_COURSES_CACHE_TTL = 60
ADDON_TYPES = {'ADVANCED_BOOK_DIGITAL', 'COACHING_TEST_SERIES'}


def clear_home_courses_cache() -> None:
    cache.delete(HOME_COURSES_PUBLIC_CACHE_KEY)


def compute_home_course_payload(course: Course) -> dict:
    """
    Computes modules, add-ons, features, individual_value, original_price, price,
    you_save, and savings_percent strictly on the server.
    """
    all_addons = [a for a in course.addons.all() if a.is_published]
    all_addons.sort(key=lambda a: (a.order, a.price, a.created_at))

    modules = [a for a in all_addons if a.addon_type not in ADDON_TYPES]
    addons = [a for a in all_addons if a.addon_type in ADDON_TYPES]
    features = sorted(course.course_features.all(), key=lambda f: (f.order, f.created_at))

    price = Decimal(str(course.price or 0))
    individual_value = sum((Decimal(str(m.price or 0)) for m in modules), Decimal('0.00'))

    raw_orig = Decimal(str(course.original_price)) if course.original_price is not None else Decimal('0.00')
    if raw_orig > price:
        original_price = raw_orig
    elif individual_value > price:
        original_price = individual_value
    else:
        original_price = price

    baseline_for_savings = individual_value if individual_value > price else original_price
    you_save = max(Decimal('0.00'), baseline_for_savings - price)
    savings_percent = int(round((original_price - price) / original_price * 100)) if original_price > price else 0

    return {
        'id': str(course.id),
        'slug': course.slug,
        'name': course.title,
        'tagline': course.tagline or course.subtitle,
        'description': course.description,
        'has_live_classes': bool(course.has_live_classes),
        'price': str(price),
        'original_price': str(original_price) if original_price > price else None,
        'individual_value': str(individual_value),
        'you_save': str(you_save),
        'savings_percent': savings_percent,
        'modules': [
            {
                'id': str(m.id),
                'addon_type': m.addon_type,
                'title': m.title,
                'price': str(m.price),
            }
            for m in modules
        ],
        'addons': [
            {
                'id': str(a.id),
                'addon_type': a.addon_type,
                'title': a.title,
                'price': str(a.price),
            }
            for a in addons
        ],
        'features': [
            {'id': str(f.id), 'text': f.text, 'order': f.order}
            for f in features
        ],
    }


def _renumber_classes_locked(classes: List[HomeCourseClass]) -> None:
    to_update = []
    for idx, hc in enumerate(classes, start=1):
        if hc.position != idx:
            hc.position = idx
            to_update.append(hc)
    if to_update:
        HomeCourseClass.objects.bulk_update(to_update, ['position'])


def _renumber_courses_locked(entries: List[HomeCourse]) -> None:
    to_update = []
    for idx, entry in enumerate(entries, start=1):
        if entry.position != idx:
            entry.position = idx
            to_update.append(entry)
    if to_update:
        HomeCourse.objects.bulk_update(to_update, ['position'])


def add_home_class(academic_class_id: str) -> HomeCourseClass:
    try:
        ac = AcademicClass.objects.get(id=academic_class_id)
    except AcademicClass.DoesNotExist:
        raise NotFound('AcademicClass not found.')

    with transaction.atomic():
        locked = list(HomeCourseClass.objects.select_for_update().order_by('position', 'id'))
        if any(str(hc.academic_class_id) == str(ac.id) for hc in locked):
            raise DRFValidationError({'academic_class_id': 'This class is already added to Home Page Courses.'})
        _renumber_classes_locked(locked)
        hc = HomeCourseClass.objects.create(academic_class=ac, position=len(locked) + 1)

    clear_home_courses_cache()
    return hc


def remove_home_class(home_class_id: str) -> None:
    with transaction.atomic():
        locked = list(HomeCourseClass.objects.select_for_update().order_by('position', 'id'))
        target = next((hc for hc in locked if str(hc.id) == str(home_class_id)), None)
        if not target:
            raise NotFound('HomeCourseClass not found.')
        remaining = [hc for hc in locked if str(hc.id) != str(home_class_id)]
        target.delete()
        _renumber_classes_locked(remaining)
    clear_home_courses_cache()


def move_home_class(home_class_id: str, target_position: int) -> List[HomeCourseClass]:
    if not isinstance(target_position, int):
        raise DRFValidationError({'position': 'Position must be an integer.'})

    with transaction.atomic():
        locked = list(HomeCourseClass.objects.select_for_update().order_by('position', 'id'))
        total = len(locked)
        if total == 0:
            raise NotFound('HomeCourseClass not found.')
        if target_position < 1 or target_position > total:
            raise DRFValidationError({'position': f'Position must be between 1 and {total}.'})

        idx = next((i for i, hc in enumerate(locked) if str(hc.id) == str(home_class_id)), None)
        if idx is None:
            raise NotFound('HomeCourseClass not found.')

        if idx != target_position - 1:
            item = locked.pop(idx)
            locked.insert(target_position - 1, item)
        _renumber_classes_locked(locked)

    clear_home_courses_cache()
    return locked


def reorder_home_classes(ordered_ids: List[str]) -> List[HomeCourseClass]:
    if not isinstance(ordered_ids, list):
        raise DRFValidationError({'ordered_ids': 'ordered_ids must be a list.'})
    str_ids = [str(x) for x in ordered_ids]
    if len(str_ids) != len(set(str_ids)):
        raise DRFValidationError({'ordered_ids': 'Duplicate class IDs are not allowed.'})

    with transaction.atomic():
        locked = list(HomeCourseClass.objects.select_for_update().order_by('position', 'id'))
        by_id = {str(hc.id): hc for hc in locked}
        if set(str_ids) != set(by_id.keys()):
            raise DRFValidationError({'ordered_ids': 'ordered_ids must match all HomeCourseClass entries.'})
        reordered = [by_id[cid] for cid in str_ids]
        _renumber_classes_locked(reordered)

    clear_home_courses_cache()
    return reordered


def add_home_course(home_class_id: str, course_id: str) -> HomeCourse:
    try:
        hc = HomeCourseClass.objects.get(id=home_class_id)
    except HomeCourseClass.DoesNotExist:
        raise NotFound('HomeCourseClass not found.')
    try:
        course = Course.objects.get(id=course_id)
    except Course.DoesNotExist:
        raise NotFound('Course not found.')

    with transaction.atomic():
        locked = list(
            HomeCourse.objects.select_for_update()
            .filter(home_class=hc)
            .order_by('position', 'id')
        )
        if any(str(entry.course_id) == str(course.id) for entry in locked):
            raise DRFValidationError({'course_id': 'This course is already ticked for this class.'})
        _renumber_courses_locked(locked)
        entry = HomeCourse.objects.create(home_class=hc, course=course, position=len(locked) + 1)

    clear_home_courses_cache()
    return entry


def remove_home_course(home_class_id: str, course_id: str) -> None:
    with transaction.atomic():
        locked = list(
            HomeCourse.objects.select_for_update()
            .filter(home_class_id=home_class_id)
            .order_by('position', 'id')
        )
        target = next((e for e in locked if str(e.course_id) == str(course_id)), None)
        if not target:
            raise NotFound('HomeCourse entry not found.')
        remaining = [e for e in locked if str(e.course_id) != str(course_id)]
        target.delete()
        _renumber_courses_locked(remaining)
    clear_home_courses_cache()


def move_home_course(home_class_id: str, course_id: str, target_position: int) -> List[HomeCourse]:
    if not isinstance(target_position, int):
        raise DRFValidationError({'position': 'Position must be an integer.'})

    with transaction.atomic():
        locked = list(
            HomeCourse.objects.select_for_update()
            .filter(home_class_id=home_class_id)
            .order_by('position', 'id')
        )
        total = len(locked)
        if total == 0:
            raise NotFound('HomeCourse entry not found.')
        if target_position < 1 or target_position > total:
            raise DRFValidationError({'position': f'Position must be between 1 and {total}.'})

        idx = next((i for i, e in enumerate(locked) if str(e.course_id) == str(course_id)), None)
        if idx is None:
            raise NotFound('HomeCourse entry not found.')

        if idx != target_position - 1:
            moved = locked.pop(idx)
            locked.insert(target_position - 1, moved)
        _renumber_courses_locked(locked)

    clear_home_courses_cache()
    return locked


def reorder_home_courses(home_class_id: str, ordered_course_ids: List[str]) -> List[HomeCourse]:
    if not isinstance(ordered_course_ids, list):
        raise DRFValidationError({'ordered_course_ids': 'ordered_course_ids must be a list.'})
    str_ids = [str(x) for x in ordered_course_ids]
    if len(str_ids) != len(set(str_ids)):
        raise DRFValidationError({'ordered_course_ids': 'Duplicate course IDs are not allowed.'})

    with transaction.atomic():
        locked = list(
            HomeCourse.objects.select_for_update()
            .filter(home_class_id=home_class_id)
            .order_by('position', 'id')
        )
        by_cid = {str(e.course_id): e for e in locked}
        if set(str_ids) != set(by_cid.keys()):
            raise DRFValidationError({'ordered_course_ids': 'ordered_course_ids must match all ticked courses in this class.'})
        reordered = [by_cid[cid] for cid in str_ids]
        _renumber_courses_locked(reordered)

    clear_home_courses_cache()
    return reordered


def report_home_courses_state() -> dict:
    """
    Read-only report of:
    - courses currently shown on the home page (via CourseCategory or HomeCourse)
    - published courses with no AcademicClass
    """
    legacy_categories = list(
        CourseCategory.objects.filter(is_published=True)
        .prefetch_related('courses__classes')
        .order_by('order', 'created_at')
    )
    currently_shown = []
    for cat in legacy_categories:
        for c in cat.courses.filter(is_published=True).order_by('display_order', 'created_at'):
            currently_shown.append({
                'category': cat.name,
                'course_id': str(c.id),
                'title': c.title,
                'slug': c.slug,
                'classes': [ac.name for ac in c.classes.all().order_by('order', 'name')],
            })

    no_class_courses = [
        {'id': str(c.id), 'title': c.title, 'slug': c.slug}
        for c in Course.objects.filter(is_published=True, classes__isnull=True).order_by('display_order', 'title')
    ]
    return {
        'currently_shown_legacy': currently_shown,
        'published_courses_without_class': no_class_courses,
    }


def seed_home_courses_from_current(apply: bool = False) -> dict:
    """
    Idempotent seed: creates HomeCoursesSettings, HomeCourseClass (ordered by AcademicClass.order),
    and HomeCourse rows for published courses linked to each class in display_order.
    """
    classes = list(AcademicClass.objects.order_by('order', 'name'))
    plan = []
    for ac in classes:
        courses = list(
            Course.objects.filter(is_published=True, classes=ac)
            .order_by('display_order', 'created_at', 'title')
        )
        if courses:
            plan.append({
                'academic_class': ac,
                'courses': courses,
            })

    if not apply:
        return {
            'applied': False,
            'classes': [
                {
                    'class_name': entry['academic_class'].name,
                    'class_slug': entry['academic_class'].slug,
                    'courses': [c.title for c in entry['courses']],
                }
                for entry in plan
            ],
        }

    with transaction.atomic():
        HomeCoursesSettings.get_solo()
        for entry in plan:
            ac = entry['academic_class']
            hc, _ = HomeCourseClass.objects.get_or_create(academic_class=ac)
            for c in entry['courses']:
                HomeCourse.objects.get_or_create(home_class=hc, course=c)

    clear_home_courses_cache()
    return {
        'applied': True,
        'classes': [
            {
                'class_name': entry['academic_class'].name,
                'class_slug': entry['academic_class'].slug,
                'courses': [c.title for c in entry['courses']],
            }
            for entry in plan
        ],
    }
