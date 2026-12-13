from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import Course, Enrollment
from apps.coursecontent.security import (
    generate_page_token,
    verify_page_token,
    get_pdf_page_count,
    load_protected_pdf_bytes,
    render_pdf_page_to_jpeg,
)
from .models import StudyMaterial
from .serializers import StudyMaterialSerializer


def _user_can_access_material(user, material: StudyMaterial):
    if not user or not user.is_authenticated:
        return False, Response({'error': 'Authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
    if user.is_staff or getattr(user, 'role', '') == 'ADMIN':
        return True, None

    course_filter = Q()
    if material.chapter_id:
        course_filter |= Q(course_chapters__chapter_id=material.chapter_id)
    if material.subject_id:
        course_filter |= Q(subjects__id=material.subject_id)
        if material.subject and material.subject.academic_class_id:
            course_filter |= Q(classes__id=material.subject.academic_class_id)

    linked_courses = Course.objects.filter(course_filter).distinct() if course_filter else Course.objects.none()
    if linked_courses.exists():
        is_enrolled = Enrollment.objects.filter(
            user=user,
            course__in=linked_courses,
            status='ACTIVE'
        ).exists()
        if not is_enrolled:
            return False, Response(
                {'error': 'Enrollment in an eligible course is required to view this study material.'},
                status=status.HTTP_403_FORBIDDEN
            )
    return True, None


class MaterialListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = StudyMaterialSerializer

    def get_queryset(self):
        queryset = StudyMaterial.objects.filter(is_published=True).select_related('subject', 'chapter')
        subject_param = self.request.query_params.get('subject')
        chapter_param = self.request.query_params.get('chapter')
        type_param = self.request.query_params.get('type')
        course_param = self.request.query_params.get('course')

        if subject_param:
            queryset = queryset.filter(subject_id=subject_param)
        if chapter_param:
            queryset = queryset.filter(chapter_id=chapter_param)
        if type_param:
            queryset = queryset.filter(material_type=type_param)
        if course_param:
            queryset = queryset.filter(
                Q(chapter__course_links__course_id=course_param) |
                Q(subject__courses__id=course_param)
            ).distinct()

        return queryset.order_by('-created_at')


class MaterialPagesMetaView(APIView):
    """
    GET /api/materials/<pk>/pages/
    Serves StudyMaterial PDFs strictly via STRONG watermarked page images (never downloadable).
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        material = get_object_or_404(
            StudyMaterial.objects.select_related('subject', 'chapter', 'asset'),
            id=pk,
            is_published=True,
        )
        allowed, err_resp = _user_can_access_material(request.user, material)
        if not allowed:
            return err_resp

        r2_key = (material.effective_r2_key or '').strip()
        if not r2_key:
            return Response({'error': 'No document available for this study material.'}, status=status.HTTP_404_NOT_FOUND)

        user_id_str = str(request.user.id)
        total_pages = get_pdf_page_count(r2_key, default=10)
        pages = []
        for p in range(1, total_pages + 1):
            token = generate_page_token(user_id_str, f"mat_{material.id}", p, is_solution=False)
            pages.append({
                'page_number': p,
                'url': f"/api/materials/{material.id}/page/{p}/?token={token}",
            })

        student_name = request.user.get_full_name() or request.user.username
        student_code = getattr(getattr(request.user, 'student_profile', None), 'student_code', '') or ''
        watermark_user = f"{student_name} • {student_code}" if student_code else student_name

        return Response({
            'item_id': str(material.id),
            'title': material.title,
            'viewer_mode': 'STRONG',
            'is_downloadable': False,
            'is_solution': False,
            'total_pages': total_pages,
            'pages': pages,
            'watermark_user': watermark_user,
        }, status=status.HTTP_200_OK)


class MaterialPageImageView(APIView):
    """
    GET /api/materials/<pk>/page/<page_number>/?token=...
    Streams watermarked JPEG page image for a StudyMaterial.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk, page_number):
        material = get_object_or_404(
            StudyMaterial.objects.select_related('subject', 'chapter', 'asset'),
            id=pk,
            is_published=True,
        )
        user = request.user
        if not user or not user.is_authenticated:
            return HttpResponse('Unauthorized.', status=401, content_type='text/plain')

        token = request.query_params.get('token', '')
        if not verify_page_token(token, str(user.id), f"mat_{material.id}", page_number, is_solution=False):
            return HttpResponse('Forbidden: Invalid or expired viewing token.', status=403, content_type='text/plain')

        allowed, _ = _user_can_access_material(user, material)
        if not allowed:
            return HttpResponse('Forbidden: Enrollment required.', status=403, content_type='text/plain')

        r2_key = (material.effective_r2_key or '').strip()
        pdf_bytes = load_protected_pdf_bytes(r2_key)
        student_name = user.get_full_name() or user.username
        student_code = getattr(getattr(user, 'student_profile', None), 'student_code', '') or ''
        raw_ident = user.email or user.phone or 'Student ID'
        student_id = f"{student_code} • {raw_ident}" if student_code else raw_ident
        jpeg_data = render_pdf_page_to_jpeg(
            pdf_bytes_or_path=pdf_bytes,
            page_number=page_number,
            student_name=student_name,
            student_identifier=student_id,
        )
        response = HttpResponse(jpeg_data, content_type='image/jpeg')
        response['Content-Disposition'] = 'inline'
        response['Cache-Control'] = 'private, no-store, no-cache, must-revalidate, max-age=0'
        response['X-Content-Type-Options'] = 'nosniff'
        response['X-Frame-Options'] = 'SAMEORIGIN'
        return response
