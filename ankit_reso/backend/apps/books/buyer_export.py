import csv
import io
import uuid
from datetime import datetime
from typing import Iterable

from django.db import models
from django.utils import timezone
from openpyxl import Workbook

from apps.accounts.models import normalize_phone
from apps.adminpanel.student_export import neutralize_formula, style_excel_worksheet
from .models import BookOrder

BOOK_BUYER_EXPORT_COLUMNS = [
    ('buyer_name', 'Name', 'str'),
    ('buyer_class', 'Class', 'text'),
    ('buyer_phone', 'Phone', 'text'),
    ('buyer_email', 'Email', 'str'),
    ('shipping_address', 'Full Address', 'str'),
    ('city', 'City', 'str'),
    ('state', 'State', 'str'),
    ('pincode', 'Pincode', 'text'),
    ('items', 'Items', 'str'),
    ('base_amount', 'Base Amount (INR)', 'str'),
    ('gst_amount', 'GST (INR)', 'str'),
    ('total_inr', 'Total Amount (INR)', 'str'),
    ('razorpay_payment_id', 'Payment ID', 'text'),
    ('invoice_number', 'Invoice', 'text'),
    ('status', 'Status', 'text'),
    ('shipping_status', 'Shipping Status', 'text'),
    ('created_at', 'Order Date', 'datetime'),
    ('account_type', 'Account Type', 'text'),
    ('student_code', 'Student Code', 'text'),
]


def _is_uuid(val: str) -> bool:
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, TypeError):
        return False


def get_filtered_book_orders_queryset(params):
    qs = (
        BookOrder.objects.all()
        .select_related('product', 'package', 'academic_class', 'user__student_profile')
        .order_by('-created_at')
    )

    cls = (params.get('class') or '').strip()
    if cls:
        if _is_uuid(cls):
            qs = qs.filter(academic_class_id=cls)
        else:
            qs = qs.filter(models.Q(academic_class__slug=cls) | models.Q(buyer_class__iexact=cls))

    book = (params.get('book') or '').strip()
    if book:
        if _is_uuid(book):
            qs = qs.filter(product_id=book)
        else:
            qs = qs.filter(product__slug=book)

    package = (params.get('package') or '').strip()
    if package:
        if _is_uuid(package):
            qs = qs.filter(package_id=package)
        else:
            qs = qs.filter(package__slug=package)

    order_format = (params.get('format') or '').strip()
    if order_format:
        qs = qs.filter(format=order_format.upper())

    order_status = (params.get('status') or '').strip()
    if order_status:
        qs = qs.filter(status=order_status.upper())

    shipping_status = (params.get('shipping_status') or '').strip()
    if shipping_status:
        qs = qs.filter(shipping_status=shipping_status.upper())

    date_from = (params.get('date_from') or '').strip()
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)

    date_to = (params.get('date_to') or '').strip()
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)

    search = (params.get('search') or '').strip()
    if search:
        qs = qs.filter(
            models.Q(buyer_name__icontains=search)
            | models.Q(buyer_email__icontains=search)
            | models.Q(buyer_phone__icontains=search)
            | models.Q(buyer_class__icontains=search)
            | models.Q(invoice_number__icontains=search)
            | models.Q(razorpay_payment_id__icontains=search)
            | models.Q(product__title__icontains=search)
            | models.Q(package__title__icontains=search)
        )

    return qs


def _order_items_label(order: BookOrder) -> str:
    if order.package_id:
        snap = order.package_books_snapshot or []
        titles = [entry.get('title') for entry in snap if entry.get('title')]
        if titles:
            return f"{order.package.title} ({', '.join(titles)})"
        return order.package.title
    return order.product.title if order.product_id else ''


def build_buyer_export_record(order: BookOrder) -> dict:
    profile = getattr(order.user, 'student_profile', None) if order.user_id else None
    student_code = getattr(profile, 'student_code', '') or ''
    buyer_cls = order.buyer_class or (order.academic_class.name if order.academic_class_id else '')

    dt = order.created_at
    if isinstance(dt, datetime) and timezone.is_aware(dt):
        dt = timezone.localtime(dt).replace(tzinfo=None)

    return {
        'buyer_name': order.buyer_name or '',
        'buyer_class': buyer_cls,
        'buyer_phone': order.buyer_phone or '',
        'buyer_email': order.buyer_email or '',
        'shipping_address': (order.shipping_address or '').replace('\n', ', '),
        'city': order.city or '',
        'state': order.state or '',
        'pincode': order.pincode or '',
        'items': _order_items_label(order),
        'base_amount': f"{order.base_amount:.2f}",
        'gst_amount': f"{order.gst_amount:.2f}",
        'total_inr': f"{order.total_amount_paise / 100:.2f}",
        'razorpay_payment_id': order.razorpay_payment_id or '',
        'invoice_number': order.invoice_number or '',
        'status': order.status,
        'shipping_status': order.shipping_status,
        'created_at': dt,
        'account_type': 'Student' if order.user_id else 'Guest',
        'student_code': student_code,
    }


def build_buyer_preview_row(order: BookOrder) -> dict:
    rec = build_buyer_export_record(order)
    out = {}
    for key, _, kind in BOOK_BUYER_EXPORT_COLUMNS:
        val = rec.get(key)
        if val is None or val == '':
            out[key] = ''
        elif kind == 'datetime' and isinstance(val, datetime):
            out[key] = val.strftime('%Y-%m-%d %H:%M')
        else:
            out[key] = str(val)
    return out


def generate_buyers_xlsx_bytes(queryset) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = 'Book Buyers'
    records = [build_buyer_export_record(o) for o in queryset.iterator(chunk_size=500)]
    style_excel_worksheet(ws, BOOK_BUYER_EXPORT_COLUMNS, records)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def iter_buyers_csv_chunks(queryset) -> Iterable[bytes]:
    yield b'\xef\xbb\xbf'
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([label for _, label, _ in BOOK_BUYER_EXPORT_COLUMNS])
    yield buf.getvalue().encode('utf-8')
    buf.seek(0)
    buf.truncate(0)

    for order in queryset.iterator(chunk_size=500):
        row = build_buyer_preview_row(order)
        writer.writerow([neutralize_formula(row.get(key, '')) for key, _, _ in BOOK_BUYER_EXPORT_COLUMNS])
        yield buf.getvalue().encode('utf-8')
        buf.seek(0)
        buf.truncate(0)


def build_unified_buyers(queryset) -> list[dict]:
    """
    Merges guest and logged-in buyers by normalized phone or email.
    """
    groups: dict[str, dict] = {}
    email_to_key: dict[str, str] = {}
    phone_to_key: dict[str, str] = {}

    for o in queryset.iterator(chunk_size=500):
        norm_email = (o.buyer_email or '').strip().lower()
        norm_phone = normalize_phone(o.buyer_phone or '') if o.buyer_phone else ''

        key = None
        if norm_phone and norm_phone in phone_to_key:
            key = phone_to_key[norm_phone]
        elif norm_email and norm_email in email_to_key:
            key = email_to_key[norm_email]
        else:
            key = norm_phone or norm_email or str(o.id)

        if norm_email:
            email_to_key[norm_email] = key
        if norm_phone:
            phone_to_key[norm_phone] = key

        profile = getattr(o.user, 'student_profile', None) if o.user_id else None
        student_code = getattr(profile, 'student_code', '') or ''
        buyer_cls = o.buyer_class or (o.academic_class.name if o.academic_class_id else '')

        entry = groups.get(key)
        if entry is None:
            entry = {
                'buyer_key': key,
                'buyer_name': o.buyer_name,
                'buyer_phone': norm_phone or o.buyer_phone,
                'buyer_email': norm_email or o.buyer_email,
                'buyer_class': buyer_cls,
                'account_type': 'Student' if o.user_id else 'Guest',
                'student_code': student_code,
                'user_id': str(o.user_id) if o.user_id else None,
                'total_orders': 0,
                'paid_orders': 0,
                'total_spend_paise': 0,
                'books_bought': [],
                'last_order_at': o.created_at.isoformat() if o.created_at else None,
            }
            groups[key] = entry
        else:
            if o.user_id and not entry['user_id']:
                entry['user_id'] = str(o.user_id)
                entry['account_type'] = 'Student'
                entry['student_code'] = student_code or entry['student_code']
            if buyer_cls and not entry['buyer_class']:
                entry['buyer_class'] = buyer_cls

        entry['total_orders'] += 1
        if o.status == BookOrder.Status.PAID:
            entry['paid_orders'] += 1
            entry['total_spend_paise'] += o.total_amount_paise

        item_label = _order_items_label(o)
        if item_label and item_label not in entry['books_bought']:
            entry['books_bought'].append(item_label)

    results = []
    for entry in groups.values():
        entry['total_spend_inr'] = round(entry.pop('total_spend_paise') / 100, 2)
        results.append(entry)

    results.sort(key=lambda r: (r['total_spend_inr'], r['total_orders']), reverse=True)
    return results
