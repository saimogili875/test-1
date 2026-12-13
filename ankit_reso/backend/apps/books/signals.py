from django.core.cache import cache
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from apps.academics.models import AcademicClass
from .class_linking import match_academic_class_for_book
from .models import BookOrder, BookPackage, BookPackageItem, BookProduct, LandingShowcaseItem, LandingShowcaseSettings

PUBLIC_PACKAGES_CACHE_KEY = 'books:packages:public:v1'
PUBLIC_LANDING_SHOWCASE_CACHE_KEY = 'books:landing_showcase:public:v1'


@receiver([post_save, post_delete], sender=BookPackage)
@receiver([post_save, post_delete], sender=BookPackageItem)
@receiver([post_save, post_delete], sender=BookProduct)
@receiver([post_save, post_delete], sender=LandingShowcaseItem)
@receiver([post_save, post_delete], sender=LandingShowcaseSettings)
def _invalidate_public_packages_cache(sender, **kwargs):
    cache.delete(PUBLIC_PACKAGES_CACHE_KEY)
    cache.delete(PUBLIC_LANDING_SHOWCASE_CACHE_KEY)


@receiver(post_save, sender=BookOrder)
def _link_visitor_leads_on_book_order(sender, instance, **kwargs):
    from apps.accounts.lead_services import link_leads_for_book_order
    link_leads_for_book_order(instance)


@receiver(pre_save, sender=BookProduct)
def _capture_previous_book_class_hints(sender, instance, **kwargs):
    if not instance.pk:
        instance._prev_title = None
        instance._prev_class_label = None
        return
    prev = BookProduct.objects.filter(pk=instance.pk).values('title', 'class_label').first()
    if prev:
        instance._prev_title = prev['title']
        instance._prev_class_label = prev['class_label']
    else:
        instance._prev_title = None
        instance._prev_class_label = None


@receiver(post_save, sender=BookProduct)
def _auto_link_book_academic_class(sender, instance, created, **kwargs):
    if getattr(instance, '_skip_auto_class_link', False):
        return

    all_classes = list(AcademicClass.objects.all().order_by('order', 'name'))
    if not all_classes:
        return

    matched = match_academic_class_for_book(instance.title, instance.class_label, all_classes)
    existing_ids = list(instance.academic_classes.values_list('id', flat=True))

    if created:
        if not existing_ids and matched is not None:
            instance.academic_classes.add(matched)
        return

    prev_title = getattr(instance, '_prev_title', None)
    prev_label = getattr(instance, '_prev_class_label', None)
    hints_changed = prev_title != instance.title or prev_label != instance.class_label
    if not hints_changed:
        # Existing book saved without changing title/class_label:
        # preserve admin's deliberate empty or manual selection.
        return

    if not existing_ids:
        if matched is not None:
            instance.academic_classes.add(matched)
        return

    prev_matched = match_academic_class_for_book(prev_title or '', prev_label or '', all_classes)
    if prev_matched is not None and len(existing_ids) == 1 and existing_ids[0] == prev_matched.id:
        if matched is not None:
            instance.academic_classes.set([matched])
        else:
            instance.academic_classes.clear()
