import re
import uuid
import time
from django.db import models, transaction, IntegrityError
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.contrib.auth.models import AbstractUser
from apps.core.models import TimeStampedModel

def normalize_phone(phone: str) -> str:
    """Normalizes phone numbers to standard +91XXXXXXXXXX format."""
    if not phone:
        return ""
    digits = re.sub(r'\D', '', phone)
    if digits.startswith('91') and len(digits) == 12:
        return f"+{digits}"
    elif digits.startswith('0') and len(digits) == 11:
        return f"+91{digits[1:]}"
    elif len(digits) == 10:
        return f"+91{digits}"
    elif phone.startswith('+'):
        return f"+{digits}"
    return f"+91{digits}" if len(digits) == 10 else f"+{digits}"

class User(AbstractUser):
    """
    Custom User model for AdeptEduverse Platform.
    Supports Roles: STUDENT, ADMIN, INSTRUCTOR.
    """
    class Role(models.TextChoices):
        STUDENT = 'STUDENT', 'Student'
        ADMIN = 'ADMIN', 'Admin / Content Manager'
        INSTRUCTOR = 'INSTRUCTOR', 'Instructor'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    clerk_id = models.CharField(max_length=255, unique=True, null=True, blank=True, db_index=True)
    full_name = models.CharField(max_length=255, blank=True, default='')
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True)
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)
    is_verified = models.BooleanField(default=False)
    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    active_session_key = models.CharField(max_length=64, blank=True, default='')
    active_clerk_session_id = models.CharField(max_length=128, blank=True, default='')
    active_clerk_session_iat = models.BigIntegerField(default=0)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'first_name', 'last_name']

    def __str__(self):
        return f"{self.email} ({self.role})"

    def clean(self):
        super().clean()
        if self.email:
            self.email = self.email.strip().lower()
        if self.phone:
            self.phone = normalize_phone(self.phone)

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        if self.phone:
            self.phone = normalize_phone(self.phone)
            self.phone_number = self.phone
        elif self.phone_number and not self.phone:
            self.phone = normalize_phone(self.phone_number)
            self.phone_number = self.phone

        if not self.full_name:
            name_parts = f"{self.first_name} {self.last_name}".strip()
            self.full_name = name_parts or self.username
        elif not self.first_name and not self.last_name:
            parts = self.full_name.split(' ', 1)
            self.first_name = parts[0]
            self.last_name = parts[1] if len(parts) > 1 else ''

        if self.is_superuser and self.role != self.Role.ADMIN:
            self.role = self.Role.ADMIN

        if self.is_verified:
            if not self.is_email_verified:
                self.is_email_verified = True

        super().save(*args, **kwargs)

    class Meta(AbstractUser.Meta):
        indexes = [
            models.Index(fields=['role', 'is_active', '-date_joined'], name='user_role_active_joined_idx'),
        ]


class StudentCodeCounter(models.Model):
    """
    Atomic per-year sequence counter for ANK{YY}-{6-digit sequence} student codes.
    """
    year = models.PositiveSmallIntegerField(primary_key=True)
    last_seq = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'student_code_counters'


def allocate_next_student_code(year_2digit: int | None = None) -> str:
    """
    Atomically generates the next unique ANK{YY}-XXXXXX code inside a DB transaction.
    Safe under concurrent profile creations on both PostgreSQL and SQLite.
    """
    yy = year_2digit if year_2digit is not None else (timezone.now().year % 100)
    prefix = f"ANK{yy:02d}-"

    for attempt in range(8):
        try:
            with transaction.atomic():
                counter, created = StudentCodeCounter.objects.get_or_create(
                    year=yy,
                    defaults={'last_seq': 0},
                )
                counter = StudentCodeCounter.objects.select_for_update().get(year=yy)
                # Ensure counter never trails existing codes in StudentProfile
                latest = (
                    StudentProfile.objects.filter(student_code__startswith=prefix)
                    .order_by('-student_code')
                    .values_list('student_code', flat=True)
                    .first()
                )
                if latest:
                    try:
                        latest_num = int(latest.split('-')[-1])
                        if latest_num > counter.last_seq:
                            counter.last_seq = latest_num
                    except (ValueError, IndexError):
                        pass

                counter.last_seq += 1
                counter.save(update_fields=['last_seq'])
                return f"{prefix}{counter.last_seq:06d}"
        except Exception:
            if attempt == 7:
                raise
            time.sleep(0.02 * (attempt + 1))

    raise RuntimeError("Failed to allocate unique student_code.")


class StudentProfile(TimeStampedModel):
    """
    Student profile storing unique immutable student_code, JEE target year, target exam, and progress metrics.
    """
    class TargetExam(models.TextChoices):
        JEE_MAIN = 'JEE_MAIN', 'JEE Main'
        JEE_ADVANCED = 'JEE_ADVANCED', 'JEE Advanced'
        BOTH = 'BOTH', 'JEE Main & Advanced'

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='student_profile')
    student_code = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        editable=False,
        null=True,
        blank=True,
        help_text="Immutable unique student ID in ANK{YY}-000001 format.",
    )
    academic_class = models.CharField(max_length=20, default='12', blank=True)
    target_exam = models.CharField(max_length=20, choices=TargetExam.choices, default=TargetExam.BOTH)
    target_year = models.IntegerField(default=2025)
    city = models.CharField(max_length=100, blank=True, default='')
    state = models.CharField(max_length=100, blank=True, default='')
    school_or_coaching = models.CharField(max_length=255, blank=True, default='')
    preferred_language = models.CharField(max_length=50, default='English', blank=True)
    contact_phone = models.CharField(max_length=20, blank=True, default='', help_text="Unverified 10-digit mobile contact number")
    is_onboarded = models.BooleanField(default=False)
    avatar_url = models.URLField(blank=True, null=True)
    bio = models.TextField(blank=True, null=True)
    last_selected_course_id = models.CharField(max_length=100, blank=True, default='')
    is_flagged_bulk_viewing = models.BooleanField(default=False, help_text="Flagged for downloading/scraping excessive pages in short interval")

    # Step 1 – Student details
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=30, blank=True, default='')
    academic_session = models.CharField(max_length=20, default='2026-27', blank=True)
    student_phone = models.CharField(max_length=20, blank=True, default='')

    # Step 2 – School and location
    school_name = models.CharField(max_length=255, blank=True, default='')
    board = models.CharField(max_length=50, blank=True, default='')
    state_board_name = models.CharField(max_length=100, blank=True, default='')
    medium = models.CharField(max_length=50, default='English', blank=True)
    pincode = models.CharField(max_length=10, blank=True, default='')

    # Step 3 – Parent details and consent
    parent_name = models.CharField(max_length=150, blank=True, default='')
    parent_relationship = models.CharField(max_length=50, blank=True, default='')
    parent_phone = models.CharField(max_length=20, blank=True, default='')
    parent_phone_on_whatsapp = models.BooleanField(default=True)
    parent_email = models.EmailField(blank=True, default='')
    has_emergency_contact = models.BooleanField(default=False)
    emergency_contact_name = models.CharField(max_length=150, blank=True, default='')
    emergency_contact_relationship = models.CharField(max_length=50, blank=True, default='')
    emergency_contact_phone = models.CharField(max_length=20, blank=True, default='')
    communication_language = models.CharField(max_length=50, default='English', blank=True)
    consent_email = models.BooleanField(default=False)
    consent_sms = models.BooleanField(default=False)
    consent_whatsapp = models.BooleanField(default=False)
    consent_analytics = models.BooleanField(default=True)

    # Step 4 – Academic details (skippable)
    target_exams = models.JSONField(default=list, blank=True)
    subjects_needed = models.JSONField(default=list, blank=True)
    last_exam_percentage = models.CharField(max_length=50, blank=True, default='')
    current_coaching = models.CharField(max_length=50, blank=True, default='None')
    preferred_batch_mode = models.CharField(max_length=50, blank=True, default='Live online')
    goal_this_year = models.TextField(blank=True, default='')
    hear_about_us = models.CharField(max_length=50, blank=True, default='')
    profile_photo = models.TextField(blank=True, default='')
    profile_completeness = models.IntegerField(default=75)

    class Meta:
        db_table = 'student_profiles'

    def save(self, *args, **kwargs):
        if self.pk:
            existing_code = (
                StudentProfile.objects.filter(pk=self.pk)
                .values_list('student_code', flat=True)
                .first()
            )
            if existing_code:
                if self.student_code and self.student_code != existing_code:
                    raise ValidationError({'student_code': 'student_code cannot be changed once assigned.'})
                self.student_code = existing_code

        if not self.student_code:
            created_year = (self.created_at.year % 100) if getattr(self, 'created_at', None) else None
            self.student_code = allocate_next_student_code(created_year)

        super().save(*args, **kwargs)

    def __str__(self):
        return f"Student Profile: {self.user.email} ({self.student_code or 'unassigned'})"


class ConsentRecord(TimeStampedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='consent_records')
    clerk_id = models.CharField(max_length=255, blank=True, default='')
    policy_version = models.CharField(max_length=50, default='v1.0')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'consent_records'


class ProfileChangeRequest(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='change_requests')
    field_name = models.CharField(max_length=50)  # 'student_name', 'date_of_birth', 'academic_class'
    old_value = models.TextField(blank=True, default='')
    new_value = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    review_note = models.TextField(blank=True, default='')
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_change_requests')
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'profile_change_requests'


class DeletionRequest(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        COMPLETED = 'completed', 'Completed'
        REJECTED = 'rejected', 'Rejected'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='deletion_requests')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reason = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'deletion_requests'


class ProfileAuditLog(TimeStampedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='audit_logs')
    action = models.CharField(max_length=100)
    changed_by = models.CharField(max_length=255, blank=True, default='')
    changes = models.JSONField(default=dict, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'profile_audit_logs'


class AdminAuditLog(TimeStampedModel):
    """
    Immutable audit trail for admin actions taken on student accounts
    (block/unblock, manual enroll/unenroll, force logout).
    """
    admin = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='admin_actions_performed',
    )
    target_student = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='admin_audit_logs',
    )
    target_student_code = models.CharField(max_length=20, blank=True, default='', db_index=True)
    action = models.CharField(max_length=64, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'admin_audit_logs'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['target_student', '-created_at'], name='admin_audit_target_idx'),
            models.Index(fields=['admin', '-created_at'], name='admin_audit_actor_idx'),
        ]

    def __str__(self):
        return f"[{self.action}] -> {self.target_student_code or self.target_student_id}"


class ActivityEvent(models.Model):
    """
    Batched student activity telemetry event for admin timeline & engagement analytics.
    Retained for 12 months via prune_activity_events management command.
    """
    class EventType(models.TextChoices):
        PAGE_VIEW = 'PAGE_VIEW', 'Page View'
        BOOK_VIEW = 'BOOK_VIEW', 'Book View'
        COURSE_VIEW = 'COURSE_VIEW', 'Course View'
        CLICK = 'CLICK', 'Click'
        VIDEO_PLAY = 'VIDEO_PLAY', 'Video Play'
        TEST_START = 'TEST_START', 'Test Start'
        PURCHASE = 'PURCHASE', 'Purchase'
        LOGIN = 'LOGIN', 'Login'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='activity_events')
    visitor_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    order_public_id = models.UUIDField(null=True, blank=True, db_index=True)
    session_id = models.CharField(max_length=128, blank=True, default='')
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    path = models.CharField(max_length=500, blank=True, default='')
    entity_type = models.CharField(max_length=50, blank=True, default='')
    entity_id = models.CharField(max_length=128, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    device_browser = models.CharField(max_length=255, blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'activity_events'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'created_at'], name='act_evt_user_created_idx'),
            models.Index(fields=['event_type', 'created_at'], name='act_evt_type_created_idx'),
            models.Index(fields=['visitor_id', 'created_at'], name='act_evt_visitor_created_idx'),
        ]

    def __str__(self):
        return f"{self.user_id} {self.event_type} {self.path}"


def default_lead_interests():
    return ['Books', 'Courses', 'Both', 'Not sure']


class VisitorLeadSettings(models.Model):
    """
    Singleton configuration for the visitor lead-capture popup and retention policy.
    """
    is_enabled = models.BooleanField(default=True)
    delay_seconds = models.PositiveIntegerField(default=8)
    reask_days = models.PositiveIntegerField(default=3)
    retention_days = models.PositiveIntegerField(default=365)
    interest_options = models.JSONField(default=default_lead_interests, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'visitor_lead_settings'
        verbose_name = 'Visitor Lead Settings'
        verbose_name_plural = 'Visitor Lead Settings'

    @classmethod
    def get_solo(cls):
        obj = cls.objects.order_by('id').first()
        if obj is None:
            obj = cls.objects.create()
        return obj

    def __str__(self):
        return f"VisitorLeadSettings(enabled={self.is_enabled}, delay={self.delay_seconds}s)"


class VisitorLead(models.Model):
    """
    Lead captured from unauthenticated visitors via the landing/catalog popup.
    Deduplicated by normalized phone or normalized email.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, db_index=True)
    email = models.EmailField(max_length=254, db_index=True)
    academic_class = models.ForeignKey(
        'academics.AcademicClass',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='visitor_leads',
    )
    class_text = models.CharField(max_length=100, blank=True, default='')
    city = models.CharField(max_length=120, blank=True, default='')
    interest = models.CharField(max_length=80, blank=True, default='')
    consent_given = models.BooleanField(default=False)
    consent_at = models.DateTimeField(null=True, blank=True)
    visitor_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    source_page = models.CharField(max_length=500, blank=True, default='')
    utm_source = models.CharField(max_length=120, blank=True, default='')
    utm_medium = models.CharField(max_length=120, blank=True, default='')
    utm_campaign = models.CharField(max_length=150, blank=True, default='')
    utm_term = models.CharField(max_length=120, blank=True, default='')
    utm_content = models.CharField(max_length=120, blank=True, default='')
    user_agent = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen = models.DateTimeField(default=timezone.now, db_index=True)
    converted_user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='visitor_leads',
    )
    converted_order = models.ForeignKey(
        'books.BookOrder',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='visitor_leads',
    )

    class Meta:
        db_table = 'visitor_leads'
        ordering = ['-last_seen', '-created_at']
        indexes = [
            models.Index(fields=['phone', 'email'], name='vlead_phone_email_idx'),
            models.Index(fields=['interest', 'created_at'], name='vlead_interest_created_idx'),
        ]

    def __str__(self):
        return f"Lead {self.id} ({self.interest or 'General'})"

