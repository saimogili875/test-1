from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils.text import slugify
from apps.core.models import TimeStampedModel


class Exam(TimeStampedModel):
    """
    Plain label/tag representing a target exam (e.g. JEE Main, NEET, CBSE Board).
    Used on Course, Test, and PYQ rather than owning AcademicClass.
    """
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


VALID_ACADEMIC_CLASS_NAMES = (
    'Class 6',
    'Class 7',
    'Class 8',
    'Class 9',
    'Class 10',
    'Class 11',
    'Class 12',
)
ACADEMIC_CLASS_CHOICES = [(c, c) for c in VALID_ACADEMIC_CLASS_NAMES]
ACADEMIC_CLASS_NAME_VALIDATOR = RegexValidator(
    regex=r'^Class (6|7|8|9|10|11|12)$',
    message='Class name must be one of Class 6 through Class 12.',
)


class AcademicClass(TimeStampedModel):
    """
    Standalone Academic Class (e.g. Class 6 ... Class 12).
    Created once and reused across Courses.
    """
    name = models.CharField(max_length=50)  # e.g. "Class 11", "Class 12", "Foundation"
    slug = models.SlugField(max_length=50)  # e.g. "class-11", "class-12"
    code = models.CharField(max_length=20)  # e.g. "class11", "class12"
    order = models.IntegerField(default=0)

    class Meta:
        verbose_name_plural = "Academic Classes"
        ordering = ['order', 'name']
        constraints = [
            models.UniqueConstraint(fields=['slug'], name='unique_academic_class_slug'),
            models.UniqueConstraint(fields=['code'], name='unique_academic_class_code'),
            models.UniqueConstraint(Lower('name'), name='unique_academic_class_name'),
        ]

    def __str__(self):
        return self.name


class Subject(TimeStampedModel):
    """
    Subject under a specific AcademicClass (e.g. Physics under Class 11).
    A Subject belongs to exactly ONE AcademicClass.
    """
    academic_class = models.ForeignKey(AcademicClass, on_delete=models.CASCADE, related_name='subjects')
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=50, blank=True)
    color_hex = models.CharField(max_length=10, default='#3B82F6')
    topics = models.JSONField(default=list, blank=True)
    order = models.IntegerField(default=0)
    is_visible = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'name']
        constraints = [
            models.UniqueConstraint(fields=['academic_class', 'slug'], name='unique_class_subject_slug'),
            models.UniqueConstraint(Lower('name'), 'academic_class', name='unique_class_subject_name'),
        ]

    def __str__(self):
        class_str = self.academic_class.name if hasattr(self, 'academic_class') and self.academic_class else "Unassigned"
        return f"{class_str} · {self.name}"


class Course(TimeStampedModel):
    """
    Central Course product (e.g. JEE Main + Advanced Complete Preparation Course).
    Aggregates an Exam, AcademicClasses and Subjects.
    """
    exam = models.ForeignKey(Exam, on_delete=models.SET_NULL, null=True, blank=True, related_name='courses')
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    subtitle = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    thumbnail_url = models.CharField(max_length=500, blank=True, default='/images/hero/slide-1.jpg')
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, default=7999.00)
    discount_badge = models.CharField(max_length=50, default='', blank=True)
    is_free = models.BooleanField(default=True)
    features = models.JSONField(default=list, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_published = models.BooleanField(default=True)
    allow_self_enrollment = models.BooleanField(default=True)
    classes = models.ManyToManyField(AcademicClass, related_name='courses', blank=True)
    subjects = models.ManyToManyField(Subject, related_name='courses', blank=True)
    chapters = models.ManyToManyField('Chapter', through='CourseChapter', related_name='courses', blank=True)
    category = models.ForeignKey('CourseCategory', on_delete=models.SET_NULL, null=True, blank=True, related_name='courses')
    tagline = models.CharField(max_length=500, blank=True)
    image = models.CharField(max_length=1000, blank=True, help_text="Cloudflare R2 image URL or static image path")
    has_live_classes = models.BooleanField(default=False, help_text="Set to True only if course conducts live classes")
    display_order = models.IntegerField(default=0)

    @property
    def exam_type(self) -> str:
        """Backward-compatible read-only string for legacy callers during rollout."""
        if self.exam:
            return self.exam.name
        return "JEE"

    def save(self, *args, **kwargs):
        from decimal import Decimal
        from django.db import transaction
        price_val = Decimal(str(self.price or 0))
        self.is_free = price_val <= Decimal('0')
        if self._state.adding and (self.display_order is None or self.display_order <= 0):
            with transaction.atomic():
                count = Course.objects.select_for_update().filter(category_id=self.category_id).count()
                self.display_order = count + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Category(TimeStampedModel):
    """
    Sub-groupings within subjects (e.g., Mechanics, Organic Chemistry, Calculus).
    """
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='categories')
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=150)

    class Meta:
        verbose_name_plural = "Categories"
        constraints = [
            models.UniqueConstraint(fields=['subject', 'slug'], name='unique_subject_category_slug')
        ]

    def __str__(self):
        return f"{self.subject} -> {self.name}"


class Chapter(TimeStampedModel):
    """
    Specific chapters (e.g. Kinematics, Chemical Bonding, Vectors).
    Belongs directly to a Subject.
    """
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='chapters')
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name='chapters')
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200)
    order = models.IntegerField(default=0)
    description = models.TextField(blank=True)
    source_chapter = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='shared_copies',
        help_text="Provenance tracking for chapters shared/copied across subjects"
    )
    share_mode = models.CharField(
        max_length=10,
        choices=[('LINK', 'Link'), ('COPY', 'Copy')],
        default='LINK',
        blank=True
    )

    class Meta:
        ordering = ['order', 'name']
        constraints = [
            models.UniqueConstraint(fields=['subject', 'slug'], name='unique_subject_chapter_slug'),
            models.UniqueConstraint(Lower('name'), 'subject', name='unique_subject_chapter_name'),
        ]

    @property
    def academic_class(self):
        """Derived from subject for backward compatibility."""
        return self.subject.academic_class if self.subject else None

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self._state.adding and (self.order is None or self.order <= 0):
            with transaction.atomic():
                count = Chapter.objects.select_for_update().filter(subject_id=self.subject_id).count()
                self.order = count + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.subject} -> {self.name}"

class Topic(TimeStampedModel):
    """
    Micro-topics inside a chapter (e.g., Projectile Motion, Relative Velocity).
    """
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='topics')
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200)
    order = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.chapter.name} -> {self.name}"

class Lecture(TimeStampedModel):
    """
    Educational video lecture belonging to a Chapter (optionally scoped to a Course).
    """
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='lectures',
        help_text="Course this lecture is attached to"
    )
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='lectures')
    lecture_number = models.IntegerField(default=1)
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    duration_seconds = models.IntegerField(default=0)
    is_published = models.BooleanField(default=True)
    order = models.IntegerField(default=0)

    # Cross-exam content sharing & direct video binding
    source_lecture = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='shared_copies',
        help_text="Original lecture if linked/copied from another chapter"
    )
    video = models.ForeignKey(
        'content.Video',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_lectures',
        help_text="Direct video attachment or shared reference"
    )
    share_mode = models.CharField(
        max_length=10,
        choices=[('LINK', 'Link'), ('COPY', 'Copy')],
        default='LINK',
        blank=True
    )

    class Meta:
        ordering = ['order', 'lecture_number']

    @property
    def effective_video(self):
        """
        Resolves video directly attached or from linked source lecture.
        Fix once in source, updated everywhere.
        """
        if self.video_id:
            return self.video
        if self.source_lecture_id and self.share_mode == 'LINK':
            return self.source_lecture.effective_video
        return None

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self._state.adding and (self.order is None or self.order <= 0):
            with transaction.atomic():
                count = Lecture.objects.select_for_update().filter(chapter_id=self.chapter_id).count()
                self.order = count + 1
                if not self.lecture_number or self.lecture_number <= 0:
                    self.lecture_number = self.order
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Lec {self.lecture_number}: {self.title}"


class CourseChapter(TimeStampedModel):
    """
    Links a Course to selected Chapters from the shared catalog so each Course
    shows only its own chosen Class > Subject > Chapter items.
    """
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='course_chapters')
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='course_links')
    order = models.IntegerField(default=0)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'created_at']
        constraints = [
            models.UniqueConstraint(fields=['course', 'chapter'], name='unique_course_chapter')
        ]

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self._state.adding and (self.order is None or self.order <= 0):
            with transaction.atomic():
                count = CourseChapter.objects.select_for_update().filter(course_id=self.course_id).count()
                self.order = count + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.course.title} -> {self.chapter.name}"


def _unique_slug_for_model(qs, base_slug: str, max_len: int) -> str:
    base = (base_slug or 'item')[:max_len]
    slug = base
    counter = 2
    while qs.filter(slug=slug).exists():
        suffix = f"-{counter}"
        slug = f"{base[:max_len - len(suffix)]}{suffix}"
        counter += 1
    return slug


def get_or_create_academic_class(name: str, code: str | None = None, slug: str | None = None, order: int = 0):
    """
    Returns (AcademicClass, created) without ever creating duplicate classes by name/slug/code.
    """
    normalized = " ".join((name or "").split())
    if not normalized:
        raise ValueError("Academic class name is required.")

    existing = AcademicClass.objects.filter(name__iexact=normalized).first()
    if existing:
        return existing, False
    if slug:
        existing = AcademicClass.objects.filter(slug=slug).first()
        if existing:
            return existing, False
    if code:
        existing = AcademicClass.objects.filter(code=code).first()
        if existing:
            return existing, False

    final_slug = _unique_slug_for_model(AcademicClass.objects, slug or slugify(normalized) or 'class', 50)
    base_code = (code or slugify(normalized).replace('-', '') or 'class')[:20]
    final_code = base_code
    counter = 2
    while AcademicClass.objects.filter(code=final_code).exists():
        suffix = f"-{counter}"
        final_code = f"{base_code[:20 - len(suffix)]}{suffix}"
        counter += 1

    cls, created = AcademicClass.objects.get_or_create(
        slug=final_slug,
        defaults={
            'name': normalized,
            'code': final_code,
            'order': order,
        }
    )
    return cls, created


def get_or_create_subject(academic_class: AcademicClass, name: str, **defaults):
    """
    Returns (Subject, created) uniquely under academic_class by case-insensitive name.
    """
    normalized = " ".join((name or "").split())
    if not normalized:
        raise ValueError("Subject name is required.")

    existing = Subject.objects.filter(academic_class=academic_class, name__iexact=normalized).first()
    if existing:
        return existing, False

    requested_slug = defaults.pop('slug', None) or slugify(normalized) or 'subject'
    final_slug = _unique_slug_for_model(Subject.objects.filter(academic_class=academic_class), requested_slug, 100)
    subj, created = Subject.objects.get_or_create(
        academic_class=academic_class,
        slug=final_slug,
        defaults={'name': normalized, **defaults}
    )
    return subj, created


def get_or_create_chapter(subject: Subject, name: str, **defaults):
    """
    Returns (Chapter, created) uniquely under subject by case-insensitive name.
    """
    normalized = " ".join((name or "").split())
    if not normalized:
        raise ValueError("Chapter name is required.")

    existing = Chapter.objects.filter(subject=subject, name__iexact=normalized).first()
    if existing:
        return existing, False

    requested_slug = defaults.pop('slug', None) or slugify(normalized) or 'chapter'
    final_slug = _unique_slug_for_model(Chapter.objects.filter(subject=subject), requested_slug, 200)
    chap, created = Chapter.objects.get_or_create(
        subject=subject,
        slug=final_slug,
        defaults={'name': normalized, **defaults}
    )
    return chap, created

class Enrollment(TimeStampedModel):
    """
    Central Course Enrollment linking a Student User to a Course.
    Enforces student + course = unique at the database level.
    """
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='enrollments')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='enrollments')
    student_code = models.CharField(max_length=20, blank=True, default='', db_index=True)
    enrolled_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, default='ACTIVE')

    class Meta:
        unique_together = ('user', 'course')

    def save(self, *args, **kwargs):
        if not self.student_code and self.user_id:
            profile = getattr(self.user, 'student_profile', None)
            if profile and profile.student_code:
                self.student_code = profile.student_code
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.email} -> {self.course.title} ({self.status})"


class CourseCategory(TimeStampedModel):
    """
    Admin-editable Course Categories (e.g. school, senior, dropper)
    displayed on landing and catalog pages, replacing PricingCard.
    """
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=100, unique=True, db_index=True)
    tagline = models.CharField(max_length=500, blank=True)
    badge = models.CharField(max_length=100, blank=True)
    subtitle = models.CharField(max_length=255, blank=True, default='')
    access_label = models.CharField(max_length=255, blank=True, default='')
    highlight_title = models.CharField(max_length=255, blank=True, default='')
    highlight_price = models.CharField(max_length=50, blank=True, default='')
    image_url = models.CharField(max_length=500, blank=True, default='')
    rotate_seconds = models.IntegerField(default=5, help_text="Carousel auto-advance speed in seconds")
    cta_label = models.CharField(max_length=100, default='Explore Courses')
    cta_url = models.CharField(max_length=500, default='/courses/school')
    secondary_cta_label = models.CharField(max_length=100, blank=True, default='')
    secondary_cta_url = models.CharField(max_length=500, blank=True, default='')
    is_published = models.BooleanField(default=True, db_index=True)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ['order', 'created_at']
        verbose_name_plural = "Course Categories"

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self._state.adding and (self.order is None or self.order <= 0):
            with transaction.atomic():
                count = CourseCategory.objects.select_for_update().count()
                self.order = count + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} [{self.slug}]"


class CourseFeature(TimeStampedModel):
    """
    Bullet points / highlights attached to a Course or CourseCategory.
    """
    category = models.ForeignKey(CourseCategory, on_delete=models.CASCADE, null=True, blank=True, related_name='features')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, null=True, blank=True, related_name='course_features')
    text = models.CharField(max_length=500)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ['order', 'created_at']

    def __str__(self):
        parent = self.course.title if self.course else (self.category.name if self.category else 'Unattached')
        return f"{parent} -> {self.text[:40]}"


class OrderBackupSnapshot(TimeStampedModel):
    """
    Stores a JSON backup of Chapter/CourseChapter/Lecture/ContentItem/DPP order values
    before applying an automated cleanup, enabling one-click undo.
    """
    note = models.CharField(max_length=255, blank=True, default='')
    snapshot_data = models.JSONField(default=dict)
    applied_at = models.DateTimeField(null=True, blank=True)
    restored_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"OrderBackup #{self.id} ({self.created_at})"


class CourseAddon(TimeStampedModel):
    """
    Optional add-ons on a Course (Modules, Test Series, Digital Books, etc.).
    Kept isolated so it is easy to drop if required.
    """
    class AddonType(models.TextChoices):
        MODULE = 'MODULE', 'Complete Module'
        TEST_SERIES = 'TEST_SERIES', 'Test Series'
        ADVANCED_BOOK_DIGITAL = 'ADVANCED_BOOK_DIGITAL', 'Digital Advanced Problem Book'
        SP = 'SP', 'Subject Practice / Sheet Practice'
        PP = 'PP', 'Problem Practice'
        PYQ = 'PYQ', 'Previous Years Questions'
        MENTAL_ABILITY = 'MENTAL_ABILITY', 'Mental Ability & Reasoning'
        OLYMPIAD = 'OLYMPIAD', 'Olympiad Material'
        JEE_MAINS_TEST = 'JEE_MAINS_TEST', 'JEE Mains Mock Tests'
        JEE_ADVANCED_TEST = 'JEE_ADVANCED_TEST', 'JEE Advanced Mock Tests'
        SHORT_NOTES = 'SHORT_NOTES', 'Revision Short Notes'
        COACHING_TEST_SERIES = 'COACHING_TEST_SERIES', 'National Coaching Test Series'

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='addons')
    title = models.CharField(max_length=255)
    addon_type = models.CharField(max_length=50, choices=AddonType.choices, default=AddonType.MODULE)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    description = models.TextField(blank=True)
    order = models.IntegerField(default=0)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'price', 'created_at']

    def __str__(self):
        return f"{self.course.title}: {self.title} - ₹{self.price}"


class HomeCoursesSettings(TimeStampedModel):
    """
    Singleton configuration for the home page 'Select Your Class' section.
    """
    badge = models.CharField(max_length=120, default='Interactive Class Curriculum Selector', blank=True)
    heading = models.CharField(max_length=255, default='Select Your Class', blank=True)
    description = models.TextField(
        default='Every class is structured by Ankit Kumar (B.Tech Mechanical, IIT Kharagpur, 2019). Select your class below to see all included modules, problem banks, optional add-ons, and computed bundle savings.',
        blank=True,
    )
    whatsapp_number = models.CharField(max_length=32, default='919382557693', blank=True)
    whatsapp_message_template = models.CharField(
        max_length=500,
        default='Hi Ankit Sir, I want to enroll in {class_name} ({course_name}) for ₹{price}',
        blank=True,
    )
    is_enabled = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Home Courses Settings'
        verbose_name_plural = 'Home Courses Settings'

    @classmethod
    def get_solo(cls):
        obj = cls.objects.order_by('created_at').first()
        if obj is None:
            obj = cls.objects.create()
        return obj

    def __str__(self):
        return f"HomeCoursesSettings(enabled={self.is_enabled})"


class HomeCourseClass(TimeStampedModel):
    """
    Ordered AcademicClass tab displayed on the home page (1..n).
    """
    academic_class = models.OneToOneField(
        AcademicClass,
        on_delete=models.CASCADE,
        related_name='home_course_class',
    )
    position = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ['position', 'id']
        verbose_name = 'Home Course Class'
        verbose_name_plural = 'Home Course Classes'

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self._state.adding and (self.position is None or self.position <= 0):
            with transaction.atomic():
                count = HomeCourseClass.objects.select_for_update().count()
                self.position = count + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"#{self.position}: {self.academic_class.name}"


class HomeCourse(TimeStampedModel):
    """
    Ordered Course entry inside a HomeCourseClass tab (1..n per class).
    A Course can appear in multiple classes, each with its own position.
    """
    home_class = models.ForeignKey(
        HomeCourseClass,
        on_delete=models.CASCADE,
        related_name='home_courses',
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='home_entries',
    )
    position = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ['position', 'id']
        constraints = [
            models.UniqueConstraint(fields=['home_class', 'course'], name='uniq_home_class_course'),
        ]

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self._state.adding and (self.position is None or self.position <= 0):
            with transaction.atomic():
                count = HomeCourse.objects.select_for_update().filter(home_class_id=self.home_class_id).count()
                self.position = count + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.home_class.academic_class.name} #{self.position}: {self.course.title}"

