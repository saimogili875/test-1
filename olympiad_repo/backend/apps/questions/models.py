from django.db import models
from apps.core.models import TimeStampedModel
from apps.academics.models import Topic, Subject, Exam, Chapter

class Question(TimeStampedModel):
    class Difficulty(models.TextChoices):
        EASY = 'EASY', 'Easy'
        MEDIUM = 'MEDIUM', 'Medium'
        HARD = 'HARD', 'Hard'

    class QuestionType(models.TextChoices):
        SINGLE_CHOICE = 'SINGLE', 'Single Choice MCQ'
        MULTIPLE_CHOICE = 'MULTIPLE', 'Multiple Choice MCQ'
        NUMERICAL = 'NUMERICAL', 'Numerical / Integer'
        MULTI_PART_NUMERICAL = 'multi_part_numerical', 'Multi-Part Numerical'
        SYMBOLIC_NUMERICAL = 'symbolic_numerical', 'Symbolic Numerical'

    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name='questions', null=True, blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='questions', null=True, blank=True)
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='questions', null=True, blank=True)
    question_text = models.TextField()
    question_image = models.ForeignKey(
        'coursecontent.Asset',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='question_image_questions'
    )
    question_image_url = models.CharField(max_length=1024, blank=True, default='')
    solution_text = models.TextField(blank=True)
    solution_image = models.ForeignKey(
        'coursecontent.Asset',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='solution_image_questions'
    )
    solution_image_url = models.CharField(max_length=1024, blank=True, default='')
    solution_video_url = models.URLField(blank=True, null=True)
    difficulty = models.CharField(max_length=20, choices=Difficulty.choices, default=Difficulty.MEDIUM)
    question_type = models.CharField(max_length=32, choices=QuestionType.choices, default=QuestionType.SINGLE_CHOICE)
    ideal_time_seconds = models.IntegerField(default=120, help_text="Ideal solve time in seconds")
    tags = models.CharField(max_length=255, blank=True, default='')
    numerical_lower_bound = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    numerical_upper_bound = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    multi_part_answers = models.JSONField(
        null=True,
        blank=True,
        help_text="Ordered dictionary or list of numerical part answers for multi_part_numerical questions"
    )
    symbolic_answer = models.TextField(
        blank=True,
        default='',
        help_text="Exact LaTeX/symbolic answer for symbolic_numerical questions"
    )

    @property
    def effective_question_image_url(self) -> str:
        if self.question_image_url:
            return self.question_image_url
        if self.question_image:
            from storage.service import storage_service
            return storage_service.get_public_url(self.question_image.r2_key)
        return ''

    @property
    def effective_solution_image_url(self) -> str:
        if self.solution_image_url:
            return self.solution_image_url
        if self.solution_image:
            from storage.service import storage_service
            return storage_service.get_public_url(self.solution_image.r2_key)
        return ''

    def clean(self):
        super().clean()
        if self.chapter and self.chapter.subject:
            if self.subject and self.subject_id != self.chapter.subject_id:
                from django.core.exceptions import ValidationError
                raise ValidationError({
                    'subject': f"Question subject ({self.subject}) must match chapter's subject ({self.chapter.subject})."
                })
            self.subject = self.chapter.subject

    def save(self, *args, **kwargs):
        if self.chapter and self.chapter.subject:
            self.subject = self.chapter.subject
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Question #{self.id} ({self.difficulty})"

class QuestionOption(TimeStampedModel):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='options')
    option_text = models.TextField()
    option_image = models.ForeignKey(
        'coursecontent.Asset',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='option_image_options'
    )
    image_url = models.CharField(max_length=1024, blank=True, default='')
    is_correct = models.BooleanField(default=False)

    @property
    def effective_image_url(self) -> str:
        if self.image_url:
            return self.image_url
        if self.option_image:
            from storage.service import storage_service
            return storage_service.get_public_url(self.option_image.r2_key)
        return ''

    def __str__(self):
        return f"Option for #{self.question_id}"

class PYQ(TimeStampedModel):
    """
    Previous Year Question metadata (e.g., JEE Main 2024 Shift 1, JEE Advanced 2023 Paper 1).
    """
    question = models.OneToOneField(Question, on_delete=models.CASCADE, related_name='pyq_meta')
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name='pyqs')
    year = models.IntegerField()
    shift_or_paper = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.exam.name} {self.year} {self.shift_or_paper}"

class DPP(TimeStampedModel):
    """
    Daily Practice Problem set attached to a (Course, Chapter).
    """
    course = models.ForeignKey(
        'academics.Course',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='dpps',
        help_text="Course this DPP belongs to"
    )
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='dpps')
    dpp_number = models.IntegerField(default=1)
    order = models.PositiveIntegerField(default=0, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    duration_minutes = models.IntegerField(default=20)
    is_published = models.BooleanField(default=True)
    source_dpp = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='shared_copies',
        help_text="Original DPP if linked or copied into another course"
    )
    share_mode = models.CharField(
        max_length=10,
        choices=[('LINK', 'Link'), ('COPY', 'Copy')],
        default='LINK',
        blank=True
    )

    class Meta:
        ordering = ['order', 'dpp_number', 'title']
        constraints = [
            models.UniqueConstraint(
                fields=['course', 'chapter', 'dpp_number'],
                condition=models.Q(course__isnull=False),
                name='unique_course_chapter_dpp_number',
            ),
            models.UniqueConstraint(
                fields=['chapter', 'dpp_number'],
                condition=models.Q(course__isnull=True),
                name='unique_unscoped_chapter_dpp_number',
            ),
        ]

    def save(self, *args, **kwargs):
        from django.db import transaction
        if self._state.adding and (self.order is None or self.order <= 0):
            with transaction.atomic():
                count = DPP.objects.select_for_update().filter(chapter_id=self.chapter_id).count()
                self.order = count + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"DPP {self.dpp_number}: {self.title} ({self.chapter.name})"

class DPPQuestion(TimeStampedModel):
    """
    Junction model mapping Questions to a DPP with order and scoring rules.
    """
    dpp = models.ForeignKey(DPP, on_delete=models.CASCADE, related_name='dpp_questions')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='dpp_entries')
    order = models.IntegerField(default=1)
    positive_marks = models.IntegerField(default=4)
    negative_marks = models.IntegerField(default=1)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"DPP #{self.dpp_id} - Q #{self.question_id}"
