from django.core.management.base import BaseCommand
from apps.accounts.models import User, StudentProfile
from apps.accounts.clerk_sync import patch_clerk_username


class Command(BaseCommand):
    help = "Sets each existing student's Clerk username = student_profile.student_code via Clerk Backend API."

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Preview updates without calling Clerk API.')

    def handle(self, *args, **options):
        dry_run = bool(options.get('dry_run'))
        students = User.objects.filter(role=User.Role.STUDENT).select_related('student_profile').order_by('date_joined')

        updated = 0
        skipped = 0
        failed = 0

        for user in students:
            profile, _ = StudentProfile.objects.get_or_create(user=user)
            if not user.clerk_id or not profile.student_code:
                skipped += 1
                continue
            if dry_run:
                self.stdout.write(f"[DRY-RUN] Would set Clerk username={profile.student_code} for {user.email} ({user.clerk_id})")
                updated += 1
                continue
            try:
                ok = patch_clerk_username(user.clerk_id, profile.student_code)
                if ok:
                    updated += 1
                else:
                    skipped += 1
            except Exception as exc:
                failed += 1
                self.stderr.write(f"Failed for {user.email} ({profile.student_code}): {exc}")

        self.stdout.write(self.style.SUCCESS(f"Done. updated={updated}, skipped={skipped}, failed={failed}"))
