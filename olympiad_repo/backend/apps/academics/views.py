from django.core.exceptions import ValidationError
from django.db import IntegrityError, models
from django.db.models import Prefetch
from rest_framework import generics, permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    Exam, AcademicClass, Subject, Course, CourseChapter, CourseFeature, CourseAddon,
    Category, Chapter, Topic, Lecture, Enrollment
)
from .serializers import (
    AcademicClassSerializer, SubjectSerializer, CourseSerializer,
    ChapterSerializer, LectureSerializer, EnrollmentSerializer
)


class CoursePagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class CourseListView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = CourseSerializer
    pagination_class = CoursePagination

    def get_queryset(self):
        qs = Course.objects.filter(is_published=True).select_related(
            'exam', 'category'
        ).prefetch_related(
            'classes',
            'subjects__academic_class',
            Prefetch(
                'course_features',
                queryset=CourseFeature.objects.all().order_by('order')
            ),
            Prefetch(
                'category__features',
                queryset=CourseFeature.objects.all().order_by('order')
            ),
            Prefetch(
                'addons',
                queryset=CourseAddon.objects.filter(is_published=True).order_by('order', 'price')
            )
        ).order_by('display_order', 'title')

        return qs

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user
        if user and user.is_authenticated:
            # Prefetch active enrolled course IDs once for all serialized courses
            context['enrolled_course_ids'] = set(
                Enrollment.objects.filter(user=user, status='ACTIVE').values_list('course_id', flat=True)
            )
        else:
            context['enrolled_course_ids'] = set()
        return context

class CourseDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = CourseSerializer

    def get_queryset(self):
        user = self.request.user
        is_admin = user.is_authenticated and (getattr(user, 'role', '') == 'ADMIN' or user.is_staff or user.is_superuser)
        base_qs = Course.objects.select_related(
            'exam', 'category'
        ).prefetch_related('classes', 'subjects__academic_class', 'course_features', 'category__features', 'addons')
        if is_admin:
            return base_qs.all().order_by('display_order', 'title')
        return base_qs.filter(is_published=True).order_by('display_order', 'title')

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user
        if user and user.is_authenticated:
            context['enrolled_course_ids'] = set(
                Enrollment.objects.filter(user=user, status='ACTIVE').values_list('course_id', flat=True)
            )
        else:
            context['enrolled_course_ids'] = set()
        return context

    def get_object(self):
        queryset = self.filter_queryset(self.get_queryset())
        lookup_url_kwarg = self.lookup_url_kwarg or self.lookup_field
        filter_value = self.kwargs.get(lookup_url_kwarg, self.kwargs.get('pk'))
        import uuid
        try:
            uuid.UUID(str(filter_value))
            obj = generics.get_object_or_404(queryset, id=filter_value)
        except (ValueError, AttributeError):
            obj = generics.get_object_or_404(queryset, slug=filter_value)
        self.check_object_permissions(self.request, obj)
        return obj

class CourseClassesView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk):
        user = request.user
        is_admin = user.is_authenticated and (getattr(user, 'role', '') == 'ADMIN' or user.is_staff or user.is_superuser)
        try:
            qs = Course.objects.all() if is_admin else Course.objects.filter(is_published=True)
            import uuid
            try:
                uuid.UUID(str(pk))
                course = qs.get(pk=pk)
            except (ValueError, AttributeError):
                course = qs.get(slug=pk)
            classes = course.classes.all().order_by('order', 'name')
            serializer = AcademicClassSerializer(classes, many=True)
            return Response(serializer.data)
        except Course.DoesNotExist:
            return Response({'error': 'Course not found'}, status=status.HTTP_404_NOT_FOUND)

class AcademicClassListView(generics.ListAPIView):
    serializer_class = AcademicClassSerializer
    queryset = AcademicClass.objects.all().order_by('order', 'name')
    pagination_class = None

class SubjectListView(generics.ListAPIView):
    serializer_class = SubjectSerializer
    pagination_class = None

    def get_queryset(self):
        course_id = self.request.query_params.get('course')
        if course_id:
            user = self.request.user
            if not user or not user.is_authenticated:
                from rest_framework.exceptions import NotAuthenticated
                raise NotAuthenticated()

            is_admin = getattr(user, 'role', '') == 'ADMIN' or user.is_staff or user.is_superuser
            if not is_admin:
                is_enrolled = Enrollment.objects.filter(
                    user=user,
                    course_id=course_id,
                    status='ACTIVE'
                ).exists()
                if not is_enrolled:
                    from rest_framework.exceptions import PermissionDenied
                    raise PermissionDenied("You are not actively enrolled in this course.")

            try:
                course = Course.objects.get(id=course_id)
                if course.subjects.exists():
                    return course.subjects.select_related('academic_class').order_by('order', 'name')
                return Subject.objects.filter(academic_class__in=course.classes.all()).select_related('academic_class').order_by('order', 'name')
            except (Course.DoesNotExist, ValueError):
                return Subject.objects.none()

        return Subject.objects.select_related('academic_class').all().order_by('order', 'name')

class ClassSubjectsView(APIView):
    def get(self, request, pk):
        course_param = request.query_params.get('course') or request.query_params.get('course_id')
        if course_param:
            course = Course.objects.filter(models.Q(id=course_param) | models.Q(slug=course_param)).first()
            if course:
                user = request.user
                if not user or not user.is_authenticated:
                    from rest_framework.exceptions import NotAuthenticated
                    raise NotAuthenticated()
                is_admin = getattr(user, 'role', '') == 'ADMIN' or user.is_staff or user.is_superuser
                if not is_admin and not Enrollment.objects.filter(user=user, course=course, status='ACTIVE').exists():
                    from rest_framework.exceptions import PermissionDenied
                    raise PermissionDenied("You are not actively enrolled in this course.")
        subjects = Subject.objects.filter(
            models.Q(academic_class_id=pk) |
            models.Q(academic_class__code=pk) |
            models.Q(academic_class__slug=pk)
        ).order_by('order', 'name')
        return Response(SubjectSerializer(subjects, many=True).data)

class SubjectChaptersView(APIView):
    def get(self, request, pk):
        class_param = request.query_params.get('class', None) or request.query_params.get('class_id', None) or request.query_params.get('class_slug', None)
        course_param = request.query_params.get('course', None) or request.query_params.get('course_id', None)

        course = None
        if course_param:
            try:
                course = Course.objects.filter(models.Q(id=course_param) | models.Q(slug=course_param)).first()
            except (ValidationError, ValueError):
                course = Course.objects.filter(slug=course_param).first()
            if not course:
                return Response({'error': 'Course not found'}, status=status.HTTP_404_NOT_FOUND)
            user = request.user
            if not user or not user.is_authenticated:
                from rest_framework.exceptions import NotAuthenticated
                raise NotAuthenticated()
            is_admin = getattr(user, 'role', '') == 'ADMIN' or user.is_staff or user.is_superuser
            if not is_admin:
                is_enrolled = Enrollment.objects.filter(
                    user=user, course=course, status='ACTIVE'
                ).exists()
                if not is_enrolled:
                    from rest_framework.exceptions import PermissionDenied
                    raise PermissionDenied("You are not actively enrolled in this course.")

        subject = None
        # 1. Primary lookup by exact ID (UUID or numeric)
        try:
            subject = Subject.objects.select_related('academic_class').filter(id=pk).first()
        except (ValidationError, ValueError):
            pass

        # 2. Secondary lookup by slug, strictly scoped by class or course if provided
        if not subject:
            qs = Subject.objects.select_related('academic_class').filter(slug=pk)
            if class_param:
                qs = qs.filter(
                    models.Q(academic_class_id=class_param) |
                    models.Q(academic_class__code=class_param) |
                    models.Q(academic_class__slug=class_param)
                )
            if course:
                qs = qs.filter(
                    models.Q(academic_class__in=course.classes.all()) |
                    models.Q(id__in=course.subjects.values_list('id', flat=True))
                )

            # If multiple subjects share the slug and no scoping param was passed,
            # resolve by student's active enrollment
            if qs.count() > 1 and request.user and request.user.is_authenticated:
                enrolled_classes = Enrollment.objects.filter(
                    user=request.user,
                    status='ACTIVE'
                ).values_list('course__classes__id', flat=True)
                scoped_match = qs.filter(academic_class_id__in=enrolled_classes).first()
                if scoped_match:
                    subject = scoped_match

            if not subject:
                subject = qs.first()

        if not subject:
            return Response({'error': 'Subject not found'}, status=status.HTTP_404_NOT_FOUND)

        chapters = Chapter.objects.filter(
            models.Q(subject=subject) | models.Q(category__subject=subject)
        ).distinct()

        if course and CourseChapter.objects.filter(course=course, is_published=True).exists():
            chapters = chapters.filter(course_links__course=course, course_links__is_published=True)

        chapters = chapters.order_by('order', 'name', 'id')
        serializer = ChapterSerializer(chapters, many=True)
        return Response(serializer.data)

class ChapterLecturesView(generics.ListAPIView):
    serializer_class = LectureSerializer

    def get_queryset(self):
        chapter_id = self.kwargs.get('pk')
        qs = Lecture.objects.filter(chapter_id=chapter_id, is_published=True)
        course_id = self.request.query_params.get('course')
        if course_id:
            try:
                course = Course.objects.filter(models.Q(id=course_id) | models.Q(slug=course_id)).first()
            except (ValidationError, ValueError):
                course = Course.objects.filter(slug=course_id).first()
            if not course:
                from rest_framework.exceptions import NotFound
                raise NotFound("Course not found.")
            user = self.request.user
            if not user or not user.is_authenticated:
                from rest_framework.exceptions import NotAuthenticated
                raise NotAuthenticated()
            is_admin = getattr(user, 'role', '') == 'ADMIN' or user.is_staff or user.is_superuser
            if not is_admin and not Enrollment.objects.filter(user=user, course=course, status='ACTIVE').exists():
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You are not actively enrolled in this course.")
            qs = qs.filter(models.Q(course=course) | models.Q(course__isnull=True))
        return qs.order_by('order', 'lecture_number', 'created_at')

class EnrollView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        course_id = request.data.get('course_id') or request.data.get('courseId')
        if not course_id:
            msg = 'Please select a valid course to enroll.'
            return Response({'error': msg, 'detail': msg}, status=status.HTTP_400_BAD_REQUEST)

        course = None
        try:
            course = Course.objects.filter(models.Q(id=course_id) | models.Q(slug=course_id)).first()
        except (ValidationError, ValueError):
            course = Course.objects.filter(slug=course_id).first()

        if not course:
            msg = 'Course not found.'
            return Response({'error': msg, 'detail': msg}, status=status.HTTP_404_NOT_FOUND)

        is_admin_or_staff = request.user.is_staff or getattr(request.user, 'role', '') == 'ADMIN'
        if not course.is_published and not is_admin_or_staff:
            msg = 'This course is not currently published for enrollment.'
            return Response({'error': msg, 'detail': msg}, status=status.HTTP_404_NOT_FOUND)

        if not course.allow_self_enrollment and not is_admin_or_staff:
            msg = 'Direct self-enrollment is disabled for this course. Please contact administration to enroll manually.'
            return Response({'error': msg, 'detail': msg}, status=status.HTTP_403_FORBIDDEN)

        # Check if course requires payment (price > 0 is authoritative even if legacy is_free was stale)
        is_paid = bool(course.price and course.price > 0)
        if is_paid and not is_admin_or_staff:
            from apps.payments.models import Payment
            has_paid = Payment.objects.filter(
                course=course,
                user=request.user,
                status=Payment.Status.PAID
            ).exists()
            if not has_paid:
                msg = 'Payment required to enroll in this course. Please complete checkout first.'
                return Response({
                    'error': msg,
                    'detail': msg,
                    'payment_required': True,
                    'course_id': str(course.id),
                    'price': str(course.price),
                }, status=status.HTTP_402_PAYMENT_REQUIRED)

        user = request.user
        enrollment, created = Enrollment.objects.get_or_create(
            user=user,
            course=course,
            defaults={'status': 'ACTIVE'}
        )
        if not created and enrollment.status != 'ACTIVE':
            enrollment.status = 'ACTIVE'
            enrollment.save(update_fields=['status'])
            created = True

        return Response({
            'message': 'Enrollment successful' if created else 'Already enrolled',
            'already_enrolled': not created,
            'enrollment': EnrollmentSerializer(enrollment, context={'request': request}).data
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

class MyCoursesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        enrollments = Enrollment.objects.filter(
            user=request.user,
            status='ACTIVE',
            course__is_published=True,
        ).select_related(
            'course__exam', 'course__category'
        ).prefetch_related(
            'course__classes',
            'course__subjects__academic_class',
            'course__course_features',
            'course__category__features',
            'course__addons',
        ).order_by('course__display_order', 'course__title')
        courses = [e.course for e in enrollments]
        enrolled_ids = {c.id for c in courses}
        return Response(
            CourseSerializer(
                courses,
                many=True,
                context={'request': request, 'enrolled_course_ids': enrolled_ids}
            ).data
        )
