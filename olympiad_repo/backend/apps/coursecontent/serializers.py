from rest_framework import serializers
from django.db.models import Q
from django.utils import timezone
import uuid
from apps.academics.models import CourseChapter
from apps.content.models import Video
from apps.tests.models import Test
from .models import CourseSection, ContentItem, Asset, resolve_pdf_key
from .utils import extract_youtube_id


class ContentItemAdminSerializer(serializers.ModelSerializer):
    """
    Serializer for Admin to manage ContentItem.
    Supports a single video input string: either a YouTube URL/ID or an existing Video ID/R2 key.
    """
    video_input = serializers.CharField(write_only=True, required=False, allow_blank=True)
    section_type = serializers.ChoiceField(
        choices=CourseSection.SectionType.choices, write_only=True, required=False
    )
    resolved_section_type = serializers.ReadOnlyField(source='section.section_type')
    video_title = serializers.ReadOnlyField(source='video.title')
    video_source_type = serializers.ReadOnlyField(source='video.video_source_type')
    youtube_video_id = serializers.ReadOnlyField(source='video.youtube_video_id')
    exam_title = serializers.ReadOnlyField(source='exam.title')

    pdf_asset = serializers.PrimaryKeyRelatedField(
        queryset=Asset.objects.all(), required=False, allow_null=True
    )
    solution_pdf_asset = serializers.PrimaryKeyRelatedField(
        queryset=Asset.objects.all(), required=False, allow_null=True
    )
    pdf_asset_details = serializers.SerializerMethodField()
    solution_pdf_asset_details = serializers.SerializerMethodField()

    class Meta:
        model = ContentItem
        fields = [
            'id',
            'course',
            'section',
            'section_type',
            'resolved_section_type',
            'title',
            'description',
            'order',
            'is_published',
            'is_free_preview',
            'subject',
            'chapter',
            'year',
            'group_label',
            'pdf_asset',
            'solution_pdf_asset',
            'pdf_asset_details',
            'solution_pdf_asset_details',
            'source_item',
            'viewer_mode',
            'video',
            'video_input',
            'video_title',
            'video_source_type',
            'youtube_video_id',
            'exam',
            'exam_title',
            'is_exam',
            'release_at',
            'solution_release_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['source_item', 'created_at', 'updated_at']

    def get_pdf_asset_details(self, obj):
        if obj.pdf_asset:
            return {
                'id': str(obj.pdf_asset.id),
                'original_filename': obj.pdf_asset.original_filename,
                'size_bytes': obj.pdf_asset.size_bytes,
                'r2_key': obj.pdf_asset.r2_key,
                'content_type': obj.pdf_asset.content_type,
            }
        return None

    def get_solution_pdf_asset_details(self, obj):
        if obj.solution_pdf_asset:
            return {
                'id': str(obj.solution_pdf_asset.id),
                'original_filename': obj.solution_pdf_asset.original_filename,
                'size_bytes': obj.solution_pdf_asset.size_bytes,
                'r2_key': obj.solution_pdf_asset.r2_key,
                'content_type': obj.solution_pdf_asset.content_type,
            }
        return None

    def create(self, validated_data):
        video_input = validated_data.pop('video_input', None)
        section_type = validated_data.pop('section_type', None)
        course = validated_data.get('course')
        if not validated_data.get('section') and course and section_type:
            title_map = {
                'MODULES': 'Study Modules',
                'SHORT_NOTES': 'Short Notes',
                'PRACTICE': 'Practice & PYQs',
                'TEST_SERIES': 'Test Series',
            }
            section, _ = CourseSection.objects.get_or_create(
                course=course,
                section_type=section_type,
                defaults={
                    'title': title_map.get(section_type, section_type.replace('_', ' ').title()),
                    'order': 1 if section_type == 'MODULES' else 2,
                    'is_published': True,
                }
            )
            validated_data['section'] = section
        if not validated_data.get('course') and validated_data.get('section'):
            validated_data['course'] = validated_data['section'].course
        validated_data['viewer_mode'] = 'STRONG'
        item = super().create(validated_data)
        if item.course_id and item.chapter_id:
            CourseChapter.objects.get_or_create(course_id=item.course_id, chapter_id=item.chapter_id)
        self._handle_video_input(item, video_input)
        return item

    def update(self, instance, validated_data):
        video_input = validated_data.pop('video_input', None)
        validated_data.pop('section_type', None)
        if 'viewer_mode' in validated_data:
            validated_data['viewer_mode'] = 'STRONG'
        item = super().update(instance, validated_data)
        if item.course_id and item.chapter_id:
            CourseChapter.objects.get_or_create(course_id=item.course_id, chapter_id=item.chapter_id)
        if video_input is not None:
            self._handle_video_input(item, video_input)
        return item

    def _handle_video_input(self, item: ContentItem, video_input: str):
        if not video_input or not video_input.strip():
            return

        cleaned = video_input.strip()
        yt_id = extract_youtube_id(cleaned)
        if yt_id:
            # YouTube video
            video, _ = Video.objects.get_or_create(
                youtube_video_id=yt_id,
                defaults={
                    'title': item.title,
                    'video_source_type': Video.VideoSourceType.YOUTUBE,
                    'status': Video.Status.READY,
                    'is_published': True,
                }
            )
            item.video = video
            item.save(update_fields=['video'])
        else:
            # Check if it's an existing Video ID or Cloudflare R2 object key
            try:
                existing_video = None
                try:
                    uuid.UUID(cleaned)
                    existing_video = Video.objects.filter(id=cleaned).first()
                except (ValueError, TypeError):
                    pass

                if not existing_video:
                    existing_video = Video.objects.filter(
                        Q(r2_object_key=cleaned) | Q(original_key=cleaned)
                    ).first()

                if existing_video:
                    item.video = existing_video
                    item.save(update_fields=['video'])
            except Exception:
                pass


class CourseSectionAdminSerializer(serializers.ModelSerializer):
    """
    Serializer for Admin to manage CourseSections.
    """
    items_count = serializers.IntegerField(source='items.count', read_only=True)
    items = ContentItemAdminSerializer(many=True, read_only=True)

    class Meta:
        model = CourseSection
        fields = [
            'id',
            'course',
            'section_type',
            'title',
            'order',
            'is_published',
            'items_count',
            'items',
            'created_at',
            'updated_at',
        ]


class ContentItemStudentSerializer(serializers.ModelSerializer):
    """
    Student-facing serializer. Strictly gates locked content:
    Non-enrolled students only receive metadata, never protected PDF keys, video URLs or exams.
    """
    section_type = serializers.SerializerMethodField()
    chapter_id = serializers.UUIDField(source='chapter.id', read_only=True, allow_null=True)
    chapter_name = serializers.CharField(source='chapter.name', read_only=True, allow_null=True)
    subject_id = serializers.IntegerField(source='subject.id', read_only=True, allow_null=True)
    subject_name = serializers.CharField(source='subject.name', read_only=True, allow_null=True)
    academic_class_name = serializers.CharField(source='subject.academic_class.name', read_only=True, allow_null=True)
    has_pdf = serializers.SerializerMethodField()
    has_solution_pdf = serializers.SerializerMethodField()
    is_locked = serializers.SerializerMethodField()
    lock_reason = serializers.SerializerMethodField()
    is_solution_locked = serializers.SerializerMethodField()
    solution_lock_reason = serializers.SerializerMethodField()
    viewer_mode = serializers.SerializerMethodField()
    is_downloadable = serializers.SerializerMethodField()
    video_info = serializers.SerializerMethodField()
    exam_info = serializers.SerializerMethodField()
    viewer_url = serializers.SerializerMethodField()
    solution_viewer_url = serializers.SerializerMethodField()

    class Meta:
        model = ContentItem
        fields = [
            'id',
            'course',
            'section',
            'section_type',
            'title',
            'description',
            'order',
            'is_free_preview',
            'is_locked',
            'lock_reason',
            'is_solution_locked',
            'solution_lock_reason',
            'subject',
            'subject_id',
            'subject_name',
            'academic_class_name',
            'chapter',
            'chapter_id',
            'chapter_name',
            'year',
            'group_label',
            'is_exam',
            'viewer_mode',
            'is_downloadable',
            'has_pdf',
            'has_solution_pdf',
            'video_info',
            'exam_info',
            'viewer_url',
            'solution_viewer_url',
            'release_at',
            'solution_release_at',
        ]

    def get_viewer_mode(self, obj: ContentItem) -> str:
        return ContentItem.ViewerMode.STRONG

    def get_is_downloadable(self, obj: ContentItem) -> bool:
        return False

    def get_section_type(self, obj: ContentItem) -> str | None:
        return obj.section.section_type if obj.section else None

    def _is_enrolled(self) -> bool:
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_staff or getattr(request.user, 'role', '') == 'ADMIN':
            return True
        return self.context.get('is_enrolled', False)

    def get_is_locked(self, obj: ContentItem) -> bool:
        if obj.is_free_preview:
            return False
        if self._is_enrolled():
            if obj.release_at and obj.release_at > timezone.now():
                return True
            return False
        return True

    def get_lock_reason(self, obj: ContentItem) -> str | None:
        if not self.get_is_locked(obj):
            return None
        if not self._is_enrolled():
            return "not_enrolled"
        if obj.release_at and obj.release_at > timezone.now():
            return "releases_at"
        return "not_enrolled"

    def get_is_solution_locked(self, obj: ContentItem) -> bool:
        if not self._is_enrolled():
            return True
        if obj.solution_release_at and obj.solution_release_at > timezone.now():
            return True
        return False

    def get_solution_lock_reason(self, obj: ContentItem) -> str | None:
        if not self.get_is_solution_locked(obj):
            return None
        if not self._is_enrolled():
            return "not_enrolled"
        if obj.solution_release_at and obj.solution_release_at > timezone.now():
            return "solution_locked_until"
        return "not_enrolled"

    def get_has_pdf(self, obj: ContentItem) -> bool:
        return bool(resolve_pdf_key(obj))

    def get_has_solution_pdf(self, obj: ContentItem) -> bool:
        return bool(resolve_pdf_key(obj, solution=True))

    def get_viewer_url(self, obj: ContentItem) -> str | None:
        if self.get_is_locked(obj) or not self.get_has_pdf(obj):
            return None
        return f"/api/course-content/items/{obj.id}/pages/"

    def get_solution_viewer_url(self, obj: ContentItem) -> str | None:
        if self.get_solution_lock_reason(obj) or not self.get_has_solution_pdf(obj):
            return None
        return f"/api/course-content/items/{obj.id}/pages/?solution=1"

    def get_video_info(self, obj: ContentItem) -> dict | None:
        if self.get_is_locked(obj) or not obj.video:
            return None

        video = obj.video
        if video.video_source_type == Video.VideoSourceType.YOUTUBE:
            return {
                'id': str(video.id),
                'source_type': 'YOUTUBE',
                'youtube_video_id': video.youtube_video_id,
                'title': video.title,
                'duration_seconds': video.duration_seconds,
            }
        else:
            return {
                'id': str(video.id),
                'source_type': 'CLOUD',
                'hls_url': f"/api/content/videos/{video.id}/playback-info/",
                'title': video.title,
                'duration_seconds': video.duration_seconds,
            }

    def get_exam_info(self, obj: ContentItem) -> dict | None:
        if self.get_is_locked(obj) or not obj.exam:
            return None

        exam = obj.exam
        user = self._get_user()
        latest_attempt = None
        if user and user.is_authenticated:
            try:
                from apps.tests.models import TestAttempt
                latest_attempt = TestAttempt.objects.filter(user=user, test=exam).order_by('-created_at').first()
            except Exception:
                pass

        attempt_info = None
        if latest_attempt:
            attempt_info = {
                'id': str(latest_attempt.id),
                'is_completed': latest_attempt.is_completed,
                'score': str(latest_attempt.score),
                'rank': latest_attempt.rank,
                'percentile': str(latest_attempt.percentile) if latest_attempt.percentile else None,
            }

        return {
            'id': str(exam.id),
            'title': exam.title,
            'duration_minutes': exam.duration_minutes,
            'total_marks': exam.total_marks,
            'start_time': exam.start_time.isoformat() if exam.start_time else None,
            'end_time': exam.end_time.isoformat() if exam.end_time else None,
            'attempt_url': f"/tests/{exam.id}/attempt",
            'result_url': f"/tests/{exam.id}/result?attempt_id={latest_attempt.id}" if latest_attempt and latest_attempt.is_completed else f"/tests/{exam.id}/result",
            'attempt': attempt_info,
        }

    def _get_user(self):
        request = self.context.get('request')
        if request and hasattr(request, 'user'):
            return request.user
        return None


class CourseSectionStudentSerializer(serializers.ModelSerializer):
    """
    Student-facing serializer for sections, bundling items.
    """
    items = serializers.SerializerMethodField()

    class Meta:
        model = CourseSection
        fields = [
            'id',
            'section_type',
            'title',
            'order',
            'items',
        ]

    def get_items(self, obj: CourseSection):
        request = self.context.get('request')
        is_enrolled = self.context.get('is_enrolled', False)

        items_qs = obj.items.filter(is_published=True).select_related(
            'section',
            'video',
            'exam',
            'subject',
            'subject__academic_class',
            'chapter',
            'pdf_asset',
            'solution_pdf_asset'
        ).order_by('order', 'created_at')
        return ContentItemStudentSerializer(
            items_qs,
            many=True,
            context={'request': request, 'is_enrolled': is_enrolled}
        ).data
