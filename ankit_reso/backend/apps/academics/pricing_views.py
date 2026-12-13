import logging
from django.core.cache import cache
from django.db import transaction, models
from rest_framework import generics, viewsets, status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from apps.accounts.permissions import IsAdminRole
from .models import CourseCategory, Course, CourseFeature, CourseAddon, AcademicClass
from .serializers import (
    CourseCategoryPublicSerializer,
    CourseCategoryAdminSerializer,
    CourseSerializer,
    CourseFeaturePublicSerializer,
    CourseFeatureAdminSerializer,
    CourseAddonPublicSerializer,
    CourseAddonAdminSerializer,
)
from .services import process_and_upload_course_image

logger = logging.getLogger(__name__)

PRICING_CACHE_KEY = "pricing_courses_public"
CACHE_TTL = 60  # seconds


def clear_pricing_cache():
    cache.delete(PRICING_CACHE_KEY)
    cache.delete("pricing_cards_public")
    from .home_courses_services import clear_home_courses_cache
    clear_home_courses_cache()


# ---------------------------------------------------------------------------
# PUBLIC READ-ONLY ENDPOINTS (Cached 60s, published only)
# ---------------------------------------------------------------------------

class CourseCategoryListView(APIView):
    """
    GET /api/pricing/categories/ and GET /api/pricing/cards/
    Returns all published course categories with nested courses, features, and images.
    Cached for 60 seconds.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cached = cache.get(PRICING_CACHE_KEY)
        if cached is not None:
            return Response(cached)

        categories = CourseCategory.objects.filter(
            is_published=True
        ).prefetch_related(
            'courses',
            'features',
            'courses__addons',
            'courses__course_features',
            'courses__classes',
            'courses__subjects',
        ).order_by('order', 'created_at')

        data = CourseCategoryPublicSerializer(categories, many=True, context={'request': request}).data
        cache.set(PRICING_CACHE_KEY, data, CACHE_TTL)
        return Response(data)


# Backward compatibility alias
PricingCardListView = CourseCategoryListView


class CoursePricingDetailView(APIView):
    """
    GET /api/pricing/courses/<slug>/
    Returns detailed course sales info, addons breakdown, features, and enrollment status.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, slug):
        qs = Course.objects.select_related('category').prefetch_related(
            'addons', 'course_features', 'classes', 'subjects'
        )

        is_admin = request.user.is_authenticated and (
            request.user.is_staff or getattr(request.user, 'role', '') == 'ADMIN'
        )
        if not is_admin:
            qs = qs.filter(is_published=True)

        course = qs.filter(models.Q(slug=slug) | models.Q(id=slug if len(str(slug)) == 36 else None)).first()
        if not course:
            return Response({'error': 'Course not found or not published.'}, status=status.HTTP_404_NOT_FOUND)

        return Response(CourseSerializer(course, context={'request': request}).data)



class CourseCategoryDetailView(APIView):
    """
    GET /api/pricing/categories/<key>/
    Returns all published courses belonging to the category key (school, senior, dropper).
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, key):
        category = CourseCategory.objects.filter(slug=key, is_published=True).first()
        if not category:
            return Response({'error': f'Category {key} not found.'}, status=status.HTTP_404_NOT_FOUND)

        courses = Course.objects.filter(
            category=category,
            is_published=True
        ).select_related('category').prefetch_related(
            'addons', 'course_features', 'classes', 'subjects'
        ).order_by('display_order', 'created_at')

        return Response({
            'category': CourseCategoryPublicSerializer(category, context={'request': request}).data,
            'courses': CourseSerializer(courses, many=True, context={'request': request}).data
        })


# Backward compatibility alias
PricingCategoryListView = CourseCategoryDetailView


# ---------------------------------------------------------------------------
# ADMIN MANAGEMENT VIEWSETS (IsAdminRole)
# ---------------------------------------------------------------------------

class CourseCategoryAdminViewSet(viewsets.ModelViewSet):
    """
    CRUD management for CourseCategory (replaces PricingCard).
    """
    permission_classes = [IsAdminRole]
    serializer_class = CourseCategoryAdminSerializer
    queryset = CourseCategory.objects.all().prefetch_related('features', 'courses').order_by('order', 'created_at')
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save()
        clear_pricing_cache()

    def perform_update(self, serializer):
        serializer.save()
        clear_pricing_cache()

    def perform_destroy(self, instance):
        instance.delete()
        from .ordering import renumber_all_categories
        renumber_all_categories()


# Backward compatibility alias
PricingCardAdminViewSet = CourseCategoryAdminViewSet


class CourseFeatureAdminViewSet(viewsets.ModelViewSet):
    """
    CRUD management for CourseFeature.
    """
    permission_classes = [IsAdminRole]
    serializer_class = CourseFeatureAdminSerializer
    queryset = CourseFeature.objects.all()
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save()
        clear_pricing_cache()

    def perform_update(self, serializer):
        serializer.save()
        clear_pricing_cache()

    def perform_destroy(self, instance):
        instance.delete()
        clear_pricing_cache()


class CourseAddonAdminViewSet(viewsets.ModelViewSet):
    """
    CRUD management for CourseAddon (course optional extras).
    """
    permission_classes = [IsAdminRole]
    serializer_class = CourseAddonAdminSerializer
    queryset = CourseAddon.objects.all()
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save()
        clear_pricing_cache()

    def perform_update(self, serializer):
        serializer.save()
        clear_pricing_cache()

    def perform_destroy(self, instance):
        instance.delete()
        clear_pricing_cache()


def build_course_ordering_payload():
    categories = list(
        CourseCategory.objects.prefetch_related('courses')
        .order_by('order', 'created_at', 'id')
    )
    serialized_cats = []
    for cat in categories:
        cat_courses = sorted(
            cat.courses.all(),
            key=lambda c: (c.display_order, c.created_at, str(c.id)),
        )
        published_count = sum(1 for c in cat_courses if c.is_published)
        serialized_cats.append({
            'id': str(cat.id),
            'name': cat.name,
            'slug': cat.slug,
            'order': cat.order,
            'is_published': cat.is_published,
            'highlight_price': cat.highlight_price,
            'published_courses_count': published_count,
            'courses': [
                {
                    'id': str(c.id),
                    'title': c.title,
                    'slug': c.slug,
                    'price': str(c.price),
                    'original_price': str(c.original_price) if c.original_price is not None else None,
                    'is_published': c.is_published,
                    'display_order': c.display_order,
                    'category': str(c.category_id) if c.category_id else None,
                }
                for c in cat_courses
            ],
        })

    uncategorized = list(
        Course.objects.filter(category__isnull=True).order_by('display_order', 'created_at', 'id')
    )
    return {
        'categories': serialized_cats,
        'uncategorized_courses': [
            {
                'id': str(c.id),
                'title': c.title,
                'slug': c.slug,
                'price': str(c.price),
                'is_published': c.is_published,
                'display_order': c.display_order,
            }
            for c in uncategorized
        ],
    }


class CourseOrderingOverviewView(APIView):
    """
    GET /api/admin-panel/course-ordering/
    Returns all categories (1..n) with their courses (1..n) and uncategorized courses.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response(build_course_ordering_payload())


class MoveCategoryOrderingView(APIView):
    """
    POST /api/admin-panel/course-ordering/move-category/
    Payload: { category_id, position }
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        from .ordering import move_category
        category_id = request.data.get('category_id')
        raw_pos = request.data.get('position')
        if not category_id:
            return Response({'error': 'category_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            position = int(raw_pos)
        except (TypeError, ValueError):
            return Response({'error': 'position must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)

        move_category(str(category_id), position)
        return Response(build_course_ordering_payload())


class MoveCourseOrderingView(APIView):
    """
    POST /api/admin-panel/course-ordering/move-course/
    Payload: { course_id, position?, target_category_id? }
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        from .ordering import move_course
        course_id = request.data.get('course_id')
        if not course_id:
            return Response({'error': 'course_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        raw_pos = request.data.get('position')
        position = None
        if raw_pos is not None and raw_pos != '':
            try:
                position = int(raw_pos)
            except (TypeError, ValueError):
                return Response({'error': 'position must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)

        target_cat_id = request.data.get('target_category_id')
        move_course(str(course_id), target_position=position, target_category_id=target_cat_id)
        return Response(build_course_ordering_payload())


class ReorderCoursesAndCategoriesView(APIView):
    """
    POST /api/admin-panel/course-ordering/reorder/
    Payload: { category_ids: [...], courses_by_category?: {...}, confirm_empty?: bool }
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        from .ordering import reorder_all
        category_ids = request.data.get('category_ids')
        courses_by_category = request.data.get('courses_by_category')
        confirm_empty = bool(request.data.get('confirm_empty', False))
        reorder_all(category_ids, courses_by_category=courses_by_category, confirm_empty=confirm_empty)
        return Response(build_course_ordering_payload())
