import uuid
from django.db import models
from django.conf import settings
from apps.core.models import TimeStampedModel


class Asset(TimeStampedModel):
    """
    Uploaded media/document asset stored in Cloudflare R2.
    Deduplicated by SHA-256 hash per asset kind.
    """
    class Kind(models.TextChoices):
        PDF = 'PDF', 'PDF Document'
        IMAGE = 'IMAGE', 'Image'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PDF, db_index=True)
    r2_key = models.CharField(max_length=512)
    original_filename = models.CharField(max_length=255)
    size_bytes = models.BigIntegerField()
    content_type = models.CharField(max_length=100)
    sha256 = models.CharField(max_length=64, db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='uploaded_assets'
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['kind', 'sha256']),
        ]

    def __str__(self):
        return f"[{self.kind}] {self.original_filename} ({self.sha256[:8]})"


def resolve_pdf_key(item, solution: bool = False) -> str:
    """
    Returns the Cloudflare R2 object key for item's primary or solution PDF,
    resolving from Asset FK (direct or LINK-inherited).
    """
    if not item:
        return ''
    if solution:
        asset = getattr(item, 'effective_solution_pdf_asset', None) or getattr(item, 'solution_pdf_asset', None)
        return asset.r2_key if asset else ''
    asset = getattr(item, 'effective_pdf_asset', None) or getattr(item, 'pdf_asset', None)
    return asset.r2_key if asset else ''


class CourseSection(TimeStampedModel):
    """
    Sections within an academic Course (Modules, Practice, Short Notes, Test Series, Advanced Test Series).
    """
    class SectionType(models.TextChoices):
        MODULES = 'MODULES', 'Modules & Practice Books'
        PRACTICE = 'PRACTICE', 'Practice Tests & PYQs'
        SHORT_NOTES = 'SHORT_NOTES', 'Revision Short Notes'
        TEST_SERIES = 'TEST_SERIES', 'Test Series'
        ADVANCED_TEST_SERIES = 'ADVANCED_TEST_SERIES', 'Advanced Test Series'

    course = models.ForeignKey(
        'academics.Course',
        on_delete=models.CASCADE,
        related_name='course_sections'
    )
    section_type = models.CharField(
        max_length=50,
        choices=SectionType.choices,
        default=SectionType.MODULES,
        db_index=True
    )
    title = models.CharField(max_length=255)
    order = models.IntegerField(default=0)
    is_published = models.BooleanField(default=True, db_index=True)
    source_section = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='shared_copies',
        help_text="Provenance tracking for sections shared/copied across courses"
    )
    share_mode = models.CharField(
        max_length=10,
        choices=[('LINK', 'Link'), ('COPY', 'Copy')],
        default='LINK',
        blank=True
    )

    class Meta:
        ordering = ['order', 'created_at']
        indexes = [
            models.Index(fields=['course', 'is_published']),
            models.Index(fields=['course', 'section_type']),
        ]

    def __str__(self):
        return f"{self.course.title} - {self.get_section_type_display()}: {self.title}"


class ContentItem(TimeStampedModel):
    """
    Individual content item belonging to a Course/Chapter (via CourseSection or direct course/chapter):
    - PDF modules / short notes (view-only via Asset)
    - Solution PDFs (via Asset)
    - Lecture / solution videos (YouTube or Cloudflare R2 HLS)
    - CBT Mock Exams / Online Tests
    """
    course = models.ForeignKey(
        'academics.Course',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='content_items',
        help_text="Course this item is scoped to"
    )
    section = models.ForeignKey(
        CourseSection,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='items'
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    order = models.IntegerField(default=0)
    is_published = models.BooleanField(default=True, db_index=True)
    is_free_preview = models.BooleanField(default=False, db_index=True)

    # Optional taxonomy bindings
    subject = models.ForeignKey(
        'academics.Subject',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='content_items'
    )
    chapter = models.ForeignKey(
        'academics.Chapter',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='content_items'
    )
    year = models.IntegerField(null=True, blank=True, help_text="Exam year for PYQ papers (e.g. 2007-2026)")
    group_label = models.CharField(
        max_length=100,
        blank=True,
        help_text="Grouping label e.g. 'JEE Mains', 'JEE Advanced', 'Olympiad', 'Week 1', 'Month 2'"
    )

    # Asset relationships (protected Cloudflare R2 storage)
    pdf_asset = models.ForeignKey(
        Asset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='content_items_pdf',
        help_text="Direct Asset FK for primary document"
    )
    solution_pdf_asset = models.ForeignKey(
        Asset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='content_items_solution',
        help_text="Direct Asset FK for solution document"
    )
    source_item = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='shared_copies',
        help_text="Provenance tracking for items shared/copied from another course"
    )
    share_mode = models.CharField(
        max_length=10,
        choices=[('LINK', 'Link'), ('COPY', 'Copy')],
        default='LINK',
        blank=True
    )

    @property
    def effective_video(self):
        if self.video_id:
            return self.video
        if self.source_item_id and self.share_mode == 'LINK':
            return self.source_item.effective_video
        return None

    @property
    def effective_pdf_asset(self):
        if self.pdf_asset_id:
            return self.pdf_asset
        if self.source_item_id and self.share_mode == 'LINK':
            return self.source_item.effective_pdf_asset
        return None

    @property
    def effective_solution_pdf_asset(self):
        if self.solution_pdf_asset_id:
            return self.solution_pdf_asset
        if self.source_item_id and self.share_mode == 'LINK':
            return self.source_item.effective_solution_pdf_asset
        return None

    # Associated media / test entities
    video = models.ForeignKey(
        'content.Video',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='course_content_items'
    )
    exam = models.ForeignKey(
        'tests.Test',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='course_content_items'
    )
    is_exam = models.BooleanField(default=False)

    # Schedule / Release Gates
    release_at = models.DateTimeField(null=True, blank=True, help_text="When this item becomes visible to students")
    solution_release_at = models.DateTimeField(null=True, blank=True, help_text="When solutions unlock for students")

    # Viewer Mode (Phase 3 Secure Viewing)
    class ViewerMode(models.TextChoices):
        STRONG = 'STRONG', 'Strong (Server-Rendered Watermarked Page Images)'
        BASIC = 'BASIC', 'Basic (Protected Embedded Viewer with Toolbar Hidden)'

    viewer_mode = models.CharField(
        max_length=20,
        choices=ViewerMode.choices,
        default=ViewerMode.STRONG,
        help_text="Viewer mode: STRONG renders server-side watermarked images; BASIC uses protected embedded viewer."
    )

    class Meta:
        ordering = ['order', 'created_at']
        indexes = [
            models.Index(fields=['section', 'is_published']),
            models.Index(fields=['course', 'chapter', 'is_published']),
            models.Index(fields=['group_label']),
            models.Index(fields=['year']),
        ]

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self.section_id and not self.course_id and self.section:
            self.course_id = self.section.course_id
        if self._state.adding and (self.order is None or self.order <= 0) and self.chapter_id:
            with transaction.atomic():
                qs = ContentItem.objects.select_for_update().filter(chapter_id=self.chapter_id)
                if self.section_id:
                    qs = qs.filter(section__section_type=self.section.section_type)
                self.order = qs.count() + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        prefix = self.section.title if self.section else (self.course.title if self.course else 'Unscoped')
        return f"{prefix} -> {self.title}"


class ContentItemAccessLog(models.Model):
    """
    Audit log for document page views and anti-leak monitoring.
    Tracks user, item, page viewed, IP, and detects bulk viewing patterns.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='content_access_logs'
    )
    item = models.ForeignKey(
        ContentItem,
        on_delete=models.CASCADE,
        related_name='access_logs'
    )
    page_number = models.IntegerField(default=1)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True, default='')
    accessed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-accessed_at']
        indexes = [
            models.Index(fields=['user', 'accessed_at']),
            models.Index(fields=['item', 'accessed_at']),
        ]

    def __str__(self):
        return f"User {self.user_id} viewed item {self.item_id} p.{self.page_number} at {self.accessed_at}"
