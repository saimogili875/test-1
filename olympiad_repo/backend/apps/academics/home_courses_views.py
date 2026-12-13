from django.core.cache import cache
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole
from .home_courses_services import (
    HOME_COURSES_CACHE_TTL,
    HOME_COURSES_PUBLIC_CACHE_KEY,
    add_home_class,
    add_home_course,
    clear_home_courses_cache,
    compute_home_course_payload,
    move_home_class,
    move_home_course,
    remove_home_class,
    remove_home_course,
    reorder_home_classes,
    reorder_home_courses,
    report_home_courses_state,
)
from .models import AcademicClass, Course, HomeCourseClass, HomeCoursesSettings


def _serialize_settings(cfg: HomeCoursesSettings) -> dict:
    return {
        'badge': cfg.badge,
        'heading': cfg.heading,
        'description': cfg.description,
        'whatsapp_number': cfg.whatsapp_number,
        'whatsapp_message_template': cfg.whatsapp_message_template,
        'is_enabled': cfg.is_enabled,
    }


def _build_admin_home_courses_payload() -> dict:
    cfg = HomeCoursesSettings.get_solo()
    home_classes = list(
        HomeCourseClass.objects.select_related('academic_class')
        .prefetch_related('home_courses__course__addons', 'home_courses__course__course_features')
        .order_by('position', 'id')
    )
    used_class_ids = {str(hc.academic_class_id) for hc in home_classes}
    available_classes = [
        {'id': str(ac.id), 'name': ac.name, 'slug': ac.slug, 'order': ac.order}
        for ac in AcademicClass.objects.order_by('order', 'name')
        if str(ac.id) not in used_class_ids
    ]

    serialized_classes = []
    empty_class_warnings = []
    unpublished_course_warnings = []

    for hc in home_classes:
        ac = hc.academic_class
        ticked_entries = sorted(hc.home_courses.all(), key=lambda e: (e.position, str(e.id)))
        ticked_by_course_id = {str(e.course_id): e for e in ticked_entries}

        # All courses linked to this AcademicClass
        linked_courses = list(
            Course.objects.filter(classes=ac)
            .prefetch_related('addons', 'course_features')
            .order_by('display_order', 'title')
        )
        linked_by_id = {str(c.id): c for c in linked_courses}

        # Ordered ticked courses first (1..n), then unticked linked courses
        ordered_rows = []
        for entry in ticked_entries:
            c = entry.course
            payload = compute_home_course_payload(c)
            payload['show_on_home'] = True
            payload['position'] = entry.position
            payload['is_published'] = c.is_published
            ordered_rows.append(payload)
            if not c.is_published:
                unpublished_course_warnings.append({
                    'class_name': ac.name,
                    'course_id': str(c.id),
                    'course_title': c.title,
                })

        for c in linked_courses:
            if str(c.id) not in ticked_by_course_id:
                payload = compute_home_course_payload(c)
                payload['show_on_home'] = False
                payload['position'] = None
                payload['is_published'] = c.is_published
                ordered_rows.append(payload)

        visible_count = sum(1 for entry in ticked_entries if entry.course.is_published)
        if visible_count == 0:
            empty_class_warnings.append({'home_class_id': str(hc.id), 'class_name': ac.name, 'position': hc.position})

        serialized_classes.append({
            'id': str(hc.id),
            'academic_class_id': str(ac.id),
            'name': ac.name,
            'slug': ac.slug,
            'position': hc.position,
            'visible_course_count': visible_count,
            'courses': ordered_rows,
        })

    no_class_courses = [
        {'id': str(c.id), 'title': c.title, 'slug': c.slug, 'is_published': c.is_published}
        for c in Course.objects.filter(is_published=True, classes__isnull=True).order_by('display_order', 'title')
    ]

    return {
        'settings': _serialize_settings(cfg),
        'classes': serialized_classes,
        'available_classes': available_classes,
        'no_class_courses': no_class_courses,
        'warnings': {
            'empty_classes': empty_class_warnings,
            'unpublished_ticked_courses': unpublished_course_warnings,
        },
    }


class HomeCoursesPublicView(APIView):
    """
    GET /api/home-courses/
    Public endpoint returning HomeCoursesSettings and visible HomeCourseClass tabs (1..n)
    with their ticked, published HomeCourse items (1..n) and server-computed totals.
    Cached for 60 seconds; cleared on every admin save.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cached = cache.get(HOME_COURSES_PUBLIC_CACHE_KEY)
        if cached is not None:
            return Response(cached)

        cfg = HomeCoursesSettings.get_solo()
        classes_payload = []

        if cfg.is_enabled:
            home_classes = (
                HomeCourseClass.objects.select_related('academic_class')
                .prefetch_related('home_courses__course__addons', 'home_courses__course__course_features')
                .order_by('position', 'id')
            )
            for hc in home_classes:
                entries = sorted(hc.home_courses.all(), key=lambda e: (e.position, str(e.id)))
                visible_courses = [
                    {
                        **compute_home_course_payload(e.course),
                        'position': e.position,
                    }
                    for e in entries
                    if e.course.is_published
                ]
                if not visible_courses:
                    continue
                classes_payload.append({
                    'id': str(hc.id),
                    'academic_class_id': str(hc.academic_class_id),
                    'name': hc.academic_class.name,
                    'slug': hc.academic_class.slug,
                    'position': hc.position,
                    'courses': visible_courses,
                })

        payload = {
            'settings': _serialize_settings(cfg),
            'classes': classes_payload,
        }
        cache.set(HOME_COURSES_PUBLIC_CACHE_KEY, payload, HOME_COURSES_CACHE_TTL)
        return Response(payload)


class AdminHomeCoursesOverviewView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response(_build_admin_home_courses_payload())


class AdminHomeCoursesSettingsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response(_serialize_settings(HomeCoursesSettings.get_solo()))

    def put(self, request):
        return self._save(request)

    def patch(self, request):
        return self._save(request)

    def _save(self, request):
        cfg = HomeCoursesSettings.get_solo()
        data = request.data if isinstance(request.data, dict) else {}
        for field in ('badge', 'heading', 'description', 'whatsapp_number', 'whatsapp_message_template'):
            if field in data:
                setattr(cfg, field, str(data[field] or '').strip())
        if 'is_enabled' in data:
            cfg.is_enabled = bool(data['is_enabled'])
        cfg.save()
        clear_home_courses_cache()
        return Response(_build_admin_home_courses_payload())


class AdminHomeClassAddView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        ac_id = request.data.get('academic_class_id')
        if not ac_id:
            return Response({'error': 'academic_class_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        add_home_class(str(ac_id))
        return Response(_build_admin_home_courses_payload(), status=status.HTTP_201_CREATED)


class AdminHomeClassDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def delete(self, request, home_class_id):
        remove_home_class(str(home_class_id))
        return Response(_build_admin_home_courses_payload())


class AdminHomeClassMoveView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        hc_id = request.data.get('home_class_id')
        raw_pos = request.data.get('position')
        if not hc_id:
            return Response({'error': 'home_class_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            pos = int(raw_pos)
        except (TypeError, ValueError):
            return Response({'error': 'position must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)
        move_home_class(str(hc_id), pos)
        return Response(_build_admin_home_courses_payload())


class AdminHomeClassReorderView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        reorder_home_classes(request.data.get('ordered_ids'))
        return Response(_build_admin_home_courses_payload())


class AdminHomeCourseToggleView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        hc_id = request.data.get('home_class_id')
        course_id = request.data.get('course_id')
        show_on_home = bool(request.data.get('show_on_home'))
        if not hc_id or not course_id:
            return Response({'error': 'home_class_id and course_id are required.'}, status=status.HTTP_400_BAD_REQUEST)
        if show_on_home:
            add_home_course(str(hc_id), str(course_id))
        else:
            remove_home_course(str(hc_id), str(course_id))
        return Response(_build_admin_home_courses_payload())


class AdminHomeCourseMoveView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        hc_id = request.data.get('home_class_id')
        course_id = request.data.get('course_id')
        raw_pos = request.data.get('position')
        if not hc_id or not course_id:
            return Response({'error': 'home_class_id and course_id are required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            pos = int(raw_pos)
        except (TypeError, ValueError):
            return Response({'error': 'position must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)
        move_home_course(str(hc_id), str(course_id), pos)
        return Response(_build_admin_home_courses_payload())


class AdminHomeCourseReorderView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        hc_id = request.data.get('home_class_id')
        ordered_course_ids = request.data.get('ordered_course_ids')
        if not hc_id:
            return Response({'error': 'home_class_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        reorder_home_courses(str(hc_id), ordered_course_ids)
        return Response(_build_admin_home_courses_payload())


class AdminHomeCoursesReportView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response(report_home_courses_state())
