import re
from datetime import timedelta
from typing import Optional
from django.db.models import Q
from django.utils import timezone

from .models import VisitorLead, VisitorLeadSettings

INDIAN_PHONE_RE = re.compile(r'^[6-9]\d{9}$')


def normalize_indian_phone(raw_phone: Optional[str]) -> str:
    """
    Normalizes an Indian mobile number to 10 digits (e.g. +91 98765-43210 -> 9876543210).
    Returns '' if invalid.
    """
    if not raw_phone:
        return ''
    digits = re.sub(r'\D', '', str(raw_phone).strip())
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if INDIAN_PHONE_RE.match(digits):
        return digits
    return ''


def normalize_email(raw_email: Optional[str]) -> str:
    if not raw_email:
        return ''
    return str(raw_email).strip().lower()[:254]


def link_leads_for_user(user) -> int:
    """
    Links any unlinked VisitorLead matching the user's normalized phone or email.
    """
    if not user or not getattr(user, 'pk', None):
        return 0
    phone = normalize_indian_phone(getattr(user, 'phone_number', '') or getattr(user, 'phone', ''))
    email = normalize_email(getattr(user, 'email', ''))
    if not phone and not email:
        return 0

    query = Q()
    if phone:
        query |= Q(phone=phone)
    if email:
        query |= Q(email__iexact=email)

    return VisitorLead.objects.filter(query, converted_user__isnull=True).update(converted_user=user)


def link_leads_for_book_order(order) -> int:
    """
    Links any matching VisitorLead (by normalized phone, email, or visitor_id) to this BookOrder.
    """
    if not order or not getattr(order, 'pk', None):
        return 0
    phone = normalize_indian_phone(getattr(order, 'buyer_phone', ''))
    email = normalize_email(getattr(order, 'buyer_email', ''))
    visitor_id = (getattr(order, 'visitor_id', '') or '').strip()

    query = Q()
    if phone:
        query |= Q(phone=phone)
    if email:
        query |= Q(email__iexact=email)
    if visitor_id:
        query |= Q(visitor_id=visitor_id)

    if not query:
        return 0

    update_kwargs = {'converted_order': order}
    if getattr(order, 'user_id', None):
        VisitorLead.objects.filter(query, converted_user__isnull=True).update(converted_user=order.user)
    return VisitorLead.objects.filter(query, converted_order__isnull=True).update(**update_kwargs)


def purge_expired_leads() -> int:
    settings_obj = VisitorLeadSettings.get_solo()
    days = max(1, int(settings_obj.retention_days or 365))
    cutoff = timezone.now() - timedelta(days=days)
    deleted_count, _ = VisitorLead.objects.filter(last_seen__lt=cutoff).delete()
    return deleted_count


def delete_leads_by_contact(phone: Optional[str] = None, email: Optional[str] = None) -> int:
    norm_phone = normalize_indian_phone(phone)
    norm_email = normalize_email(email)
    if not norm_phone and not norm_email:
        return 0

    query = Q()
    if norm_phone:
        query |= Q(phone=norm_phone)
    if norm_email:
        query |= Q(email__iexact=norm_email)

    deleted_count, _ = VisitorLead.objects.filter(query).delete()
    return deleted_count
