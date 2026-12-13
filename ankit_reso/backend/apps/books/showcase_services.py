from typing import List, Optional, Tuple
from django.core.cache import cache
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError

from .models import BookPackage, LandingShowcaseItem

PUBLIC_LANDING_SHOWCASE_CACHE_KEY = 'books:landing_showcase:public:v1'


def invalidate_landing_showcase_cache() -> None:
    cache.delete(PUBLIC_LANDING_SHOWCASE_CACHE_KEY)


def evaluate_package_visibility(package: BookPackage) -> Tuple[bool, Optional[str]]:
    """
    A featured package is visible on the landing page only if:
    1) the package itself is published, AND
    2) it has at least one book and all of its books still exist and are published.
    """
    if not package.is_published:
        return False, 'Package is unpublished.'

    items = list(package.items.all())
    if not items:
        return False, 'Package has no books.'

    unpublished_titles = [
        item.book.title
        for item in items
        if not item.book_id or not item.book.is_published
    ]
    if unpublished_titles:
        return False, f"Contains unpublished book(s): {', '.join(unpublished_titles)}"

    return True, None


def _renumber_locked_items(items: List[LandingShowcaseItem]) -> List[LandingShowcaseItem]:
    to_update: List[LandingShowcaseItem] = []
    for idx, item in enumerate(items, start=1):
        if item.position != idx:
            item.position = idx
            to_update.append(item)
    if to_update:
        LandingShowcaseItem.objects.bulk_update(to_update, ['position'])
    return items


def add_showcase_package(package: BookPackage) -> LandingShowcaseItem:
    if not package.is_published:
        raise DRFValidationError({'package_id': 'Only published packages can be featured on the landing page.'})

    with transaction.atomic():
        locked = list(
            LandingShowcaseItem.objects.select_for_update()
            .order_by('position', 'id')
        )
        if any(str(item.package_id) == str(package.id) for item in locked):
            raise DRFValidationError({'package_id': 'This package is already featured in Home Books.'})

        _renumber_locked_items(locked)
        item = LandingShowcaseItem.objects.create(
            package=package,
            position=len(locked) + 1,
        )
    invalidate_landing_showcase_cache()
    return item


def remove_showcase_item(item_id: str) -> List[LandingShowcaseItem]:
    with transaction.atomic():
        locked = list(
            LandingShowcaseItem.objects.select_for_update()
            .order_by('position', 'id')
        )
        target = next((it for it in locked if str(it.id) == str(item_id)), None)
        if target is None:
            raise NotFound('Showcase item not found.')

        remaining = [it for it in locked if str(it.id) != str(item_id)]
        target.delete()
        _renumber_locked_items(remaining)

    invalidate_landing_showcase_cache()
    return remaining


def move_showcase_item(item_id: str, target_position: int) -> List[LandingShowcaseItem]:
    with transaction.atomic():
        locked = list(
            LandingShowcaseItem.objects.select_for_update()
            .order_by('position', 'id')
        )
        total = len(locked)
        if total == 0:
            raise NotFound('Showcase item not found.')

        if not isinstance(target_position, int) or target_position < 1 or target_position > total:
            raise DRFValidationError({'position': f'Position must be between 1 and {total}.'})

        idx = next((i for i, it in enumerate(locked) if str(it.id) == str(item_id)), None)
        if idx is None:
            raise NotFound('Showcase item not found.')

        item = locked.pop(idx)
        locked.insert(target_position - 1, item)
        _renumber_locked_items(locked)

    invalidate_landing_showcase_cache()
    return locked


def reorder_showcase_items(ordered_ids: List[str]) -> List[LandingShowcaseItem]:
    if not isinstance(ordered_ids, list):
        raise DRFValidationError({'ordered_ids': 'ordered_ids must be a list.'})

    str_ids = [str(x) for x in ordered_ids]
    if len(str_ids) != len(set(str_ids)):
        raise DRFValidationError({'ordered_ids': 'Duplicate item IDs are not allowed.'})

    with transaction.atomic():
        locked = list(
            LandingShowcaseItem.objects.select_for_update()
            .order_by('position', 'id')
        )
        by_id = {str(it.id): it for it in locked}
        if set(str_ids) != set(by_id.keys()):
            raise DRFValidationError({
                'ordered_ids': 'ordered_ids must match the exact set of featured showcase items.'
            })

        reordered = [by_id[item_id] for item_id in str_ids]
        _renumber_locked_items(reordered)

    invalidate_landing_showcase_cache()
    return reordered
