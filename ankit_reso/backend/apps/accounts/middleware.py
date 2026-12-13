from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse


class SingleActiveSessionMiddleware:
    """
    Detects when a student's Django session was invalidated because they logged in elsewhere,
    returning 'You were logged out because you signed in elsewhere' on API calls.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        cookie_name = getattr(settings, 'SESSION_COOKIE_NAME', 'sessionid')
        raw_sid = request.COOKIES.get(cookie_name)
        is_kicked = bool(raw_sid and cache.get(f"kicked_session_{raw_sid}"))

        if is_kicked:
            request._session_kicked_elsewhere = True
            clean_path = request.path.rstrip('/')
            if clean_path.startswith('/api/') and clean_path not in (
                '/api/auth/me',
                '/api/auth/login',
                '/api/auth/logout',
                '/api/auth/csrf',
            ):
                resp = JsonResponse(
                    {
                        'detail': 'You were logged out because you signed in elsewhere.',
                        'code': 'signed_in_elsewhere',
                    },
                    status=401,
                )
                resp.delete_cookie(cookie_name)
                return resp

        response = self.get_response(request)
        if is_kicked and getattr(request, '_clear_kicked_cookie', False):
            response.delete_cookie(cookie_name)
            cache.delete(f"kicked_session_{raw_sid}")
        return response
