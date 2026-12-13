import datetime
import logging
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db.models import Q
from apps.coursecontent.models import Asset, ContentItem
from apps.materials.models import StudyMaterial
from apps.academics.models import Course
from apps.questions.models import Question, QuestionOption
from apps.content.models import HeroSlide, StudentResult, Doubt
from apps.books.models import BookProduct
from storage.service import storage_service

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Identifies and cleans up orphaned Assets and uploaded images that are not referenced "
        "by any database record and are older than 7 days. Runs in dry-run mode by default."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--days',
            type=int,
            default=7,
            help='Retention cutoff in days (default: 7). Assets newer than this are preserved.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            default=True,
            help='Simulate scan without deleting files (enabled by default).',
        )
        parser.add_argument(
            '--execute',
            '--delete',
            dest='execute',
            action='store_true',
            default=False,
            help='Execute actual deletion of unreferenced assets from R2 storage and database.',
        )

    def handle(self, *args, **options):
        days = options.get('days', 7)
        execute = options.get('execute', False)
        dry_run = not execute

        cutoff = timezone.now() - datetime.timedelta(days=days)
        mode_label = "DRY-RUN (Simulated)" if dry_run else "LIVE EXECUTION (Deleting)"

        self.stdout.write(self.style.NOTICE(
            f"=== Cleanup Unused Assets [{mode_label}] ===\n"
            f"Cutoff Date: {cutoff.strftime('%Y-%m-%d %H:%M:%S UTC')} (older than {days} days)"
        ))

        # 1. Collect all directly referenced Asset foreign keys
        referenced_asset_ids = set()

        # ContentItem PDF assets
        referenced_asset_ids.update(
            ContentItem.objects.filter(pdf_asset__isnull=False).values_list('pdf_asset_id', flat=True)
        )
        referenced_asset_ids.update(
            ContentItem.objects.filter(solution_pdf_asset__isnull=False).values_list('solution_pdf_asset_id', flat=True)
        )
        # StudyMaterial assets
        referenced_asset_ids.update(
            StudyMaterial.objects.filter(asset__isnull=False).values_list('asset_id', flat=True)
        )

        # 2. Collect all active string keys and URLs across models
        referenced_keys_and_urls = set()

        for val in StudyMaterial.objects.exclude(r2_object_key='').values_list('r2_object_key', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in Course.objects.exclude(image='').values_list('image', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in HeroSlide.objects.exclude(image_url='').values_list('image_url', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in Question.objects.exclude(question_image_url='').values_list('question_image_url', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in Question.objects.exclude(solution_image_url='').values_list('solution_image_url', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in QuestionOption.objects.exclude(image_url='').values_list('image_url', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in StudentResult.objects.exclude(photo='').values_list('photo', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in Doubt.objects.exclude(image_url='').values_list('image_url', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in BookProduct.objects.exclude(cover_image='').values_list('cover_image', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())
        for val in BookProduct.objects.exclude(pdf_key='').values_list('pdf_key', flat=True):
            if val: referenced_keys_and_urls.add(val.strip())

        self.stdout.write(
            f"Indexed {len(referenced_asset_ids)} referenced Asset FKs and {len(referenced_keys_and_urls)} referenced keys/URLs across the system."
        )

        # 3. Scan Asset records created before cutoff
        candidate_assets = Asset.objects.filter(created_at__lt=cutoff)
        orphaned_assets = []
        total_orphaned_bytes = 0

        for asset in candidate_assets:
            # Check 1: Is Asset ID directly referenced?
            if asset.id in referenced_asset_ids:
                continue

            # Check 2: Is r2_key or filename referenced in any key/URL string?
            key = (asset.r2_key or '').strip()
            if key and any(key in ref or ref in key for ref in referenced_keys_and_urls):
                continue

            orphaned_assets.append(asset)
            total_orphaned_bytes += (asset.size_bytes or 0)

        # 4. Display findings
        if not orphaned_assets:
            self.stdout.write(self.style.SUCCESS(
                f"No orphaned assets older than {days} days were found. Database and storage are clean!"
            ))
            return

        total_mb = total_orphaned_bytes / (1024 * 1024)
        self.stdout.write(self.style.WARNING(
            f"\nFound {len(orphaned_assets)} orphaned asset(s) totaling {total_mb:.2f} MB:"
        ))

        header = f"{'Asset ID':<38} | {'Kind':<6} | {'Created At':<20} | {'Size (KB)':<10} | {'Key / Filename'}"
        self.stdout.write("-" * len(header))
        self.stdout.write(header)
        self.stdout.write("-" * len(header))

        for a in orphaned_assets:
            size_kb = f"{(a.size_bytes or 0) / 1024:.1f}"
            created_str = a.created_at.strftime('%Y-%m-%d %H:%M') if a.created_at else 'Unknown'
            self.stdout.write(
                f"{str(a.id):<38} | {a.kind:<6} | {created_str:<20} | {size_kb:<10} | {a.r2_key or a.original_filename}"
            )

        self.stdout.write("-" * len(header))

        # 5. Handle Action: Dry-run vs Execution
        if dry_run:
            self.stdout.write(self.style.NOTICE(
                f"\n[DRY-RUN COMPLETE] {len(orphaned_assets)} asset(s) would be deleted ({total_mb:.2f} MB recoverable).\n"
                f"To delete these assets, rerun with the --execute flag:\n"
                f"  python manage.py cleanup_unused_assets --execute"
            ))
        else:
            self.stdout.write(self.style.WARNING(
                f"\nDeleting {len(orphaned_assets)} orphaned asset(s) from Cloudflare R2 and database..."
            ))
            deleted_count = 0
            storage_delete_errors = 0

            for a in orphaned_assets:
                # Attempt storage deletion
                if a.r2_key:
                    try:
                        storage_service.delete_object(a.r2_key)
                    except Exception as exc:
                        storage_delete_errors += 1
                        logger.warning("Failed to delete R2 object key %s: %s", a.r2_key, exc)

                a.delete()
                deleted_count += 1

            self.stdout.write(self.style.SUCCESS(
                f"Successfully deleted {deleted_count} orphaned asset(s) totaling {total_mb:.2f} MB from the database."
            ))
            if storage_delete_errors > 0:
                self.stdout.write(self.style.WARNING(
                    f"Note: {storage_delete_errors} object(s) could not be deleted from R2 storage (storage may be unconfigured or keys already expired)."
                ))
