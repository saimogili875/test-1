from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import ActivityEvent


class Command(BaseCommand):
    help = 'Deletes ActivityEvent records older than the retention window (default 12 months).'

    def add_arguments(self, parser):
        parser.add_argument('--months', type=int, default=12, help='Retention window in months (default 12).')
        parser.add_argument('--dry-run', action='store_true', help='Show count without deleting.')

    def handle(self, *args, **options):
        months = max(1, options['months'])
        cutoff = timezone.now() - timedelta(days=months * 30)
        qs = ActivityEvent.objects.filter(created_at__lt=cutoff)
        count = qs.count()
        if options['dry_run']:
            self.stdout.write(f"[DRY-RUN] Would delete {count} ActivityEvent rows older than {cutoff.isoformat()}.")
            return
        deleted, _ = qs.delete()
        self.stdout.write(f"Deleted {deleted} ActivityEvent rows older than {cutoff.isoformat()}.")
