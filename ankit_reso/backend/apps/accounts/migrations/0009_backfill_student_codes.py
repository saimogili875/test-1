import json
import os
from django.db import migrations


def backfill_student_codes(apps, schema_editor):
    User = apps.get_model('accounts', 'User')
    StudentProfile = apps.get_model('accounts', 'StudentProfile')
    StudentCodeCounter = apps.get_model('accounts', 'StudentCodeCounter')
    Enrollment = apps.get_model('academics', 'Enrollment')
    Payment = apps.get_model('payments', 'Payment')
    Doubt = apps.get_model('content', 'Doubt')

    # Keep counters per 2-digit year initialized from existing codes
    year_counters = {}
    for counter in StudentCodeCounter.objects.all():
        year_counters[counter.year] = counter.last_seq

    students = User.objects.filter(role='STUDENT').order_by('date_joined', 'id')
    backup_rows = []
    code_by_user_id = {}

    for user in students:
        profile, _ = StudentProfile.objects.get_or_create(user=user)
        if not profile.student_code:
            dt = getattr(profile, 'created_at', None) or getattr(user, 'date_joined', None)
            yy = (dt.year % 100) if dt else 26
            prefix = f"ANK{yy:02d}-"
            seq = year_counters.get(yy, 0)
            # Check DB to avoid any collision
            existing_max = (
                StudentProfile.objects.filter(student_code__startswith=prefix)
                .order_by('-student_code')
                .values_list('student_code', flat=True)
                .first()
            )
            if existing_max:
                try:
                    seq = max(seq, int(existing_max.split('-')[-1]))
                except (ValueError, IndexError):
                    pass
            seq += 1
            year_counters[yy] = seq
            profile.student_code = f"{prefix}{seq:06d}"
            profile.save(update_fields=['student_code'])
            backup_rows.append({
                'user_id': str(user.id),
                'email': user.email,
                'student_code': profile.student_code,
            })
        code_by_user_id[user.id] = profile.student_code

    for yy, seq in year_counters.items():
        StudentCodeCounter.objects.update_or_create(year=yy, defaults={'last_seq': seq})

    for uid, code in code_by_user_id.items():
        if not code:
            continue
        Enrollment.objects.filter(user_id=uid, student_code='').update(student_code=code)
        Payment.objects.filter(user_id=uid, student_code='').update(student_code=code)
        Doubt.objects.filter(student_id=uid, student_code='').update(student_code=code)

    try:
        log_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'logs')
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, 'phase5_student_code_backfill.json'), 'w') as fh:
            json.dump({'backfilled_count': len(backup_rows), 'rows': backup_rows}, fh, indent=2)
    except Exception:
        pass


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0008_studentcodecounter_studentprofile_student_code_and_more'),
        ('academics', '0018_enrollment_student_code'),
        ('content', '0013_doubt_student_code'),
        ('payments', '0007_payment_student_code'),
    ]

    operations = [
        migrations.RunPython(backfill_student_codes, reverse_code=noop_reverse),
    ]
