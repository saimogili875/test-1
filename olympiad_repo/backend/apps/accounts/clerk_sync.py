import logging
import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def patch_clerk_username(clerk_id: str, student_code: str) -> bool:
    """
    Sets the Clerk user's username to student_code via the Clerk Backend API.
    Returns True if updated (or skipped because CLERK_SECRET_KEY is not configured).
    Raises RuntimeError if Clerk API returns an error status so Celery tasks can retry.
    """
    secret_key = getattr(settings, 'CLERK_SECRET_KEY', '') or ''
    if not secret_key or not clerk_id or not student_code:
        return False

    url = f"https://api.clerk.com/v1/users/{clerk_id}"
    resp = requests.patch(
        url,
        json={'username': student_code},
        headers={
            'Authorization': f"Bearer {secret_key}",
            'Content-Type': 'application/json',
        },
        timeout=8,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Clerk PATCH username failed ({resp.status_code}): {resp.text[:300]}")
    return True


def revoke_clerk_session(clerk_session_id: str) -> bool:
    """
    Best-effort revocation of a superseded Clerk session when a student logs in elsewhere.
    """
    secret_key = getattr(settings, 'CLERK_SECRET_KEY', '') or ''
    if not secret_key or not clerk_session_id:
        return False
    try:
        url = f"https://api.clerk.com/v1/sessions/{clerk_session_id}/revoke"
        resp = requests.post(
            url,
            headers={'Authorization': f"Bearer {secret_key}"},
            timeout=5,
        )
        return resp.status_code in (200, 201)
    except Exception as exc:
        logger.warning("Failed to revoke Clerk session %s: %s", clerk_session_id, exc)
        return False


def sync_student_code_to_clerk(user, student_code: str = '') -> None:
    """
    Attempts immediate Clerk username sync; never raises or blocks user creation.
    On failure, queues a Celery retry task and logs the issue.
    Avoids touching user.student_profile descriptor cache during post_save signals.
    """
    clerk_id = getattr(user, 'clerk_id', None)
    if not clerk_id:
        return

    if not student_code:
        from .models import StudentProfile
        student_code = (
            StudentProfile.objects.filter(user_id=user.pk)
            .values_list('student_code', flat=True)
            .first()
            or ''
        )
    if not student_code:
        return

    secret_key = getattr(settings, 'CLERK_SECRET_KEY', '') or ''
    if not secret_key:
        return

    try:
        patch_clerk_username(clerk_id, student_code)
    except Exception as exc:
        logger.warning("Clerk username sync failed for %s (%s); queuing Celery retry: %s", user.id, student_code, exc)
        try:
            from .tasks import sync_clerk_username_task
            sync_clerk_username_task.delay(str(user.id))
        except Exception as celery_exc:
            logger.error("Could not queue Clerk username retry task for %s: %s", user.id, celery_exc)
