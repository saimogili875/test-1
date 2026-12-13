import re
from datetime import timedelta
from django.conf import settings
from rest_framework import serializers
from django.db import transaction
from django.db.models import Q
from django.utils.text import slugify

from apps.academics.models import (
    Exam, AcademicClass, Subject, Category, Chapter, Topic, Lecture, Course, CourseChapter, Enrollment
)
from apps.content.models import (
    Video, HeroSlide, QuickAccessItem, Announcement, Doubt,
    ScheduleEvent, Notification,
    LandingBanner, LandingBannerSettings, StudentResult
)
from apps.questions.models import (
    Question, QuestionOption, PYQ, DPP, DPPQuestion
)
from apps.materials.models import StudyMaterial
from apps.tests.models import Test, TestQuestion, TestAttempt, TestSeries
from apps.coursecontent.models import Asset, ContentItem
from apps.accounts.models import User, StudentProfile
from apps.progress.models import DPPAttempt, VideoProgress
from apps.analytics.models import RankPredictor


def extract_youtube_id(value: str) -> str:
    """
    Extracts an 11-character YouTube video ID from YouTube URLs (up to 500 chars)
    or validates an existing 11-character ID.
    """
    if not value:
        return ""
    val = value.strip()[:500]
    if len(val) == 11 and re.match(r'^[a-zA-Z0-9_-]{11}$', val):
        return val

    pattern = r'(?:v=|\/youtu\.be\/|youtu\.be\/|\/embed\/|\/shorts\/|\/live\/|\/video\/|\/v\/|^)([a-zA-Z0-9_-]{11})(?:[&?\/]|$)'
    match = re.search(pattern, val)
    if match:
        return match.group(1)

    raise serializers.ValidationError(
        "Invalid YouTube video ID or URL. Please provide a valid YouTube URL (up to 500 chars)."
    )


class AdminQuestionOptionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(required=False)
    image_url = serializers.CharField(required=False, allow_blank=True, default='')
    option_image = serializers.PrimaryKeyRelatedField(
        queryset=Asset.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = QuestionOption
        fields = ['id', 'option_text', 'image_url', 'option_image', 'is_correct']
        extra_kwargs = {
            'option_text': {'required': False, 'allow_blank': True},
        }


class AdminPYQSerializer(serializers.ModelSerializer):
    exam_name = serializers.CharField(source='exam.name', read_only=True)

    class Meta:
        model = PYQ
        fields = ['id', 'exam', 'exam_name', 'year', 'shift_or_paper']


class AdminQuestionSerializer(serializers.ModelSerializer):
    options = AdminQuestionOptionSerializer(many=True, required=False)
    pyq_meta = AdminPYQSerializer(read_only=True)

    question_image = serializers.PrimaryKeyRelatedField(
        queryset=Asset.objects.all(), required=False, allow_null=True
    )
    question_image_url = serializers.CharField(required=False, allow_blank=True, default='')
    solution_image = serializers.PrimaryKeyRelatedField(
        queryset=Asset.objects.all(), required=False, allow_null=True
    )
    solution_image_url = serializers.CharField(required=False, allow_blank=True, default='')

    # Optional PYQ write fields
    pyq_exam = serializers.PrimaryKeyRelatedField(
        queryset=Exam.objects.all(), required=False, allow_null=True, write_only=True
    )
    pyq_year = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    pyq_shift_or_paper = serializers.CharField(
        required=False, allow_blank=True, default='', write_only=True
    )

    subject_id = serializers.IntegerField(source='subject.id', read_only=True, allow_null=True)
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    class_id = serializers.UUIDField(source='subject.academic_class.id', read_only=True, allow_null=True)
    class_name = serializers.CharField(source='subject.academic_class.name', read_only=True, default='')
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    topic_name = serializers.CharField(source='topic.name', read_only=True)

    class Meta:
        model = Question
        fields = [
            'id', 'topic', 'topic_name', 'subject', 'subject_id', 'subject_name', 'subject_label',
            'class_id', 'class_name',
            'chapter', 'chapter_name', 'question_text', 'question_image', 'question_image_url',
            'solution_text', 'solution_image', 'solution_image_url',
            'solution_video_url', 'difficulty', 'question_type',
            'numerical_lower_bound', 'numerical_upper_bound',
            'multi_part_answers', 'symbolic_answer',
            'options', 'pyq_meta', 'pyq_exam', 'pyq_year', 'pyq_shift_or_paper',
            'created_at', 'updated_at'
        ]

    def get_subject_label(self, obj):
        if obj.subject and obj.subject.academic_class:
            return f"{obj.subject.academic_class.name} · {obj.subject.name}"
        return obj.subject.name if obj.subject else ''

    def validate(self, data):
        question_text = data.get('question_text')
        if question_text is not None and not question_text.strip():
            raise serializers.ValidationError({"question_text": "Question text cannot be empty."})

        # Derive subject from chapter or topic if missing
        subject = data.get('subject') or getattr(self.instance, 'subject', None)
        chapter = data.get('chapter') or getattr(self.instance, 'chapter', None)
        topic = data.get('topic') or getattr(self.instance, 'topic', None)

        if not subject:
            if chapter and hasattr(chapter, 'subject') and chapter.subject:
                subject = chapter.subject
                data['subject'] = subject
            elif topic and topic.chapter and topic.chapter.subject:
                subject = topic.chapter.subject
                data['subject'] = subject

        if chapter and subject and chapter.subject_id != subject.id:
            raise serializers.ValidationError({
                "chapter": f"Chapter '{chapter.name}' belongs to subject '{chapter.subject.name}', not '{subject.name}'."
            })

        # Validate options if provided
        options_data = self.initial_data.get('options')
        if options_data is not None:
            if not isinstance(options_data, list):
                raise serializers.ValidationError({"options": "Options must be a list."})

            q_type = data.get('question_type', getattr(self.instance, 'question_type', Question.QuestionType.SINGLE_CHOICE))
            correct_count = sum(1 for opt in options_data if opt.get('is_correct') is True)

            for opt in options_data:
                has_text = bool(str(opt.get('option_text', '')).strip())
                has_img = bool(str(opt.get('image_url', '')).strip() or opt.get('option_image'))
                if not has_text and not has_img:
                    raise serializers.ValidationError({"options": "Each option must have text or an image."})

            if q_type == Question.QuestionType.SINGLE_CHOICE:
                if len(options_data) < 2:
                    raise serializers.ValidationError(
                        {"options": "Single choice questions require at least 2 options."}
                    )
                if correct_count != 1:
                    raise serializers.ValidationError(
                        {"options": "Single choice questions must have exactly 1 correct option."}
                    )
            elif q_type == Question.QuestionType.MULTIPLE_CHOICE:
                if len(options_data) < 2:
                    raise serializers.ValidationError(
                        {"options": "Multiple choice questions require at least 2 options."}
                    )
                if correct_count < 1:
                    raise serializers.ValidationError(
                        {"options": "Multiple choice questions must have at least 1 correct option."}
                    )
            elif q_type == Question.QuestionType.NUMERICAL:
                if len(options_data) > 1:
                    raise serializers.ValidationError(
                        {"options": "Numerical questions can have at most 1 option representing the answer."}
                    )
                if len(options_data) == 1 and not options_data[0].get('is_correct'):
                    raise serializers.ValidationError(
                        {"options": "The numerical answer option must be marked as correct."}
                    )

        q_type = data.get('question_type', getattr(self.instance, 'question_type', Question.QuestionType.SINGLE_CHOICE))
        if q_type == Question.QuestionType.NUMERICAL:
            num_lower = data.get('numerical_lower_bound', getattr(self.instance, 'numerical_lower_bound', None))
            num_upper = data.get('numerical_upper_bound', getattr(self.instance, 'numerical_upper_bound', None))
            if num_lower is not None and num_upper is not None and num_lower > num_upper:
                raise serializers.ValidationError({"numerical_upper_bound": "Upper bound must be greater than or equal to lower bound."})
        elif q_type == Question.QuestionType.MULTI_PART_NUMERICAL:
            mp_ans = data.get('multi_part_answers', getattr(self.instance, 'multi_part_answers', None))
            if not mp_ans or not isinstance(mp_ans, (dict, list)):
                raise serializers.ValidationError({"multi_part_answers": "Multi-part numerical questions require a non-empty dictionary or list of part answers."})
            values = mp_ans.values() if isinstance(mp_ans, dict) else mp_ans
            if len(list(values)) == 0:
                raise serializers.ValidationError({"multi_part_answers": "At least one part answer is required."})
            for val in values:
                try:
                    float(val)
                except (TypeError, ValueError):
                    raise serializers.ValidationError({"multi_part_answers": f"Invalid numeric value '{val}' in multi_part_answers."})
        elif q_type == Question.QuestionType.SYMBOLIC_NUMERICAL:
            sym_ans = data.get('symbolic_answer', getattr(self.instance, 'symbolic_answer', ''))
            if not str(sym_ans or '').strip():
                raise serializers.ValidationError({"symbolic_answer": "Symbolic numerical questions require a non-empty symbolic_answer."})

        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data

    @transaction.atomic
    def create(self, validated_data):
        options_data = self.initial_data.get('options', [])
        pyq_exam = validated_data.pop('pyq_exam', None)
        pyq_year = validated_data.pop('pyq_year', None)
        pyq_shift_or_paper = validated_data.pop('pyq_shift_or_paper', '')
        validated_data.pop('options', None)

        question = Question.objects.create(**validated_data)

        # Create nested options
        for opt in options_data:
            opt_image = opt.get('option_image')
            opt_image_obj = opt_image if isinstance(opt_image, Asset) else (Asset.objects.filter(id=opt_image).first() if opt_image else None)
            QuestionOption.objects.create(
                question=question,
                option_text=opt.get('option_text', '').strip(),
                image_url=opt.get('image_url', '').strip(),
                option_image=opt_image_obj,
                is_correct=bool(opt.get('is_correct', False))
            )

        # Create PYQ metadata if provided
        if pyq_exam and pyq_year:
            PYQ.objects.create(
                question=question,
                exam=pyq_exam,
                year=pyq_year,
                shift_or_paper=pyq_shift_or_paper or ''
            )

        return question

    @transaction.atomic
    def update(self, instance, validated_data):
        options_data = self.initial_data.get('options')
        has_pyq_exam = 'pyq_exam' in validated_data
        pyq_exam = validated_data.pop('pyq_exam', None)
        pyq_year = validated_data.pop('pyq_year', None)
        pyq_shift_or_paper = validated_data.pop('pyq_shift_or_paper', '')
        validated_data.pop('options', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # Update options if explicitly provided
        if options_data is not None:
            instance.options.all().delete()
            for opt in options_data:
                opt_image = opt.get('option_image')
                opt_image_obj = opt_image if isinstance(opt_image, Asset) else (Asset.objects.filter(id=opt_image).first() if opt_image else None)
                QuestionOption.objects.create(
                    question=instance,
                    option_text=opt.get('option_text', '').strip(),
                    image_url=opt.get('image_url', '').strip(),
                    option_image=opt_image_obj,
                    is_correct=bool(opt.get('is_correct', False))
                )

        # Update or delete PYQ
        if has_pyq_exam:
            if pyq_exam and pyq_year:
                PYQ.objects.update_or_create(
                    question=instance,
                    defaults={
                        'exam': pyq_exam,
                        'year': pyq_year,
                        'shift_or_paper': pyq_shift_or_paper or ''
                    }
                )
            else:
                PYQ.objects.filter(question=instance).delete()

        return instance


class AdminChapterSerializer(serializers.ModelSerializer):
    subject_id = serializers.IntegerField(source='subject.id', read_only=True)
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    academic_class_id = serializers.UUIDField(source='subject.academic_class.id', read_only=True)
    academic_class_name = serializers.CharField(source='subject.academic_class.name', read_only=True)
    class_id = serializers.UUIDField(source='subject.academic_class.id', read_only=True)
    class_name = serializers.CharField(source='subject.academic_class.name', read_only=True)
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    source_chapter_id = serializers.UUIDField(source='source_chapter.id', read_only=True, allow_null=True)

    lectures_count = serializers.SerializerMethodField()
    dpps_count = serializers.SerializerMethodField()
    questions_count = serializers.SerializerMethodField()

    class Meta:
        model = Chapter
        fields = [
            'id', 'subject', 'subject_id', 'subject_name', 'subject_label',
            'academic_class_id', 'academic_class_name', 'class_id', 'class_name',
            'category', 'category_name', 'name', 'slug', 'order',
            'description', 'source_chapter', 'source_chapter_id', 'share_mode',
            'lectures_count', 'dpps_count', 'questions_count',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['slug', 'created_at', 'updated_at']
        validators = []

    def get_subject_label(self, obj):
        if obj.subject and obj.subject.academic_class:
            return f"{obj.subject.academic_class.name} · {obj.subject.name}"
        return obj.subject.name if obj.subject else ''

    def get_lectures_count(self, obj):
        return obj.lectures.count()

    def get_dpps_count(self, obj):
        return obj.dpps.count()

    def get_questions_count(self, obj):
        return obj.questions.count()

    def validate(self, data):
        subject = data.get('subject') or getattr(self.instance, 'subject', None)
        category = data.get('category') or getattr(self.instance, 'category', None)

        if not subject and category and category.subject:
            subject = category.subject
            data['subject'] = subject

        if not subject:
            raise serializers.ValidationError({"subject": "Subject is required for a chapter."})

        if category and category.subject_id != subject.id:
            raise serializers.ValidationError({
                "category": f"Category '{category.name}' belongs to subject '{category.subject.name}', not '{subject.name}'."
            })

        name = data.get('name') or getattr(self.instance, 'name', '')
        name = name.strip()
        if not name:
            raise serializers.ValidationError({"name": "Chapter name is required."})

        # Name uniqueness per subject
        qs_name = Chapter.objects.filter(subject=subject, name__iexact=name)
        if self.instance:
            qs_name = qs_name.exclude(pk=self.instance.pk)
        if qs_name.exists():
            raise serializers.ValidationError({"name": f"Chapter '{name}' already exists in {subject.name}."})

        # Auto-generate slug scoped per subject on create only (rename keeps slug)
        if not self.instance:
            base_slug = slugify(name) or 'chapter'
            slug = base_slug
            counter = 1
            qs = Chapter.objects.filter(subject=subject, slug=slug)
            while qs.exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
                qs = Chapter.objects.filter(subject=subject, slug=slug)
            data['slug'] = slug
        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data


class AdminLectureSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source='course.title', read_only=True, default='')
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    subject_id = serializers.IntegerField(source='chapter.subject.id', read_only=True)
    subject_name = serializers.CharField(source='chapter.subject.name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    class_id = serializers.UUIDField(source='chapter.subject.academic_class.id', read_only=True, allow_null=True)
    class_name = serializers.CharField(source='chapter.subject.academic_class.name', read_only=True, default='')
    source_lecture_id = serializers.UUIDField(source='source_lecture.id', read_only=True, allow_null=True)
    video_id = serializers.PrimaryKeyRelatedField(
        source='video', queryset=Video.objects.all(), required=False, allow_null=True, write_only=True
    )
    video = serializers.SerializerMethodField()

    class Meta:
        model = Lecture
        fields = [
            'id', 'course', 'course_title', 'chapter', 'chapter_name', 'subject_id', 'subject_name',
            'subject_label', 'class_id', 'class_name', 'lecture_number',
            'title', 'slug', 'description', 'duration_seconds', 'is_published',
            'order', 'source_lecture', 'source_lecture_id', 'share_mode', 'video', 'video_id',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['slug', 'created_at', 'updated_at']
        validators = []

    def get_subject_label(self, obj):
        if obj.chapter and obj.chapter.subject and obj.chapter.subject.academic_class:
            return f"{obj.chapter.subject.academic_class.name} · {obj.chapter.subject.name}"
        return obj.chapter.subject.name if (obj.chapter and obj.chapter.subject) else ''

    def get_video(self, obj):
        v = obj.effective_video
        if not v:
            return None
        return {
            'id': v.id,
            'title': v.title,
            'video_source_type': v.video_source_type,
            'youtube_video_id': v.youtube_video_id,
            'r2_object_key': v.r2_object_key,
            'duration_seconds': v.duration_seconds,
            'status': v.status,
            'processing_progress': v.processing_progress,
            'error_message': v.error_message,
            'hls_ready': bool(v.hls_manifest_key),
        }

    def validate(self, data):
        title = data.get('title') or getattr(self.instance, 'title', '')
        if not title.strip():
            raise serializers.ValidationError({"title": "Lecture title is required."})

        base_slug = slugify(title)
        slug = base_slug
        counter = 1
        qs = Lecture.objects.filter(slug=slug)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        while qs.exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
            qs = Lecture.objects.filter(slug=slug)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
        data['slug'] = slug
        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data


def get_asset_used_in(obj):
    from apps.coursecontent.models import ContentItem
    from apps.materials.models import StudyMaterial
    from apps.academics.models import Course

    res = []
    seen = set()

    items = ContentItem.objects.filter(
        Q(pdf_asset=obj) | Q(solution_pdf_asset=obj) |
        Q(source_item__pdf_asset=obj) | Q(source_item__solution_pdf_asset=obj)
    ).select_related('course', 'section__course', 'section')
    for it in items:
        c = it.course or (it.section.course if it.section else None)
        course_id_str = str(c.id) if c else ''
        course_title = c.title if c else 'Unassigned Course'
        key = ('course_content', course_id_str, it.title)
        if key not in seen:
            seen.add(key)
            res.append({
                'type': 'course_content',
                'course_id': course_id_str,
                'course_title': course_title,
                'section_title': it.section.title if it.section else 'Course Content',
                'item_title': it.title,
            })

    mats = StudyMaterial.objects.filter(asset=obj).select_related('chapter__subject__academic_class', 'subject__academic_class')
    for m in mats:
        chap = m.chapter
        subject = m.subject or (chap.subject if chap else None)
        academic_class = subject.academic_class if subject else None
        class_name = academic_class.name if academic_class else ''
        subject_name = subject.name if subject else ''
        chapter_name = chap.name if chap else ''
        hierarchy = ' • '.join([p for p in [class_name, subject_name, chapter_name] if p])

        courses = Course.objects.filter(
            Q(classes=academic_class) | Q(subjects=subject)
        ).distinct() if (academic_class or subject) else []

        if courses:
            for c in courses:
                key = ('material', str(c.id), m.title)
                if key not in seen:
                    seen.add(key)
                    res.append({
                        'type': 'material',
                        'course_id': str(c.id),
                        'course_title': c.title,
                        'section_title': hierarchy or 'Study Materials',
                        'item_title': m.title,
                    })
        else:
            key = ('material', hierarchy, m.title)
            if key not in seen:
                seen.add(key)
                res.append({
                    'type': 'material',
                    'course_id': '',
                    'course_title': class_name or hierarchy or 'Study Materials',
                    'section_title': hierarchy or 'Study Materials',
                    'item_title': m.title,
                })
    return res


def get_video_used_in(obj):
    from apps.coursecontent.models import ContentItem
    from apps.academics.models import Lecture, Course

    res = []
    seen = set()

    # 1. CourseContent items (direct and linked)
    items = ContentItem.objects.filter(
        Q(video=obj) | Q(source_item__video=obj)
    ).select_related('course', 'section__course', 'section')
    for it in items:
        c = it.course or (it.section.course if it.section else None)
        course_id_str = str(c.id) if c else ''
        course_title = c.title if c else 'Unassigned Course'
        key = ('course_content', course_id_str, it.title)
        if key not in seen:
            seen.add(key)
            res.append({
                'type': 'course_content',
                'course_id': course_id_str,
                'course_title': course_title,
                'section_title': it.section.title if it.section else 'Course Content',
                'item_title': it.title,
            })

    # 2. Lectures (direct or linked)
    direct_lecs = Lecture.objects.filter(
        Q(video=obj)
    ).select_related('course', 'chapter__subject__academic_class')

    linked_lecs = Lecture.objects.filter(
        share_mode='LINK',
        source_lecture__in=direct_lecs
    ).select_related('course', 'chapter__subject__academic_class')

    all_lecs = list(direct_lecs) + list(linked_lecs)
    for lec in all_lecs:
        chap = lec.chapter
        subject = chap.subject if chap else None
        academic_class = subject.academic_class if subject else None
        class_name = academic_class.name if academic_class else ''
        subject_name = subject.name if subject else ''
        chapter_name = chap.name if chap else ''
        hierarchy = ' • '.join([p for p in [class_name, subject_name, chapter_name] if p])

        if lec.course:
            courses = [lec.course]
        elif academic_class or subject:
            courses = Course.objects.filter(
                Q(classes=academic_class) | Q(subjects=subject)
            ).distinct()
        else:
            courses = []

        if courses:
            for c in courses:
                key = ('lecture', str(c.id), lec.title)
                if key not in seen:
                    seen.add(key)
                    res.append({
                        'type': 'lecture',
                        'course_id': str(c.id),
                        'course_title': c.title,
                        'section_title': hierarchy,
                        'item_title': lec.title,
                    })
        else:
            key = ('lecture', hierarchy, lec.title)
            if key not in seen:
                seen.add(key)
                res.append({
                    'type': 'lecture',
                    'course_id': '',
                    'course_title': class_name or hierarchy or 'Academic Hierarchy',
                    'section_title': hierarchy,
                    'item_title': lec.title,
                })
    return res


class AdminAssetSerializer(serializers.ModelSerializer):
    uploaded_by_email = serializers.CharField(source='uploaded_by.email', read_only=True, default='')
    used_in = serializers.SerializerMethodField()
    used_in_courses_count = serializers.SerializerMethodField()
    used_in_courses_label = serializers.SerializerMethodField()
    public_url = serializers.SerializerMethodField()

    class Meta:
        model = Asset
        fields = [
            'id', 'kind', 'r2_key', 'original_filename', 'size_bytes',
            'content_type', 'sha256', 'uploaded_by', 'uploaded_by_email',
            'used_in', 'used_in_courses_count', 'used_in_courses_label',
            'public_url', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_public_url(self, obj):
        if obj.kind == Asset.Kind.PDF:
            return None
        from storage.service import storage_service
        return storage_service.get_public_url(obj.r2_key)

    def get_used_in(self, obj):
        return get_asset_used_in(obj)

    def get_used_in_courses_count(self, obj):
        used = self.get_used_in(obj)
        courses = {u['course_title'] for u in used if u.get('course_title')}
        return len(courses)

    def get_used_in_courses_label(self, obj):
        count = self.get_used_in_courses_count(obj)
        if count == 0:
            return "Not in use"
        return f"Used in {count} course{'s' if count != 1 else ''}"


class AdminVideoSerializer(serializers.ModelSerializer):
    lecture = serializers.PrimaryKeyRelatedField(
        queryset=Lecture.objects.all(), required=False, allow_null=True, write_only=True
    )
    lecture_title = serializers.SerializerMethodField()
    chapter_name = serializers.SerializerMethodField()
    topic_name = serializers.CharField(source='topic.name', read_only=True)
    used_in = serializers.SerializerMethodField()
    used_in_courses_count = serializers.SerializerMethodField()
    used_in_courses_label = serializers.SerializerMethodField()

    class Meta:
        model = Video
        fields = [
            'id', 'lecture', 'lecture_title', 'chapter_name', 'topic', 'topic_name',
            'title', 'description', 'duration_seconds', 'video_source_type',
            'status', 'processing_progress', 'error_message',
            'original_key', 'hls_manifest_key', 'poster_key', 'sprite_key', 'vtt_key',
            'source_width', 'source_height', 'source_fps', 'file_size', 'renditions',
            'youtube_video_id', 'r2_object_key', 'thumbnail_key',
            'is_free_preview', 'is_published', 'processed_at',
            'used_in', 'used_in_courses_count', 'used_in_courses_label',
            'created_at', 'updated_at'
        ]

    def get_lecture_title(self, obj):
        lec = obj.assigned_lectures.first()
        return lec.title if lec else None

    def get_chapter_name(self, obj):
        lec = obj.assigned_lectures.select_related('chapter').first()
        return lec.chapter.name if (lec and lec.chapter) else None

    def get_used_in(self, obj):
        return get_video_used_in(obj)

    def get_used_in_courses_count(self, obj):
        used = self.get_used_in(obj)
        courses = {u['course_title'] for u in used if u.get('course_title')}
        return len(courses)

    def get_used_in_courses_label(self, obj):
        count = self.get_used_in_courses_count(obj)
        if count == 0:
            return "Not in use"
        return f"Used in {count} course{'s' if count != 1 else ''}"

    def validate(self, data):
        duration = data.get('duration_seconds', getattr(self.instance, 'duration_seconds', 0))
        if duration is not None and duration < 0:
            raise serializers.ValidationError({"duration_seconds": "Duration must be greater than or equal to 0."})

        v_type = data.get('video_source_type', getattr(self.instance, 'video_source_type', Video.VideoSourceType.YOUTUBE))
        if v_type == Video.VideoSourceType.YOUTUBE:
            raw_youtube = data.get('youtube_video_id', getattr(self.instance, 'youtube_video_id', None))
            if not raw_youtube:
                raise serializers.ValidationError({"youtube_video_id": "YouTube video ID or URL is required for YouTube videos."})
            data['youtube_video_id'] = extract_youtube_id(raw_youtube)
        elif v_type == Video.VideoSourceType.CLOUD:
            r2_key = data.get('r2_object_key', getattr(self.instance, 'r2_object_key', None))
            orig_key = data.get('original_key', getattr(self.instance, 'original_key', None))
            hls_key = data.get('hls_manifest_key', getattr(self.instance, 'hls_manifest_key', None))
            if not (r2_key or orig_key or hls_key):
                raise serializers.ValidationError({"r2_object_key": "Cloudflare R2 object key or video file is required for Cloud hosted videos."})

        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data

    def create(self, validated_data):
        lecture = validated_data.pop('lecture', None)
        video = super().create(validated_data)
        if lecture:
            lecture.video = video
            lecture.save(update_fields=['video'])
        return video

    def update(self, instance, validated_data):
        lecture = validated_data.pop('lecture', None)
        video = super().update(instance, validated_data)
        if lecture:
            lecture.video = video
            lecture.save(update_fields=['video'])
        return video


class AdminDPPQuestionSerializer(serializers.ModelSerializer):
    question_text = serializers.CharField(source='question.question_text', read_only=True)
    difficulty = serializers.CharField(source='question.difficulty', read_only=True)
    question_type = serializers.CharField(source='question.question_type', read_only=True)

    class Meta:
        model = DPPQuestion
        fields = [
            'id', 'question', 'question_text', 'difficulty', 'question_type',
            'order', 'positive_marks', 'negative_marks'
        ]


class AdminDPPSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source='course.title', read_only=True, default='')
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    subject_id = serializers.IntegerField(source='chapter.subject.id', read_only=True)
    subject_name = serializers.CharField(source='chapter.subject.name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    class_id = serializers.UUIDField(source='chapter.subject.academic_class.id', read_only=True, allow_null=True)
    class_name = serializers.CharField(source='chapter.subject.academic_class.name', read_only=True, default='')
    dpp_questions = AdminDPPQuestionSerializer(many=True, read_only=True)
    questions_count = serializers.SerializerMethodField()

    question_ids = serializers.ListField(
        child=serializers.CharField(), required=False, write_only=True
    )
    positive_marks = serializers.IntegerField(default=4, required=False, write_only=True)
    negative_marks = serializers.IntegerField(default=1, required=False, write_only=True)

    class Meta:
        model = DPP
        fields = [
            'id', 'course', 'course_title', 'chapter', 'chapter_name', 'subject_id', 'subject_name',
            'subject_label', 'class_id', 'class_name', 'dpp_number',
            'title', 'description', 'duration_minutes', 'is_published',
            'source_dpp', 'share_mode',
            'questions_count', 'dpp_questions', 'question_ids',
            'positive_marks', 'negative_marks', 'created_at', 'updated_at'
        ]
        validators = []

    def get_subject_label(self, obj):
        if obj.chapter and obj.chapter.subject and obj.chapter.subject.academic_class:
            return f"{obj.chapter.subject.academic_class.name} · {obj.chapter.subject.name}"
        return obj.chapter.subject.name if (obj.chapter and obj.chapter.subject) else ''

    def get_questions_count(self, obj):
        return obj.dpp_questions.count()

    def validate(self, data):
        q_ids = self.initial_data.get('question_ids')
        if q_ids is not None:
            if not isinstance(q_ids, list):
                raise serializers.ValidationError({"question_ids": "question_ids must be a list of question IDs."})
            if q_ids:
                str_ids = [str(x) for x in q_ids]
                existing_ids = set(str(qid) for qid in Question.objects.filter(id__in=str_ids).values_list('id', flat=True))
                missing = [qid for qid in str_ids if qid not in existing_ids]
                if missing:
                    raise serializers.ValidationError(
                        {"question_ids": f"Questions with IDs {missing} do not exist."}
                    )
        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data

    @transaction.atomic
    def create(self, validated_data):
        q_ids = validated_data.pop('question_ids', None)
        pos_marks = validated_data.pop('positive_marks', 4)
        neg_marks = validated_data.pop('negative_marks', 1)

        dpp = DPP.objects.create(**validated_data)

        if q_ids:
            for idx, qid in enumerate(q_ids):
                DPPQuestion.objects.create(
                    dpp=dpp,
                    question_id=qid,
                    order=idx + 1,
                    positive_marks=pos_marks,
                    negative_marks=neg_marks
                )
        return dpp

    @transaction.atomic
    def update(self, instance, validated_data):
        has_q_ids = 'question_ids' in self.initial_data
        q_ids = validated_data.pop('question_ids', None)
        pos_marks = validated_data.pop('positive_marks', 4)
        neg_marks = validated_data.pop('negative_marks', 1)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if has_q_ids:
            instance.dpp_questions.all().delete()
            if q_ids:
                for idx, qid in enumerate(q_ids):
                    DPPQuestion.objects.create(
                        dpp=instance,
                        question_id=qid,
                        order=idx + 1,
                        positive_marks=pos_marks,
                        negative_marks=neg_marks
                    )

        return instance


class AdminHeroSlideSerializer(serializers.ModelSerializer):
    class Meta:
        model = HeroSlide
        fields = '__all__'


class AdminQuickAccessSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuickAccessItem
        fields = '__all__'


class AdminStudentResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentResult
        fields = '__all__'


class AdminExamSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(required=False, allow_blank=True)
    courses_count = serializers.SerializerMethodField()

    class Meta:
        model = Exam
        fields = [
            'id', 'name', 'slug', 'description', 'order', 'is_active',
            'courses_count', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_courses_count(self, obj):
        return obj.courses.count()

    def validate_name(self, value):
        trimmed = value.strip() if value else ''
        if not trimmed:
            raise serializers.ValidationError("Exam name cannot be empty.")
        qs = Exam.objects.filter(name__iexact=trimmed)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("An exam with this name already exists.")
        return trimmed

    def create(self, validated_data):
        if not validated_data.get('slug'):
            base_slug = slugify(validated_data['name']) or 'exam'
            slug = base_slug
            counter = 1
            while Exam.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            validated_data['slug'] = slug
        return super().create(validated_data)


class AdminAcademicClassSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=50)
    slug = serializers.SlugField(required=False, allow_blank=True)
    code = serializers.CharField(required=False, allow_blank=True)
    subjects_count = serializers.SerializerMethodField()
    chapters_count = serializers.SerializerMethodField()

    class Meta:
        model = AcademicClass
        fields = [
            'id', 'name', 'slug', 'code',
            'order', 'subjects_count', 'chapters_count', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']
        validators = []

    def get_subjects_count(self, obj):
        return obj.subjects.count()

    def get_chapters_count(self, obj):
        return Chapter.objects.filter(subject__academic_class=obj).count()

    def validate(self, data):
        import re
        raw_name = data.get('name') if 'name' in data else getattr(self.instance, 'name', '')
        name = " ".join((raw_name or '').split()).strip()
        if not name:
            raise serializers.ValidationError({"name": "Class name cannot be empty."})
        if len(name) > 50:
            raise serializers.ValidationError({"name": "Class name must be 50 characters or fewer."})
        match = re.match(r'^class\s+(\d+)$', name, flags=re.IGNORECASE)
        if match:
            name = f"Class {match.group(1)}"
        data['name'] = name

        qs_name = AcademicClass.objects.filter(name__iexact=name)
        if self.instance:
            qs_name = qs_name.exclude(pk=self.instance.pk)
        if qs_name.exists():
            raise serializers.ValidationError({"name": f"Class '{name}' already exists."})

        if not self.instance:
            code = (data.get('code') or '').strip()
            if code:
                if AcademicClass.objects.filter(code=code).exists():
                    raise serializers.ValidationError({"code": f"Class code '{code}' already exists."})
            else:
                clean_code = slugify(name).replace('-', '') or 'class'
                candidate_code = clean_code[:20]
                counter = 2
                while AcademicClass.objects.filter(code=candidate_code).exists():
                    suffix = f"-{counter}"
                    candidate_code = f"{clean_code[:20 - len(suffix)]}{suffix}"
                    counter += 1
                data['code'] = candidate_code

            if not data.get('slug'):
                base_slug = slugify(name) or 'class'
                slug = base_slug
                counter = 1
                while AcademicClass.objects.filter(slug=slug).exists():
                    slug = f"{base_slug}-{counter}"
                    counter += 1
                data['slug'] = slug
        else:
            # Rename / partial PATCH must not overwrite existing slug/code unless explicitly sent
            data.pop('slug', None) if not data.get('slug') else None
            data.pop('code', None) if not data.get('code') else None

        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data


class AdminSubjectSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(required=False, allow_blank=True)
    academic_class_id = serializers.UUIDField(source='academic_class.id', read_only=True)
    class_id = serializers.UUIDField(source='academic_class.id', read_only=True)
    class_name = serializers.CharField(source='academic_class.name', read_only=True)
    subject_id = serializers.IntegerField(source='id', read_only=True)
    subject_name = serializers.CharField(source='name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    categories_count = serializers.SerializerMethodField()
    chapters_count = serializers.SerializerMethodField()

    class Meta:
        model = Subject
        fields = [
            'id', 'academic_class', 'academic_class_id', 'class_id', 'class_name',
            'subject_id', 'subject_name', 'name', 'slug', 'subject_label',
            'description', 'icon', 'color_hex', 'topics', 'order',
            'is_visible', 'categories_count', 'chapters_count', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']
        validators = []

    def get_subject_label(self, obj):
        if obj.academic_class:
            return f"{obj.academic_class.name} · {obj.name}"
        return obj.name

    def get_categories_count(self, obj):
        return obj.categories.count()

    def get_chapters_count(self, obj):
        return obj.chapters.count()

    def validate(self, data):
        academic_class = data.get('academic_class') or getattr(self.instance, 'academic_class', None)
        if not academic_class:
            raise serializers.ValidationError({"academic_class": "Academic class is required for a subject."})

        name = data.get('name') or getattr(self.instance, 'name', '')
        name = name.strip()
        if not name:
            raise serializers.ValidationError({"name": "Subject name cannot be empty."})

        qs_name = Subject.objects.filter(academic_class=academic_class, name__iexact=name)
        if self.instance:
            qs_name = qs_name.exclude(pk=self.instance.pk)
        if qs_name.exists():
            raise serializers.ValidationError({"name": f"Subject '{name}' already exists in {academic_class.name}."})

        if not self.instance and not data.get('slug'):
            base_slug = slugify(name) or 'subject'
            slug = base_slug
            counter = 1
            qs_slug = Subject.objects.filter(academic_class=academic_class, slug=slug)
            while qs_slug.exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
                qs_slug = Subject.objects.filter(academic_class=academic_class, slug=slug)
            data['slug'] = slug

        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data


class AdminCategorySerializer(serializers.ModelSerializer):
    subject_id = serializers.IntegerField(source='subject.id', read_only=True)
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    chapters_count = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            'id', 'subject', 'subject_id', 'subject_name', 'subject_label',
            'name', 'slug', 'chapters_count', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']
        validators = []
        extra_kwargs = {
            'slug': {'required': False, 'allow_blank': True},
        }

    def get_subject_label(self, obj):
        if obj.subject and obj.subject.academic_class:
            return f"{obj.subject.academic_class.name} · {obj.subject.name}"
        return obj.subject.name if obj.subject else ''

    def get_chapters_count(self, obj):
        return obj.chapters.count()

    def validate(self, data):
        subject = data.get('subject') or getattr(self.instance, 'subject', None)
        if not subject:
            raise serializers.ValidationError({"subject": "Subject is required for a category."})

        name = data.get('name') or getattr(self.instance, 'name', '')
        name = name.strip()
        if not name:
            raise serializers.ValidationError({"name": "Category name cannot be empty."})

        if not data.get('slug'):
            base_slug = slugify(name) or 'category'
            slug = base_slug
            counter = 1
            qs_slug = Category.objects.filter(subject=subject, slug=slug)
            if self.instance:
                qs_slug = qs_slug.exclude(pk=self.instance.pk)
            while qs_slug.exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
                qs_slug = Category.objects.filter(subject=subject, slug=slug)
                if self.instance:
                    qs_slug = qs_slug.exclude(pk=self.instance.pk)
            data['slug'] = slug

        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data


class AdminTopicSerializer(serializers.ModelSerializer):
    chapter_id = serializers.UUIDField(source='chapter.id', read_only=True)
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    subject_id = serializers.IntegerField(source='chapter.subject.id', read_only=True)
    subject_name = serializers.CharField(source='chapter.subject.name', read_only=True)

    class Meta:
        model = Topic
        fields = [
            'id', 'chapter', 'chapter_id', 'chapter_name',
            'subject_id', 'subject_name', 'name', 'slug', 'order',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']
        extra_kwargs = {
            'slug': {'required': False, 'allow_blank': True},
        }

    def validate(self, data):
        chapter = data.get('chapter') or getattr(self.instance, 'chapter', None)
        if not chapter:
            raise serializers.ValidationError({"chapter": "Chapter is required for a topic."})

        name = data.get('name') or getattr(self.instance, 'name', '')
        name = name.strip()
        if not name:
            raise serializers.ValidationError({"name": "Topic name cannot be empty."})

        if not data.get('slug'):
            base_slug = slugify(name) or 'topic'
            slug = base_slug
            counter = 1
            qs_slug = Topic.objects.filter(chapter=chapter, slug=slug)
            if self.instance:
                qs_slug = qs_slug.exclude(pk=self.instance.pk)
            while qs_slug.exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
                qs_slug = Topic.objects.filter(chapter=chapter, slug=slug)
                if self.instance:
                    qs_slug = qs_slug.exclude(pk=self.instance.pk)
            data['slug'] = slug

        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data


class AdminCourseSerializer(serializers.ModelSerializer):
    enrolled_count = serializers.SerializerMethodField()
    classes_names = serializers.SerializerMethodField()
    subjects_names = serializers.SerializerMethodField()
    exam_name = serializers.CharField(source='exam.name', read_only=True, default='')
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    category_slug = serializers.CharField(source='category.slug', read_only=True, default='')

    classes = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=AcademicClass.objects.all(),
        required=False,
        error_messages={
            'does_not_exist': 'Invalid selection. Classes: please select valid classes.',
            'incorrect_type': 'Invalid selection. Classes: please select valid classes.',
        }
    )
    subjects = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Subject.objects.all(),
        required=False,
        error_messages={
            'does_not_exist': 'Invalid selection. Subjects: please select valid subjects.',
            'incorrect_type': 'Invalid selection. Subjects: please select valid subjects.',
        }
    )

    class Meta:
        model = Course
        fields = [
            'id', 'title', 'slug', 'subtitle', 'tagline', 'description',
            'image', 'thumbnail_url', 'exam', 'exam_name', 'exam_type', 'price', 'original_price',
            'discount_badge', 'is_free', 'features', 'has_live_classes', 'display_order',
            'category', 'category_name', 'category_slug',
            'start_date', 'end_date',
            'is_published', 'allow_self_enrollment',
            'classes', 'subjects', 'classes_names', 'subjects_names',
            'enrolled_count', 'created_at', 'updated_at'
        ]
        extra_kwargs = {
            'slug': {'required': False, 'allow_blank': True},
        }

    def validate_title(self, value):
        trimmed = value.strip() if value else ''
        if not trimmed:
            raise serializers.ValidationError("Course title cannot be empty.")
        qs = Course.objects.filter(title__iexact=trimmed)
        if self.instance:
            qs = qs.exclude(id=self.instance.id)
        if qs.exists():
            raise serializers.ValidationError("A course with this title already exists.")
        return trimmed

    def validate_thumbnail_url(self, value):
        if not value:
            return value
        trimmed = value.strip()
        if len(trimmed) > 500:
            raise serializers.ValidationError("Thumbnail URL cannot exceed 500 characters.")
        lower = trimmed.lower()
        if lower.startswith(('javascript:', 'data:', 'http://')):
            raise serializers.ValidationError("Insecure or invalid URL format. Please provide an HTTPS URL or local image path.")

        r2_url = getattr(settings, 'R2_PUBLIC_URL', '').rstrip('/')
        is_allowed = (
            trimmed.startswith('/images/') or
            trimmed.startswith('https://') or
            (r2_url and trimmed.startswith(r2_url))
        )
        if not is_allowed:
            raise serializers.ValidationError(
                "Thumbnail URL must be a path starting with '/images/', an 'https://' URL, or a Cloudflare R2 public URL."
            )
        return trimmed

    def validate(self, data):
        classes = data.get('classes')
        if (self.instance is None and not classes) or (classes is not None and len(classes) == 0):
            raise serializers.ValidationError({
                "classes": "A course must have at least 1 eligible class."
            })
        subjects = data.get('subjects')
        if subjects is not None:
            allowed_classes = set(classes) if classes is not None else (set(self.instance.classes.all()) if self.instance else set())
            if allowed_classes:
                for subj in subjects:
                    if subj.academic_class not in allowed_classes:
                        raise serializers.ValidationError({
                            "subjects": f"Subject '{subj.name}' ({subj.academic_class.name}) does not belong to any selected class for this course."
                        })
        price = data.get('price', self.instance.price if self.instance else 0)
        original_price = data.get('original_price', self.instance.original_price if self.instance else None)
        if price is not None and price < 0:
            raise serializers.ValidationError({"price": "Course price cannot be negative."})
        if original_price is not None and price is not None and original_price < price:
            raise serializers.ValidationError({"original_price": "Original price cannot be less than the selling price."})

        start_date = data.get('start_date', self.instance.start_date if self.instance else None)
        end_date = data.get('end_date', self.instance.end_date if self.instance else None)
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError({"end_date": "Course end date cannot be earlier than start date."})

        pyq_exam = data.get('pyq_exam')
        pyq_year = data.get('pyq_year')
        if pyq_exam and not pyq_year:
            raise serializers.ValidationError({"pyq_year": "PYQ year is required when an exam is selected."})
        if pyq_year and not pyq_exam and 'pyq_exam' in data:
            raise serializers.ValidationError({"pyq_exam": "PYQ exam is required when a year is provided."})

        return data

    def get_enrolled_count(self, obj):
        if hasattr(obj, 'active_enrolled_count'):
            return obj.active_enrolled_count
        return obj.enrollments.filter(status='ACTIVE').count()

    def get_classes_names(self, obj):
        return [c.name for c in obj.classes.all()]

    def get_subjects_names(self, obj):
        return [f"{s.academic_class.name} · {s.name}" if s.academic_class else s.name for s in obj.subjects.all()]

    def create(self, validated_data):
        if not validated_data.get('slug'):
            base_slug = slugify(validated_data.get('title', 'course')) or 'course'
            slug = base_slug
            counter = 2
            while Course.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            validated_data['slug'] = slug

        thumbnail_url = validated_data.get('thumbnail_url', '')
        image = validated_data.get('image', '')
        r2_url = getattr(settings, 'R2_PUBLIC_URL', '').rstrip('/')
        if thumbnail_url and (not image or (r2_url and thumbnail_url.startswith(r2_url))):
            validated_data['image'] = thumbnail_url

        return super().create(validated_data)

    def update(self, instance, validated_data):
        thumbnail_url = validated_data.get('thumbnail_url')
        if thumbnail_url:
            current_image = validated_data.get('image', instance.image)
            r2_url = getattr(settings, 'R2_PUBLIC_URL', '').rstrip('/')
            if not current_image or (r2_url and thumbnail_url.startswith(r2_url)):
                validated_data['image'] = thumbnail_url

        return super().update(instance, validated_data)


class AdminTestSeriesSerializer(serializers.ModelSerializer):
    tests_count = serializers.SerializerMethodField()
    course_title = serializers.CharField(source='course.title', read_only=True)
    addon_title = serializers.CharField(source='course_addon.title', read_only=True, default='')

    class Meta:
        model = TestSeries
        fields = [
            'id', 'title', 'description', 'course', 'course_title',
            'order', 'is_published', 'price', 'course_addon', 'addon_title',
            'tests_count', 'created_at', 'updated_at'
        ]

    def get_tests_count(self, obj):
        return obj.tests.count()


class AdminTestQuestionSerializer(serializers.ModelSerializer):
    question_text = serializers.CharField(source='question.question_text', read_only=True)
    question_type = serializers.CharField(source='question.question_type', read_only=True)
    difficulty = serializers.CharField(source='question.difficulty', read_only=True)

    class Meta:
        model = TestQuestion
        fields = [
            'id', 'question', 'question_text', 'question_type',
            'difficulty', 'positive_marks', 'negative_marks', 'order'
        ]


class AdminTestSerializer(serializers.ModelSerializer):
    exam_name = serializers.CharField(source='exam.name', read_only=True)
    test_questions = AdminTestQuestionSerializer(many=True, read_only=True)
    questions_count = serializers.SerializerMethodField()
    attempts_count = serializers.SerializerMethodField()

    question_ids = serializers.ListField(
        child=serializers.CharField(), required=False, write_only=True
    )
    positive_marks = serializers.DecimalField(max_digits=4, decimal_places=1, default=4.0, required=False, write_only=True)
    negative_marks = serializers.DecimalField(max_digits=4, decimal_places=1, default=1.0, required=False, write_only=True)

    course_title = serializers.CharField(source='course.title', read_only=True)
    test_series_title = serializers.CharField(source='test_series.title', read_only=True, default='')
    used_in = serializers.SerializerMethodField()

    def to_internal_value(self, data):
        if isinstance(data, dict) and 'test_type' in data:
            val = str(data.get('test_type') or '').strip().upper()
            mapping = {
                'FULL': Test.TestType.MOCK,
                'SUBJECT': Test.TestType.SECTIONAL,
            }
            mapped_val = mapping.get(val, val)
            data = data.copy()
            data['test_type'] = mapped_val
        return super().to_internal_value(data)

    def validate_test_type(self, value):
        if not value:
            return value
        val_upper = str(value).strip().upper()
        mapping = {
            'FULL': Test.TestType.MOCK,
            'SUBJECT': Test.TestType.SECTIONAL,
        }
        val_mapped = mapping.get(val_upper, val_upper)
        valid_choices = [c[0] for c in Test.TestType.choices]
        if val_mapped not in valid_choices:
            raise serializers.ValidationError(
                f"'{value}' is not a valid choice. Valid choices are: {', '.join(valid_choices)}."
            )
        return val_mapped

    audience_courses = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Course.objects.all(), required=False
    )
    audience_students = serializers.PrimaryKeyRelatedField(
        many=True, queryset=User.objects.all(), required=False
    )

    class Meta:
        model = Test
        fields = [
            'id', 'title', 'description', 'exam', 'exam_name',
            'course', 'course_title',
            'test_series', 'test_series_title',
            'audience', 'audience_courses', 'audience_students',
            'test_type', 'duration_minutes', 'total_marks', 'cutoff_score',
            'start_time', 'end_time', 'publish_results_immediately',
            'instructions', 'is_published', 'priority', 'rank_board_enabled', 'rank_publish_time',
            'questions_count', 'attempts_count', 'test_questions',
            'question_ids', 'positive_marks', 'negative_marks', 'used_in', 'created_at', 'updated_at'
        ]

    def get_used_in(self, obj):
        res = []
        items = ContentItem.objects.filter(exam=obj).select_related('section__course')
        for it in items:
            if it.section and it.section.course:
                res.append({
                    'course_id': str(it.section.course.id),
                    'course_title': it.section.course.title,
                    'section_title': it.section.title,
                    'item_title': it.title,
                })
        if obj.test_series and obj.test_series.course:
            res.append({
                'course_id': str(obj.test_series.course.id),
                'course_title': obj.test_series.course.title,
                'section_title': obj.test_series.title,
                'item_title': obj.title,
            })
        return res

    def get_questions_count(self, obj):
        return obj.test_questions.count()

    def get_attempts_count(self, obj):
        return obj.attempts.count()

    def validate(self, data):
        duration = data.get('duration_minutes', getattr(self.instance, 'duration_minutes', None))
        if duration is not None and duration <= 0:
            raise serializers.ValidationError({"duration_minutes": "Duration must be greater than 0 minutes."})

        total_marks = data.get('total_marks', getattr(self.instance, 'total_marks', None))
        if total_marks is not None and total_marks < 0:
            raise serializers.ValidationError({"total_marks": "Total marks cannot be negative."})

        start_time = data.get('start_time', getattr(self.instance, 'start_time', None))
        end_time = data.get('end_time', getattr(self.instance, 'end_time', None))
        if start_time and end_time and end_time <= start_time:
            raise serializers.ValidationError({"end_time": "Expiry / end time must be after start time."})

        audience = data.get('audience', getattr(self.instance, 'audience', Test.Audience.ALL_LOGGED_IN))
        if audience == Test.Audience.SELECTED_COURSES:
            courses = data.get('audience_courses')
            if courses is None and self.instance is not None:
                courses = list(self.instance.audience_courses.all())
            if not courses:
                raise serializers.ValidationError({"audience_courses": "Select at least one course for Selected Courses audience."})
        elif audience == Test.Audience.SELECTED_STUDENTS:
            students = data.get('audience_students')
            if students is None and self.instance is not None:
                students = list(self.instance.audience_students.all())
            if not students:
                raise serializers.ValidationError({"audience_students": "Select at least one student for Selected Students audience."})

        return data

    @transaction.atomic
    def create(self, validated_data):
        q_ids = validated_data.pop('question_ids', None)
        pos = validated_data.pop('positive_marks', 4.0)
        neg = validated_data.pop('negative_marks', 1.0)
        audience_courses = validated_data.pop('audience_courses', None)
        audience_students = validated_data.pop('audience_students', None)
        test = Test.objects.create(**validated_data)
        if audience_courses is not None:
            test.audience_courses.set(audience_courses)
        if audience_students is not None:
            test.audience_students.set(audience_students)
        if q_ids:
            seen_q = set()
            ordered_q_ids = []
            for qid in q_ids:
                sq = str(qid).strip()
                if sq and sq not in seen_q:
                    seen_q.add(sq)
                    ordered_q_ids.append(sq)
            existing_ids = set(str(x) for x in Question.objects.filter(id__in=ordered_q_ids).values_list('id', flat=True))
            missing = [qid for qid in ordered_q_ids if qid not in existing_ids]
            if missing:
                raise serializers.ValidationError({'question_ids': f'Invalid question id(s): {", ".join(missing)}'})
            for idx, qid in enumerate(ordered_q_ids):
                TestQuestion.objects.create(
                    test=test, question_id=qid, order=idx + 1,
                    positive_marks=pos, negative_marks=neg
                )
        return test

    @transaction.atomic
    def update(self, instance, validated_data):
        has_q_ids = 'question_ids' in self.initial_data
        q_ids = validated_data.pop('question_ids', None)
        pos = validated_data.pop('positive_marks', 4.0)
        neg = validated_data.pop('negative_marks', 1.0)
        audience_courses = validated_data.pop('audience_courses', None)
        audience_students = validated_data.pop('audience_students', None)

        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        instance.save()
        if audience_courses is not None:
            instance.audience_courses.set(audience_courses)
        if audience_students is not None:
            instance.audience_students.set(audience_students)

        if has_q_ids:
            seen_q = set()
            ordered_q_ids = []
            for qid in (q_ids or []):
                sq = str(qid).strip()
                if sq and sq not in seen_q:
                    seen_q.add(sq)
                    ordered_q_ids.append(sq)
            if ordered_q_ids:
                existing_ids = set(str(x) for x in Question.objects.filter(id__in=ordered_q_ids).values_list('id', flat=True))
                missing = [qid for qid in ordered_q_ids if qid not in existing_ids]
                if missing:
                    raise serializers.ValidationError({'question_ids': f'Invalid question id(s): {", ".join(missing)}'})
            instance.test_questions.all().delete()
            for idx, qid in enumerate(ordered_q_ids):
                TestQuestion.objects.create(
                    test=instance, question_id=qid, order=idx + 1,
                    positive_marks=pos, negative_marks=neg
                )
        return instance


class AdminStudyMaterialSerializer(serializers.ModelSerializer):
    subject_id = serializers.IntegerField(source='subject.id', read_only=True, allow_null=True)
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    class_id = serializers.UUIDField(source='subject.academic_class.id', read_only=True, allow_null=True)
    class_name = serializers.CharField(source='subject.academic_class.name', read_only=True, default='')
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)

    asset = serializers.PrimaryKeyRelatedField(
        queryset=Asset.objects.all(), required=False, allow_null=True
    )
    asset_details = serializers.SerializerMethodField()

    class Meta:
        model = StudyMaterial
        fields = [
            'id', 'title', 'description', 'material_type',
            'subject', 'subject_id', 'subject_name', 'subject_label',
            'class_id', 'class_name',
            'chapter', 'chapter_name',
            'asset', 'asset_details',
            'r2_object_key', 'file_size_bytes', 'is_published', 'created_at', 'updated_at'
        ]

    def get_asset_details(self, obj):
        if obj.asset:
            return {
                'id': str(obj.asset.id),
                'original_filename': obj.asset.original_filename,
                'size_bytes': obj.asset.size_bytes,
                'r2_key': obj.asset.r2_key,
                'content_type': obj.asset.content_type,
            }
        return None

    def get_subject_label(self, obj):
        if obj.subject and obj.subject.academic_class:
            return f"{obj.subject.academic_class.name} · {obj.subject.name}"
        return obj.subject.name if obj.subject else ''


class AdminAnnouncementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = '__all__'


class AdminDoubtSerializer(serializers.ModelSerializer):
    student_email = serializers.CharField(source='student.email', read_only=True)
    student_name = serializers.SerializerMethodField()
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    replied_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Doubt
        fields = [
            'id', 'student', 'student_email', 'student_name',
            'subject', 'subject_name', 'title', 'question_text',
            'image_url', 'status', 'reply_text', 'replied_by',
            'replied_by_name', 'replied_at', 'created_at'
        ]
        read_only_fields = ['student', 'replied_by', 'replied_at']

    def get_student_name(self, obj):
        name = f"{obj.student.first_name} {obj.student.last_name}".strip()
        return name or obj.student.username

    def get_replied_by_name(self, obj):
        if not obj.replied_by:
            return None
        name = f"{obj.replied_by.first_name} {obj.replied_by.last_name}".strip()
        return name or obj.replied_by.username


class AdminStudentSerializer(serializers.ModelSerializer):
    student_code = serializers.CharField(source='student_profile.student_code', read_only=True, default='')
    academic_class = serializers.CharField(source='student_profile.academic_class', read_only=True, default='')
    full_name = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()
    email_masked = serializers.SerializerMethodField()
    phone_number = serializers.SerializerMethodField()
    phone_masked = serializers.SerializerMethodField()
    enrolled_courses = serializers.SerializerMethodField()
    test_attempts_count = serializers.SerializerMethodField()
    dpp_attempts_count = serializers.SerializerMethodField()
    completed_videos_count = serializers.SerializerMethodField()
    overall_accuracy = serializers.SerializerMethodField()
    target_exam = serializers.CharField(source='student_profile.target_exam', read_only=True)
    target_year = serializers.IntegerField(source='student_profile.target_year', read_only=True)
    ip_address = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id', 'student_code', 'email', 'email_masked', 'username', 'full_name',
            'first_name', 'last_name', 'phone_number', 'phone_masked', 'academic_class',
            'is_active', 'is_verified', 'last_login', 'date_joined', 'ip_address',
            'target_exam', 'target_year',
            'enrolled_courses', 'test_attempts_count', 'dpp_attempts_count',
            'completed_videos_count', 'overall_accuracy'
        ]

    def get_full_name(self, obj):
        return obj.full_name or f"{obj.first_name} {obj.last_name}".strip() or obj.username

    def get_email(self, obj):
        return obj.email or ''

    def get_email_masked(self, obj):
        from .student_services import mask_email
        return mask_email(obj.email)

    def get_phone_number(self, obj):
        return obj.phone_number or obj.phone or ''

    def get_phone_masked(self, obj):
        from .student_services import mask_phone
        return mask_phone(obj.phone_number or obj.phone or '')

    def get_ip_address(self, obj):
        ip = getattr(obj, 'ann_last_ip', None) or getattr(obj, 'ann_consent_ip', None)
        if ip:
            return str(ip)
        return ''

    def get_enrolled_courses(self, obj):
        prefetched = getattr(obj, 'prefetched_active_enrollments', None)
        if prefetched is not None:
            return [
                {
                    'course__id': e.course_id,
                    'course__title': e.course.title if e.course else '',
                    'enrolled_at': e.enrolled_at,
                }
                for e in prefetched
            ]
        return list(
            Enrollment.objects.filter(user=obj, status='ACTIVE')
            .values('course__id', 'course__title', 'enrolled_at')
        )

    def get_test_attempts_count(self, obj):
        if hasattr(obj, 'ann_test_attempts_count'):
            return obj.ann_test_attempts_count or 0
        return TestAttempt.objects.filter(user=obj).count()

    def get_dpp_attempts_count(self, obj):
        if hasattr(obj, 'ann_dpp_attempts_count'):
            return obj.ann_dpp_attempts_count or 0
        return DPPAttempt.objects.filter(user=obj).count()

    def get_completed_videos_count(self, obj):
        if hasattr(obj, 'ann_completed_videos_count'):
            return obj.ann_completed_videos_count or 0
        return VideoProgress.objects.filter(user=obj, completed=True).count()

    def get_overall_accuracy(self, obj):
        if hasattr(obj, 'ann_dpp_correct') and hasattr(obj, 'ann_dpp_incorrect'):
            total_correct = obj.ann_dpp_correct or 0
            total_ans = total_correct + (obj.ann_dpp_incorrect or 0)
            return round((total_correct / total_ans) * 100, 1) if total_ans > 0 else 0.0
        attempts = DPPAttempt.objects.filter(user=obj)
        total_correct = sum(a.correct_count for a in attempts)
        total_ans = sum(a.correct_count + a.incorrect_count for a in attempts)
        return round((total_correct / total_ans) * 100, 1) if total_ans > 0 else 0.0


class AdminScheduleEventSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source='course.title', read_only=True, default=None)
    student_email = serializers.CharField(source='student.email', read_only=True, default=None)
    student_name = serializers.SerializerMethodField()
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    subject_label = serializers.SerializerMethodField()
    class_name = serializers.CharField(source='subject.academic_class.name', read_only=True, default='')
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    test_title = serializers.CharField(source='test.title', read_only=True)
    dpp_title = serializers.CharField(source='dpp.title', read_only=True)
    lecture_title = serializers.CharField(source='lecture.title', read_only=True)
    recording_video_title = serializers.CharField(source='recording_video.title', read_only=True, default=None)
    recording_video_details = serializers.SerializerMethodField()

    class Meta:
        model = ScheduleEvent
        fields = [
            'id', 'course', 'course_title', 'student', 'student_email', 'student_name',
            'event_type', 'live_platform', 'title', 'description',
            'subject', 'subject_name', 'subject_label', 'class_name',
            'chapter', 'chapter_name',
            'start_time', 'end_time', 'link',
            'recording_video', 'recording_video_title', 'recording_video_details',
            'test', 'test_title',
            'dpp', 'dpp_title',
            'lecture', 'lecture_title',
            'is_published', 'created_at', 'updated_at'
        ]

    def get_student_name(self, obj):
        if not obj.student:
            return None
        full = f"{obj.student.first_name} {obj.student.last_name}".strip()
        return full or obj.student.username

    def validate(self, attrs):
        course = attrs.get('course') if 'course' in attrs else (self.instance and self.instance.course)
        student = attrs.get('student') if 'student' in attrs else (self.instance and self.instance.student)
        if not course and not student:
            raise serializers.ValidationError({"course": "Select either a Course or a Student for this schedule event."})

        event_type = attrs.get('event_type') or (self.instance and self.instance.event_type)
        if event_type == ScheduleEvent.EventType.LIVE_CLASS:
            start_time = attrs.get('start_time') or (self.instance and self.instance.start_time)
            if not start_time:
                raise serializers.ValidationError({"start_time": "Start time is required for a Live Class."})

            end_time = attrs.get('end_time') or (self.instance and self.instance.end_time)
            if not end_time:
                end_time = start_time + timedelta(minutes=60)
                attrs['end_time'] = end_time
            elif end_time <= start_time:
                raise serializers.ValidationError({"end_time": "End time must be after start time."})

            link = attrs.get('link') if 'link' in attrs else (self.instance and self.instance.link)
            if not link or not link.strip():
                raise serializers.ValidationError({"link": "A valid https:// link is required for a Live Class."})

            clean_link = link.strip().lower()
            if not clean_link.startswith('https://') or clean_link.startswith('javascript:') or clean_link.startswith('data:'):
                raise serializers.ValidationError({"link": "Live Class link must be a secure https:// URL."})

        return attrs

    def get_subject_label(self, obj):
        if obj.subject and obj.subject.academic_class:
            return f"{obj.subject.academic_class.name} · {obj.subject.name}"
        return obj.subject.name if obj.subject else ''

    def get_recording_video_details(self, obj):
        if not obj.recording_video:
            return None
        return {
            'id': str(obj.recording_video.id),
            'title': obj.recording_video.title,
            'duration_seconds': obj.recording_video.duration_seconds,
            'source_type': obj.recording_video.video_source_type,
            'status': obj.recording_video.status,
        }


class AdminNotificationSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source='user.email', read_only=True)

    class Meta:
        model = Notification
        fields = [
            'id', 'user', 'user_email', 'title', 'message',
            'notification_type', 'link_url', 'is_read', 'created_at'
        ]


class AdminRankPredictorSerializer(serializers.ModelSerializer):
    class Meta:
        model = RankPredictor
        fields = '__all__'


class AdminLandingBannerSerializer(serializers.ModelSerializer):
    image_display_url = serializers.SerializerMethodField()

    class Meta:
        model = LandingBanner
        fields = [
            'id', 'title', 'caption', 'image', 'image_url', 'image_display_url',
            'link_url', 'show_from', 'show_until', 'order', 'is_active',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_image_display_url(self, obj):
        if obj.image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return obj.image_url or ''


class AdminLandingBannerSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = LandingBannerSettings
        fields = ['display_count']



