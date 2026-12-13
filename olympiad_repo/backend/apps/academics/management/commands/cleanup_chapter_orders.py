from django.core.management.base import BaseCommand
from apps.academics.chapter_ordering import apply_clean_order, propose_clean_order, undo_order_backup


class Command(BaseCommand):
    help = 'Dry-run proposal (default), --apply cleanup, or --undo latest order backup.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply the proposed 1..n ordering after creating a backup')
        parser.add_argument('--undo', action='store_true', help='Restore order values from the latest applied backup')

    def handle(self, *args, **options):
        if options['undo']:
            snap = undo_order_backup()
            self.stdout.write(self.style.SUCCESS(f"Restored order values from backup {snap.id}"))
            return

        proposal = propose_clean_order()
        dirty = [s for s in proposal['sequences'] if not s['is_clean']]
        self.stdout.write(f"Total sequences: {len(proposal['sequences'])}, needing cleanup: {len(dirty)}")
        for seq in dirty:
            self.stdout.write(f"\n[{seq['scope_type']}] {seq['scope_label']}")
            for row in seq['items']:
                self.stdout.write(f"  {row['old_order']} -> {row['proposed_order']} : {row['title']}")

        if not options['apply']:
            self.stdout.write(self.style.WARNING('\nDRY RUN ONLY: no database writes were made. Pass --apply to commit.'))
            return

        snap = apply_clean_order(note='CLI cleanup_chapter_orders --apply')
        self.stdout.write(self.style.SUCCESS(f"Applied 1..n cleanup (backup snapshot id={snap.id})."))
