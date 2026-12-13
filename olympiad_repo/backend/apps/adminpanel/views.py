import csv
import uuid
import re
import logging
from django.conf import settings
from django.http import HttpResponse
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.text import slugify
from rest_framework import viewsets, status, filters, permissions
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.throttling import SimpleRateThrottle
from django.db import transaction
from django.db.models import Count, Q, Avg, Max, Min, Sum, ProtectedError, Prefetch, OuterRef, Subquery, IntegerField, Value
from django.db.models.functions import Coalesce
from apps.core.exceptions import R2StorageNotConfiguredError

logger = logging.getLogger(__name__)
from django.db.models.functions import TruncDate
from django.utils import timezone
from datetime import timedelta

from storage.service import storage_service
from apps.accounts.models import User
from apps.accounts.permissions import IsAdminRole
from apps.coursecontent.models import Asset, ContentItem, CourseSection
from .student_services import (
    build_student_courses,
    build_student_overview,
    get_students_queryset,
    perform_student_action,
)
from apps.academics.models import (
    Exam, AcademicClass, Subject, Category, Chapter, Topic, Lecture, Course, CourseChapter, Enrollment,
    CourseCategory, CourseFeature, CourseAddon,
    get_or_create_academic_class, get_or_create_subject, get_or_create_chapter,
)
from apps.academics.services import process_and_upload_course_image
from apps.content.models import (
    Video, HeroSlide, QuickAccessItem, Announcement, Doubt,
    ScheduleEvent, Notification,
    LandingBanner, LandingBannerSettings, StudentResult
)
from apps.questions.models import Question, QuestionOption, DPP, DPPQuestion
from apps.materials.models import StudyMaterial
from apps.tests.models import (
    Test, TestSection, TestQuestion, TestAttempt, QuestionAttemptLog,
    TestAttemptAnalysis, AnalysisSettings, TestSeries
)
from apps.progress.models import DPPAttempt, VideoProgress
from apps.analytics.models import RankPredictor
from apps.accounts.serializers import UserSerializer
from apps.payments.models import Payment

from .serializers import (
    AdminExamSerializer,
    AdminAcademicClassSerializer,
    AdminSubjectSerializer,
    AdminCategorySerializer,
    AdminTopicSerializer,
    AdminChapterSerializer,
    AdminQuestionSerializer,
    AdminLectureSerializer,
    AdminVideoSerializer,
    AdminDPPSerializer,
    AdminHeroSlideSerializer,
    AdminQuickAccessSerializer,
    AdminStudentResultSerializer,
    AdminCourseSerializer,
    AdminTestSeriesSerializer,
    AdminTestSerializer,
    AdminStudyMaterialSerializer,
    AdminAssetSerializer,
    AdminAnnouncementSerializer,
    AdminDoubtSerializer,
    AdminStudentSerializer,
    AdminScheduleEventSerializer,
    AdminNotificationSerializer,
    AdminRankPredictorSerializer,
    AdminLandingBannerSerializer,
    AdminLandingBannerSettingsSerializer,
    extract_youtube_id,
)


class OverviewView(APIView):
    """
    Overview analytics and counts for the Admin Dashboard.
    """
    permission_classes = [IsAdminRole]

    def get(self, request):
        data = {
            'students_count': User.objects.filter(role=User.Role.STUDENT).count(),
            'courses_count': Course.objects.count(),
            'subjects_count': Subject.objects.count(),
            'chapters_count': Chapter.objects.count(),
            'lectures_count': Lecture.objects.count(),
            'videos_count': Video.objects.count(),
            'dpps_count': DPP.objects.count(),
            'questions_count': Question.objects.count(),
            'tests_count': Test.objects.count(),
            'materials_count': StudyMaterial.objects.count(),
            'open_doubts_count': Doubt.objects.filter(status='OPEN').count(),
            'announcements_count': Announcement.objects.filter(is_active=True).count(),
            'schedule_events_count': ScheduleEvent.objects.count(),
        }
        return Response(data, status=status.HTTP_200_OK)


class OverviewTrendsView(APIView):
    """
    Read-only endpoint returning signups and payments per day for the last 30 days.
    """
    permission_classes = [IsAdminRole]

    def get(self, request):
        today = timezone.localdate() if timezone.is_aware(timezone.now()) else timezone.now().date()
        start_date = today - timedelta(days=29)

        # Aggregate signups per day
        signups_qs = (
            User.objects.filter(
                role=User.Role.STUDENT,
                date_joined__date__gte=start_date,
                date_joined__date__lte=today,
            )
            .annotate(day=TruncDate('date_joined'))
            .values('day')
            .annotate(count=Count('id'))
        )
        signups_map = {item['day'].strftime('%Y-%m-%d'): item['count'] for item in signups_qs if item['day']}

        # Aggregate payments per day (status=paid)
        payments_qs = (
            Payment.objects.filter(
                status=Payment.Status.PAID,
                created_at__date__gte=start_date,
                created_at__date__lte=today,
            )
            .annotate(day=TruncDate('created_at'))
            .values('day')
            .annotate(count=Count('id'), total_paise=Sum('amount_paise'))
        )
        payments_map = {
            item['day'].strftime('%Y-%m-%d'): {
                'count': item['count'],
                'amount': float((item['total_paise'] or 0) / 100.0),
            }
            for item in payments_qs if item['day']
        }

        daily_trends = []
        total_signups = 0
        total_payments_count = 0
        total_revenue = 0.0

        for i in range(30):
            day = start_date + timedelta(days=i)
            day_str = day.strftime('%Y-%m-%d')
            day_signups = signups_map.get(day_str, 0)
            pay_data = payments_map.get(day_str, {'count': 0, 'amount': 0.0})
            day_payments = pay_data['count']
            day_amount = pay_data['amount']

            total_signups += day_signups
            total_payments_count += day_payments
            total_revenue += day_amount

            daily_trends.append({
                'date': day_str,
                'label': day.strftime('%d %b'),
                'signups': day_signups,
                'payments_count': day_payments,
                'payments_amount': round(day_amount, 2),
            })

        return Response({
            'total_signups_30d': total_signups,
            'total_payments_count_30d': total_payments_count,
            'total_revenue_30d': round(total_revenue, 2),
            'start_date': start_date.strftime('%Y-%m-%d'),
            'end_date': today.strftime('%Y-%m-%d'),
            'trends': daily_trends,
        }, status=status.HTTP_200_OK)


class OptionsView(APIView):
    """
    Lookup choices for forms across Question, Chapter, Lecture, Video, Test, Material, and DPP creation.
    Supports ?exam=<id>, ?class=<id>, ?subject=<id> filtering and returns full hierarchical tree.
    """
    permission_classes = [IsAdminRole]

    def get(self, request):
        course_id = request.query_params.get('course')
        exam_id = request.query_params.get('exam')
        class_id = request.query_params.get('class') or request.query_params.get('academic_class')
        subject_id = request.query_params.get('subject')

        exams_qs = Exam.objects.filter(is_active=True).order_by('order', 'name')
        if exam_id:
            exams_qs = exams_qs.filter(id=exam_id)

        classes_qs = AcademicClass.objects.all().order_by('order', 'name')
        if course_id:
            classes_qs = classes_qs.filter(courses__id=course_id).distinct()
        if class_id:
            classes_qs = classes_qs.filter(id=class_id)

        subjects_qs = Subject.objects.select_related('academic_class').all().order_by('order', 'name')
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                subjects_qs = subjects_qs.filter(
                    Q(id__in=course.subjects.all()) |
                    Q(academic_class__in=course.classes.all())
                ).distinct()
            else:
                subjects_qs = subjects_qs.none()
        if class_id:
            subjects_qs = subjects_qs.filter(academic_class_id=class_id)
        if subject_id:
            subjects_qs = subjects_qs.filter(id=subject_id)

        chapters_qs = Chapter.objects.select_related('subject__academic_class', 'category').all().order_by('subject__name', 'order', 'name')
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                if CourseChapter.objects.filter(course=course).exists():
                    chapters_qs = chapters_qs.filter(course_links__course=course).distinct()
                else:
                    chapters_qs = chapters_qs.filter(
                        Q(subject__in=course.subjects.all()) |
                        Q(subject__academic_class__in=course.classes.all())
                    ).distinct()
            else:
                chapters_qs = chapters_qs.none()
        if class_id:
            chapters_qs = chapters_qs.filter(subject__academic_class_id=class_id)
        if subject_id:
            chapters_qs = chapters_qs.filter(subject_id=subject_id)

        categories_qs = Category.objects.select_related('subject__academic_class').all().order_by('subject__name', 'name')
        if subject_id:
            categories_qs = categories_qs.filter(subject_id=subject_id)
        elif class_id:
            categories_qs = categories_qs.filter(subject__academic_class_id=class_id)

        topics_qs = Topic.objects.select_related('chapter__subject').all().order_by('order', 'name')
        if subject_id:
            topics_qs = topics_qs.filter(chapter__subject_id=subject_id)
        elif class_id:
            topics_qs = topics_qs.filter(chapter__subject__academic_class_id=class_id)

        courses = Course.objects.all().order_by('-created_at').values('id', 'title', 'slug')
        lectures = Lecture.objects.select_related('chapter').all().order_by('chapter__name', 'lecture_number')
        tests = Test.objects.all().order_by('-created_at').values('id', 'title', 'test_type', 'course_id', 'is_published')
        dpps = DPP.objects.all().order_by('chapter__name', 'dpp_number').values('id', 'title', 'chapter_id', 'course_id', 'dpp_number', 'is_published')

        exams_data = [
            {'id': str(e.id), 'name': e.name, 'slug': e.slug, 'order': e.order, 'is_active': e.is_active}
            for e in exams_qs
        ]

        classes_data = [
            {
                'id': str(c.id),
                'name': c.name,
                'code': c.code,
                'slug': c.slug,
                'order': c.order,
            }
            for c in classes_qs
        ]

        subjects_data = [
            {
                'id': s.id,
                'name': s.name,
                'slug': s.slug,
                'color_hex': s.color_hex,
                'order': s.order,
                'academic_class_id': str(s.academic_class.id) if s.academic_class else None,
                'class_name': s.academic_class.name if s.academic_class else '',
                'subject_label': f"{s.academic_class.name} · {s.name}" if s.academic_class else s.name,
            }
            for s in subjects_qs
        ]

        categories_data = [
            {
                'id': str(c.id),
                'name': c.name,
                'slug': c.slug,
                'subject_id': c.subject.id,
                'subject_name': c.subject.name,
                'subject_label': f"{c.subject.academic_class.name} · {c.subject.name}" if (c.subject and c.subject.academic_class) else c.subject.name,
            }
            for c in categories_qs
        ]

        chapters_data = [
            {
                'id': str(ch.id),
                'name': ch.name,
                'slug': ch.slug,
                'category_id': str(ch.category.id) if ch.category else None,
                'category_name': ch.category.name if ch.category else None,
                'subject_id': ch.subject.id if ch.subject else None,
                'subject_name': ch.subject.name if ch.subject else None,
                'subject_label': f"{ch.subject.academic_class.name} · {ch.subject.name}" if (ch.subject and ch.subject.academic_class) else (ch.subject.name if ch.subject else ''),
                'class_id': str(ch.subject.academic_class.id) if (ch.subject and ch.subject.academic_class) else None,
                'class_name': ch.subject.academic_class.name if (ch.subject and ch.subject.academic_class) else None,
            }
            for ch in chapters_qs
        ]

        topics_data = [
            {
                'id': str(t.id),
                'name': t.name,
                'slug': t.slug,
                'chapter_id': str(t.chapter.id),
                'chapter_name': t.chapter.name,
            }
            for t in topics_qs
        ]

        lectures_data = [
            {
                'id': str(l.id),
                'title': l.title,
                'lecture_number': l.lecture_number,
                'course_id': str(l.course_id) if l.course_id else None,
                'chapter_id': str(l.chapter.id),
                'chapter_name': l.chapter.name,
            }
            for l in lectures
        ]

        # Build cascading Class > Subject > Chapter tree
        all_classes = AcademicClass.objects.prefetch_related(
            'subjects__chapters'
        ).order_by('order', 'name')

        tree = []
        for c in all_classes:
            c_node = {
                'id': str(c.id),
                'name': c.name,
                'code': c.code,
                'slug': c.slug,
                'subjects': []
            }
            for s in c.subjects.all():
                s_node = {
                    'id': s.id,
                    'name': s.name,
                    'slug': s.slug,
                    'label': f"{c.name} · {s.name}",
                    'chapters': [
                        {'id': str(ch.id), 'name': ch.name, 'slug': ch.slug}
                        for ch in s.chapters.all()
                    ]
                }
                c_node['subjects'].append(s_node)
            tree.append(c_node)

        return Response({
            'exams': exams_data,
            'classes': classes_data,
            'subjects': subjects_data,
            'categories': categories_data,
            'chapters': chapters_data,
            'topics': topics_data,
            'courses': list(courses),
            'lectures': lectures_data,
            'tests': list(tests),
            'dpps': list(dpps),
            'tree': tree,
        }, status=status.HTTP_200_OK)


class AdminPagination(PageNumberPagination):
    page_size = 100
    page_size_query_param = 'page_size'
    max_page_size = 500


class HeroSlideViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminHeroSlideSerializer
    pagination_class = None
    queryset = HeroSlide.objects.all().order_by('order', '-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'subtitle']

    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-image')
    def upload_image_standalone(self, request):
        uploaded_file = request.FILES.get('image') or request.FILES.get('file')
        if not uploaded_file:
            return Response({'error': 'No image file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        # Magic byte check
        header = uploaded_file.read(16)
        uploaded_file.seek(0)
        is_jpeg = header.startswith(b'\xff\xd8\xff')
        is_png = header.startswith(b'\x89PNG\r\n\x1a\n')
        is_webp = header.startswith(b'RIFF') and b'WEBP' in header[:16]
        if not (is_jpeg or is_png or is_webp):
            return Response({'error': 'Invalid image format. Allowed formats are JPG, PNG, and WebP with valid magic bytes.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.banners.services import process_and_upload_banner_image
            image_url, _ = process_and_upload_banner_image(
                uploaded_file,
                filename_hint=f"hero-{uuid.uuid4().hex[:8]}"
            )
            return Response({'image_url': image_url, 'success': True}, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.exception("Hero slide image standalone upload failed: %s", exc)
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-image')
    def upload_image(self, request, pk=None):
        slide = self.get_object()
        uploaded_file = request.FILES.get('image') or request.FILES.get('file')
        if not uploaded_file:
            return Response({'error': 'No image file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        # Magic byte check
        header = uploaded_file.read(16)
        uploaded_file.seek(0)
        is_jpeg = header.startswith(b'\xff\xd8\xff')
        is_png = header.startswith(b'\x89PNG\r\n\x1a\n')
        is_webp = header.startswith(b'RIFF') and b'WEBP' in header[:16]
        if not (is_jpeg or is_png or is_webp):
            return Response({'error': 'Invalid image format. Allowed formats are JPG, PNG, and WebP with valid magic bytes.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.banners.services import process_and_upload_banner_image
            image_url, _ = process_and_upload_banner_image(uploaded_file, filename_hint=f"hero-{slide.id}")
            slide.image_url = image_url
            slide.save(update_fields=['image_url'])
            return Response({'success': True, 'image_url': image_url})
        except Exception as exc:
            logger.exception("Hero slide image upload failed: %s", exc)
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class QuickAccessViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminQuickAccessSerializer
    pagination_class = None
    queryset = QuickAccessItem.objects.all().order_by('order', 'title')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'description']


class AdminStudentResultViewSet(viewsets.ModelViewSet):
    """
    Admin-only CRUD and photo upload management for StudentResult (toppers/achievements).
    """
    permission_classes = [IsAdminRole]
    serializer_class = AdminStudentResultSerializer
    pagination_class = None
    queryset = StudentResult.objects.all().order_by('display_order', '-year', '-created_at')
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'exam', 'rank', 'notes']
    ordering_fields = ['display_order', 'year', 'created_at', 'name']

    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-photo')
    def upload_photo_standalone(self, request):
        return self._handle_photo_upload(request)

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-photo')
    def upload_photo_detail(self, request, pk=None):
        result_obj = self.get_object()
        return self._handle_photo_upload(request, result_obj=result_obj)

    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-image')
    def upload_image_standalone(self, request):
        return self._handle_photo_upload(request)

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-image')
    def upload_image_detail(self, request, pk=None):
        result_obj = self.get_object()
        return self._handle_photo_upload(request, result_obj=result_obj)

    def _handle_photo_upload(self, request, result_obj=None):
        uploaded_file = request.FILES.get('image') or request.FILES.get('file') or request.FILES.get('photo')
        if not uploaded_file:
            return Response({'error': 'No image file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        # 5 MB max size check
        MAX_SIZE = 5 * 1024 * 1024
        if uploaded_file.size > MAX_SIZE:
            return Response({'error': f'Image file size cannot exceed 5 MB ({uploaded_file.size / (1024*1024):.2f} MB).'}, status=status.HTTP_400_BAD_REQUEST)

        # Magic byte check
        header = uploaded_file.read(16)
        uploaded_file.seek(0)
        is_jpeg = header.startswith(b'\xff\xd8\xff')
        is_png = header.startswith(b'\x89PNG\r\n\x1a\n')
        is_webp = header.startswith(b'RIFF') and b'WEBP' in header[:16]
        if not (is_jpeg or is_png or is_webp):
            return Response({'error': 'Invalid image format. Allowed formats are JPG, PNG, and WebP with valid magic bytes.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.academics.services import process_and_upload_course_image
            hint = f"topper-{result_obj.id if result_obj else uuid.uuid4().hex[:8]}"
            image_url, _ = process_and_upload_course_image(uploaded_file, filename_hint=hint)
            if result_obj:
                result_obj.photo = image_url
                result_obj.save(update_fields=['photo'])
            return Response({'image_url': image_url, 'photo_url': image_url, 'success': True}, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.exception("Student result photo upload failed: %s", exc)
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class ExamViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminExamSerializer
    pagination_class = None
    queryset = Exam.objects.all().order_by('order', 'name')
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'slug']

    @action(detail=True, methods=['get'])
    def cascade_info(self, request, pk=None):
        exam = self.get_object()
        courses_count = Course.objects.filter(exam=exam).count()
        tests_count = Test.objects.filter(exam=exam).count()
        return Response({
            'exam_id': str(exam.id),
            'exam_name': exam.name,
            'courses_count': courses_count,
            'tests_count': tests_count,
        }, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        exam = self.get_object()
        confirm = request.query_params.get('confirm') == 'true'
        courses_count = Course.objects.filter(exam=exam).count()
        if courses_count > 0 and not confirm:
            return Response({
                'error': f"Exam '{exam.name}' is tagged on {courses_count} courses. Pass ?confirm=true to delete.",
                'courses_count': courses_count,
            }, status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)


class AdminUploadThrottle(SimpleRateThrottle):
    scope = 'admin_upload'
    rate = '30/min'

    def get_rate(self):
        if hasattr(self, 'THROTTLE_RATES') and self.scope in self.THROTTLE_RATES:
            return self.THROTTLE_RATES[self.scope]
        return self.rate

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            return f"admin_upload_user_{request.user.id}"
        ident = request.META.get('REMOTE_ADDR')
        return f"admin_upload_ip_{ident}"


class SubjectViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminSubjectSerializer
    pagination_class = None
    queryset = Subject.objects.select_related('academic_class').all().order_by('order', 'name')
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'slug', 'academic_class__name']

    def get_queryset(self):
        qs = super().get_queryset()
        class_id = self.request.query_params.get('academic_class') or self.request.query_params.get('class')
        if class_id:
            qs = qs.filter(academic_class_id=class_id)
        return qs

    @action(detail=False, methods=['post'], url_path='get-or-create')
    def get_or_create_subject_action(self, request):
        class_id = request.data.get('academic_class') or request.data.get('class_id')
        name = (request.data.get('name') or '').strip()
        course_id = request.data.get('course_id') or request.data.get('course')
        if not class_id or not name:
            return Response({'error': 'academic_class and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        academic_class = AcademicClass.objects.filter(id=class_id).first()
        if not academic_class:
            return Response({'error': 'AcademicClass not found.'}, status=status.HTTP_404_NOT_FOUND)
        subject, created = get_or_create_subject(academic_class, name)
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                course.classes.add(academic_class)
                course.subjects.add(subject)
        return Response(
            {**AdminSubjectSerializer(subject).data, 'created': created},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )

    @action(detail=True, methods=['get'])
    def cascade_info(self, request, pk=None):
        subject = self.get_object()
        chapters_count = subject.chapters.count()
        categories_count = subject.categories.count()
        questions_count = subject.questions.count()
        materials_count = StudyMaterial.objects.filter(subject=subject).count()
        return Response({
            'subject_id': subject.id,
            'subject_name': subject.name,
            'class_name': subject.academic_class.name if subject.academic_class else '',
            'chapters_count': chapters_count,
            'categories_count': categories_count,
            'questions_count': questions_count,
            'materials_count': materials_count,
        }, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        subject = self.get_object()
        confirm = request.query_params.get('confirm') == 'true'
        chapters_count = subject.chapters.count()
        questions_count = subject.questions.count()
        total_items = chapters_count + questions_count
        if total_items > 0 and not confirm:
            return Response({
                'error': f"Subject '{subject.name}' has {chapters_count} chapters and {questions_count} questions. Pass ?confirm=true to delete.",
                'chapters_count': chapters_count,
                'questions_count': questions_count,
            }, status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)


class CategoryViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminCategorySerializer
    pagination_class = None
    queryset = Category.objects.select_related('subject__academic_class').all().order_by('name')
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'slug', 'subject__name']

    def get_queryset(self):
        qs = super().get_queryset()
        subject_id = self.request.query_params.get('subject')
        if subject_id:
            qs = qs.filter(subject_id=subject_id)
        return qs

    @action(detail=True, methods=['get'])
    def cascade_info(self, request, pk=None):
        cat = self.get_object()
        return Response({
            'category_id': str(cat.id),
            'category_name': cat.name,
            'chapters_count': cat.chapters.count(),
        }, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        cat = self.get_object()
        confirm = request.query_params.get('confirm') == 'true'
        chapters_count = cat.chapters.count()
        if chapters_count > 0 and not confirm:
            return Response({
                'error': f"Category '{cat.name}' has {chapters_count} chapters. Pass ?confirm=true to delete.",
                'chapters_count': chapters_count,
            }, status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)


class CourseViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminCourseSerializer
    pagination_class = None
    queryset = Course.objects.prefetch_related('classes', 'subjects').annotate(
        active_enrolled_count=Count('enrollments', filter=Q(enrollments__status='ACTIVE'), distinct=True)
    ).all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'slug', 'subtitle', 'description']

    def perform_create(self, serializer):
        serializer.save()
        from apps.academics.pricing_views import clear_pricing_cache
        clear_pricing_cache()

    def perform_update(self, serializer):
        old_cat_id = serializer.instance.category_id
        course = serializer.save()
        if str(course.category_id) != str(old_cat_id):
            from apps.academics.ordering import renumber_courses_for_category
            renumber_courses_for_category(old_cat_id)
            renumber_courses_for_category(course.category_id)
        from apps.academics.pricing_views import clear_pricing_cache
        clear_pricing_cache()

    def destroy(self, request, *args, **kwargs):
        try:
            instance = self.get_object()
            old_cat_id = instance.category_id
            with transaction.atomic():
                self.perform_destroy(instance)
            from apps.academics.ordering import renumber_courses_for_category
            renumber_courses_for_category(old_cat_id)
            from apps.academics.pricing_views import clear_pricing_cache
            clear_pricing_cache()
            return Response(status=status.HTTP_204_NO_CONTENT)
        except ProtectedError as pe:
            protected_objects = [str(o) for o in pe.protected_objects]
            return Response(
                {'error': f"Cannot delete course because it is referenced by: {', '.join(protected_objects[:5])}"},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as exc:
            logger.exception("Failed to delete course: %s", exc)
            return Response(
                {'error': f"Failed to delete course: {str(exc)}"},
                status=status.HTTP_400_BAD_REQUEST
            )

    @action(detail=True, methods=['get'])
    def students(self, request, pk=None):
        course = self.get_object()
        enrollments = Enrollment.objects.filter(course=course, status='ACTIVE').select_related('user')
        data = [
            {
                'id': str(e.user.id),
                'email': e.user.email,
                'name': f"{e.user.first_name} {e.user.last_name}".strip() or e.user.username,
                'phone_number': e.user.phone_number,
                'enrolled_at': e.enrolled_at,
            }
            for e in enrollments
        ]
        return Response(data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='enroll-student')
    def enroll_student(self, request, pk=None):
        course = self.get_object()
        user_id = request.data.get('user_id') or request.data.get('student_id')
        email = (request.data.get('email') or request.data.get('user_email') or '').strip().lower()

        user = None
        if user_id:
            user = User.objects.filter(id=user_id).filter(
                Q(role__iexact=User.Role.STUDENT) | Q(is_staff=False, is_superuser=False)
            ).first()
        elif email:
            user = User.objects.filter(email__iexact=email).filter(
                Q(role__iexact=User.Role.STUDENT) | Q(is_staff=False, is_superuser=False)
            ).first()

        if not user:
            return Response({'error': 'Valid student user_id or email is required.'}, status=status.HTTP_404_NOT_FOUND)
        enrollment, created = Enrollment.objects.get_or_create(user=user, course=course, defaults={'status': 'ACTIVE'})
        if not created and enrollment.status != 'ACTIVE':
            enrollment.status = 'ACTIVE'
            enrollment.save(update_fields=['status'])
        return Response({
            'message': f"Student {user.email} enrolled successfully into {course.title}.",
            'enrollment_id': str(enrollment.id),
            'course_id': str(course.id),
            'user_id': str(user.id),
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='unenroll-student')
    def unenroll_student(self, request, pk=None):
        course = self.get_object()
        user_id = request.data.get('user_id')
        Enrollment.objects.filter(course=course, user_id=user_id).update(status='INACTIVE')
        return Response({'message': f"Student un-enrolled from {course.title} successfully."}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-image', throttle_classes=[AdminUploadThrottle])
    def upload_standalone_image(self, request):
        uploaded_file = request.FILES.get('image') or request.FILES.get('file')
        if not uploaded_file:
            return Response({'error': 'No image file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            image_url, _ = process_and_upload_course_image(
                uploaded_file, filename_hint=f"course-{uuid.uuid4().hex[:8]}"
            )
            return Response({'success': True, 'image_url': image_url}, status=status.HTTP_200_OK)
        except (DjangoValidationError, DRFValidationError) as exc:
            msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else (
                exc.detail[0] if hasattr(exc, 'detail') and isinstance(exc.detail, list) and exc.detail else str(exc)
            )
            return Response({'error': str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except R2StorageNotConfiguredError as exc:
            detail_msg = str(getattr(exc, 'detail', str(exc)))
            return Response(
                {'error': 'File storage (R2) is not configured on the server.', 'detail': detail_msg},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        except Exception as exc:
            logger.exception("Failed to upload course image: %s", exc)
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-image', throttle_classes=[AdminUploadThrottle])
    def upload_image(self, request, pk=None):
        course = self.get_object()
        uploaded_file = request.FILES.get('image') or request.FILES.get('file')
        if not uploaded_file:
            return Response({'error': 'No image file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            image_url, _ = process_and_upload_course_image(uploaded_file, filename_hint=course.slug)
            course.image = image_url
            course.thumbnail_url = image_url
            course.save(update_fields=['image', 'thumbnail_url'])
            return Response({'success': True, 'image_url': image_url}, status=status.HTTP_200_OK)
        except (DjangoValidationError, DRFValidationError) as exc:
            msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else (
                exc.detail[0] if hasattr(exc, 'detail') and isinstance(exc.detail, list) and exc.detail else str(exc)
            )
            return Response({'error': str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except R2StorageNotConfiguredError as exc:
            detail_msg = str(getattr(exc, 'detail', str(exc)))
            return Response(
                {'error': 'File storage (R2) is not configured on the server.', 'detail': detail_msg},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        except Exception as exc:
            logger.exception("Failed to upload course image: %s", exc)
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'], url_path='sync-features')
    def sync_features(self, request, pk=None):
        course = self.get_object()
        features_data = request.data.get('features', [])
        if not isinstance(features_data, list):
            return Response({'error': 'features must be a list'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            existing_features = {str(f.id): f for f in course.course_features.all()}
            keep_ids = set()

            for idx, item in enumerate(features_data, start=1):
                feature_id = None
                text = ''
                order = idx
                if isinstance(item, str):
                    text = item.strip()
                elif isinstance(item, dict):
                    feature_id = str(item.get('id')) if item.get('id') else None
                    text = str(item.get('text', '')).strip()
                    order = item.get('order', idx)

                if not text:
                    continue

                if feature_id and feature_id in existing_features:
                    feat = existing_features[feature_id]
                    feat.text = text
                    feat.order = order
                    feat.save(update_fields=['text', 'order'])
                    keep_ids.add(feat.id)
                else:
                    new_feat = CourseFeature.objects.create(course=course, text=text, order=order)
                    keep_ids.add(new_feat.id)

            course.course_features.exclude(id__in=keep_ids).delete()

        from apps.academics.serializers import CourseSerializer
        return Response(CourseSerializer(course).data)

    @action(detail=True, methods=['get'], url_path='tree')
    def content_tree(self, request, pk=None):
        """
        Returns ONLY this course's Class -> Subject -> Chapter tree and content counts per chapter
        across the four content kinds: modules, lectures, dpps, short_notes.
        """
        course = self.get_object()
        classes = list(course.classes.all().order_by('order', 'name'))
        course_subject_ids = set(course.subjects.values_list('id', flat=True))
        linked_chapters = list(
            CourseChapter.objects.filter(course=course).select_related('chapter__subject__academic_class').order_by('order', 'chapter__order', 'chapter__name')
        )
        linked_chapter_map = {}
        for cc in linked_chapters:
            linked_chapter_map.setdefault(cc.chapter.subject_id, []).append(cc.chapter)

        subjects_qs = Subject.objects.filter(academic_class__in=classes).select_related('academic_class').order_by('order', 'name')
        if course_subject_ids:
            subjects_qs = subjects_qs.filter(Q(id__in=course_subject_ids) | Q(chapters__course_links__course=course)).distinct()

        subjects_by_class = {}
        for s in subjects_qs:
            subjects_by_class.setdefault(s.academic_class_id, []).append(s)

        # Precompute counts per chapter scoped to this course
        chap_ids = [cc.chapter_id for cc in linked_chapters]
        if not chap_ids:
            all_chaps = Chapter.objects.filter(subject__in=subjects_qs).order_by('order', 'name')
            for ch in all_chaps:
                linked_chapter_map.setdefault(ch.subject_id, []).append(ch)
            chap_ids = [ch.id for ch in all_chaps]

        modules_counts = dict(
            ContentItem.objects.filter(
                Q(course=course) | Q(section__course=course),
                section__section_type='MODULES',
                chapter_id__in=chap_ids,
            ).values_list('chapter_id').annotate(c=Count('id')).values_list('chapter_id', 'c')
        )
        short_notes_counts = dict(
            ContentItem.objects.filter(
                Q(course=course) | Q(section__course=course),
                section__section_type='SHORT_NOTES',
                chapter_id__in=chap_ids,
            ).values_list('chapter_id').annotate(c=Count('id')).values_list('chapter_id', 'c')
        )
        lecture_counts = dict(
            Lecture.objects.filter(
                Q(course=course) | Q(course__isnull=True),
                chapter_id__in=chap_ids,
            ).values_list('chapter_id').annotate(c=Count('id')).values_list('chapter_id', 'c')
        )
        dpp_counts = dict(
            DPP.objects.filter(
                Q(course=course) | Q(course__isnull=True),
                chapter_id__in=chap_ids,
            ).values_list('chapter_id').annotate(c=Count('id')).values_list('chapter_id', 'c')
        )

        tree = []
        for cls in classes:
            cls_subjects = []
            for subj in subjects_by_class.get(cls.id, []):
                chaps_list = []
                for ch in linked_chapter_map.get(subj.id, []):
                    chaps_list.append({
                        'id': str(ch.id),
                        'name': ch.name,
                        'slug': ch.slug,
                        'order': ch.order,
                        'counts': {
                            'modules': modules_counts.get(ch.id, 0),
                            'lectures': lecture_counts.get(ch.id, 0),
                            'dpps': dpp_counts.get(ch.id, 0),
                            'short_notes': short_notes_counts.get(ch.id, 0),
                        }
                    })
                cls_subjects.append({
                    'id': subj.id,
                    'name': subj.name,
                    'slug': subj.slug,
                    'chapters': chaps_list,
                })
            tree.append({
                'id': str(cls.id),
                'name': cls.name,
                'slug': cls.slug,
                'code': cls.code,
                'subjects': cls_subjects,
            })

        return Response({'course_id': str(course.id), 'course_title': course.title, 'classes': tree}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='add-subject')
    def add_subject(self, request, pk=None):
        course = self.get_object()
        class_id = request.data.get('academic_class') or request.data.get('class_id')
        name = (request.data.get('name') or '').strip()
        if not class_id or not name:
            return Response({'error': 'academic_class and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        academic_class = AcademicClass.objects.filter(id=class_id).first()
        if not academic_class:
            return Response({'error': 'AcademicClass not found.'}, status=status.HTTP_404_NOT_FOUND)
        subject, created = get_or_create_subject(academic_class, name)
        course.classes.add(academic_class)
        course.subjects.add(subject)
        return Response({**AdminSubjectSerializer(subject).data, 'created': created}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='add-chapter')
    def add_chapter(self, request, pk=None):
        course = self.get_object()
        subject_id = request.data.get('subject') or request.data.get('subject_id')
        name = (request.data.get('name') or '').strip()
        if not subject_id or not name:
            return Response({'error': 'subject and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        subject = Subject.objects.filter(id=subject_id).first()
        if not subject:
            return Response({'error': 'Subject not found.'}, status=status.HTTP_404_NOT_FOUND)
        chapter, created = get_or_create_chapter(subject, name)
        if subject.academic_class_id:
            course.classes.add(subject.academic_class_id)
        course.subjects.add(subject)
        CourseChapter.objects.get_or_create(course=course, chapter=chapter, defaults={'order': course.course_chapters.count()})
        return Response({**AdminChapterSerializer(chapter).data, 'created': created}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @staticmethod
    def _parse_uuid_param(raw_val):
        val = (raw_val or '').strip()
        if not val:
            return None, False
        try:
            return uuid.UUID(val), True
        except (ValueError, TypeError):
            return None, True

    @staticmethod
    def _parse_int_param(raw_val, default, min_val=0, max_val=None):
        try:
            parsed = int(raw_val)
        except (TypeError, ValueError):
            parsed = default
        if parsed < min_val:
            parsed = min_val
        if max_val is not None and parsed > max_val:
            parsed = max_val
        return parsed

    @staticmethod
    def _resolve_root_source(obj, fk_attr):
        """Follow LINK chains (obj -> source -> ...) to the root source, guarding against cycles."""
        curr = obj
        seen = {curr.pk}
        while getattr(curr, 'share_mode', None) == 'LINK' and getattr(curr, f'{fk_attr}_id', None):
            parent = getattr(curr, fk_attr)
            if not parent or parent.pk in seen:
                break
            seen.add(parent.pk)
            curr = parent
        return curr

    @staticmethod
    def _attach_target_chapter(course, target_chapter):
        if target_chapter.subject:
            course.subjects.add(target_chapter.subject)
            if target_chapter.subject.academic_class_id:
                course.classes.add(target_chapter.subject.academic_class_id)
        next_cc_order = (
            CourseChapter.objects.filter(course=course).aggregate(Max('order'))['order__max'] or 0
        ) + 1
        CourseChapter.objects.get_or_create(
            course=course,
            chapter=target_chapter,
            defaults={'order': next_cc_order},
        )

    @action(detail=True, methods=['get'], url_path='reusable-library')
    def reusable_library(self, request, pk=None):
        """
        Lists reusable content (MODULES | SHORT_NOTES | LECTURES | DPP) from other courses
        with search (?q=), course filter (?source_course=), and pagination (?limit=&offset=).
        """
        course = self.get_object()
        kind = (request.query_params.get('kind') or 'MODULES').strip().upper()
        if kind not in ('MODULES', 'SHORT_NOTES', 'LECTURES', 'DPP'):
            return Response({'error': f'Unsupported kind: {kind}'}, status=status.HTTP_400_BAD_REQUEST)

        q = (request.query_params.get('q') or '').strip()
        source_course_uuid, has_source_course = self._parse_uuid_param(request.query_params.get('source_course'))
        limit = self._parse_int_param(request.query_params.get('limit'), default=40, min_val=1, max_val=100)
        offset = self._parse_int_param(request.query_params.get('offset'), default=0, min_val=0)

        if has_source_course and source_course_uuid is None:
            return Response({'count': 0, 'has_more': False, 'results': []}, status=status.HTTP_200_OK)
        if source_course_uuid and source_course_uuid == course.id:
            return Response({'count': 0, 'has_more': False, 'results': []}, status=status.HTTP_200_OK)

        results = []
        if kind in ('MODULES', 'SHORT_NOTES'):
            qs = (
                ContentItem.objects.filter(
                    section__section_type=kind,
                    is_published=True,
                )
                .exclude(Q(course=course) | Q(section__course=course))
                .select_related(
                    'course',
                    'section__course',
                    'chapter',
                    'chapter__subject',
                    'chapter__subject__academic_class',
                    'subject',
                    'subject__academic_class',
                    'pdf_asset',
                )
                .order_by('-created_at', 'id')
            )
            if source_course_uuid:
                qs = qs.filter(Q(course_id=source_course_uuid) | Q(section__course_id=source_course_uuid))
            if q:
                qs = qs.filter(
                    Q(title__icontains=q)
                    | Q(chapter__name__icontains=q)
                    | Q(subject__name__icontains=q)
                    | Q(chapter__subject__name__icontains=q)
                    | Q(course__title__icontains=q)
                    | Q(section__course__title__icontains=q)
                )
            total_count = qs.count()
            page_items = list(qs[offset:offset + limit])
            for item in page_items:
                src_course = item.course or (item.section.course if item.section else None)
                subj = item.subject or (item.chapter.subject if item.chapter else None)
                cls = subj.academic_class if subj else None
                results.append({
                    'id': str(item.id),
                    'kind': kind,
                    'title': item.title,
                    'source_course_id': str(src_course.id) if src_course else None,
                    'source_course_title': src_course.title if src_course else 'Shared Catalog',
                    'class_name': cls.name if cls else '',
                    'subject_name': subj.name if subj else '',
                    'chapter_name': item.chapter.name if item.chapter else '',
                    'asset_filename': item.pdf_asset.original_filename if item.pdf_asset else '',
                })
        elif kind == 'LECTURES':
            qs = (
                Lecture.objects.exclude(course=course)
                .select_related(
                    'course',
                    'chapter',
                    'chapter__subject',
                    'chapter__subject__academic_class',
                    'video',
                )
                .order_by('-created_at', 'id')
            )
            if source_course_uuid:
                qs = qs.filter(course_id=source_course_uuid)
            if q:
                qs = qs.filter(
                    Q(title__icontains=q)
                    | Q(chapter__name__icontains=q)
                    | Q(chapter__subject__name__icontains=q)
                    | Q(course__title__icontains=q)
                )
            total_count = qs.count()
            page_items = list(qs[offset:offset + limit])
            for lec in page_items:
                subj = lec.chapter.subject if lec.chapter else None
                cls = subj.academic_class if subj else None
                results.append({
                    'id': str(lec.id),
                    'kind': 'LECTURES',
                    'title': lec.title,
                    'source_course_id': str(lec.course_id) if lec.course_id else None,
                    'source_course_title': lec.course.title if lec.course else 'Shared Catalog',
                    'class_name': cls.name if cls else '',
                    'subject_name': subj.name if subj else '',
                    'chapter_name': lec.chapter.name if lec.chapter else '',
                    'video_title': lec.video.title if lec.video else '',
                })
        else:  # DPP
            qs = (
                DPP.objects.exclude(course=course)
                .select_related(
                    'course',
                    'chapter',
                    'chapter__subject',
                    'chapter__subject__academic_class',
                )
                .annotate(q_count=Count('dpp_questions'))
                .order_by('-created_at', 'id')
            )
            if source_course_uuid:
                qs = qs.filter(course_id=source_course_uuid)
            if q:
                qs = qs.filter(
                    Q(title__icontains=q)
                    | Q(chapter__name__icontains=q)
                    | Q(chapter__subject__name__icontains=q)
                    | Q(course__title__icontains=q)
                )
            total_count = qs.count()
            page_items = list(qs[offset:offset + limit])
            for d in page_items:
                subj = d.chapter.subject if d.chapter else None
                cls = subj.academic_class if subj else None
                results.append({
                    'id': str(d.id),
                    'kind': 'DPP',
                    'title': d.title,
                    'source_course_id': str(d.course_id) if d.course_id else None,
                    'source_course_title': d.course.title if d.course else 'Shared Catalog',
                    'class_name': cls.name if cls else '',
                    'subject_name': subj.name if subj else '',
                    'chapter_name': d.chapter.name if d.chapter else '',
                    'questions_count': d.q_count,
                })

        has_more = (offset + len(results)) < total_count
        return Response(
            {'count': total_count, 'has_more': has_more, 'results': results},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='reuse-content')
    def reuse_content(self, request, pk=None):
        """
        Reuses a Module, Short Note, Lecture, or DPP from another course into (this course, target_chapter_id)
        using LINK (source_*) or COPY mode without re-uploading any video/PDF file.
        Validates everything before mutating course/chapter/content state atomically.
        """
        course = self.get_object()
        kind = (request.data.get('kind') or '').strip().upper()
        source_id = request.data.get('source_id')
        target_chapter_id = request.data.get('target_chapter_id')
        raw_mode = request.data.get('mode')
        mode = (raw_mode or 'LINK').strip().upper()

        if not kind or not source_id or not target_chapter_id:
            return Response(
                {'error': 'kind, source_id, and target_chapter_id are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if kind not in ('MODULES', 'SHORT_NOTES', 'LECTURES', 'DPP'):
            return Response({'error': f'Unsupported kind: {kind}'}, status=status.HTTP_400_BAD_REQUEST)
        if mode not in ('LINK', 'COPY'):
            return Response({'error': f'Invalid mode: {raw_mode}. Must be LINK or COPY.'}, status=status.HTTP_400_BAD_REQUEST)

        target_chapter = Chapter.objects.select_related('subject').filter(id=target_chapter_id).first()
        if not target_chapter:
            return Response({'error': 'Target chapter not found.'}, status=status.HTTP_404_NOT_FOUND)

        if kind in ('MODULES', 'SHORT_NOTES'):
            src = (
                ContentItem.objects.select_related(
                    'section', 'course', 'section__course',
                    'pdf_asset', 'solution_pdf_asset', 'video',
                    'source_item', 'source_item__pdf_asset', 'source_item__solution_pdf_asset', 'source_item__video',
                )
                .filter(id=source_id)
                .first()
            )
            if not src:
                return Response({'error': 'Source content item not found.'}, status=status.HTTP_404_NOT_FOUND)
            if src.section and src.section.section_type != kind:
                return Response(
                    {'error': f"Source item belongs to {src.section.section_type}, not {kind}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            src_course_id = src.course_id or (src.section.course_id if src.section else None)
            if src_course_id == course.id:
                return Response(
                    {'error': 'Source item is already in this course.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            root_src = self._resolve_root_source(src, 'source_item')
            if not src.is_published or not root_src.is_published:
                return Response(
                    {'error': 'Cannot reuse an unpublished content item.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            eff_pdf = src.effective_pdf_asset
            eff_sol_pdf = src.effective_solution_pdf_asset
            eff_video = src.effective_video

            dup_qs = ContentItem.objects.filter(
                course=course,
                chapter=target_chapter,
                section__section_type=kind,
            )
            dup_filter = Q(source_item=root_src)
            if eff_pdf is not None:
                dup_filter |= Q(title=root_src.title, pdf_asset=eff_pdf)
            else:
                dup_filter |= Q(title=root_src.title)
            if dup_qs.filter(dup_filter).exists():
                return Response(
                    {'error': f"'{root_src.title}' is already linked or copied into this chapter."},
                    status=status.HTTP_409_CONFLICT,
                )

            with transaction.atomic():
                self._attach_target_chapter(course, target_chapter)
                sec_title = 'Study Modules' if kind == 'MODULES' else 'Short Notes'
                section, _ = CourseSection.objects.get_or_create(
                    course=course,
                    section_type=kind,
                    defaults={'title': sec_title, 'order': 1 if kind == 'MODULES' else 2, 'is_published': True},
                )
                next_order = (
                    ContentItem.objects.filter(course=course, chapter=target_chapter)
                    .aggregate(Max('order'))['order__max'] or 0
                ) + 1
                created_item = ContentItem.objects.create(
                    course=course,
                    section=section,
                    subject=target_chapter.subject,
                    chapter=target_chapter,
                    title=root_src.title,
                    description=root_src.description,
                    order=next_order,
                    is_published=True,
                    is_free_preview=root_src.is_free_preview,
                    pdf_asset=eff_pdf,
                    solution_pdf_asset=eff_sol_pdf,
                    video=eff_video,
                    viewer_mode=root_src.viewer_mode or ContentItem.ViewerMode.STRONG,
                    source_item=root_src if mode == 'LINK' else None,
                    share_mode=mode,
                )
            return Response({'id': str(created_item.id), 'title': created_item.title, 'mode': mode}, status=status.HTTP_201_CREATED)

        if kind == 'LECTURES':
            src_lec = (
                Lecture.objects.select_related('course', 'video', 'source_lecture', 'source_lecture__video')
                .filter(id=source_id)
                .first()
            )
            if not src_lec:
                return Response({'error': 'Source lecture not found.'}, status=status.HTTP_404_NOT_FOUND)
            if src_lec.course_id == course.id:
                return Response(
                    {'error': 'Source lecture is already in this course.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            root_lec = self._resolve_root_source(src_lec, 'source_lecture')
            if not src_lec.is_published or not root_lec.is_published:
                return Response(
                    {'error': 'Cannot reuse an unpublished lecture.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            eff_video = src_lec.effective_video
            dup_qs = Lecture.objects.filter(course=course, chapter=target_chapter)
            dup_filter = Q(source_lecture=root_lec)
            if eff_video is not None:
                dup_filter |= Q(title=root_lec.title, video=eff_video)
            else:
                dup_filter |= Q(title=root_lec.title)
            if dup_qs.filter(dup_filter).exists():
                return Response(
                    {'error': f"'{root_lec.title}' is already linked or copied into this chapter."},
                    status=status.HTTP_409_CONFLICT,
                )

            with transaction.atomic():
                self._attach_target_chapter(course, target_chapter)
                agg = Lecture.objects.filter(course=course, chapter=target_chapter).aggregate(
                    max_num=Max('lecture_number'),
                    max_order=Max('order'),
                )
                next_num = (agg['max_num'] or 0) + 1
                next_order = (agg['max_order'] or 0) + 1
                created_lec = Lecture.objects.create(
                    course=course,
                    chapter=target_chapter,
                    lecture_number=next_num,
                    order=next_order,
                    title=root_lec.title,
                    description=root_lec.description,
                    duration_seconds=root_lec.duration_seconds,
                    is_published=True,
                    video=eff_video,
                    source_lecture=root_lec if mode == 'LINK' else None,
                    share_mode=mode,
                )
            return Response({'id': str(created_lec.id), 'title': created_lec.title, 'mode': mode}, status=status.HTTP_201_CREATED)

        # kind == 'DPP'
        src_dpp = (
            DPP.objects.select_related('course', 'source_dpp')
            .prefetch_related('dpp_questions')
            .filter(id=source_id)
            .first()
        )
        if not src_dpp:
            return Response({'error': 'Source DPP not found.'}, status=status.HTTP_404_NOT_FOUND)
        if src_dpp.course_id == course.id:
            return Response(
                {'error': 'Source DPP is already in this course.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        root_dpp = self._resolve_root_source(src_dpp, 'source_dpp')
        if not src_dpp.is_published or not root_dpp.is_published:
            return Response(
                {'error': 'Cannot reuse an unpublished DPP.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if DPP.objects.filter(course=course, chapter=target_chapter).filter(
            Q(source_dpp=root_dpp) | Q(title=root_dpp.title)
        ).exists():
            return Response(
                {'error': f"'{root_dpp.title}' is already linked or copied into this chapter."},
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            self._attach_target_chapter(course, target_chapter)
            agg = DPP.objects.filter(course=course, chapter=target_chapter).aggregate(
                max_num=Max('dpp_number'),
                max_order=Max('order'),
            )
            next_num = (agg['max_num'] or 0) + 1
            next_order = (agg['max_order'] or 0) + 1
            created_dpp = DPP.objects.create(
                course=course,
                chapter=target_chapter,
                dpp_number=next_num,
                order=next_order,
                title=root_dpp.title,
                description=root_dpp.description,
                duration_minutes=root_dpp.duration_minutes,
                is_published=True,
                source_dpp=root_dpp if mode == 'LINK' else None,
                share_mode=mode,
            )
            dpp_questions = list(root_dpp.dpp_questions.all())
            DPPQuestion.objects.bulk_create([
                DPPQuestion(
                    dpp=created_dpp,
                    question=dq.question,
                    order=dq.order,
                    positive_marks=dq.positive_marks,
                    negative_marks=dq.negative_marks,
                )
                for dq in dpp_questions
            ])
        return Response({'id': str(created_dpp.id), 'title': created_dpp.title, 'mode': mode}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='sync-addons')
    def sync_addons(self, request, pk=None):
        course = self.get_object()
        addons_data = request.data.get('addons', [])
        if not isinstance(addons_data, list):
            return Response({'error': 'addons must be a list'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            existing_addons = {str(a.id): a for a in course.addons.all()}
            keep_ids = set()

            for idx, it in enumerate(addons_data, start=1):
                if not isinstance(it, dict):
                    continue
                addon_id = str(it.get('id')) if it.get('id') else None
                title = it.get('title', 'Addon')
                addon_type = it.get('addon_type', CourseAddon.AddonType.MODULE)
                price = it.get('price', 0)
                description = it.get('description', '')
                order = it.get('order', idx)
                is_published = it.get('is_published', True)

                if addon_id and addon_id in existing_addons:
                    addon = existing_addons[addon_id]
                    addon.title = title
                    addon.addon_type = addon_type
                    addon.price = price
                    addon.description = description
                    addon.order = order
                    addon.is_published = is_published
                    addon.save(update_fields=['title', 'addon_type', 'price', 'description', 'order', 'is_published'])
                    keep_ids.add(addon.id)
                else:
                    new_addon = CourseAddon.objects.create(
                        course=course,
                        title=title,
                        addon_type=addon_type,
                        price=price,
                        description=description,
                        order=order,
                        is_published=is_published,
                    )
                    keep_ids.add(new_addon.id)

            course.addons.exclude(id__in=keep_ids).delete()

        from apps.academics.serializers import CourseSerializer
        return Response(CourseSerializer(course).data)


class AcademicClassViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminAcademicClassSerializer
    pagination_class = None
    queryset = AcademicClass.objects.all().order_by('order', 'name')
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'code']

    @action(detail=False, methods=['post'], url_path='get-or-create')
    def get_or_create_class(self, request):
        import re
        raw_name = " ".join((request.data.get('name') or '').split()).strip()
        if not raw_name:
            return Response({'error': 'Class name is required.'}, status=status.HTTP_400_BAD_REQUEST)
        match = re.match(r'^class\s+(6|7|8|9|10|11|12)$', raw_name, flags=re.IGNORECASE)
        if not match:
            return Response(
                {'name': ['Class name must be one of Class 6, Class 7, Class 8, Class 9, Class 10, Class 11, or Class 12.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        name = f"Class {match.group(1)}"
        cls, created = get_or_create_academic_class(
            name=name,
            code=request.data.get('code') or None,
            slug=request.data.get('slug') or None,
            order=int(request.data.get('order', 0) or 0),
        )
        return Response(
            {**AdminAcademicClassSerializer(cls).data, 'created': created},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )

    @action(detail=True, methods=['get'])
    def cascade_info(self, request, pk=None):
        from django.db.models import Q
        cls = self.get_object()
        subjects_count = cls.subjects.count()
        chapters_count = Chapter.objects.filter(subject__academic_class=cls).count()
        questions_count = Question.objects.filter(
            Q(chapter__subject__academic_class=cls) | Q(subject__academic_class=cls)
        ).distinct().count()
        courses_count = cls.courses.count()
        return Response({
            'class_id': str(cls.id),
            'class_name': cls.name,
            'subjects_count': subjects_count,
            'chapters_count': chapters_count,
            'questions_count': questions_count,
            'courses_count': courses_count,
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='merge')
    def merge_class(self, request, pk=None):
        import json
        import logging
        from django.db.models import Q
        from django.utils.text import slugify
        from apps.academics.models import Category, Topic, CourseChapter
        from apps.coursecontent.models import ContentItem
        from apps.materials.models import StudyMaterial
        from apps.questions.models import DPP
        from apps.tests.models import TestSection
        from apps.content.models import Doubt, ScheduleEvent

        logger = logging.getLogger(__name__)
        source = self.get_object()
        into_id = request.data.get('into')
        confirm = bool(request.data.get('confirm', False))

        if not into_id:
            return Response({'error': "'into' target class id is required."}, status=status.HTTP_400_BAD_REQUEST)
        if str(source.id) == str(into_id):
            return Response({'error': 'Cannot merge a class into itself.'}, status=status.HTTP_400_BAD_REQUEST)

        target = AcademicClass.objects.filter(id=into_id).first()
        if not target:
            return Response({'error': 'Target class not found.'}, status=status.HTTP_404_NOT_FOUND)

        source_subjects = list(source.subjects.all())
        target_subj_map = {s.name.strip().lower(): s for s in target.subjects.all()}
        collisions = [
            {'source_subject': s.name, 'target_subject': target_subj_map[s.name.strip().lower()].name}
            for s in source_subjects
            if s.name.strip().lower() in target_subj_map
        ]

        counts = {
            'subjects': len(source_subjects),
            'chapters': Chapter.objects.filter(subject__academic_class=source).count(),
            'questions': Question.objects.filter(
                Q(chapter__subject__academic_class=source) | Q(subject__academic_class=source)
            ).distinct().count(),
            'lectures': Lecture.objects.filter(chapter__subject__academic_class=source).count(),
            'content_items': ContentItem.objects.filter(
                Q(chapter__subject__academic_class=source) | Q(subject__academic_class=source)
            ).distinct().count(),
            'tests': TestSection.objects.filter(subject__academic_class=source).values('test_id').distinct().count(),
            'courses': source.courses.count(),
        }

        if not confirm:
            return Response({
                'preview': True,
                'source': {'id': str(source.id), 'name': source.name},
                'target': {'id': str(target.id), 'name': target.name},
                'counts': counts,
                'collisions': collisions,
            }, status=status.HTTP_200_OK)

        audit_log = {
            'source_id': str(source.id),
            'source_name': source.name,
            'target_id': str(target.id),
            'target_name': target.name,
            'counts': counts,
            'moved_subject_ids': [s.id for s in source_subjects],
            'moved_chapter_ids': [str(c.id) for c in Chapter.objects.filter(subject__academic_class=source)],
            'moved_question_ids': [
                str(qid)
                for qid in Question.objects.filter(
                    Q(chapter__subject__academic_class=source) | Q(subject__academic_class=source)
                ).values_list('id', flat=True).distinct()
            ],
        }
        logger.info("CLASS_MERGE_AUDIT %s", json.dumps(audit_log, default=str))

        with transaction.atomic():
            # Lock source and target rows
            list(AcademicClass.objects.select_for_update().filter(id__in=[source.id, target.id]))

            # Re-point Course.classes M2M
            for course in source.courses.all():
                course.classes.add(target)
                course.classes.remove(source)

            target_subj_map = {s.name.strip().lower(): s for s in target.subjects.all()}

            for src_subj in source.subjects.all():
                tgt_subj = target_subj_map.get(src_subj.name.strip().lower())
                if tgt_subj:
                    # Merge src_subj into tgt_subj
                    for course in src_subj.courses.all():
                        course.subjects.add(tgt_subj)
                        course.subjects.remove(src_subj)

                    Question.objects.filter(subject=src_subj).update(subject=tgt_subj)
                    ContentItem.objects.filter(subject=src_subj).update(subject=tgt_subj)
                    StudyMaterial.objects.filter(subject=src_subj).update(subject=tgt_subj)
                    TestSection.objects.filter(subject=src_subj).update(subject=tgt_subj)
                    Doubt.objects.filter(subject=src_subj).update(subject=tgt_subj)
                    ScheduleEvent.objects.filter(subject=src_subj).update(subject=tgt_subj)

                    for src_chap in src_subj.chapters.all():
                        tgt_chap = Chapter.objects.filter(
                            subject=tgt_subj, name__iexact=src_chap.name.strip()
                        ).first()
                        if tgt_chap:
                            Question.objects.filter(chapter=src_chap).update(chapter=tgt_chap, subject=tgt_subj)
                            for topic in Topic.objects.filter(chapter=src_chap):
                                if Topic.objects.filter(chapter=tgt_chap, slug=topic.slug).exists():
                                    topic.slug = f"{topic.slug[:85]}-{str(topic.id)[:8]}"
                                topic.chapter = tgt_chap
                                topic.save(update_fields=['chapter', 'slug'])
                            Lecture.objects.filter(chapter=src_chap).update(chapter=tgt_chap)
                            ContentItem.objects.filter(chapter=src_chap).update(
                                chapter=tgt_chap, subject=tgt_subj
                            )
                            StudyMaterial.objects.filter(chapter=src_chap).update(
                                chapter=tgt_chap, subject=tgt_subj
                            )
                            DPP.objects.filter(chapter=src_chap).update(chapter=tgt_chap)
                            ScheduleEvent.objects.filter(chapter=src_chap).update(
                                chapter=tgt_chap, subject=tgt_subj
                            )
                            for cc in CourseChapter.objects.filter(chapter=src_chap):
                                if CourseChapter.objects.filter(course=cc.course, chapter=tgt_chap).exists():
                                    cc.delete()
                                else:
                                    cc.chapter = tgt_chap
                                    cc.save(update_fields=['chapter'])
                            src_chap.delete()
                        else:
                            # Move whole chapter to tgt_subj
                            base_slug = src_chap.slug or slugify(src_chap.name) or 'chapter'
                            cand_slug = base_slug
                            counter = 1
                            while Chapter.objects.filter(subject=tgt_subj, slug=cand_slug).exists():
                                cand_slug = f"{base_slug[:90]}-{counter}"
                                counter += 1
                            src_chap.subject = tgt_subj
                            src_chap.category = None
                            src_chap.slug = cand_slug
                            src_chap.save(update_fields=['subject', 'category', 'slug'])
                            Question.objects.filter(chapter=src_chap).update(subject=tgt_subj)
                            ContentItem.objects.filter(chapter=src_chap).update(subject=tgt_subj)
                            StudyMaterial.objects.filter(chapter=src_chap).update(subject=tgt_subj)
                            ScheduleEvent.objects.filter(chapter=src_chap).update(subject=tgt_subj)

                    Category.objects.filter(subject=src_subj).delete()
                    src_subj.delete()
                else:
                    # Move whole subject to target class
                    base_slug = src_subj.slug or slugify(src_subj.name) or 'subject'
                    cand_slug = base_slug
                    counter = 1
                    while Subject.objects.filter(academic_class=target, slug=cand_slug).exists():
                        cand_slug = f"{base_slug[:90]}-{counter}"
                        counter += 1
                    src_subj.academic_class = target
                    src_subj.slug = cand_slug
                    src_subj.save(update_fields=['academic_class', 'slug'])
                    target_subj_map[src_subj.name.strip().lower()] = src_subj

            if source.subjects.exists():
                raise ValueError('Failed to move all subjects from source class.')

            source.delete()

        return Response({
            'merged': True,
            'target': {'id': str(target.id), 'name': target.name},
            'audit_log': audit_log,
        }, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        cls = self.get_object()
        confirm = request.query_params.get('confirm') == 'true'
        subjects_count = cls.subjects.count()
        if subjects_count > 0 and not confirm:
            return Response({
                'error': f"Class '{cls.name}' has {subjects_count} subjects. Pass ?confirm=true to delete.",
                'subjects_count': subjects_count,
            }, status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)


class QuestionViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminQuestionSerializer
    pagination_class = AdminPagination
    queryset = Question.objects.select_related(
        'subject__academic_class',
        'chapter__subject__academic_class',
        'topic',
        'question_image',
        'solution_image',
    ).prefetch_related('options', 'pyq_meta__exam').all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['question_text', 'chapter__name', 'subject__name']

    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser], url_path='upload-image')
    def upload_image(self, request):
        uploaded_file = request.FILES.get('file') or request.FILES.get('image')
        if not uploaded_file:
            return Response({'error': 'No image file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        # Max 5 MB check
        MAX_SIZE = 5 * 1024 * 1024
        if uploaded_file.size > MAX_SIZE:
            return Response({'error': f'Image exceeds maximum allowed size of 5 MB ({uploaded_file.size / (1024*1024):.2f} MB).'}, status=status.HTTP_400_BAD_REQUEST)

        # Magic byte check
        header = uploaded_file.read(16)
        uploaded_file.seek(0)
        is_jpeg = header.startswith(b'\xff\xd8\xff')
        is_png = header.startswith(b'\x89PNG\r\n\x1a\n')
        is_webp = header.startswith(b'RIFF') and b'WEBP' in header[:16]

        if not (is_jpeg or is_png or is_webp):
            return Response({'error': 'Invalid image format. Allowed formats are JPG, PNG, and WebP with valid magic bytes.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            image_url, object_key = process_and_upload_course_image(uploaded_file, filename_hint="question")

            import hashlib
            uploaded_file.seek(0)
            sha256 = hashlib.sha256(uploaded_file.read()).hexdigest()

            asset, _ = Asset.objects.get_or_create(
                kind=Asset.Kind.IMAGE,
                sha256=sha256,
                defaults={
                    'r2_key': object_key,
                    'original_filename': getattr(uploaded_file, 'name', 'image.webp'),
                    'size_bytes': uploaded_file.size,
                    'content_type': 'image/webp',
                    'uploaded_by': request.user if request.user.is_authenticated else None,
                }
            )

            return Response({
                'asset_id': str(asset.id),
                'image_url': image_url,
                'public_url': image_url,
                'r2_key': object_key,
            }, status=status.HTTP_200_OK)
        except Exception as e:
            logger.exception("Question image upload failed: %s", e)
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def apply_filters(self, qs, exclude_fields=None):
        exclude_fields = exclude_fields or set()
        params = self.request.query_params

        # 1. Question Type
        if 'question_type' not in exclude_fields:
            q_type = params.get('question_type')
            if q_type:
                qs = qs.filter(question_type=q_type)

        # 2. Difficulty
        if 'difficulty' not in exclude_fields:
            diff = params.get('difficulty')
            if diff:
                qs = qs.filter(difficulty=diff)

        # 3. Exam tag (via PYQ)
        if 'exam' not in exclude_fields:
            exam_id = params.get('exam')
            if exam_id:
                qs = qs.filter(pyq_meta__exam_id=exam_id)

        # 4. Class
        if 'class' not in exclude_fields:
            class_id = params.get('class')
            if class_id:
                qs = qs.filter(
                    Q(subject__academic_class_id=class_id) |
                    Q(chapter__subject__academic_class_id=class_id)
                )

        # 5. Subject
        if 'subject' not in exclude_fields:
            subject_id = params.get('subject')
            if subject_id:
                qs = qs.filter(Q(subject_id=subject_id) | Q(chapter__subject_id=subject_id))

        # 6. Chapter
        if 'chapter' not in exclude_fields:
            chapter_id = params.get('chapter')
            if chapter_id:
                qs = qs.filter(chapter_id=chapter_id)

        # 7. PYQ
        if 'pyq' not in exclude_fields:
            pyq_param = params.get('pyq')
            if pyq_param is not None:
                if pyq_param.lower() in ('true', '1'):
                    qs = qs.filter(pyq_meta__isnull=False)
                elif pyq_param.lower() in ('false', '0'):
                    qs = qs.filter(pyq_meta__isnull=True)

        # 8. Search query q (or search)
        q = params.get('q') or params.get('search')
        if q and q.strip():
            query_str = q.strip()
            qs = qs.filter(
                Q(question_text__icontains=query_str) |
                Q(chapter__name__icontains=query_str) |
                Q(subject__name__icontains=query_str)
            )

        return qs

    def get_queryset(self):
        qs = super().get_queryset()
        return self.apply_filters(qs)

    @action(detail=False, methods=['get'], url_path='counts')
    def counts(self, request):
        qs = Question.objects.all()
        scoped_qs = self.apply_filters(qs, exclude_fields={'question_type', 'pyq'})

        agg = scoped_qs.aggregate(
            total=Count('id'),
            single=Count('id', filter=Q(question_type=Question.QuestionType.SINGLE_CHOICE)),
            multiple=Count('id', filter=Q(question_type=Question.QuestionType.MULTIPLE_CHOICE)),
            numerical=Count('id', filter=Q(question_type=Question.QuestionType.NUMERICAL)),
            multi_part_numerical=Count('id', filter=Q(question_type=Question.QuestionType.MULTI_PART_NUMERICAL)),
            symbolic_numerical=Count('id', filter=Q(question_type=Question.QuestionType.SYMBOLIC_NUMERICAL)),
            easy=Count('id', filter=Q(difficulty=Question.Difficulty.EASY)),
            medium=Count('id', filter=Q(difficulty=Question.Difficulty.MEDIUM)),
            hard=Count('id', filter=Q(difficulty=Question.Difficulty.HARD)),
            pyq=Count('id', filter=Q(pyq_meta__isnull=False)),
        )

        return Response({
            'total': agg['total'],
            'by_type': {
                'SINGLE': agg['single'],
                'MULTIPLE': agg['multiple'],
                'NUMERICAL': agg['numerical'],
                'multi_part_numerical': agg['multi_part_numerical'],
                'symbolic_numerical': agg['symbolic_numerical'],
            },
            'by_difficulty': {
                'EASY': agg['easy'],
                'MEDIUM': agg['medium'],
                'HARD': agg['hard'],
            },
            'pyq': agg['pyq'],
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='tree')
    def tree(self, request):
        chapter_counts = dict(
            Question.objects.values_list('chapter_id')
            .annotate(c=Count('id'))
            .values_list('chapter_id', 'c')
        )
        subject_direct_counts = dict(
            Question.objects.filter(chapter__isnull=True)
            .values_list('subject_id')
            .annotate(c=Count('id'))
            .values_list('subject_id', 'c')
        )

        classes = AcademicClass.objects.prefetch_related('subjects__chapters').all().order_by('order', 'name')
        result = []
        for cls in classes:
            cls_data = {
                'id': str(cls.id),
                'name': cls.name,
                'slug': cls.slug,
                'questions_count': 0,
                'subjects': []
            }
            cls_total = 0
            for subj in cls.subjects.all():
                subj_total = subject_direct_counts.get(subj.id, 0)
                chapters_list = []
                for chap in subj.chapters.all():
                    c_count = chapter_counts.get(chap.id, 0)
                    subj_total += c_count
                    chapters_list.append({
                        'id': str(chap.id),
                        'name': chap.name,
                        'slug': chap.slug,
                        'questions_count': c_count,
                    })
                cls_total += subj_total
                cls_data['subjects'].append({
                    'id': subj.id,
                    'name': subj.name,
                    'slug': subj.slug,
                    'questions_count': subj_total,
                    'chapters': chapters_list,
                })
            cls_data['questions_count'] = cls_total
            result.append(cls_data)

        return Response(result, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='bulk-import')
    def bulk_import(self, request):
        dry_run = request.query_params.get('dry_run', 'false').lower() == 'true'
        rows = request.data.get('questions', [])
        if not isinstance(rows, list) or not rows:
            return Response({'error': 'No questions data provided.'}, status=status.HTTP_400_BAD_REQUEST)

        valid_count = 0
        errors = []
        created_ids = []

        serializers_to_save = []
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                errors.append({'row': idx + 1, 'error': 'Row must be a JSON object.'})
                continue
            payload = {
                'question_text': row.get('question_text', ''),
                'question_type': row.get('question_type', Question.QuestionType.SINGLE_CHOICE),
                'difficulty': row.get('difficulty', Question.Difficulty.MEDIUM),
                'subject': row.get('subject_id') or row.get('subject') or None,
                'chapter': row.get('chapter_id') or row.get('chapter') or None,
                'solution_text': row.get('solution_text', ''),
                'numerical_lower_bound': row.get('numerical_lower_bound'),
                'numerical_upper_bound': row.get('numerical_upper_bound'),
                'options': row.get('options', []),
            }
            ser = AdminQuestionSerializer(data=payload)
            if not ser.is_valid():
                errors.append({'row': idx + 1, 'error': ser.errors})
                continue
            valid_count += 1
            if not dry_run:
                serializers_to_save.append(ser)

        if not dry_run and serializers_to_save:
            with transaction.atomic():
                for ser in serializers_to_save:
                    q_obj = ser.save()
                    created_ids.append(str(q_obj.id))

        return Response({
            'dry_run': dry_run,
            'total_rows': len(rows),
            'valid_count': valid_count,
            'error_count': len(errors),
            'errors': errors,
            'created_ids': created_ids,
        }, status=status.HTTP_200_OK if dry_run else status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='add-to-dpp')
    def add_to_dpp(self, request, pk=None):
        question = self.get_object()
        dpp_id = request.data.get('dpp_id')
        if not dpp_id:
            return Response({'error': 'dpp_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        dpp = DPP.objects.filter(id=dpp_id).first()
        if not dpp:
            return Response({'error': 'DPP not found.'}, status=status.HTTP_404_NOT_FOUND)
        pos = request.data.get('positive_marks', 4.0)
        neg = request.data.get('negative_marks', 1.0)
        next_order = (dpp.dpp_questions.aggregate(Max('order'))['order__max'] or 0) + 1
        dq, created = DPPQuestion.objects.get_or_create(
            dpp=dpp,
            question=question,
            defaults={'order': next_order, 'positive_marks': pos, 'negative_marks': neg}
        )
        return Response({
            'status': 'added' if created else 'already_present',
            'created': created,
            'dpp_id': str(dpp.id),
            'dpp_title': dpp.title,
            'question_count': dpp.dpp_questions.count(),
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='add-to-exam')
    def add_to_exam(self, request, pk=None):
        question = self.get_object()
        test_id = request.data.get('test_id')
        if not test_id:
            return Response({'error': 'test_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        test = Test.objects.filter(id=test_id).first()
        if not test:
            return Response({'error': 'Exam/Test not found.'}, status=status.HTTP_404_NOT_FOUND)
        section_id = request.data.get('section_id')
        section = TestSection.objects.filter(id=section_id, test=test).first() if section_id else None
        pos = request.data.get('positive_marks', 4.0)
        neg = request.data.get('negative_marks', 1.0)
        next_order = (test.test_questions.aggregate(Max('order'))['order__max'] or 0) + 1
        tq, created = TestQuestion.objects.get_or_create(
            test=test,
            question=question,
            defaults={'section': section, 'order': next_order, 'positive_marks': pos, 'negative_marks': neg}
        )
        return Response({
            'status': 'added' if created else 'already_present',
            'created': created,
            'test_id': str(test.id),
            'test_title': test.title,
            'question_count': test.test_questions.count(),
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ChapterViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminChapterSerializer
    pagination_class = AdminPagination
    queryset = Chapter.objects.select_related('subject__academic_class', 'category').all().order_by('subject__name', 'order', 'name')
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'subject__name', 'description']

    def get_queryset(self):
        qs = super().get_queryset()
        course_id = self.request.query_params.get('course')
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                if CourseChapter.objects.filter(course=course).exists():
                    qs = qs.filter(course_links__course=course).distinct()
                else:
                    qs = qs.filter(
                        Q(subject__in=course.subjects.all()) |
                        Q(subject__academic_class__in=course.classes.all())
                    ).distinct()
            else:
                qs = qs.none()

        subject_id = self.request.query_params.get('subject')
        class_id = self.request.query_params.get('academic_class') or self.request.query_params.get('class')

        if subject_id:
            qs = qs.filter(subject_id=subject_id)
        if class_id:
            qs = qs.filter(subject__academic_class_id=class_id)
        return qs

    @action(detail=False, methods=['post'], url_path='get-or-create')
    def get_or_create_chapter_action(self, request):
        subject_id = request.data.get('subject') or request.data.get('subject_id')
        name = (request.data.get('name') or '').strip()
        course_id = request.data.get('course_id') or request.data.get('course')
        if not subject_id or not name:
            return Response({'error': 'subject and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        subject = Subject.objects.filter(id=subject_id).first()
        if not subject:
            return Response({'error': 'Subject not found.'}, status=status.HTTP_404_NOT_FOUND)
        chapter, created = get_or_create_chapter(subject, name)
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                if subject.academic_class_id:
                    course.classes.add(subject.academic_class_id)
                course.subjects.add(subject)
                CourseChapter.objects.get_or_create(
                    course=course,
                    chapter=chapter,
                    defaults={'order': course.course_chapters.count()}
                )
        return Response(
            {**AdminChapterSerializer(chapter).data, 'created': created},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )

    def perform_create(self, serializer):
        course_id = self.request.query_params.get('course') or self.request.data.get('course')
        course = Course.objects.filter(id=course_id).first() if course_id else None
        if course:
            subject = serializer.validated_data.get('subject')
            if subject and not (
                course.subjects.filter(id=subject.id).exists() or
                (subject.academic_class_id and course.classes.filter(id=subject.academic_class_id).exists())
            ):
                from rest_framework.exceptions import ValidationError
                raise ValidationError({"subject": f"Subject '{subject.name}' does not belong to the selected course."})
        chapter = serializer.save()
        if course:
            CourseChapter.objects.get_or_create(course=course, chapter=chapter, defaults={'order': course.course_chapters.count()})

    def perform_update(self, serializer):
        course_id = self.request.query_params.get('course') or self.request.data.get('course')
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                subject = serializer.validated_data.get('subject') or serializer.instance.subject
                if subject and not (
                    course.subjects.filter(id=subject.id).exists() or
                    (subject.academic_class_id and course.classes.filter(id=subject.academic_class_id).exists())
                ):
                    from rest_framework.exceptions import ValidationError
                    raise ValidationError({"subject": f"Subject '{subject.name}' does not belong to the selected course."})
        serializer.save()

    @action(detail=False, methods=['get'], url_path='academic-tree')
    def academic_tree(self, request):
        """
        Returns structured Class > Subject > Chapter tree (plus optional course filtering).
        """
        course_id = request.query_params.get('course')
        classes = AcademicClass.objects.prefetch_related('subjects__chapters').all().order_by('order', 'name')
        course = Course.objects.filter(id=course_id).first() if course_id else None
        if course:
            classes = classes.filter(courses=course).distinct()

        linked_ids = set(
            CourseChapter.objects.filter(course=course).values_list('chapter_id', flat=True)
        ) if course else None

        tree = []
        for cls in classes:
            class_data = {
                'id': str(cls.id),
                'name': cls.name,
                'code': cls.code,
                'subjects': []
            }
            for subj in cls.subjects.all().order_by('order', 'name'):
                if course and course.subjects.exists() and not course.subjects.filter(id=subj.id).exists():
                    continue
                chaps = [
                    {'id': str(ch.id), 'name': ch.name, 'slug': ch.slug}
                    for ch in subj.chapters.all().order_by('order', 'name')
                    if linked_ids is None or not linked_ids or ch.id in linked_ids
                ]
                class_data['subjects'].append({
                    'id': str(subj.id),
                    'name': subj.name,
                    'slug': subj.slug,
                    'chapters': chaps,
                })
            tree.append(class_data)

        return Response(tree, status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'])
    def cascade_info(self, request, pk=None):
        chapter = self.get_object()
        return Response({
            'chapter_id': str(chapter.id),
            'chapter_name': chapter.name,
            'lectures_count': chapter.lectures.count(),
            'dpps_count': chapter.dpps.count(),
            'questions_count': chapter.questions.count(),
            'materials_count': StudyMaterial.objects.filter(chapter=chapter).count(),
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='share')
    def share(self, request, pk=None):
        """
        Share this Chapter to target Subject(s) across classes/courses.
        mode:
        - LINK: Target chapter and lectures point to source (fix once, updated everywhere).
        - COPY: Independent clone of chapter, lectures, and video records.
        Both modes reuse the same Video sources (YouTube URL / R2 key) and Asset (PDFs); nothing is re-uploaded.
        """
        source_chapter = self.get_object()
        target_subject_ids = request.data.get('target_subject_ids') or request.data.get('target_subjects', [])
        target_course_id = request.data.get('target_course_id')
        mode = str(request.data.get('mode', 'LINK')).upper()

        if not target_subject_ids or not isinstance(target_subject_ids, list):
            return Response(
                {'error': 'target_subject_ids must be a non-empty list of Subject IDs.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        if mode not in ['LINK', 'COPY']:
            return Response(
                {'error': "mode must be either 'LINK' or 'COPY'."},
                status=status.HTTP_400_BAD_REQUEST
            )

        target_subjects = Subject.objects.filter(id__in=target_subject_ids).exclude(id=source_chapter.subject_id)
        if not target_subjects.exists():
            return Response(
                {'error': 'No valid target subjects found (target cannot be the source subject).'},
                status=status.HTTP_400_BAD_REQUEST
            )

        target_course = Course.objects.filter(id=target_course_id).first() if target_course_id else None
        created_chapters = []
        skipped_subjects = []

        with transaction.atomic():
            for target_subj in target_subjects:
                existing = Chapter.objects.filter(
                    subject=target_subj,
                    source_chapter=source_chapter
                ).first()
                if existing:
                    skipped_subjects.append({
                        'subject_id': str(target_subj.id),
                        'subject_name': target_subj.name,
                        'reason': 'Already shared to this subject'
                    })
                    continue

                base_slug = source_chapter.slug
                slug = base_slug
                counter = 1
                while Chapter.objects.filter(subject=target_subj, slug=slug).exists():
                    slug = f"{base_slug}-{counter}"
                    counter += 1

                new_order = target_subj.chapters.count()
                target_chapter = Chapter.objects.create(
                    subject=target_subj,
                    name=source_chapter.name,
                    slug=slug,
                    order=new_order,
                    description=source_chapter.description,
                    source_chapter=source_chapter,
                    share_mode=mode,
                )
                if target_course:
                    CourseChapter.objects.get_or_create(
                        course=target_course,
                        chapter=target_chapter,
                        defaults={'order': target_course.course_chapters.count()}
                    )

                # Propagate Lectures
                for src_lec in source_chapter.lectures.all().order_by('order', 'lecture_number'):
                    lec_slug = f"{src_lec.slug}-{str(target_chapter.id)[:8]}"[:200]
                    if mode == 'LINK':
                        Lecture.objects.create(
                            course=target_course or src_lec.course,
                            chapter=target_chapter,
                            lecture_number=src_lec.lecture_number,
                            title=src_lec.title,
                            slug=lec_slug,
                            description=src_lec.description,
                            duration_seconds=src_lec.duration_seconds,
                            is_published=src_lec.is_published,
                            order=src_lec.order,
                            source_lecture=src_lec,
                            video=src_lec.effective_video,
                            share_mode='LINK',
                        )
                    else:
                        v_src = src_lec.effective_video
                        cloned_video = None
                        if v_src:
                            cloned_video = Video.objects.create(
                                title=v_src.title,
                                description=v_src.description,
                                duration_seconds=v_src.duration_seconds,
                                video_source_type=v_src.video_source_type,
                                status=v_src.status,
                                processing_progress=v_src.processing_progress,
                                original_key=v_src.original_key,
                                r2_object_key=v_src.r2_object_key,
                                hls_manifest_key=v_src.hls_manifest_key,
                                poster_key=v_src.poster_key,
                                sprite_key=v_src.sprite_key,
                                vtt_key=v_src.vtt_key,
                                thumbnail_key=v_src.thumbnail_key,
                                source_width=v_src.source_width,
                                source_height=v_src.source_height,
                                source_fps=v_src.source_fps,
                                file_size=v_src.file_size,
                                renditions=v_src.renditions,
                                youtube_video_id=v_src.youtube_video_id,
                                is_free_preview=v_src.is_free_preview,
                                is_published=v_src.is_published,
                            )
                        Lecture.objects.create(
                            course=target_course or src_lec.course,
                            chapter=target_chapter,
                            lecture_number=src_lec.lecture_number,
                            title=src_lec.title,
                            slug=lec_slug,
                            description=src_lec.description,
                            duration_seconds=src_lec.duration_seconds,
                            is_published=src_lec.is_published,
                            order=src_lec.order,
                            source_lecture=src_lec,
                            video=cloned_video,
                            share_mode='COPY',
                        )

                # Propagate StudyMaterials (both modes reuse same Asset PDF or r2 key, no re-upload)
                for mat in source_chapter.materials.all():
                    StudyMaterial.objects.create(
                        subject=target_subj,
                        chapter=target_chapter,
                        title=mat.title,
                        description=mat.description,
                        material_type=mat.material_type,
                        asset=mat.asset,
                        r2_object_key=mat.r2_object_key,
                        file_size_bytes=mat.file_size_bytes,
                        is_published=mat.is_published,
                    )

                created_chapters.append({
                    'id': str(target_chapter.id),
                    'name': target_chapter.name,
                    'subject_id': str(target_subj.id),
                    'subject_name': target_subj.name,
                    'class_name': target_subj.academic_class.name if target_subj.academic_class else '',
                    'lectures_count': target_chapter.lectures.count(),
                    'mode': mode,
                })

        return Response({
            'success': True,
            'mode': mode,
            'created_count': len(created_chapters),
            'skipped_count': len(skipped_subjects),
            'created_chapters': created_chapters,
            'skipped_subjects': skipped_subjects,
        }, status=status.HTTP_201_CREATED if created_chapters else status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        chapter = self.get_object()
        confirm = request.query_params.get('confirm') == 'true'
        children = chapter.lectures.count() + chapter.dpps.count() + chapter.questions.count()
        if children > 0 and not confirm:
            return Response({
                'error': f"Chapter '{chapter.name}' has {children} associated items (lectures, DPPs, questions). Pass ?confirm=true to delete.",
                'lectures_count': chapter.lectures.count(),
                'dpps_count': chapter.dpps.count(),
                'questions_count': chapter.questions.count(),
            }, status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)


class TopicViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminTopicSerializer
    pagination_class = None
    queryset = Topic.objects.select_related('chapter__subject').all().order_by('order', 'name')
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'slug', 'chapter__name']

    def get_queryset(self):
        qs = super().get_queryset()
        chapter_id = self.request.query_params.get('chapter')
        if chapter_id:
            qs = qs.filter(chapter_id=chapter_id)
        return qs


class LectureViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminLectureSerializer
    pagination_class = AdminPagination
    queryset = Lecture.objects.select_related('course', 'video', 'chapter__subject__academic_class', 'chapter__category__subject').all().order_by('chapter', 'lecture_number')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'chapter__name']

    def get_queryset(self):
        qs = super().get_queryset()
        course_id = self.request.query_params.get('course')
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                qs = qs.filter(
                    Q(course=course) |
                    Q(
                        course__isnull=True,
                        chapter__course_links__course=course,
                    ) |
                    Q(
                        course__isnull=True,
                        chapter__subject__in=course.subjects.all(),
                    ) |
                    Q(
                        course__isnull=True,
                        chapter__subject__academic_class__in=course.classes.all(),
                    )
                ).distinct()
            else:
                qs = qs.none()

        chapter_id = self.request.query_params.get('chapter')
        if chapter_id:
            qs = qs.filter(chapter_id=chapter_id)
        return qs

    def perform_create(self, serializer):
        lec = serializer.save()
        if lec.course_id and lec.chapter_id:
            CourseChapter.objects.get_or_create(course_id=lec.course_id, chapter_id=lec.chapter_id)

    @action(detail=True, methods=['get'])
    def cascade_info(self, request, pk=None):
        lecture = self.get_object()
        return Response({
            'lecture_id': str(lecture.id),
            'lecture_title': lecture.title,
            'videos_count': 1 if lecture.video_id else 0,
        }, status=status.HTTP_200_OK)


class VideoViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminVideoSerializer
    pagination_class = AdminPagination
    queryset = Video.objects.select_related('topic').prefetch_related('assigned_lectures__chapter').all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'assigned_lectures__title', 'youtube_video_id', 'r2_object_key']

    def get_queryset(self):
        qs = super().get_queryset()
        lecture_id = self.request.query_params.get('lecture')
        source_type = self.request.query_params.get('video_source_type')

        if lecture_id:
            qs = qs.filter(assigned_lectures__id=lecture_id)
        if source_type:
            qs = qs.filter(video_source_type=source_type)
        return qs

    @action(detail=True, methods=['get'], url_path='diagnostics')
    def diagnostics(self, request, pk=None):
        video = self.get_object()
        user_id = request.query_params.get('user')
        from apps.content.management.commands.check_video_pipeline import run_video_pipeline_diagnostics
        report = run_video_pipeline_diagnostics(video_id=str(video.id), user_id=user_id)
        return Response(report, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        used_in = serializer.data.get('used_in', [])
        if used_in:
            return Response(
                {
                    'detail': f"Cannot delete video '{instance.title}'. It is currently used in {len(used_in)} course item(s).",
                    'used_in': used_in,
                },
                status=status.HTTP_409_CONFLICT
            )
        return super().destroy(request, *args, **kwargs)


class DPPViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminDPPSerializer
    pagination_class = AdminPagination
    queryset = DPP.objects.select_related('course', 'chapter__subject__academic_class', 'chapter__category__subject').prefetch_related('dpp_questions__question').all().order_by('chapter', 'dpp_number')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'chapter__name']

    def get_queryset(self):
        qs = super().get_queryset()
        course_id = self.request.query_params.get('course')
        if course_id:
            course = Course.objects.filter(id=course_id).first()
            if course:
                qs = qs.filter(
                    Q(course=course) |
                    Q(course__isnull=True, chapter__course_links__course=course) |
                    Q(course__isnull=True, chapter__subject__in=course.subjects.all()) |
                    Q(course__isnull=True, chapter__subject__academic_class__in=course.classes.all())
                ).distinct()
            else:
                qs = qs.none()

        chapter_id = self.request.query_params.get('chapter')
        if chapter_id:
            qs = qs.filter(chapter_id=chapter_id)
        return qs

    def perform_create(self, serializer):
        dpp = serializer.save()
        if dpp.course_id and dpp.chapter_id:
            CourseChapter.objects.get_or_create(course_id=dpp.course_id, chapter_id=dpp.chapter_id)


class TestSeriesAdminViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminTestSeriesSerializer
    pagination_class = AdminPagination
    queryset = TestSeries.objects.select_related('course', 'course_addon').prefetch_related('tests').all().order_by('order', '-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'description', 'course__title']

    def get_queryset(self):
        qs = super().get_queryset()
        course_id = self.request.query_params.get('course') or self.request.query_params.get('course_id')
        if course_id:
            qs = qs.filter(course_id=course_id)
        return qs


class TestViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminTestSerializer
    pagination_class = AdminPagination
    queryset = Test.objects.filter(is_deleted=False).select_related('exam', 'course', 'test_series').prefetch_related('test_questions__question').order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'description']

    def get_queryset(self):
        qs = super().get_queryset()
        test_type = self.request.query_params.get('test_type')
        if test_type:
            qs = qs.filter(test_type=test_type)
        course_id = self.request.query_params.get('course') or self.request.query_params.get('course_id')
        if course_id:
            qs = qs.filter(course_id=course_id)
        series_id = self.request.query_params.get('series') or self.request.query_params.get('test_series')
        if series_id:
            qs = qs.filter(test_series_id=series_id)
        return qs

    @action(detail=True, methods=['post'], url_path='clone')
    def clone_test(self, request, pk=None):
        original = self.get_object()
        new_test = Test.objects.create(
            title=f"Copy of {original.title}",
            description=original.description,
            test_type=original.test_type,
            duration_minutes=original.duration_minutes,
            total_marks=original.total_marks,
            cutoff_score=original.cutoff_score,
            publish_results_immediately=original.publish_results_immediately,
            is_published=False,
            exam=original.exam,
            course=original.course,
        )

        section_map = {}
        for sec in original.sections.all():
            new_sec = TestSection.objects.create(
                test=new_test,
                subject=sec.subject,
                name=sec.name,
                order=sec.order,
                instructions=sec.instructions,
            )
            section_map[sec.id] = new_sec

        for tq in original.test_questions.all():
            TestQuestion.objects.create(
                test=new_test,
                section=section_map.get(tq.section_id),
                question=tq.question,
                order=tq.order,
                positive_marks=tq.positive_marks,
                negative_marks=tq.negative_marks,
            )

        serializer = self.get_serializer(new_test)
        return Response({
            'message': 'Test cloned successfully.',
            'test': serializer.data,
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='add-questions')
    def add_questions(self, request, pk=None):
        test = self.get_object()
        q_ids = request.data.get('question_ids', [])
        if not isinstance(q_ids, list) or not q_ids:
            return Response({'error': 'question_ids list is required.'}, status=status.HTTP_400_BAD_REQUEST)
        pos = request.data.get('positive_marks', 4.0)
        neg = request.data.get('negative_marks', 1.0)
        next_order = (test.test_questions.aggregate(Max('order'))['order__max'] or 0) + 1
        added = 0
        for q_id in q_ids:
            q_obj = Question.objects.filter(id=q_id).first()
            if not q_obj:
                continue
            _, created = TestQuestion.objects.get_or_create(
                test=test,
                question=q_obj,
                defaults={'order': next_order, 'positive_marks': pos, 'negative_marks': neg}
            )
            if created:
                added += 1
                next_order += 1
        return Response({
            'added': added,
            'question_count': test.test_questions.count(),
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='remove-question')
    def remove_question(self, request, pk=None):
        test = self.get_object()
        question_id = request.data.get('question_id')
        if not question_id:
            return Response({'error': 'question_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        deleted, _ = TestQuestion.objects.filter(test=test, question_id=question_id).delete()
        return Response({
            'removed': deleted,
            'question_count': test.test_questions.count(),
        }, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        has_attempts = instance.attempts.exists()
        if has_attempts:
            instance.is_deleted = True
            instance.is_published = False
            instance.deleted_at = timezone.now()
            instance.save(update_fields=['is_deleted', 'is_published', 'deleted_at', 'updated_at'])
            return Response({
                'deleted': True,
                'soft_deleted': True,
                'message': f"Exam '{instance.title}' archived; existing student results and analytics are preserved.",
            }, status=status.HTTP_200_OK)
        return super().destroy(request, *args, **kwargs)


class StudyMaterialViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminStudyMaterialSerializer
    pagination_class = AdminPagination
    queryset = StudyMaterial.objects.select_related('subject', 'chapter').all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'description', 'subject__name', 'chapter__name']

    def get_queryset(self):
        qs = super().get_queryset()
        subject_id = self.request.query_params.get('subject')
        chapter_id = self.request.query_params.get('chapter')
        if subject_id:
            qs = qs.filter(subject_id=subject_id)
        if chapter_id:
            qs = qs.filter(chapter_id=chapter_id)
        return qs


class AnnouncementViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminAnnouncementSerializer
    pagination_class = None
    queryset = Announcement.objects.all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'message']


class DoubtViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminDoubtSerializer
    pagination_class = AdminPagination
    queryset = Doubt.objects.select_related('student', 'subject', 'replied_by').all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'question_text', 'student__email']

    def get_queryset(self):
        qs = super().get_queryset()
        status_filter = self.request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter.upper())
        return qs

    @action(detail=True, methods=['post'])
    def reply(self, request, pk=None):
        doubt = self.get_object()
        reply_text = request.data.get('reply_text', '').strip()
        if not reply_text:
            return Response({'error': 'reply_text is required'}, status=status.HTTP_400_BAD_REQUEST)

        doubt.reply_text = reply_text
        doubt.replied_by = request.user
        doubt.replied_at = timezone.now()
        doubt.status = Doubt.Status.RESOLVED
        doubt.save()

        return Response(AdminDoubtSerializer(doubt).data, status=status.HTTP_200_OK)


class StudentPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'page_size'
    max_page_size = 100


class StudentViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminStudentSerializer
    pagination_class = StudentPagination

    def get_queryset(self):
        return get_students_queryset(self.request.query_params)

    @action(detail=False, methods=['get'], url_path='export-preview')
    def export_preview(self, request):
        from .student_export import STUDENT_EXPORT_COLUMNS, build_preview_row

        qs = self.get_queryset().order_by('student_profile__student_code', 'date_joined')
        page = self.paginate_queryset(qs)
        items = page if page is not None else list(qs[:25])
        columns = [{'key': key, 'label': label, 'kind': kind} for key, label, kind in STUDENT_EXPORT_COLUMNS]
        rows = [build_preview_row(u) for u in items]
        if page is not None:
            resp = self.get_paginated_response(rows)
            resp.data['columns'] = columns
            return resp
        return Response({'columns': columns, 'results': rows, 'count': len(rows)})

    @action(detail=False, methods=['get'], url_path='export')
    def export_students(self, request):
        from django.http import HttpResponse, StreamingHttpResponse
        from django.utils import timezone
        from .student_export import generate_students_xlsx_bytes, iter_students_csv_chunks

        fmt = (request.query_params.get('file_format') or request.query_params.get('fmt') or 'xlsx').strip().lower()
        group_by_class = (request.query_params.get('group_by_class') or '').strip().lower() in ('1', 'true', 'yes')
        qs = self.get_queryset().order_by('student_profile__student_code', 'date_joined')
        stamp = timezone.now().strftime('%Y%m%d_%H%M%S')

        if fmt == 'csv':
            response = StreamingHttpResponse(
                iter_students_csv_chunks(qs),
                content_type='text/csv; charset=utf-8',
            )
            response['Content-Disposition'] = f'attachment; filename="students_{stamp}.csv"'
            return response

        xlsx_bytes = generate_students_xlsx_bytes(qs, group_by_class=group_by_class)
        response = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="students_{stamp}.xlsx"'
        return response

    def retrieve(self, request, pk=None):
        student = self.get_object()
        return Response(build_student_overview(student), status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='toggle-block')
    def toggle_block(self, request, pk=None):
        student = self.get_object()
        reason = str(request.data.get('reason', '') or '')[:255]
        res = perform_student_action(request.user, student, 'toggle_block', reason=reason)
        return Response(res, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='toggle-status')
    def toggle_status(self, request, pk=None):
        return self.toggle_block(request, pk=pk)

    @action(detail=True, methods=['post'], url_path='force-logout')
    def force_logout(self, request, pk=None):
        student = self.get_object()
        reason = str(request.data.get('reason', '') or '')[:255]
        res = perform_student_action(request.user, student, 'force_logout', reason=reason)
        return Response(res, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        student = self.get_object()
        new_password = request.data.get('new_password', '').strip()
        if len(new_password) < 6:
            return Response({'error': 'Password must be at least 6 characters.'}, status=status.HTTP_400_BAD_REQUEST)

        student.set_password(new_password)
        student.save()
        return Response({'message': 'Password reset successfully.'}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='enroll')
    def enroll_course(self, request, pk=None):
        student = self.get_object()
        course_id = request.data.get('course_id')
        try:
            res = perform_student_action(request.user, student, 'enroll', course_id=course_id)
        except (Course.DoesNotExist, ValueError, TypeError):
            return Response({'error': 'Valid course_id is required.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(res, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='unenroll')
    def unenroll_course(self, request, pk=None):
        student = self.get_object()
        course_id = request.data.get('course_id')
        res = perform_student_action(request.user, student, 'unenroll', course_id=course_id)
        return Response(res, status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='courses')
    def student_courses(self, request, pk=None):
        student = self.get_object()
        return Response(build_student_courses(student), status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='progress')
    def student_progress(self, request, pk=None):
        student = self.get_object()
        from .student_services import build_student_progress
        return Response(build_student_progress(student), status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='exams')
    def student_exams(self, request, pk=None):
        student = self.get_object()
        from .student_services import build_student_exams
        return Response(build_student_exams(student), status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='payments')
    def student_payments(self, request, pk=None):
        student = self.get_object()
        from .student_services import build_student_payments
        return Response(build_student_payments(student), status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='activity')
    def student_activity(self, request, pk=None):
        student = self.get_object()
        from .student_services import build_student_activity
        return Response(build_student_activity(student), status=status.HTTP_200_OK)


class ScheduleEventViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminScheduleEventSerializer
    pagination_class = AdminPagination
    queryset = ScheduleEvent.objects.select_related('course', 'student', 'subject', 'chapter', 'test', 'dpp', 'lecture', 'recording_video').all().order_by('-start_time')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'description', 'course__title', 'student__email', 'subject__name']

    def get_queryset(self):
        qs = super().get_queryset()
        course_id = self.request.query_params.get('course')
        student_id = self.request.query_params.get('student')
        if course_id:
            qs = qs.filter(course_id=course_id)
        if student_id:
            qs = qs.filter(student_id=student_id)
        return qs

    def perform_create(self, serializer):
        event = serializer.save()
        self._auto_link_event(event)

    def perform_update(self, serializer):
        event = serializer.save()
        self._auto_link_event(event)

    @action(detail=True, methods=['post'], url_path='attach-recording')
    def attach_recording(self, request, pk=None):
        event = self.get_object()
        video_id = request.data.get('video_id')
        if not video_id:
            event.recording_video = None
            event.save(update_fields=['recording_video'])
            return Response({'status': 'Recording detached', 'recording_video': None})
        try:
            video = Video.objects.get(id=video_id)
        except (Video.DoesNotExist, ValueError):
            return Response({'detail': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)
        event.recording_video = video
        event.save(update_fields=['recording_video'])
        return Response({
            'status': 'Recording attached',
            'recording_video': str(video.id),
            'recording_video_title': video.title
        })

    def _auto_link_event(self, event):
        updated = False
        if event.event_type == ScheduleEvent.EventType.EXAM and event.test and not event.link:
            event.link = '/tests'
            updated = True
        elif event.event_type == ScheduleEvent.EventType.PRACTICE_DEADLINE and event.dpp and not event.link:
            event.link = '/practice'
            updated = True
        elif event.event_type == ScheduleEvent.EventType.RECORDED_CLASS and event.lecture and not event.link:
            event.link = '/learn'
            updated = True
        if updated:
            event.save()


class NotificationViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminNotificationSerializer
    pagination_class = AdminPagination
    queryset = Notification.objects.all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'message', 'user__email']


class TestAnalyticsViewSet(viewsets.ViewSet):
    """
    Administrative analytics for Tests:
    - Test-level summaries (attempts count, highest/lowest/avg score, pass rate)
    - Question-level distractor analysis & anomaly detection (flagging questions where toppers failed)
    - Aggregate weak chapters
    - Student roster per test with export to CSV
    """
    permission_classes = [IsAdminRole]

    def list(self, request):
        tests = Test.objects.all().order_by('-created_at')
        data = []
        for t in tests:
            submitted = t.attempts.filter(
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            )
            count = submitted.count()
            scores = [float(a.score) for a in submitted]
            times = [a.time_taken_seconds for a in submitted]
            pass_count = sum(1 for s in scores if s >= float(t.cutoff_score)) if t.cutoff_score > 0 else count

            data.append({
                'id': str(t.id),
                'title': t.title,
                'test_type': t.test_type,
                'total_marks': t.total_marks,
                'duration_minutes': t.duration_minutes,
                'cutoff_score': float(t.cutoff_score),
                'is_published': t.is_published,
                'publish_results_immediately': t.publish_results_immediately,
                'start_time': t.start_time,
                'end_time': t.end_time,
                'attempts_count': count,
                'highest_score': max(scores) if scores else None,
                'lowest_score': min(scores) if scores else None,
                'avg_score': round(sum(scores) / count, 1) if count > 0 else None,
                'avg_time_seconds': round(sum(times) / count, 1) if count > 0 else None,
                'pass_count': pass_count,
                'pass_percentage': round(pass_count / count * 100, 1) if count > 0 else 0.0,
            })
        return Response(data, status=status.HTTP_200_OK)

    def retrieve(self, request, pk=None):
        test = Test.objects.filter(id=pk).prefetch_related('test_questions__question').first()
        if not test:
            return Response({'error': 'Test not found'}, status=status.HTTP_404_NOT_FOUND)

        submitted_attempts = list(
            test.attempts.filter(
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            ).select_related('user').order_by('-score', 'time_taken_seconds')
        )

        count = len(submitted_attempts)
        scores = [float(a.score) for a in submitted_attempts]
        times = [a.time_taken_seconds for a in submitted_attempts]
        cutoff = float(test.cutoff_score)
        pass_count = sum(1 for s in scores if s >= cutoff) if cutoff > 0 else count

        # Top 25% students for anomaly detection
        topper_threshold_idx = max(1, count // 4)
        topper_attempt_ids = set(a.id for a in submitted_attempts[:topper_threshold_idx])

        # Question analytics
        test_questions = test.test_questions.select_related(
            'question', 'question__subject', 'question__chapter'
        ).prefetch_related('question__options').order_by('order')

        question_stats = []
        weak_chapter_map = {}

        for tq in test_questions:
            q = tq.question
            logs = list(
                QuestionAttemptLog.objects.filter(
                    attempt__test=test,
                    question=q,
                    attempt__status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
                )
            )

            q_attempts = len(logs)
            q_correct = sum(1 for l in logs if l.is_correct)
            q_accuracy = round(q_correct / q_attempts * 100, 1) if q_attempts > 0 else 0.0
            q_avg_time = round(sum(l.time_spent_seconds for l in logs) / q_attempts, 1) if q_attempts > 0 else 0.0

            # Distractor Analysis (most picked wrong option)
            wrong_picks = {}
            for l in logs:
                if not l.is_correct and l.selected_answer:
                    wrong_picks[l.selected_answer] = wrong_picks.get(l.selected_answer, 0) + 1

            most_picked_option_text = None
            if wrong_picks:
                most_picked_id = max(wrong_picks, key=wrong_picks.get)
                # Find option text
                for opt in q.options.all():
                    if str(opt.id) == most_picked_id or opt.option_text == most_picked_id:
                        most_picked_option_text = f"{opt.option_text} ({wrong_picks[most_picked_id]} students)"
                        break

            # Anomaly Detection: Did top performers fail this question while class did not, or is accuracy < 15%?
            topper_correct_count = sum(1 for l in logs if l.attempt_id in topper_attempt_ids and l.is_correct)
            topper_acc = round(topper_correct_count / max(1, len(topper_attempt_ids)) * 100, 1) if topper_attempt_ids else 0.0
            is_anomaly = (topper_acc < 25.0 and q_attempts >= 2) or (q_accuracy < 15.0 and q_attempts >= 3)

            stat_item = {
                'question_id': str(q.id),
                'order': tq.order,
                'question_text': q.question_text[:120] + '...',
                'difficulty': q.difficulty,
                'subject_name': q.subject.name if q.subject else '',
                'chapter_name': q.chapter.name if q.chapter else '',
                'positive_marks': float(tq.positive_marks),
                'negative_marks': float(tq.negative_marks),
                'total_attempts': q_attempts,
                'correct_count': q_correct,
                'accuracy': q_accuracy,
                'avg_time_seconds': q_avg_time,
                'most_common_wrong_pick': most_picked_option_text,
                'is_flagged_anomaly': is_anomaly,
            }
            question_stats.append(stat_item)

            # Aggregate weak chapters
            if q.chapter:
                chap_id = str(q.chapter.id)
                if chap_id not in weak_chapter_map:
                    weak_chapter_map[chap_id] = {
                        'chapter_id': chap_id,
                        'chapter_name': q.chapter.name,
                        'subject_name': q.chapter.category.subject.name if q.chapter.category and q.chapter.category.subject else '',
                        'total_questions': 0,
                        'correct_count': 0,
                    }
                weak_chapter_map[chap_id]['total_questions'] += q_attempts
                weak_chapter_map[chap_id]['correct_count'] += q_correct

        # Aggregate weak chapters
        top_weak_chapters = []
        for bc in weak_chapter_map.values():
            tot = bc['total_questions']
            acc = round(bc['correct_count'] / tot * 100, 1) if tot > 0 else 0.0
            bc['accuracy'] = acc
            top_weak_chapters.append(bc)
        top_weak_chapters.sort(key=lambda x: x['accuracy'])

        # Toughest & Easiest questions
        toughest_questions = sorted([q for q in question_stats if q['total_attempts'] > 0], key=lambda x: x['accuracy'])[:5]
        easiest_questions = sorted([q for q in question_stats if q['total_attempts'] > 0], key=lambda x: -x['accuracy'])[:5]

        # Student roster
        roster = [
            {
                'attempt_id': str(a.id),
                'student_id': str(a.user.id),
                'student_name': f"{a.user.first_name} {a.user.last_name}".strip() or a.user.username,
                'student_email': a.user.email,
                'score': float(a.score),
                'total_marks': test.total_marks,
                'rank': a.rank,
                'percentile': float(a.percentile) if a.percentile is not None else None,
                'accuracy': float(a.accuracy_percentage),
                'time_taken_seconds': a.time_taken_seconds,
                'status': a.status,
                'submitted_at': a.submitted_at,
            }
            for a in submitted_attempts
        ]

        return Response({
            'test': {
                'id': str(test.id),
                'title': test.title,
                'test_type': test.test_type,
                'total_marks': test.total_marks,
                'duration_minutes': test.duration_minutes,
                'cutoff_score': cutoff,
                'is_published': test.is_published,
                'publish_results_immediately': test.publish_results_immediately,
            },
            'overview': {
                'attempts_count': count,
                'highest_score': max(scores) if scores else None,
                'lowest_score': min(scores) if scores else None,
                'avg_score': round(sum(scores) / count, 1) if count > 0 else None,
                'avg_time_seconds': round(sum(times) / count, 1) if count > 0 else None,
                'pass_count': pass_count,
                'pass_percentage': round(pass_count / count * 100, 1) if count > 0 else 0.0,
            },
            'question_stats': question_stats,
            'toughest_questions': toughest_questions,
            'easiest_questions': easiest_questions,
            'weak_chapters': top_weak_chapters[:5],
            'student_roster': roster,
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='export')
    def export_csv(self, request, pk=None):
        test = Test.objects.filter(id=pk).first()
        if not test:
            return Response({'error': 'Test not found'}, status=status.HTTP_404_NOT_FOUND)

        submitted_attempts = test.attempts.filter(
            status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
        ).select_related('user').order_by('-score', 'time_taken_seconds')

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="test_{test.id}_results.csv"'

        writer = csv.writer(response)
        writer.writerow(['Rank', 'Student Name', 'Email', 'Score', 'Total Marks', 'Accuracy (%)', 'Time (Seconds)', 'Status', 'Submitted At'])

        for att in submitted_attempts:
            name = f"{att.user.first_name} {att.user.last_name}".strip() or att.user.username
            writer.writerow([
                att.rank or '',
                name,
                att.user.email,
                att.score,
                test.total_marks,
                att.accuracy_percentage,
                att.time_taken_seconds,
                att.status,
                att.submitted_at.strftime('%Y-%m-%d %H:%M:%S') if att.submitted_at else '',
            ])

        return response


class RankPredictorViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = AdminRankPredictorSerializer
    pagination_class = None
    queryset = RankPredictor.objects.all().order_by('-min_marks')


class SettingsViewSet(viewsets.ViewSet):
    """
    Manages analysis settings (ideal time per difficulty, quick/wasted thresholds,
    time-slot size, percentile bands, comparative minimum attempts) and rank predictor table.
    """
    permission_classes = [IsAdminRole]

    def list(self, request):
        settings = AnalysisSettings.get_settings()
        predictors = list(RankPredictor.objects.all().order_by('-min_marks').values())
        return Response({
            'analysis_settings': {
                'id': settings.id,
                'name': settings.name,
                'easy_ideal_time': settings.easy_ideal_time,
                'moderate_ideal_time': settings.moderate_ideal_time,
                'tough_ideal_time': settings.tough_ideal_time,
                'quick_wasted_threshold_percent': settings.quick_wasted_threshold_percent,
                'time_slot_minutes': settings.time_slot_minutes,
                'percentile_band_1': settings.percentile_band_1,
                'percentile_band_2': settings.percentile_band_2,
                'comparative_min_attempts': settings.comparative_min_attempts,
                'show_solutions_after_window': settings.show_solutions_after_window,
            },
            'rank_predictor_table': predictors,
        }, status=status.HTTP_200_OK)

    def create(self, request):
        settings = AnalysisSettings.get_settings()
        data = request.data.get('analysis_settings', request.data)
        for field in [
            'easy_ideal_time', 'moderate_ideal_time', 'tough_ideal_time',
            'quick_wasted_threshold_percent', 'time_slot_minutes',
            'percentile_band_1', 'percentile_band_2', 'comparative_min_attempts',
            'show_solutions_after_window'
        ]:
            if field in data:
                setattr(settings, field, data[field])
        settings.save()
        return Response({
            'message': 'Settings saved successfully.',
            'analysis_settings': {
                'easy_ideal_time': settings.easy_ideal_time,
                'moderate_ideal_time': settings.moderate_ideal_time,
                'tough_ideal_time': settings.tough_ideal_time,
                'quick_wasted_threshold_percent': settings.quick_wasted_threshold_percent,
                'time_slot_minutes': settings.time_slot_minutes,
                'percentile_band_1': settings.percentile_band_1,
                'percentile_band_2': settings.percentile_band_2,
                'comparative_min_attempts': settings.comparative_min_attempts,
                'show_solutions_after_window': settings.show_solutions_after_window,
            }
        }, status=status.HTTP_200_OK)


class AdminUserViewSet(viewsets.ModelViewSet):
    """
    CRUD for admin and instructor accounts.
    """
    permission_classes = [IsAdminRole]
    pagination_class = AdminPagination
    queryset = User.objects.filter(role__in=[User.Role.ADMIN, User.Role.INSTRUCTOR]).order_by('-date_joined')
    serializer_class = UserSerializer

    def create(self, request, *args, **kwargs):
        data = request.data
        role = data.get('role', User.Role.INSTRUCTOR)
        if role not in [User.Role.ADMIN, User.Role.INSTRUCTOR]:
            return Response({'error': 'Role must be ADMIN or INSTRUCTOR.'}, status=status.HTTP_400_BAD_REQUEST)

        email = data.get('email', '').strip().lower()
        password = data.get('password')
        if not email or not password:
            return Response({'error': 'Email and password are required.'}, status=status.HTTP_400_BAD_REQUEST)

        if User.objects.filter(email=email).exists():
            return Response({'error': 'User with this email already exists.'}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.create(
            email=email,
            username=email,
            first_name=data.get('first_name', ''),
            last_name=data.get('last_name', ''),
            role=role,
            is_staff=True if role == User.Role.ADMIN else False,
            is_verified=True,
        )
        user.set_password(password)
        user.save()

        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class LandingBannerViewSet(viewsets.ModelViewSet):
    """
    Admin CRUD for landing page promotional banners with multipart image upload support.
    """
    permission_classes = [IsAdminRole]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    serializer_class = AdminLandingBannerSerializer
    pagination_class = None
    queryset = LandingBanner.objects.all().order_by('order', '-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'caption']


class LandingBannerSettingsView(APIView):
    """
    Admin GET/PUT endpoint for landing banner display settings (display_count).
    """
    permission_classes = [IsAdminRole]

    def get(self, request):
        settings_obj = LandingBannerSettings.load()
        return Response({'display_count': settings_obj.display_count}, status=status.HTTP_200_OK)

    def put(self, request):
        return self._update(request)

    def patch(self, request):
        return self._update(request)

    def _update(self, request):
        settings_obj = LandingBannerSettings.load()
        display_count = request.data.get('display_count')
        try:
            val = int(display_count)
            if val not in [1, 2]:
                return Response({'error': 'display_count must be 1 or 2.'}, status=status.HTTP_400_BAD_REQUEST)
            settings_obj.display_count = val
            settings_obj.save()
            return Response({'display_count': settings_obj.display_count}, status=status.HTTP_200_OK)
        except (ValueError, TypeError):
            return Response({'error': 'A valid integer (1 or 2) is required.'}, status=status.HTTP_400_BAD_REQUEST)


class AssetUploadInitView(APIView):
    """
    POST /api/admin-panel/assets/init/
    Initiates single-file asset upload (PDF or Image) to Cloudflare R2.
    Checks SHA-256 for instant deduplication.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        filename = str(request.data.get('filename', '')).strip()
        content_type = str(request.data.get('content_type', '')).strip().lower()
        kind = str(request.data.get('kind', 'PDF')).strip().upper()
        sha256 = str(request.data.get('sha256', '')).strip().lower()
        size_bytes = request.data.get('size_bytes')

        if not filename:
            return Response({'error': 'filename is required'}, status=status.HTTP_400_BAD_REQUEST)
        if kind not in ['PDF', 'IMAGE']:
            return Response({'error': 'kind must be PDF or IMAGE'}, status=status.HTTP_400_BAD_REQUEST)
        if not sha256 or len(sha256) != 64 or not re.match(r'^[0-9a-f]{64}$', sha256):
            return Response({'error': 'Valid 64-character hex sha256 is required'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            size_bytes = int(size_bytes)
            if size_bytes <= 0:
                raise ValueError()
        except (TypeError, ValueError):
            return Response({'error': 'size_bytes must be a positive integer'}, status=status.HTTP_400_BAD_REQUEST)

        # Validate content_type, extension, and size limit (no silent extension rewrites)
        ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
        if kind == 'PDF':
            if content_type != 'application/pdf' or ext != 'pdf':
                return Response(
                    {'error': 'PDF assets must have .pdf extension and content_type application/pdf.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            max_size = getattr(settings, 'ASSET_MAX_PDF_MB', 50) * 1024 * 1024
            if size_bytes > max_size:
                return Response(
                    {'error': f'PDF file exceeds maximum allowed size of {getattr(settings, "ASSET_MAX_PDF_MB", 50)} MB.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        elif kind == 'IMAGE':
            allowed_image_exts = {'jpg', 'jpeg', 'png', 'webp'}
            allowed_image_mimes = {'image/jpeg', 'image/jpg', 'image/png', 'image/webp'}
            if content_type not in allowed_image_mimes or ext not in allowed_image_exts:
                return Response(
                    {'error': 'Unsupported image format. Allowed formats: jpg, jpeg, png, webp.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            max_size = 5 * 1024 * 1024  # Max 5 MB
            if size_bytes > max_size:
                return Response({'error': 'Image exceeds maximum allowed size of 5 MB.'}, status=status.HTTP_400_BAD_REQUEST)

        # Deduplication check
        existing = Asset.objects.filter(kind=kind, sha256=sha256).first()
        if existing:
            return Response({
                'reused': True,
                'asset_id': str(existing.id),
                'asset': AdminAssetSerializer(existing).data
            }, status=status.HTTP_200_OK)

        clean_name = slugify(filename.rsplit('.', 1)[0]) or ('pdf_file' if kind == 'PDF' else 'image_file')
        key = f"assets/{kind.lower()}/{uuid.uuid4().hex}_{clean_name}.{ext}"

        public_bucket = getattr(settings, 'R2_PUBLIC_BUCKET_NAME', '') or storage_service.provider.public_bucket_name or storage_service.provider.bucket_name
        target_bucket = public_bucket if kind == 'IMAGE' else storage_service.provider.bucket_name

        upload_url = storage_service.provider.generate_presigned_url(
            key,
            expiration=900,
            client_method='put_object',
            bucket=target_bucket,
            content_type=content_type,
        )
        if not upload_url:
            if getattr(settings, 'TESTING', False):
                upload_url = f"https://mock-r2.adepteduverse.local/{key}?signed=1"
            else:
                return Response(
                    {'error': 'File storage (R2) is not configured on the server.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

        from django.core.cache import cache
        cache.set(
            f"asset_upload_session:{key}",
            {
                'admin_id': str(request.user.id),
                'bucket': target_bucket,
                'kind': kind,
                'content_type': content_type,
                'max_size': max_size,
            },
            timeout=3600,
        )

        return Response({
            'reused': False,
            'key': key,
            'kind': kind,
            'upload_url': upload_url,
        }, status=status.HTTP_200_OK)


class AssetUploadCompleteView(APIView):
    """
    POST /api/admin-panel/assets/complete/
    Finalizes the uploaded asset after verifying object metadata on R2.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        key = str(request.data.get('key', '')).strip()
        original_filename = str(request.data.get('original_filename', '')).strip()
        content_type = str(request.data.get('content_type', '')).strip().lower()
        kind = str(request.data.get('kind', 'PDF')).strip().upper()
        sha256 = str(request.data.get('sha256', '')).strip().lower()
        size_bytes = request.data.get('size_bytes')

        if not key or not original_filename:
            return Response({'error': 'key and original_filename are required'}, status=status.HTTP_400_BAD_REQUEST)
        if kind not in ['PDF', 'IMAGE']:
            return Response({'error': 'kind must be PDF or IMAGE'}, status=status.HTTP_400_BAD_REQUEST)
        if not sha256 or len(sha256) != 64:
            return Response({'error': 'Valid sha256 is required'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            size_bytes = int(size_bytes)
        except (TypeError, ValueError):
            return Response({'error': 'size_bytes must be an integer'}, status=status.HTTP_400_BAD_REQUEST)

        existing = Asset.objects.filter(kind=kind, sha256=sha256).first()
        if existing:
            return Response(AdminAssetSerializer(existing).data, status=status.HTTP_200_OK)

        from django.core.cache import cache
        session = cache.get(f"asset_upload_session:{key}") or {}
        public_bucket = getattr(settings, 'R2_PUBLIC_BUCKET_NAME', '') or storage_service.provider.public_bucket_name or storage_service.provider.bucket_name
        target_bucket = session.get('bucket') or (public_bucket if kind == 'IMAGE' else storage_service.provider.bucket_name)
        max_size = session.get('max_size') or ((5 * 1024 * 1024) if kind == 'IMAGE' else (getattr(settings, 'ASSET_MAX_PDF_MB', 50) * 1024 * 1024))

        # Finalize verification against R2 when configured or outside unit-test mock mode
        if storage_service.provider.is_configured or not getattr(settings, 'TESTING', False):
            meta = storage_service.provider.head_object(key, bucket=target_bucket)
            if not meta:
                return Response(
                    {'error': 'Uploaded object not found on storage.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            actual_size = int(meta.get('ContentLength', 0) or 0)
            actual_ct = str(meta.get('ContentType', '')).split(';', 1)[0].strip().lower()
            norm_expected = 'image/jpeg' if content_type == 'image/jpg' else content_type
            norm_actual = 'image/jpeg' if actual_ct == 'image/jpg' else actual_ct
            if actual_size <= 0 or actual_size > max_size or (norm_expected and norm_actual != norm_expected):
                storage_service.delete_object(key, bucket=target_bucket)
                cache.delete(f"asset_upload_session:{key}")
                return Response(
                    {'error': 'Uploaded file failed size or Content-Type verification and was removed.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        asset = Asset.objects.create(
            kind=kind,
            r2_key=key,
            original_filename=original_filename,
            size_bytes=size_bytes,
            content_type=content_type,
            sha256=sha256,
            uploaded_by=request.user
        )
        cache.delete(f"asset_upload_session:{key}")
        return Response(AdminAssetSerializer(asset).data, status=status.HTTP_201_CREATED)


class AssetUploadAbortView(APIView):
    """
    POST /api/admin-panel/assets/abort/
    Purges an uncommitted R2 object when an upload is cancelled by the admin who initiated it.
    Refuses (409) if the key is already committed as an Asset or referenced by any model.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        key = str(request.data.get('key', '')).strip()
        if not key or not key.startswith('assets/'):
            return Response({'error': 'Valid asset key is required.'}, status=status.HTTP_400_BAD_REQUEST)

        from apps.books.models import BookProduct
        if (
            Asset.objects.filter(r2_key=key).exists()
            or BookProduct.objects.filter(Q(cover_image__icontains=key) | Q(pdf_key=key)).exists()
            or Video.objects.filter(Q(original_key=key) | Q(thumbnail_key=key) | Q(poster_key=key)).exists()
            or Course.objects.filter(Q(thumbnail_url__icontains=key) | Q(image__icontains=key)).exists()
        ):
            return Response(
                {'error': 'Cannot abort upload: key is already committed or referenced.'},
                status=status.HTTP_409_CONFLICT,
            )

        from django.core.cache import cache
        session_cache_key = f"asset_upload_session:{key}"
        session = cache.get(session_cache_key)
        if not session or str(session.get('admin_id')) != str(request.user.id):
            return Response(
                {'error': 'You can only abort an active upload session you initiated.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        target_bucket = session.get('bucket')
        storage_service.delete_object(key, bucket=target_bucket)
        cache.delete(session_cache_key)
        return Response({'status': 'aborted'}, status=status.HTTP_200_OK)


class AssetViewSet(viewsets.ModelViewSet):
    """
    CRUD for Assets with conflict safeguards on deletion.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]
    serializer_class = AdminAssetSerializer
    pagination_class = AdminPagination
    queryset = Asset.objects.all().order_by('-created_at')
    filter_backends = [filters.SearchFilter]
    search_fields = ['original_filename', 'r2_key', 'sha256']

    def get_queryset(self):
        qs = super().get_queryset()
        kind = self.request.query_params.get('kind')
        if kind:
            qs = qs.filter(kind=kind.upper())
        return qs

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        used_in = serializer.data.get('used_in', [])
        if used_in:
            return Response(
                {
                    'detail': f"Cannot delete asset '{instance.original_filename}'. It is currently used in {len(used_in)} item(s).",
                    'used_in': used_in,
                },
                status=status.HTTP_409_CONFLICT
            )
        r2_key = instance.r2_key
        response = super().destroy(request, *args, **kwargs)
        other_assets = Asset.objects.filter(r2_key=r2_key).exists()
        if not other_assets:
            try:
                storage_service.delete_object(r2_key)
            except Exception as e:
                logger.warning(f"Failed to delete R2 object {r2_key}: {e}")
        return response


class StorageStatusView(APIView):
    """
    GET /api/admin-panel/storage-status/ (and /api/admin/storage-status/)
    Admin-only diagnostic endpoint reporting Cloudflare R2 credentials configuration
    and reachability of both private and public buckets.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        from storage.service import storage_service
        data = storage_service.provider.get_storage_status()
        return Response(data, status=status.HTTP_200_OK)



