import logging
from django.apps import AppConfig
from django.conf import settings
from django.core.checks import Error, register

logger = logging.getLogger(__name__)


@register()
def check_r2_public_url_in_production(app_configs, **kwargs):
    if not settings.DEBUG and not getattr(settings, 'TESTING', False):
        public_url = (getattr(settings, 'R2_PUBLIC_URL', '') or '').strip()
        if not public_url:
            logger.error("System check storage.E001: R2_PUBLIC_URL is empty while DEBUG=False.")
            return [
                Error(
                    'R2_PUBLIC_URL must be configured when DEBUG=False (refusing private S3 endpoint fallback).',
                    id='storage.E001',
                )
            ]
    return []


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.core'
