from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.academics.models import AcademicClass
from .lead_services import (
    delete_leads_by_contact,
    normalize_email,
    normalize_indian_phone,
)
from .models import VisitorLead, VisitorLeadSettings


class LeadIPThrottle(SimpleRateThrottle):
    scope = 'lead_ip'
    rate = '10/min'

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        if not ident:
            return None
        return f'throttle_lead_ip:{ident}'


class LeadVisitorThrottle(SimpleRateThrottle):
    scope = 'lead_visitor'
    rate = '5/min'

    def get_cache_key(self, request, view):
        vid = ''
        if hasattr(request, 'data') and isinstance(request.data, dict):
            vid = str(request.data.get('visitor_id') or '').strip()[:64]
        if not vid:
            vid = str(request.COOKIES.get('adept_vid') or '').strip()[:64]
        if not vid:
            return None
        return f'throttle_lead_vid:{vid}'


class LeadConfigPublicView(APIView):
    """
    GET /api/leads/config/
    Returns popup settings and ordered AcademicClass options for the lead form.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cfg = VisitorLeadSettings.get_solo()
        classes = list(
            AcademicClass.objects.order_by('order', 'name').values('id', 'name', 'slug', 'order')
        )
        return Response({
            'is_enabled': cfg.is_enabled,
            'delay_seconds': cfg.delay_seconds,
            'reask_days': cfg.reask_days,
            'retention_days': cfg.retention_days,
            'interest_options': cfg.interest_options or ['Books', 'Courses', 'Both', 'Not sure'],
            'classes': [
                {
                    'id': str(c['id']),
                    'name': c['name'],
                    'slug': c['slug'],
                    'order': c['order'],
                }
                for c in classes
            ],
        })


class LeadCaptureView(APIView):
    """
    POST /api/leads/
    Public visitor lead capture with strict Indian phone & email validation,
    IP + visitor_id throttling, honeypot protection, and phone/email deduplication.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LeadIPThrottle, LeadVisitorThrottle]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}

        # Honeypot field: silently accept bot submissions without persisting
        honeypot = str(data.get('website') or data.get('hp_website') or '').strip()
        if honeypot:
            return Response({'ok': True, 'captured': False}, status=status.HTTP_201_CREATED)

        name = str(data.get('name') or '').strip()[:150]
        if len(name) < 2:
            return Response({'error': 'Please enter your full name.'}, status=status.HTTP_400_BAD_REQUEST)

        norm_phone = normalize_indian_phone(data.get('phone'))
        if not norm_phone:
            return Response(
                {'error': 'Please enter a valid 10-digit Indian mobile number.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        norm_email = normalize_email(data.get('email'))
        try:
            validate_email(norm_email)
        except DjangoValidationError:
            return Response({'error': 'Please enter a valid email address.'}, status=status.HTTP_400_BAD_REQUEST)

        consent_given = bool(data.get('consent_given'))
        if not consent_given:
            return Response(
                {'error': 'Please agree to be contacted and accept the privacy policy.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        academic_class = None
        class_text = str(data.get('class_text') or '').strip()[:100]
        class_id = str(data.get('academic_class_id') or '').strip()
        if class_id:
            academic_class = AcademicClass.objects.filter(id=class_id).first()
            if academic_class and not class_text:
                class_text = academic_class.name

        city = str(data.get('city') or '').strip()[:120]
        interest = str(data.get('interest') or '').strip()[:80]
        visitor_id = str(data.get('visitor_id') or request.COOKIES.get('adept_vid') or '').strip()[:64]
        source_page = str(data.get('source_page') or '').strip()[:500]
        utm_source = str(data.get('utm_source') or '').strip()[:120]
        utm_medium = str(data.get('utm_medium') or '').strip()[:120]
        utm_campaign = str(data.get('utm_campaign') or '').strip()[:150]
        utm_term = str(data.get('utm_term') or '').strip()[:120]
        utm_content = str(data.get('utm_content') or '').strip()[:120]
        user_agent = str(request.META.get('HTTP_USER_AGENT') or '')[:255]
        now = timezone.now()

        with transaction.atomic():
            existing = (
                VisitorLead.objects.select_for_update()
                .filter(Q(phone=norm_phone) | Q(email__iexact=norm_email))
                .order_by('-last_seen', '-created_at')
                .first()
            )
            if existing:
                existing.name = name
                existing.phone = norm_phone
                existing.email = norm_email
                if academic_class is not None:
                    existing.academic_class = academic_class
                if class_text:
                    existing.class_text = class_text
                if city:
                    existing.city = city
                if interest:
                    existing.interest = interest
                if visitor_id:
                    existing.visitor_id = visitor_id
                if source_page:
                    existing.source_page = source_page
                if utm_source:
                    existing.utm_source = utm_source
                if utm_medium:
                    existing.utm_medium = utm_medium
                if utm_campaign:
                    existing.utm_campaign = utm_campaign
                if utm_term:
                    existing.utm_term = utm_term
                if utm_content:
                    existing.utm_content = utm_content
                if user_agent:
                    existing.user_agent = user_agent
                existing.consent_given = True
                existing.consent_at = now
                existing.last_seen = now
                existing.save()
                lead = existing
                deduped = True
            else:
                lead = VisitorLead.objects.create(
                    name=name,
                    phone=norm_phone,
                    email=norm_email,
                    academic_class=academic_class,
                    class_text=class_text,
                    city=city,
                    interest=interest,
                    consent_given=True,
                    consent_at=now,
                    visitor_id=visitor_id,
                    source_page=source_page,
                    utm_source=utm_source,
                    utm_medium=utm_medium,
                    utm_campaign=utm_campaign,
                    utm_term=utm_term,
                    utm_content=utm_content,
                    user_agent=user_agent,
                    created_at=now,
                    last_seen=now,
                )
                deduped = False

        return Response(
            {
                'ok': True,
                'captured': True,
                'deduped': deduped,
                'lead_id': str(lead.id),
            },
            status=status.HTTP_201_CREATED,
        )


class LeadDeleteRequestView(APIView):
    """
    POST /api/leads/delete-request/
    Privacy deletion on request by normalized phone or email.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LeadIPThrottle]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        phone = data.get('phone')
        email = data.get('email')
        if not normalize_indian_phone(phone) and not normalize_email(email):
            return Response(
                {'error': 'Provide a valid phone number or email address.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        deleted = delete_leads_by_contact(phone=phone, email=email)
        return Response({'ok': True, 'deleted': deleted}, status=status.HTTP_200_OK)
