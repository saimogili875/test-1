import json
from django.core.management.base import BaseCommand
from apps.academics.chapter_ordering import create_order_backup, generate_order_report


class Command(BaseCommand):
    help = 'Read-only report of chapter & content order ties, gaps, and duplicates (optionally exports JSON backup).'

    def add_arguments(self, parser):
        parser.add_argument('--backup-json', type=str, default='', help='Optional path to write JSON order backup')

    def handle(self, *args, **options):
        report = generate_order_report()
        for subj in report['subjects']:
            ca = subj['chapters_audit']
            status_str = 'CLEAN' if ca['is_clean'] else f"DIRTY(ties={ca['zero_ties']}, dups={ca['duplicates']}, gaps={ca['gaps']})"
            self.stdout.write(f"[{subj['class_name']} / {subj['subject_name']}] Chapters={ca['count']} -> {status_str}")
            for ch in subj['chapters']:
                for kind in ('lectures', 'modules', 'short_notes', 'dpps'):
                    ka = ch[kind]
                    if ka['count'] > 0 and not ka['is_clean']:
                        self.stdout.write(
                            f"   - Ch#{ch['order']} {ch['name']} [{kind}]: count={ka['count']} ties={ka['zero_ties']} dups={ka['duplicates']} gaps={ka['gaps']}"
                        )

        backup_path = (options.get('backup_json') or '').strip()
        if backup_path:
            snap = create_order_backup(note='CLI audit_chapter_orders backup')
            with open(backup_path, 'w', encoding='utf-8') as f:
                json.dump(snap.snapshot_data, f, indent=2)
            self.stdout.write(self.style.SUCCESS(f"Backup written to {backup_path} (snapshot id={snap.id})"))
