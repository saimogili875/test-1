import io
from datetime import datetime
from django.db.models import Count, F, Max, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from openpyxl import Workbook
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import ActivityEvent, User
from apps.academics.models import Enrollment
from apps.books.models import BookOrder
from apps.progress.models import VideoProgress
from apps.tests.models import TestAttempt
from apps.accounts.permissions import IsAdminRole
from .student_export import style_excel_worksheet
from .student_services import mask_email, mask_phone


def _parse_date(val: str):
    if not val:
        return None
    try:
        return datetime.strptime(val.strip()[:10], '%Y-%m-%d').date()
    except ValueError:
        return None


def _build_student_timeline(student: User, date_from=None, date_to=None) -> list[dict]:
    items = []

    order_qs = BookOrder.objects.filter(
        Q(user=student) | Q(buyer_email__iexact=student.email)
    ).select_related('product', 'package')
    order_public_ids = list(order_qs.values_list('public_id', flat=True))
    order_visitor_ids = [vid for vid in order_qs.values_list('visitor_id', flat=True) if vid]

    evt_filter = Q(user=student)
    if order_public_ids:
        evt_filter |= Q(order_public_id__in=order_public_ids)
    if order_visitor_ids:
        evt_filter |= Q(visitor_id__in=order_visitor_ids)

    evt_qs = ActivityEvent.objects.filter(evt_filter).distinct()
    if date_from:
        evt_qs = evt_qs.filter(created_at__date__gte=date_from)
    if date_to:
        evt_qs = evt_qs.filter(created_at__date__lte=date_to)
    for ev in evt_qs.order_by('-created_at')[:300]:
        items.append({
            'id': f"evt-{ev.id}",
            'timestamp': ev.created_at,
            'category': ev.event_type,
            'title': ev.event_type.replace('_', ' ').title(),
            'detail': ev.path or (f"{ev.entity_type}:{ev.entity_id}" if ev.entity_type else ''),
            'device': ev.device_browser[:80] if ev.device_browser else '',
            'ip_address': ev.ip_address or '',
        })

    if student.last_login:
        in_range = (not date_from or student.last_login.date() >= date_from) and (
            not date_to or student.last_login.date() <= date_to
        )
        if in_range:
            items.append({
                'id': f"login-{student.id}",
                'timestamp': student.last_login,
                'category': 'LOGIN',
                'title': 'Last Account Login',
                'detail': 'Authenticated session',
                'device': '',
                'ip_address': '',
            })

    if date_from:
        order_qs = order_qs.filter(created_at__date__gte=date_from)
    if date_to:
        order_qs = order_qs.filter(created_at__date__lte=date_to)
    for o in order_qs.order_by('-created_at')[:100]:
        title = o.package.title if o.package_id else (o.product.title if o.product_id else 'Book Order')
        items.append({
            'id': f"order-{o.id}",
            'timestamp': o.created_at,
            'category': 'PURCHASE',
            'title': f"Book Order ({o.status})",
            'detail': f"{title} - ₹{o.total_amount_paise / 100:.2f}",
            'device': '',
            'ip_address': o.ip_address or '',
        })

    enr_qs = Enrollment.objects.filter(user=student).select_related('course')
    if date_from:
        enr_qs = enr_qs.filter(created_at__date__gte=date_from)
    if date_to:
        enr_qs = enr_qs.filter(created_at__date__lte=date_to)
    for enr in enr_qs.order_by('-created_at')[:100]:
        items.append({
            'id': f"enroll-{enr.id}",
            'timestamp': enr.created_at,
            'category': 'PURCHASE',
            'title': f"Course Enrollment ({enr.status})",
            'detail': enr.course.title if enr.course_id else '',
            'device': '',
            'ip_address': '',
        })

    ta_qs = TestAttempt.objects.filter(user=student).select_related('test')
    if date_from:
        ta_qs = ta_qs.filter(started_at__date__gte=date_from)
    if date_to:
        ta_qs = ta_qs.filter(started_at__date__lte=date_to)
    for ta in ta_qs.order_by('-started_at')[:100]:
        items.append({
            'id': f"test-{ta.id}",
            'timestamp': ta.started_at,
            'category': 'TEST',
            'title': f"Test Attempt ({ta.status})",
            'detail': f"{ta.test.title if ta.test_id else 'Test'} - Score: {ta.total_score}",
            'device': '',
            'ip_address': '',
        })

    vp_qs = VideoProgress.objects.filter(user=student).select_related('video')
    if date_from:
        vp_qs = vp_qs.filter(updated_at__date__gte=date_from)
    if date_to:
        vp_qs = vp_qs.filter(updated_at__date__lte=date_to)
    for vp in vp_qs.order_by('-updated_at')[:100]:
        items.append({
            'id': f"video-{vp.id}",
            'timestamp': vp.updated_at,
            'category': 'VIDEO',
            'title': 'Video Completed' if vp.completed else 'Video Watched',
            'detail': vp.video.title if vp.video_id else '',
            'device': '',
            'ip_address': '',
        })

    items.sort(key=lambda x: x['timestamp'], reverse=True)
    return items


class AdminActivityStudentsView(APIView):
    """
    GET /api/admin/activity/students/?search=...
    Lists students ordered by student_code ascending.
    """
    permission_classes = [IsAdminRole]

    def get(self, request):
        search = (request.query_params.get('search') or '').strip()
        qs = User.objects.filter(role=User.Role.STUDENT).select_related('student_profile')
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(student_profile__student_code__icontains=search)
            )
        qs = qs.order_by(F('student_profile__student_code').asc(nulls_last=True), 'date_joined')[:100]

        results = []
        for u in qs:
            profile = getattr(u, 'student_profile', None)
            results.append({
                'id': str(u.id),
                'student_code': getattr(profile, 'student_code', '') or '',
                'full_name': u.full_name or f"{u.first_name} {u.last_name}".strip() or u.username,
                'email_masked': mask_email(u.email),
                'phone_masked': mask_phone(u.phone or u.phone_number or ''),
                'academic_class': getattr(profile, 'academic_class', '') or '',
                'last_login': u.last_login.isoformat() if u.last_login else None,
            })
        return Response({'results': results})


class AdminActivityShortcutsView(APIView):
    """
    GET /api/admin/activity/shortcuts/?kind=books|courses|tests|purchases
    Returns students with visit_count and last_visit for quick admin discovery.
    """
    permission_classes = [IsAdminRole]

    def get(self, request):
        kind = (request.query_params.get('kind') or 'books').strip().lower()
        rows_by_user: dict[str, dict] = {}

        def _merge(user_id, count_val, last_dt):
            uid = str(user_id)
            cur = rows_by_user.get(uid)
            if cur is None:
                rows_by_user[uid] = {'count': count_val, 'last_visit': last_dt}
            else:
                cur['count'] += count_val
                if last_dt and (cur['last_visit'] is None or last_dt > cur['last_visit']):
                    cur['last_visit'] = last_dt

        if kind == 'books':
            agg = (
                ActivityEvent.objects.filter(
                    Q(event_type=ActivityEvent.EventType.BOOK_VIEW) | Q(path__startswith='/books')
                )
                .values('user_id')
                .annotate(c=Count('id'), last_dt=Max('created_at'))
            )
            for r in agg:
                _merge(r['user_id'], r['c'], r['last_dt'])
        elif kind == 'courses':
            agg = (
                ActivityEvent.objects.filter(
                    Q(event_type=ActivityEvent.EventType.COURSE_VIEW) | Q(path__startswith='/courses')
                )
                .values('user_id')
                .annotate(c=Count('id'), last_dt=Max('created_at'))
            )
            for r in agg:
                _merge(r['user_id'], r['c'], r['last_dt'])
        elif kind == 'tests':
            ev_agg = (
                ActivityEvent.objects.filter(event_type=ActivityEvent.EventType.TEST_START)
                .values('user_id')
                .annotate(c=Count('id'), last_dt=Max('created_at'))
            )
            for r in ev_agg:
                _merge(r['user_id'], r['c'], r['last_dt'])
            ta_agg = (
                TestAttempt.objects.values('user_id')
                .annotate(c=Count('id'), last_dt=Max('started_at'))
            )
            for r in ta_agg:
                if r['user_id']:
                    _merge(r['user_id'], r['c'], r['last_dt'])
        elif kind == 'purchases':
            ev_agg = (
                ActivityEvent.objects.filter(event_type=ActivityEvent.EventType.PURCHASE)
                .values('user_id')
                .annotate(c=Count('id'), last_dt=Max('created_at'))
            )
            for r in ev_agg:
                _merge(r['user_id'], r['c'], r['last_dt'])
            bo_agg = (
                BookOrder.objects.filter(status=BookOrder.Status.PAID, user__isnull=False)
                .values('user_id')
                .annotate(c=Count('id'), last_dt=Max('created_at'))
            )
            for r in bo_agg:
                _merge(r['user_id'], r['c'], r['last_dt'])
            enr_agg = (
                Enrollment.objects.filter(status='ACTIVE')
                .values('user_id')
                .annotate(c=Count('id'), last_dt=Max('created_at'))
            )
            for r in enr_agg:
                _merge(r['user_id'], r['c'], r['last_dt'])
        else:
            return Response({'error': 'Invalid kind.'}, status=status.HTTP_400_BAD_REQUEST)

        users = (
            User.objects.filter(id__in=list(rows_by_user.keys()), role=User.Role.STUDENT)
            .select_related('student_profile')
        )
        results = []
        for u in users:
            meta = rows_by_user[str(u.id)]
            profile = getattr(u, 'student_profile', None)
            results.append({
                'id': str(u.id),
                'student_code': getattr(profile, 'student_code', '') or '',
                'full_name': u.full_name or f"{u.first_name} {u.last_name}".strip() or u.username,
                'email_masked': mask_email(u.email),
                'academic_class': getattr(profile, 'academic_class', '') or '',
                'visit_count': meta['count'],
                'last_visit': meta['last_visit'].isoformat() if meta['last_visit'] else None,
            })

        results.sort(key=lambda x: x['last_visit'] or '', reverse=True)
        return Response({'kind': kind, 'results': results})


class AdminStudentTimelineView(APIView):
    """
    GET /api/admin/activity/students/<user_id>/timeline/?from=YYYY-MM-DD&to=YYYY-MM-DD&export=xlsx
    Returns unified activity timeline or exports it to Excel.
    """
    permission_classes = [IsAdminRole]

    def get(self, request, user_id):
        student = get_object_or_404(
            User.objects.select_related('student_profile'),
            id=user_id,
            role=User.Role.STUDENT,
        )
        date_from = _parse_date(request.query_params.get('from') or '')
        date_to = _parse_date(request.query_params.get('to') or '')
        items = _build_student_timeline(student, date_from=date_from, date_to=date_to)

        if (request.query_params.get('export') or '').strip().lower() == 'xlsx':
            columns = [
                ('timestamp', 'Timestamp', 'datetime'),
                ('category', 'Category', 'text'),
                ('title', 'Event', 'str'),
                ('detail', 'Detail / Path', 'str'),
                ('device', 'Device / Browser', 'str'),
                ('ip_address', 'IP Address', 'text'),
            ]
            records = []
            for it in items:
                ts = it['timestamp']
                if ts and timezone.is_aware(ts):
                    ts = timezone.localtime(ts).replace(tzinfo=None)
                records.append({
                    'timestamp': ts,
                    'category': it['category'],
                    'title': it['title'],
                    'detail': it['detail'],
                    'device': it['device'],
                    'ip_address': it['ip_address'],
                })

            wb = Workbook()
            ws = wb.active
            ws.title = 'Timeline'
            style_excel_worksheet(ws, columns, records)
            buf = io.BytesIO()
            wb.save(buf)
            buf.seek(0)
            profile = getattr(student, 'student_profile', None)
            code = getattr(profile, 'student_code', None) or str(student.id)[:8]
            resp = HttpResponse(
                buf.getvalue(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            )
            resp['Content-Disposition'] = f'attachment; filename="timeline_{code}.xlsx"'
            return resp

        profile = getattr(student, 'student_profile', None)
        return Response({
            'student': {
                'id': str(student.id),
                'student_code': getattr(profile, 'student_code', '') or '',
                'full_name': student.full_name or student.username,
                'email_masked': mask_email(student.email),
                'academic_class': getattr(profile, 'academic_class', '') or '',
            },
            'timeline': [
                {
                    **it,
                    'timestamp': it['timestamp'].isoformat() if it['timestamp'] else None,
                }
                for it in items
            ],
        })
