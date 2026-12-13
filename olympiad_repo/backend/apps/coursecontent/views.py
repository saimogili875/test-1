import logging
import uuid
from rest_framework import viewsets, generics, status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import models, transaction
from django.http import HttpResponse
from django.utils import timezone
from apps.accounts.permissions import IsAdminRole
from apps.academics.models import (
    Course,
    CourseChapter,
    Enrollment,
    Subject,
    Chapter,
    Lecture,
)
from apps.questions.models import DPP
from apps.tests.models import Test, TestSection, TestQuestion, TestSeries
from .models import CourseSection, ContentItem, Asset, resolve_pdf_key
from .serializers import (
    CourseSectionAdminSerializer,
    ContentItemAdminSerializer,
    CourseSectionStudentSerializer,
    ContentItemStudentSerializer,
)
from .security import (
    generate_page_token,
    verify_page_token,
    get_pdf_page_count,
    load_protected_pdf_bytes,
    render_pdf_page_to_jpeg,
    check_and_flag_bulk_viewing,
)

logger = logging.getLogger(__name__)


class AdminCourseSectionViewSet(viewsets.ModelViewSet):
    """
    CRUD for course sections (Admin only).
    Filterable by course_id: ?course=<course_id>
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]
    serializer_class = CourseSectionAdminSerializer
    queryset = CourseSection.objects.all().select_related('course').prefetch_related('items')

    def get_queryset(self):
        qs = super().get_queryset()
        course_id = self.request.query_params.get('course')
        if course_id:
            qs = qs.filter(models.Q(course__id=course_id) | models.Q(course__slug=course_id))
        section_type = self.request.query_params.get('type')
        if section_type:
            qs = qs.filter(section_type=section_type.upper())
        return qs.order_by('order', 'created_at')


class AdminContentItemViewSet(viewsets.ModelViewSet):
    """
    CRUD for content items (Admin only).
    Filterable by section_id: ?section=<section_id>
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]
    serializer_class = ContentItemAdminSerializer
    queryset = ContentItem.objects.all().select_related('course', 'section', 'video', 'exam', 'subject', 'chapter')

    def get_queryset(self):
        qs = super().get_queryset()
        course_id = self.request.query_params.get('course')
        if course_id:
            qs = qs.filter(models.Q(course_id=course_id) | models.Q(section__course_id=course_id))
        section_id = self.request.query_params.get('section')
        if section_id:
            qs = qs.filter(section__id=section_id)
        chapter_id = self.request.query_params.get('chapter')
        if chapter_id:
            qs = qs.filter(chapter_id=chapter_id)
        section_type = self.request.query_params.get('section_type')
        if section_type:
            qs = qs.filter(section__section_type=section_type.upper())
        group_label = self.request.query_params.get('group')
        if group_label:
            qs = qs.filter(group_label=group_label)
        return qs.order_by('order', 'created_at')


class StudentCourseContentView(APIView):
    """
    GET /api/course-content/courses/{course_id}/
    Returns course sections and items formatted for students.
    Server-side verification of Enrollment:
    - Enrolled: all content items unlocked (respecting release_at & solution_release_at).
    - Non-enrolled: titles, groupings, and metadata only; file keys, exam questions, and full videos locked.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, course_id):
        try:
            uuid.UUID(str(course_id))
            course_q = models.Q(id=course_id) | models.Q(slug=course_id)
        except (ValueError, TypeError):
            course_q = models.Q(slug=course_id)

        course = Course.objects.filter(
            course_q,
            is_published=True
        ).first()

        if not course:
            return Response({'error': 'Course not found.'}, status=status.HTTP_404_NOT_FOUND)

        is_enrolled = False
        user = request.user
        if user and user.is_authenticated:
            if user.is_staff or getattr(user, 'role', '') == 'ADMIN':
                is_enrolled = True
            else:
                is_enrolled = Enrollment.objects.filter(
                    user=user,
                    course=course,
                    status='ACTIVE'
                ).exists()

        items_prefetch = models.Prefetch(
            'items',
            queryset=ContentItem.objects.filter(is_published=True).select_related(
                'section', 'video', 'exam', 'subject', 'subject__academic_class', 'chapter', 'pdf_asset', 'solution_pdf_asset'
            ).order_by('order', 'created_at')
        )
        sections = CourseSection.objects.filter(
            course=course,
            is_published=True
        ).prefetch_related(items_prefetch).order_by('order', 'created_at')

        section_type_param = request.query_params.get('type')
        if section_type_param:
            sections = sections.filter(section_type=section_type_param.upper())

        serialized_sections = CourseSectionStudentSerializer(
            sections,
            many=True,
            context={'request': request, 'is_enrolled': is_enrolled}
        ).data

        # Build unified Classes -> Subjects -> Chapters -> 4 Content Kinds tree
        classes_qs = course.classes.all().order_by('order', 'name')
        course_subject_ids = set(course.subjects.values_list('id', flat=True))
        linked_chapters = list(
            CourseChapter.objects.filter(course=course, is_published=True)
            .select_related('chapter__subject__academic_class')
            .order_by('order', 'chapter__order', 'chapter__name')
        )
        linked_chapter_map = {}
        for cc in linked_chapters:
            linked_chapter_map.setdefault(cc.chapter.subject_id, []).append(cc.chapter)

        if course_subject_ids or linked_chapters:
            subjects_qs = Subject.objects.filter(
                models.Q(id__in=course_subject_ids) |
                models.Q(chapters__course_links__course=course, chapters__course_links__is_published=True)
            ).select_related('academic_class').distinct().order_by('order', 'name')
        else:
            subjects_qs = Subject.objects.filter(academic_class__in=classes_qs).select_related('academic_class').order_by('order', 'name')

        classes_list = list(classes_qs)
        seen_class_ids = {c.id for c in classes_list}
        subjects_by_class = {}
        for subj in subjects_qs:
            subjects_by_class.setdefault(subj.academic_class_id, []).append(subj)
            if subj.academic_class and subj.academic_class_id not in seen_class_ids:
                classes_list.append(subj.academic_class)
                seen_class_ids.add(subj.academic_class_id)

        chap_ids = [cc.chapter_id for cc in linked_chapters]
        if not chap_ids:
            fallback_chaps = list(Chapter.objects.filter(subject__in=subjects_qs).order_by('order', 'name'))
            for ch in fallback_chaps:
                linked_chapter_map.setdefault(ch.subject_id, []).append(ch)
            chap_ids = [ch.id for ch in fallback_chaps]

        item_qs = ContentItem.objects.filter(
            models.Q(course=course) | models.Q(section__course=course),
            is_published=True,
            chapter_id__in=chap_ids,
        ).select_related('section', 'video', 'exam', 'subject', 'subject__academic_class', 'chapter', 'pdf_asset', 'solution_pdf_asset').order_by('order', 'created_at')

        serialized_items = ContentItemStudentSerializer(
            item_qs, many=True, context={'request': request, 'is_enrolled': is_enrolled}
        ).data
        modules_by_chap = {}
        notes_by_chap = {}
        for item_data in serialized_items:
            cid = str(item_data.get('chapter_id') or '')
            if not cid:
                continue
            stype = (item_data.get('section_type') or '').upper()
            if stype == 'SHORT_NOTES':
                notes_by_chap.setdefault(cid, []).append(item_data)
            elif stype == 'MODULES':
                modules_by_chap.setdefault(cid, []).append(item_data)

        lectures_qs = Lecture.objects.filter(
            models.Q(course=course) | models.Q(course__isnull=True),
            chapter_id__in=chap_ids,
            is_published=True,
        ).select_related('video').order_by('order', 'lecture_number', 'created_at')
        lectures_by_chap = {}
        for lec in lectures_qs:
            unlocked = bool(is_enrolled)
            lectures_by_chap.setdefault(str(lec.chapter_id), []).append({
                'id': str(lec.id),
                'order': lec.order,
                'lecture_number': lec.lecture_number,
                'title': lec.title,
                'description': lec.description,
                'duration_seconds': lec.duration_seconds,
                'is_locked': not unlocked,
                'lock_reason': None if unlocked else 'not_enrolled',
                'has_video': bool(lec.video_id),
                'video_source_type': lec.video.video_source_type if (unlocked and lec.video) else None,
            })

        dpps_qs = DPP.objects.filter(
            models.Q(course=course) | models.Q(course__isnull=True),
            chapter_id__in=chap_ids,
            is_published=True,
        ).annotate(q_count=models.Count('dpp_questions')).order_by('order', 'dpp_number', 'created_at')
        dpps_by_chap = {}
        for dpp in dpps_qs:
            unlocked = bool(is_enrolled)
            dpps_by_chap.setdefault(str(dpp.chapter_id), []).append({
                'id': str(dpp.id),
                'order': dpp.order,
                'dpp_number': dpp.dpp_number,
                'title': dpp.title,
                'description': dpp.description,
                'duration_minutes': dpp.duration_minutes,
                'questions_count': dpp.q_count,
                'is_locked': not unlocked,
                'lock_reason': None if unlocked else 'not_enrolled',
                'is_downloadable': False,
            })

        hierarchy_tree = []
        for cls in classes_list:
            cls_subjects = []
            for subj in subjects_by_class.get(cls.id, []):
                chaps_list = []
                for ch in linked_chapter_map.get(subj.id, []):
                    ch_id = str(ch.id)
                    chaps_list.append({
                        'id': ch_id,
                        'name': ch.name,
                        'slug': ch.slug,
                        'order': ch.order,
                        'modules': modules_by_chap.get(ch_id, []),
                        'lectures': lectures_by_chap.get(ch_id, []),
                        'dpps': dpps_by_chap.get(ch_id, []),
                        'short_notes': notes_by_chap.get(ch_id, []),
                    })
                cls_subjects.append({
                    'id': subj.id,
                    'name': subj.name,
                    'slug': subj.slug,
                    'chapters': chaps_list,
                })
            hierarchy_tree.append({
                'id': str(cls.id),
                'name': cls.name,
                'slug': cls.slug,
                'code': cls.code,
                'subjects': cls_subjects,
            })

        return Response({
            'course': {
                'id': str(course.id),
                'title': course.title,
                'slug': course.slug,
                'subtitle': course.subtitle,
                'description': course.description,
                'thumbnail_url': course.thumbnail_url,
                'exam_type': course.exam_type,
                'price': str(course.price),
                'original_price': str(course.original_price) if course.original_price else None,
                'is_free': course.is_free,
                'allow_self_enrollment': course.allow_self_enrollment,
                'is_enrolled': is_enrolled,
            },
            'sections': serialized_sections,
            'hierarchy_tree': hierarchy_tree,
        }, status=status.HTTP_200_OK)


def _user_can_access_item(user, item: ContentItem, is_solution: bool = False):
    """
    Enforces course enrollment (or is_free_preview / admin) plus release_at gates.
    Returns (allowed: bool, error_response: Response | None).
    """
    is_admin = bool(user and user.is_authenticated and (user.is_staff or getattr(user, 'role', '') == 'ADMIN'))
    if is_admin:
        return True, None

    course = item.course or (item.section.course if item.section else None)
    is_enrolled = False
    if user and user.is_authenticated and course:
        is_enrolled = Enrollment.objects.filter(user=user, course=course, status='ACTIVE').exists()

    if not is_enrolled and not item.is_free_preview:
        return False, Response(
            {'error': 'Content is locked. Enrollment in this course is required.'},
            status=status.HTTP_403_FORBIDDEN
        )

    now = timezone.now()
    if item.release_at and now < item.release_at:
        return False, Response(
            {'error': f'Content will unlock at {item.release_at.isoformat()}.'},
            status=status.HTTP_403_FORBIDDEN
        )

    if is_solution and item.solution_release_at and now < item.solution_release_at:
        return False, Response(
            {'error': f'Solutions will unlock at {item.solution_release_at.isoformat()}.'},
            status=status.HTTP_403_FORBIDDEN
        )

    return True, None


class SecureItemPagesMetaView(APIView):
    """
    GET /api/course-content/items/{item_id}/pages/?solution=0|1
    Returns secure viewer metadata and short-lived signed URLs for each page image.
    Always enforces STRONG watermarked page-image viewer mode (no downloads / no direct R2 URLs).
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, item_id):
        item = get_object_or_404(
            ContentItem.objects.select_related('course', 'section', 'section__course'),
            id=item_id,
            is_published=True
        )

        user = request.user
        is_solution = request.query_params.get('solution') in ['1', 'true', 'True']
        allowed, err_resp = _user_can_access_item(user, item, is_solution=is_solution)
        if not allowed:
            return err_resp

        target_pdf = resolve_pdf_key(item, solution=is_solution)
        if not target_pdf:
            return Response({'error': 'No document available for this item.'}, status=status.HTTP_404_NOT_FOUND)

        viewer_mode = ContentItem.ViewerMode.STRONG
        user_id_str = str(user.id) if user and user.is_authenticated else 'guest'

        total_pages = get_pdf_page_count(target_pdf, default=10)
        pages = []
        for p in range(1, total_pages + 1):
            token = generate_page_token(user_id_str, str(item.id), p, is_solution=is_solution)
            page_url = f"/api/course-content/items/{item.id}/page/{p}/?token={token}&sol={int(is_solution)}"
            pages.append({
                'page_number': p,
                'url': page_url,
            })

        student_name = (user.get_full_name() or user.username) if user and user.is_authenticated else 'Student Preview'
        student_code = (getattr(getattr(user, 'student_profile', None), 'student_code', '') or '') if user and user.is_authenticated else ''
        watermark_user = f"{student_name} • {student_code}" if student_code else student_name

        resp = Response({
            'item_id': str(item.id),
            'title': item.title,
            'viewer_mode': viewer_mode,
            'is_downloadable': False,
            'is_solution': is_solution,
            'total_pages': total_pages,
            'pages': pages,
            'watermark_user': watermark_user,
        }, status=status.HTTP_200_OK)
        resp['Cache-Control'] = 'private, no-store, no-cache, must-revalidate, max-age=0'
        resp['X-Content-Type-Options'] = 'nosniff'
        return resp


class SecurePageImageView(APIView):
    """
    GET /api/course-content/items/{item_id}/page/{page_number}/?token=...&sol=0|1
    Streams the watermarked JPEG image of a single document page.
    Validates cryptographic signature, re-checks course enrollment/preview, logs access,
    and flags bulk-viewing scraping anomalies.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, item_id, page_number):
        item = get_object_or_404(
            ContentItem.objects.select_related('course', 'section', 'section__course'),
            id=item_id,
            is_published=True
        )

        user = request.user
        user_id_str = str(user.id) if user and user.is_authenticated else 'guest'
        token = request.query_params.get('token', '')
        is_solution = request.query_params.get('sol') in ['1', 'true', 'True']

        # Cryptographic token verification (expires in 300 seconds)
        if not verify_page_token(token, user_id_str, str(item.id), page_number, is_solution=is_solution):
            return HttpResponse('Forbidden: Invalid or expired viewing token.', status=403, content_type='text/plain')

        # Re-enforce enrollment / free preview / release gate
        allowed, _ = _user_can_access_item(user, item, is_solution=is_solution)
        if not allowed:
            return HttpResponse('Forbidden: Enrollment required.', status=403, content_type='text/plain')

        # Log viewing and check bulk-viewing anomaly
        ip_addr = request.META.get('HTTP_X_FORWARDED_FOR', request.META.get('REMOTE_ADDR', '127.0.0.1'))
        if ip_addr and ',' in ip_addr:
            ip_addr = ip_addr.split(',')[0].strip()
        user_agent = request.META.get('HTTP_USER_AGENT', '')

        if user and user.is_authenticated:
            check_and_flag_bulk_viewing(user, item, ip_addr, user_agent)

        student_name = (user.get_full_name() or user.username) if user and user.is_authenticated else 'Visitor'
        student_code = (getattr(getattr(user, 'student_profile', None), 'student_code', '') or '') if user and user.is_authenticated else ''
        raw_ident = (user.email or user.phone or 'Student ID') if user and user.is_authenticated else 'Guest Preview'
        student_id = f"{student_code} • {raw_ident}" if student_code else raw_ident

        target_pdf = resolve_pdf_key(item, solution=is_solution)
        pdf_bytes = load_protected_pdf_bytes(target_pdf)

        # Render watermarked JPEG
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


def clone_test_for_course(original_test: Test, target_course: Course) -> Test:
    """Clones a Test along with its sections and question entries for target_course without attempts."""
    new_test = Test.objects.create(
        title=f"{original_test.title} (Copy)",
        description=original_test.description,
        test_type=original_test.test_type,
        duration_minutes=original_test.duration_minutes,
        total_marks=original_test.total_marks,
        cutoff_score=original_test.cutoff_score,
        publish_results_immediately=original_test.publish_results_immediately,
        is_published=False,
        exam=target_course.exam or original_test.exam,
        course=target_course,
    )
    for sec in original_test.sections.all():
        new_sec = TestSection.objects.create(
            test=new_test,
            name=sec.name,
            order=sec.order,
            instructions=sec.instructions,
            subject=sec.subject
        )
        for tq in sec.test_questions.all():
            TestQuestion.objects.create(
                test=new_test,
                section=new_sec,
                question=tq.question,
                order=tq.order,
                positive_marks=getattr(tq, 'positive_marks', 4),
                negative_marks=getattr(tq, 'negative_marks', 1),
            )
    return new_test


class AdminSharePreviewView(APIView):
    """
    GET /api/course-content/admin/share-preview/?course=<id>
    Returns all sections, content items, and test series in the source course
    to populate the share selection tree.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        course_id = request.query_params.get('course')
        if not course_id:
            return Response({'error': 'course query parameter is required.'}, status=status.HTTP_400_BAD_REQUEST)

        course = Course.objects.filter(models.Q(id=course_id) | models.Q(slug=course_id)).first()
        if not course:
            return Response({'error': 'Course not found.'}, status=status.HTTP_404_NOT_FOUND)

        sections = CourseSection.objects.filter(course=course).prefetch_related(
            'items__video',
            'items__exam',
            'items__pdf_asset',
            'items__solution_pdf_asset',
            'items__subject',
            'items__chapter'
        ).order_by('order', 'created_at')

        sections_data = []
        for sec in sections:
            items_data = []
            for it in sec.items.all().order_by('order', 'created_at'):
                items_data.append({
                    'id': str(it.id),
                    'title': it.title,
                    'order': it.order,
                    'is_published': it.is_published,
                    'is_free_preview': it.is_free_preview,
                    'has_pdf': bool(resolve_pdf_key(it)),
                    'has_solution': bool(resolve_pdf_key(it, solution=True)),
                    'has_video': bool(it.video_id),
                    'video_title': it.video.title if it.video else None,
                    'has_exam': bool(it.exam_id),
                    'exam_title': it.exam.title if it.exam else None,
                    'source_item_id': str(it.source_item_id) if it.source_item_id else None,
                    'subject_name': it.subject.name if it.subject else None,
                    'chapter_name': it.chapter.name if it.chapter else None,
                })
            sections_data.append({
                'id': str(sec.id),
                'title': sec.title,
                'section_type': sec.section_type,
                'order': sec.order,
                'items_count': len(items_data),
                'items': items_data,
            })

        test_series = TestSeries.objects.filter(course=course).prefetch_related('tests').order_by('order', 'created_at')
        series_data = []
        for ts in test_series:
            tests_data = []
            for t in ts.tests.all():
                tests_data.append({
                    'id': str(t.id),
                    'title': t.title,
                    'test_type': t.test_type,
                    'duration_minutes': t.duration_minutes,
                    'total_marks': t.total_marks,
                })
            series_data.append({
                'id': str(ts.id),
                'title': ts.title,
                'price': str(ts.price),
                'tests_count': len(tests_data),
                'tests': tests_data,
            })

        return Response({
            'course': {
                'id': str(course.id),
                'title': course.title,
            },
            'sections': sections_data,
            'test_series': series_data,
        }, status=status.HTTP_200_OK)


class AdminShareView(APIView):
    """
    POST /api/course-content/admin/share/
    Shares or clones content items and test series from a source course to one or more target courses.
    Modes:
    - 'link': Reuses references to existing Video, Asset, and Test objects.
    - 'copy': Reuses Video, duplicates Asset records referencing the same R2 key, deep-clones Tests.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        source_course_id = request.data.get('source_course')
        target_course_ids = request.data.get('target_courses', [])
        mode = str(request.data.get('mode', 'link')).strip().lower()
        section_ids = request.data.get('section_ids', [])
        item_ids = request.data.get('item_ids', [])
        series_ids = request.data.get('series_ids', [])
        test_ids = request.data.get('test_ids', [])

        if not source_course_id:
            return Response({'error': 'source_course is required.'}, status=status.HTTP_400_BAD_REQUEST)
        if not target_course_ids or not isinstance(target_course_ids, list):
            return Response({'error': 'target_courses must be a non-empty list of course IDs.'}, status=status.HTTP_400_BAD_REQUEST)
        if mode not in ['link', 'copy']:
            return Response({'error': "mode must be either 'link' or 'copy'."}, status=status.HTTP_400_BAD_REQUEST)

        source_course = Course.objects.filter(models.Q(id=source_course_id) | models.Q(slug=source_course_id)).first()
        if not source_course:
            return Response({'error': 'Source course not found.'}, status=status.HTTP_404_NOT_FOUND)

        target_courses = Course.objects.filter(id__in=target_course_ids).exclude(id=source_course.id)
        if not target_courses.exists():
            return Response({'error': 'No valid target courses found (target cannot be source).'}, status=status.HTTP_400_BAD_REQUEST)

        # Collect source items
        selected_items = list(ContentItem.objects.filter(
            section__course=source_course,
            id__in=item_ids
        ).select_related('section', 'video', 'exam', 'pdf_asset', 'solution_pdf_asset', 'subject', 'chapter'))

        if section_ids:
            sec_items = ContentItem.objects.filter(
                section__course=source_course,
                section_id__in=section_ids
            ).select_related('section', 'video', 'exam', 'pdf_asset', 'solution_pdf_asset', 'subject', 'chapter')
            seen_item_ids = {it.id for it in selected_items}
            for it in sec_items:
                if it.id not in seen_item_ids:
                    selected_items.append(it)
                    seen_item_ids.add(it.id)

        # Collect source series
        selected_series = list(TestSeries.objects.filter(
            course=source_course,
            id__in=series_ids
        ).prefetch_related('tests__sections__test_questions'))

        if not selected_items and not selected_series and not test_ids:
            return Response({'error': 'Please select at least one item, section, or test series to share.'}, status=status.HTTP_400_BAD_REQUEST)

        total_created = 0
        total_skipped = 0
        per_course_summary = []

        for target in target_courses:
            with transaction.atomic():
                course_created = 0
                course_skipped = 0

                # 1. Share/clone Content Items
                for s_item in selected_items:
                    already_shared = ContentItem.objects.filter(
                        section__course=target,
                        source_item=s_item
                    ).exists()
                    if already_shared:
                        course_skipped += 1
                        continue

                    target_sec, _ = CourseSection.objects.get_or_create(
                        course=target,
                        section_type=s_item.section.section_type,
                        title=s_item.section.title,
                        defaults={
                            'order': s_item.section.order,
                            'is_published': s_item.section.is_published,
                        }
                    )

                    if mode == 'link':
                        ContentItem.objects.create(
                            course=target,
                            section=target_sec,
                            title=s_item.title,
                            description=s_item.description,
                            order=s_item.order,
                            is_published=s_item.is_published,
                            is_free_preview=s_item.is_free_preview,
                            viewer_mode=s_item.viewer_mode,
                            subject=s_item.subject,
                            chapter=s_item.chapter,
                            year=s_item.year,
                            group_label=s_item.group_label,
                            pdf_asset=s_item.pdf_asset,
                            solution_pdf_asset=s_item.solution_pdf_asset,
                            video=s_item.video,
                            exam=s_item.exam,
                            is_exam=s_item.is_exam,
                            release_at=s_item.release_at,
                            solution_release_at=s_item.solution_release_at,
                            source_item=s_item,
                            share_mode='LINK',
                        )
                        course_created += 1
                    else:  # mode == 'copy'
                        pdf_asset_copy = None
                        if s_item.pdf_asset:
                            pdf_asset_copy = Asset.objects.create(
                                kind=s_item.pdf_asset.kind,
                                r2_key=s_item.pdf_asset.r2_key,
                                original_filename=s_item.pdf_asset.original_filename,
                                size_bytes=s_item.pdf_asset.size_bytes,
                                content_type=s_item.pdf_asset.content_type,
                                sha256=s_item.pdf_asset.sha256,
                                uploaded_by=request.user,
                            )

                        sol_asset_copy = None
                        if s_item.solution_pdf_asset:
                            sol_asset_copy = Asset.objects.create(
                                kind=s_item.solution_pdf_asset.kind,
                                r2_key=s_item.solution_pdf_asset.r2_key,
                                original_filename=s_item.solution_pdf_asset.original_filename,
                                size_bytes=s_item.solution_pdf_asset.size_bytes,
                                content_type=s_item.solution_pdf_asset.content_type,
                                sha256=s_item.solution_pdf_asset.sha256,
                                uploaded_by=request.user,
                            )

                        cloned_video = None
                        if s_item.video:
                            v_orig = s_item.video
                            cloned_video = Video.objects.create(
                                title=v_orig.title,
                                description=v_orig.description,
                                duration_seconds=v_orig.duration_seconds,
                                video_source_type=v_orig.video_source_type,
                                status=v_orig.status,
                                processing_progress=v_orig.processing_progress,
                                original_key=v_orig.original_key,
                                r2_object_key=v_orig.r2_object_key,
                                hls_manifest_key=v_orig.hls_manifest_key,
                                poster_key=v_orig.poster_key,
                                sprite_key=v_orig.sprite_key,
                                vtt_key=v_orig.vtt_key,
                                thumbnail_key=v_orig.thumbnail_key,
                                source_width=v_orig.source_width,
                                source_height=v_orig.source_height,
                                source_fps=v_orig.source_fps,
                                file_size=v_orig.file_size,
                                renditions=v_orig.renditions,
                                youtube_video_id=v_orig.youtube_video_id,
                                is_free_preview=v_orig.is_free_preview,
                                is_published=v_orig.is_published,
                            )

                        cloned_exam = None
                        if s_item.exam:
                            cloned_exam = clone_test_for_course(s_item.exam, target)

                        ContentItem.objects.create(
                            course=target,
                            section=target_sec,
                            title=s_item.title,
                            description=s_item.description,
                            order=s_item.order,
                            is_published=s_item.is_published,
                            is_free_preview=s_item.is_free_preview,
                            viewer_mode=s_item.viewer_mode,
                            subject=s_item.subject,
                            chapter=s_item.chapter,
                            year=s_item.year,
                            group_label=s_item.group_label,
                            pdf_asset=pdf_asset_copy or s_item.pdf_asset,
                            solution_pdf_asset=sol_asset_copy or s_item.solution_pdf_asset,
                            video=cloned_video or s_item.video,
                            exam=cloned_exam or s_item.exam,
                            is_exam=s_item.is_exam,
                            release_at=s_item.release_at,
                            solution_release_at=s_item.solution_release_at,
                            source_item=s_item,
                            share_mode='COPY',
                        )
                        course_created += 1

                # 2. Share/clone Test Series
                for s_series in selected_series:
                    target_series, _ = TestSeries.objects.get_or_create(
                        course=target,
                        title=s_series.title,
                        defaults={
                            'description': s_series.description,
                            'price': s_series.price,
                            'order': s_series.order,
                        }
                    )
                    for t in s_series.tests.all():
                        if mode == 'copy':
                            cloned_test = clone_test_for_course(t, target)
                            cloned_test.test_series = target_series
                            cloned_test.save(update_fields=['test_series'])
                        else:
                            if not t.test_series_id:
                                t.test_series = target_series
                                t.save(update_fields=['test_series'])

                total_created += course_created
                total_skipped += course_skipped
                per_course_summary.append({
                    'course_id': str(target.id),
                    'course_title': target.title,
                    'created': course_created,
                    'skipped': course_skipped,
                })

        return Response({
            'message': f"Successfully shared content across {len(target_courses)} course(s).",
            'mode': mode,
            'total_created': total_created,
            'total_skipped': total_skipped,
            'courses': per_course_summary,
        }, status=status.HTTP_200_OK)
