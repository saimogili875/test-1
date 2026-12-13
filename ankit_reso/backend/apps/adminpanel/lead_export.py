import csv
import io
import uuid
from typing import Iterable

from django.db import models
from openpyxl import Workbook

from apps.accounts.models import VisitorLead
from apps.adminpanel.student_export import (
    _naive_dt,
    neutralize_formula,
    style_excel_worksheet,
)

LEAD_EXPORT_COLUMNS = [
    ('name', 'Name', 'str'),
    ('phone', 'Phone', 'text'),
    ('email', 'Email', 'str'),
    ('class_display', 'Class', 'text'),
    ('city', 'City', 'str'),
    ('interest', 'Interest', 'str'),
    ('source_page', 'Source Page', 'str'),
    ('utm_source', 'UTM Source', 'str'),
    ('utm_campaign', 'UTM Campaign', 'str'),
    ('consent_given', 'Consent', 'bool'),
    ('consent_at', 'Consent At', 'datetime'),
    ('converted_status', 'Converted', 'text'),
    ('converted_user_email', 'Converted User', 'str'),
    ('converted_order_id', 'Converted Order', 'text'),
    ('visitor_id', 'Visitor ID', 'text'),
    ('created_at', 'Created At', 'datetime'),
    ('last_seen', 'Last Seen', 'datetime'),
]


def _is_uuid(val: str) -> bool:
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, TypeError):
        return False


def get_filtered_leads_queryset(params):
    qs = (
        VisitorLead.objects.all()
        .select_related('academic_class', 'converted_user', 'converted_order')
        .order_by('-last_seen', '-created_at')
    )

    cls = (params.get('class') or '').strip()
    if cls:
        if _is_uuid(cls):
            qs = qs.filter(academic_class_id=cls)
        else:
            qs = qs.filter(models.Q(academic_class__slug=cls) | models.Q(class_text__iexact=cls))

    interest = (params.get('interest') or '').strip()
    if interest:
        qs = qs.filter(interest__iexact=interest)

    city = (params.get('city') or '').strip()
    if city:
        qs = qs.filter(city__icontains=city)

    converted = (params.get('converted') or '').strip().lower()
    if converted in ('true', '1', 'yes'):
        qs = qs.filter(models.Q(converted_user__isnull=False) | models.Q(converted_order__isnull=False))
    elif converted in ('false', '0', 'no'):
        qs = qs.filter(converted_user__isnull=True, converted_order__isnull=True)

    date_from = (params.get('date_from') or '').strip()
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)

    date_to = (params.get('date_to') or '').strip()
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)

    search = (params.get('search') or '').strip()
    if search:
        qs = qs.filter(
            models.Q(name__icontains=search)
            | models.Q(phone__icontains=search)
            | models.Q(email__icontains=search)
            | models.Q(city__icontains=search)
            | models.Q(class_text__icontains=search)
            | models.Q(visitor_id__icontains=search)
        )

    return qs


def build_lead_export_record(lead: VisitorLead) -> dict:
    class_display = lead.academic_class.name if lead.academic_class_id else (lead.class_text or '')
    is_converted = bool(lead.converted_user_id or lead.converted_order_id)
    if lead.converted_user_id and lead.converted_order_id:
        converted_status = 'User + Order'
    elif lead.converted_user_id:
        converted_status = 'Signed Up'
    elif lead.converted_order_id:
        converted_status = 'Book Buyer'
    else:
        converted_status = 'Lead Only'

    return {
        'id': str(lead.id),
        'name': lead.name or '',
        'phone': lead.phone or '',
        'email': lead.email or '',
        'class_display': class_display,
        'city': lead.city or '',
        'interest': lead.interest or '',
        'source_page': lead.source_page or '',
        'utm_source': lead.utm_source or '',
        'utm_medium': lead.utm_medium or '',
        'utm_campaign': lead.utm_campaign or '',
        'consent_given': bool(lead.consent_given),
        'consent_at': lead.consent_at,
        'is_converted': is_converted,
        'converted_status': converted_status,
        'converted_user_email': lead.converted_user.email if lead.converted_user_id else '',
        'converted_order_id': str(lead.converted_order.public_id) if lead.converted_order_id else '',
        'visitor_id': lead.visitor_id or '',
        'created_at': lead.created_at,
        'last_seen': lead.last_seen,
    }


def _format_cell(val, col_type: str):
    if col_type == 'bool':
        return 'Yes' if val else 'No'
    if col_type == 'datetime':
        dt = _naive_dt(val)
        return dt.strftime('%Y-%m-%d %H:%M') if dt else ''
    return neutralize_formula(val)


def generate_leads_csv_bytes(leads: Iterable[VisitorLead]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([col[1] for col in LEAD_EXPORT_COLUMNS])
    for lead in leads:
        rec = build_lead_export_record(lead)
        writer.writerow([_format_cell(rec.get(key), col_type) for key, _, col_type in LEAD_EXPORT_COLUMNS])
    return ('\ufeff' + buf.getvalue()).encode('utf-8')


def generate_leads_xlsx_bytes(leads: Iterable[VisitorLead]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = 'Visitor Leads'

    records = []
    for lead in leads:
        rec = build_lead_export_record(lead)
        rec['consent_at'] = _naive_dt(rec.get('consent_at'))
        rec['created_at'] = _naive_dt(rec.get('created_at'))
        rec['last_seen'] = _naive_dt(rec.get('last_seen'))
        records.append(rec)

    style_excel_worksheet(ws, LEAD_EXPORT_COLUMNS, records)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
