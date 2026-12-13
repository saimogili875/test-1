from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.lead_services import purge_expired_leads
from apps.accounts.models import ActivityEvent, VisitorLead, VisitorLeadSettings
from apps.accounts.permissions import IsAdminRole
from .lead_export import (
    build_lead_export_record,
    generate_leads_csv_bytes,
    generate_leads_xlsx_bytes,
    get_filtered_leads_queryset,
)


class AdminVisitorLeadListView(APIView):
    """
    GET /api/admin-panel/leads/
    Returns filtered VisitorLead preview rows (same records as export) + summary stats.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = get_filtered_leads_queryset(request.query_params)
        leads = list(qs[:500])
        records = [build_lead_export_record(lead) for lead in leads]

        total_count = qs.count()
        converted_count = qs.filter(
            Q(converted_user__isnull=False) | Q(converted_order__isnull=False)
        ).count()

        return Response({
            'results': records,
            'total_count': total_count,
            'converted_count': converted_count,
        })


class AdminVisitorLeadDetailView(APIView):
    """
    GET /api/admin-panel/leads/<uuid:lead_id>/
    DELETE /api/admin-panel/leads/<uuid:lead_id>/
    Returns lead detail + linked ActivityEvent timeline (visitor_id, converted_user, converted_order).
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request, lead_id):
        lead = get_object_or_404(
            VisitorLead.objects.select_related('academic_class', 'converted_user', 'converted_order'),
            id=lead_id,
        )
        record = build_lead_export_record(lead)

        evt_query = Q()
        if lead.visitor_id:
            evt_query |= Q(visitor_id=lead.visitor_id)
        if lead.converted_user_id:
            evt_query |= Q(user_id=lead.converted_user_id)
        if lead.converted_order_id:
            evt_query |= Q(order_public_id=lead.converted_order.public_id)

        timeline = []
        if evt_query:
            events = ActivityEvent.objects.filter(evt_query).order_by('-created_at')[:200]
            timeline = [
                {
                    'id': str(ev.id),
                    'event_type': ev.event_type,
                    'path': ev.path,
                    'entity_type': ev.entity_type,
                    'entity_id': ev.entity_id,
                    'metadata': ev.metadata,
                    'created_at': ev.created_at,
                }
                for ev in events
            ]

        return Response({
            'lead': record,
            'timeline': timeline,
        })

    def delete(self, request, lead_id):
        lead = get_object_or_404(VisitorLead, id=lead_id)
        lead.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminVisitorLeadExportView(APIView):
    """
    GET /api/admin-panel/leads/export/?export_format=xlsx|csv
    Exports the exact filtered VisitorLead rows as Excel or CSV.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        fmt = (request.query_params.get('export_format') or 'xlsx').strip().lower()
        leads = list(get_filtered_leads_queryset(request.query_params))
        stamp = timezone.localtime(timezone.now()).strftime('%Y%m%d_%H%M')

        if fmt == 'csv':
            payload = generate_leads_csv_bytes(leads)
            resp = HttpResponse(payload, content_type='text/csv; charset=utf-8')
            resp['Content-Disposition'] = f'attachment; filename="visitor_leads_{stamp}.csv"'
            return resp

        payload = generate_leads_xlsx_bytes(leads)
        resp = HttpResponse(
            payload,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="visitor_leads_{stamp}.xlsx"'
        return resp


class AdminVisitorLeadSettingsView(APIView):
    """
    GET / PUT / PATCH /api/admin-panel/leads/settings/
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def _serialize(self, cfg: VisitorLeadSettings) -> dict:
        return {
            'is_enabled': cfg.is_enabled,
            'delay_seconds': cfg.delay_seconds,
            'reask_days': cfg.reask_days,
            'retention_days': cfg.retention_days,
            'interest_options': cfg.interest_options or ['Books', 'Courses', 'Both', 'Not sure'],
            'updated_at': cfg.updated_at,
        }

    def get(self, request):
        return Response(self._serialize(VisitorLeadSettings.get_solo()))

    def put(self, request):
        return self._update(request)

    def patch(self, request):
        return self._update(request)

    def _update(self, request):
        cfg = VisitorLeadSettings.get_solo()
        data = request.data if isinstance(request.data, dict) else {}

        if 'is_enabled' in data:
            cfg.is_enabled = bool(data['is_enabled'])
        if 'delay_seconds' in data:
            try:
                cfg.delay_seconds = max(0, min(300, int(data['delay_seconds'])))
            except (TypeError, ValueError):
                return Response({'error': 'delay_seconds must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)
        if 'reask_days' in data:
            try:
                cfg.reask_days = max(1, min(365, int(data['reask_days'])))
            except (TypeError, ValueError):
                return Response({'error': 'reask_days must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)
        if 'retention_days' in data:
            try:
                cfg.retention_days = max(1, min(3650, int(data['retention_days'])))
            except (TypeError, ValueError):
                return Response({'error': 'retention_days must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)
        if 'interest_options' in data:
            opts = data['interest_options']
            if not isinstance(opts, list) or not all(isinstance(x, str) and x.strip() for x in opts):
                return Response(
                    {'error': 'interest_options must be a list of non-empty strings.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            cfg.interest_options = [x.strip()[:80] for x in opts[:20]]

        cfg.save()
        return Response(self._serialize(cfg))


class AdminVisitorLeadPurgeView(APIView):
    """
    POST /api/admin-panel/leads/purge-expired/
    Deletes leads whose last_seen is older than retention_days.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        deleted = purge_expired_leads()
        return Response({'ok': True, 'deleted': deleted})
