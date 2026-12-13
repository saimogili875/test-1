import csv
import io
import re
from datetime import date, datetime
from typing import Iterable

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins

FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')

STUDENT_EXPORT_COLUMNS = [
    ('student_code', 'Student Code', 'text'),
    ('full_name', 'Full Name', 'str'),
    ('first_name', 'First Name', 'str'),
    ('last_name', 'Last Name', 'str'),
    ('email', 'Email', 'str'),
    ('phone', 'Primary Phone', 'text'),
    ('phone_number', 'Phone Number', 'text'),
    ('contact_phone', 'Contact Phone', 'text'),
    ('student_phone', 'Student Phone', 'text'),
    ('academic_class', 'Class', 'text'),
    ('board', 'Board', 'str'),
    ('state_board_name', 'State Board Name', 'str'),
    ('medium', 'Medium', 'str'),
    ('school_or_coaching', 'School / Coaching', 'str'),
    ('school_name', 'School Name', 'str'),
    ('city', 'City', 'str'),
    ('state', 'State', 'str'),
    ('pincode', 'Pincode', 'text'),
    ('date_of_birth', 'DOB', 'date'),
    ('gender', 'Gender', 'str'),
    ('academic_session', 'Academic Session', 'str'),
    ('target_exam', 'Target Exam', 'str'),
    ('target_exams', 'Target Exams', 'str'),
    ('target_year', 'Target Year', 'str'),
    ('subjects_needed', 'Subjects Needed', 'str'),
    ('last_exam_percentage', 'Last Exam %', 'str'),
    ('current_coaching', 'Current Coaching', 'str'),
    ('preferred_batch_mode', 'Batch Mode', 'str'),
    ('goal_this_year', 'Goal This Year', 'str'),
    ('parent_name', 'Parent Name', 'str'),
    ('parent_relationship', 'Parent Relationship', 'str'),
    ('parent_phone', 'Parent Phone', 'text'),
    ('parent_phone_on_whatsapp', 'Parent WhatsApp', 'bool'),
    ('parent_email', 'Parent Email', 'str'),
    ('has_emergency_contact', 'Has Emergency Contact', 'bool'),
    ('emergency_contact_name', 'Emergency Contact Name', 'str'),
    ('emergency_contact_relationship', 'Emergency Relationship', 'str'),
    ('emergency_contact_phone', 'Emergency Phone', 'text'),
    ('communication_language', 'Communication Language', 'str'),
    ('consent_email', 'Consent Email', 'bool'),
    ('consent_sms', 'Consent SMS', 'bool'),
    ('consent_whatsapp', 'Consent WhatsApp', 'bool'),
    ('consent_analytics', 'Consent Analytics', 'bool'),
    ('hear_about_us', 'Hear About Us', 'str'),
    ('is_active', 'Active', 'bool'),
    ('is_onboarded', 'Onboarded', 'bool'),
    ('date_joined', 'Joined Date', 'datetime'),
    ('last_login', 'Last Login', 'datetime'),
    ('ip_address', 'IP Address', 'text'),
]


def neutralize_formula(value):
    if value is None:
        return ''
    s = str(value)
    if s and s[0] in FORMULA_PREFIXES:
        return f"'{s}"
    return s


def _naive_dt(dt):
    if dt is None:
        return None
    if isinstance(dt, datetime):
        if timezone.is_aware(dt):
            dt = timezone.localtime(dt).replace(tzinfo=None)
        return dt
    return dt


def build_student_export_record(user) -> dict:
    profile = getattr(user, 'student_profile', None)
    target_exams = getattr(profile, 'target_exams', None) or []
    subjects_needed = getattr(profile, 'subjects_needed', None) or []

    return {
        'student_code': getattr(profile, 'student_code', '') or '',
        'full_name': user.full_name or f"{user.first_name} {user.last_name}".strip() or user.username,
        'first_name': user.first_name or '',
        'last_name': user.last_name or '',
        'email': user.email or '',
        'phone': user.phone or '',
        'phone_number': user.phone_number or '',
        'contact_phone': getattr(profile, 'contact_phone', '') or '',
        'student_phone': getattr(profile, 'student_phone', '') or '',
        'academic_class': getattr(profile, 'academic_class', '') or '',
        'board': getattr(profile, 'board', '') or '',
        'state_board_name': getattr(profile, 'state_board_name', '') or '',
        'medium': getattr(profile, 'medium', '') or '',
        'school_or_coaching': getattr(profile, 'school_or_coaching', '') or '',
        'school_name': getattr(profile, 'school_name', '') or '',
        'city': getattr(profile, 'city', '') or '',
        'state': getattr(profile, 'state', '') or '',
        'pincode': getattr(profile, 'pincode', '') or '',
        'date_of_birth': getattr(profile, 'date_of_birth', None),
        'gender': getattr(profile, 'gender', '') or '',
        'academic_session': getattr(profile, 'academic_session', '') or '',
        'target_exam': getattr(profile, 'target_exam', '') or '',
        'target_exams': ', '.join(str(x) for x in target_exams),
        'target_year': str(getattr(profile, 'target_year', '') or ''),
        'subjects_needed': ', '.join(str(x) for x in subjects_needed),
        'last_exam_percentage': getattr(profile, 'last_exam_percentage', '') or '',
        'current_coaching': getattr(profile, 'current_coaching', '') or '',
        'preferred_batch_mode': getattr(profile, 'preferred_batch_mode', '') or '',
        'goal_this_year': getattr(profile, 'goal_this_year', '') or '',
        'parent_name': getattr(profile, 'parent_name', '') or '',
        'parent_relationship': getattr(profile, 'parent_relationship', '') or '',
        'parent_phone': getattr(profile, 'parent_phone', '') or '',
        'parent_phone_on_whatsapp': bool(getattr(profile, 'parent_phone_on_whatsapp', False)),
        'parent_email': getattr(profile, 'parent_email', '') or '',
        'has_emergency_contact': bool(getattr(profile, 'has_emergency_contact', False)),
        'emergency_contact_name': getattr(profile, 'emergency_contact_name', '') or '',
        'emergency_contact_relationship': getattr(profile, 'emergency_contact_relationship', '') or '',
        'emergency_contact_phone': getattr(profile, 'emergency_contact_phone', '') or '',
        'communication_language': getattr(profile, 'communication_language', '') or '',
        'consent_email': bool(getattr(profile, 'consent_email', False)),
        'consent_sms': bool(getattr(profile, 'consent_sms', False)),
        'consent_whatsapp': bool(getattr(profile, 'consent_whatsapp', False)),
        'consent_analytics': bool(getattr(profile, 'consent_analytics', True)),
        'hear_about_us': getattr(profile, 'hear_about_us', '') or '',
        'is_active': bool(user.is_active),
        'is_onboarded': bool(getattr(profile, 'is_onboarded', False)),
        'date_joined': _naive_dt(user.date_joined),
        'last_login': _naive_dt(user.last_login),
        'ip_address': str(getattr(user, 'ann_last_ip', None) or getattr(user, 'ann_consent_ip', None) or ''),
    }


def format_preview_value(val, kind: str) -> str:
    if val is None or val == '':
        return ''
    if kind == 'bool':
        return 'Yes' if val else 'No'
    if kind == 'date' and isinstance(val, date):
        return val.strftime('%Y-%m-%d')
    if kind == 'datetime' and isinstance(val, datetime):
        return val.strftime('%Y-%m-%d %H:%M')
    return str(val)


def build_preview_row(user) -> dict:
    rec = build_student_export_record(user)
    return {
        key: format_preview_value(rec.get(key), kind)
        for key, _, kind in STUDENT_EXPORT_COLUMNS
    }


def _safe_sheet_title(name: str, existing: set[str]) -> str:
    cleaned = re.sub(r'[\\/*?:\[\]]', '_', (name or 'Unassigned').strip()) or 'Unassigned'
    base = cleaned[:28]
    candidate = base
    idx = 1
    while candidate in existing:
        suffix = f"_{idx}"
        candidate = f"{base[:31 - len(suffix)]}{suffix}"
        idx += 1
    existing.add(candidate)
    return candidate


def style_excel_worksheet(ws, columns, records: list[dict]):
    header_fill = PatternFill(start_color='0F172A', end_color='0F172A', fill_type='solid')
    header_font = Font(bold=True, color='FFFFFF', size=11)
    header_align = Alignment(horizontal='left', vertical='center', wrap_text=True)
    data_align = Alignment(horizontal='left', vertical='top', wrap_text=True)

    col_widths = [len(label) + 4 for _, label, _ in columns]

    # Header row
    for c_idx, (_, label, _) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=c_idx, value=label)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
    ws.row_dimensions[1].height = 24

    # Data rows
    for r_idx, rec in enumerate(records, start=2):
        for c_idx, (key, _, kind) in enumerate(columns, start=1):
            raw_val = rec.get(key)
            if kind == 'text':
                safe_val = neutralize_formula(raw_val or '')
                cell = ws.cell(row=r_idx, column=c_idx, value=safe_val)
                cell.number_format = '@'
                cell.data_type = 's'
                display_len = len(safe_val)
            elif kind == 'date':
                dt_val = raw_val if isinstance(raw_val, date) else None
                cell = ws.cell(row=r_idx, column=c_idx, value=dt_val)
                if dt_val is not None:
                    cell.number_format = 'yyyy-mm-dd'
                display_len = 12
            elif kind == 'datetime':
                dt_val = raw_val if isinstance(raw_val, datetime) else None
                cell = ws.cell(row=r_idx, column=c_idx, value=dt_val)
                if dt_val is not None:
                    cell.number_format = 'yyyy-mm-dd hh:mm'
                display_len = 18
            elif kind == 'bool':
                bool_str = 'Yes' if raw_val else 'No'
                cell = ws.cell(row=r_idx, column=c_idx, value=bool_str)
                display_len = len(bool_str)
            else:
                safe_val = neutralize_formula(raw_val or '')
                cell = ws.cell(row=r_idx, column=c_idx, value=safe_val)
                display_len = len(safe_val)

            cell.alignment = data_align
            if display_len + 3 > col_widths[c_idx - 1]:
                col_widths[c_idx - 1] = display_len + 3

    # Auto column widths clamped to sensible min/max
    for c_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = max(12, min(38, width))

    ws.freeze_panes = 'A2'
    last_col = get_column_letter(len(columns))
    ws.auto_filter.ref = f"A1:{last_col}{max(1, len(records) + 1)}"

    # Print setup: Landscape, fit to 1 page wide, repeat header row, margins
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = '1:1'
    ws.page_margins = PageMargins(
        left=0.4,
        right=0.4,
        top=0.5,
        bottom=0.5,
        header=0.25,
        footer=0.25,
    )


def generate_students_xlsx_bytes(queryset, group_by_class: bool = False) -> bytes:
    wb = Workbook()
    records = [build_student_export_record(u) for u in queryset.iterator(chunk_size=500)]

    if group_by_class and records:
        grouped: dict[str, list[dict]] = {}
        for rec in records:
            cls_key = (rec.get('academic_class') or '').strip() or 'Unassigned'
            grouped.setdefault(cls_key, []).append(rec)

        used_names: set[str] = set()
        first = True
        for cls_name, cls_records in grouped.items():
            ws = wb.active if first else wb.create_sheet()
            first = False
            ws.title = _safe_sheet_title(f"Class {cls_name}" if cls_name != 'Unassigned' else cls_name, used_names)
            style_excel_worksheet(ws, STUDENT_EXPORT_COLUMNS, cls_records)
    else:
        ws = wb.active
        ws.title = 'Students'
        style_excel_worksheet(ws, STUDENT_EXPORT_COLUMNS, records)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def iter_students_csv_chunks(queryset) -> Iterable[bytes]:
    # UTF-8 BOM so Excel opens CSV cleanly with full Unicode support
    yield b'\xef\xbb\xbf'

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([label for _, label, _ in STUDENT_EXPORT_COLUMNS])
    yield buf.getvalue().encode('utf-8')
    buf.seek(0)
    buf.truncate(0)

    for user in queryset.iterator(chunk_size=500):
        rec = build_student_export_record(user)
        row = []
        for key, _, kind in STUDENT_EXPORT_COLUMNS:
            val = format_preview_value(rec.get(key), kind)
            row.append(neutralize_formula(val))
        writer.writerow(row)
        yield buf.getvalue().encode('utf-8')
        buf.seek(0)
        buf.truncate(0)
