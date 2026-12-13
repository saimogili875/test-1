import re
from urllib.parse import urlsplit
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ActivityEvent, ConsentRecord, StudentProfile, User

BOT_UA_RE = re.compile(r'(bot|crawler|spider|headless|curl|wget|python-requests|httpclient)', re.I)
EMAIL_IN_PATH_RE = re.compile(r'[^/\s@]+@[^/\s@]+\.[^/\s@]+')
PHONE_IN_PATH_RE = re.compile(r'(?:\+91|91)?[6-9]\d{9}')
PII_META_KEYS = {'email', 'phone', 'phone_number', 'password', 'token', 'secret', 'address', 'pincode'}

ALLOWED_EVENT_TYPES = {choice[0] for choice in ActivityEvent.EventType.choices}


def sanitize_activity_path(raw_path: str) -> str:
    if not raw_path:
        return '/'
    parsed = urlsplit(str(raw_path).strip())
    clean = parsed.path or '/'
    clean = EMAIL_IN_PATH_RE.sub('[redacted]', clean)
    clean = PHONE_IN_PATH_RE.sub('[redacted]', clean)
    return clean[:500]


def sanitize_metadata(raw_meta) -> dict:
    if not isinstance(raw_meta, dict):
        return {}
    clean = {}
    for k, v in raw_meta.items():
        key_str = str(k)[:64]
        if key_str.lower() in PII_META_KEYS:
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            clean[key_str] = str(v)[:200] if isinstance(v, str) else v
    return clean


def _get_client_ip(request) -> str | None:
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()[:45]
    return (request.META.get('REMOTE_ADDR') or '')[:45] or None


class ActivityBatchIngestView(APIView):
    """
    POST /api/accounts/activity/batch/
    Accepts batched frontend activity events for authenticated students with analytics consent.
    Ignores admins, instructors, and bots. Never stores query-string PII.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        if user.role != User.Role.STUDENT or user.is_staff or user.is_superuser:
            return Response({'accepted': 0, 'ignored': 'non_student'}, status=status.HTTP_200_OK)

        ua = str(request.META.get('HTTP_USER_AGENT') or '')
        if BOT_UA_RE.search(ua):
            return Response({'accepted': 0, 'ignored': 'bot'}, status=status.HTTP_200_OK)

        profile = StudentProfile.objects.filter(user=user).only('consent_analytics').first()
        if profile is not None and not profile.consent_analytics:
            return Response({'accepted': 0, 'ignored': 'no_consent'}, status=status.HTTP_200_OK)

        raw_events = request.data.get('events')
        if not isinstance(raw_events, list):
            return Response({'error': 'events list is required.'}, status=status.HTTP_400_BAD_REQUEST)

        ip = _get_client_ip(request)
        device_browser = ua[:255]
        to_create = []
        for item in raw_events[:50]:
            if not isinstance(item, dict):
                continue
            event_type = str(item.get('event_type') or 'PAGE_VIEW').upper().strip()
            if event_type not in ALLOWED_EVENT_TYPES:
                event_type = ActivityEvent.EventType.CLICK

            to_create.append(
                ActivityEvent(
                    user=user,
                    visitor_id=str(item.get('visitor_id') or '')[:64],
                    session_id=str(item.get('session_id') or '')[:128],
                    event_type=event_type,
                    path=sanitize_activity_path(item.get('path') or '/'),
                    entity_type=str(item.get('entity_type') or '')[:50],
                    entity_id=str(item.get('entity_id') or '')[:128],
                    metadata=sanitize_metadata(item.get('metadata')),
                    device_browser=device_browser,
                    ip_address=ip,
                )
            )

        if to_create:
            ActivityEvent.objects.bulk_create(to_create)

        return Response({'accepted': len(to_create)}, status=status.HTTP_201_CREATED)


class GuestActivityBatchIngestView(APIView):
    """
    POST /api/auth/activity/guest-batch/
    Accepts anonymous visitor_id (first-party cookie) page views on /books, book detail,
    package detail, and checkout interactions. Ignores bots and never stores PII in URLs.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        if request.user.is_authenticated and (
            request.user.role != User.Role.STUDENT or request.user.is_staff or request.user.is_superuser
        ):
            return Response({'accepted': 0, 'ignored': 'non_student'}, status=status.HTTP_200_OK)

        ua = str(request.META.get('HTTP_USER_AGENT') or '')
        if BOT_UA_RE.search(ua):
            return Response({'accepted': 0, 'ignored': 'bot'}, status=status.HTTP_200_OK)

        visitor_id = str(request.data.get('visitor_id') or '').strip()[:64]
        raw_events = request.data.get('events')
        if not visitor_id or not isinstance(raw_events, list):
            return Response({'error': 'visitor_id and events list are required.'}, status=status.HTTP_400_BAD_REQUEST)

        ip = _get_client_ip(request)
        device_browser = ua[:255]
        linked_user = request.user if request.user.is_authenticated else None

        to_create = []
        for item in raw_events[:25]:
            if not isinstance(item, dict):
                continue
            event_type = str(item.get('event_type') or 'BOOK_VIEW').upper().strip()
            if event_type not in ALLOWED_EVENT_TYPES:
                event_type = ActivityEvent.EventType.BOOK_VIEW
            clean_path = sanitize_activity_path(item.get('path') or '/books')
            if not clean_path.startswith('/books'):
                continue

            to_create.append(
                ActivityEvent(
                    user=linked_user,
                    visitor_id=str(item.get('visitor_id') or visitor_id)[:64],
                    session_id=str(item.get('session_id') or '')[:128],
                    event_type=event_type,
                    path=clean_path,
                    entity_type=str(item.get('entity_type') or '')[:50],
                    entity_id=str(item.get('entity_id') or '')[:128],
                    metadata=sanitize_metadata(item.get('metadata')),
                    device_browser=device_browser,
                    ip_address=ip,
                )
            )

        if to_create:
            ActivityEvent.objects.bulk_create(to_create)

        return Response({'accepted': len(to_create)}, status=status.HTTP_201_CREATED)


class ActivityConsentView(APIView):
    """
    GET / PATCH /api/accounts/me/consent/
    Allows the authenticated student to view or update analytics consent.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = StudentProfile.objects.filter(user=request.user).only('consent_analytics').first()
        return Response({
            'consent_analytics': bool(profile.consent_analytics) if profile else True,
            'policy_version': 'v1.1',
        })

    def patch(self, request):
        val = request.data.get('consent_analytics')
        if not isinstance(val, bool):
            return Response({'error': 'consent_analytics boolean is required.'}, status=status.HTTP_400_BAD_REQUEST)
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        profile.consent_analytics = val
        profile.save(update_fields=['consent_analytics'])
        ConsentRecord.objects.create(
            user=request.user,
            clerk_id=request.user.clerk_id or '',
            policy_version='v1.1',
            ip_address=_get_client_ip(request),
        )
        return Response({'consent_analytics': profile.consent_analytics, 'policy_version': 'v1.1'})
