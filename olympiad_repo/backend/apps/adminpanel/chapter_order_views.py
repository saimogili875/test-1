import json
from django.http import HttpResponse
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole
from apps.academics.chapter_ordering import (
    apply_clean_order,
    create_order_backup,
    generate_order_report,
    move_chapter,
    move_chapter_content,
    propose_clean_order,
    reorder_chapter_content,
    reorder_chapters,
    undo_order_backup,
)
from apps.academics.models import AcademicClass, Chapter, Lecture, OrderBackupSnapshot, Subject
from apps.coursecontent.models import ContentItem
from apps.questions.models import DPP


def _build_subject_chapters_payload(subject_id: str) -> list:
    chapters = list(
        Chapter.objects.filter(subject_id=subject_id).order_by('order', 'name', 'id')
    )
    chap_ids = [ch.id for ch in chapters]

    lecs_by_chap = {}
    for l in Lecture.objects.filter(chapter_id__in=chap_ids).order_by('order', 'lecture_number', 'created_at', 'id'):
        lecs_by_chap.setdefault(str(l.chapter_id), []).append({
            'id': str(l.id),
            'title': l.title,
            'order': l.order,
            'lecture_number': l.lecture_number,
            'is_published': l.is_published,
        })

    mods_by_chap = {}
    notes_by_chap = {}
    for ci in ContentItem.objects.filter(
        chapter_id__in=chap_ids,
        section__section_type__in=['MODULES', 'SHORT_NOTES'],
    ).select_related('section').order_by('order', 'created_at', 'id'):
        entry = {
            'id': str(ci.id),
            'title': ci.title,
            'order': ci.order,
            'is_published': ci.is_published,
        }
        if ci.section and ci.section.section_type == 'SHORT_NOTES':
            notes_by_chap.setdefault(str(ci.chapter_id), []).append(entry)
        else:
            mods_by_chap.setdefault(str(ci.chapter_id), []).append(entry)

    dpps_by_chap = {}
    for d in DPP.objects.filter(chapter_id__in=chap_ids).order_by('order', 'dpp_number', 'created_at', 'id'):
        dpps_by_chap.setdefault(str(d.chapter_id), []).append({
            'id': str(d.id),
            'title': d.title,
            'order': d.order,
            'dpp_number': d.dpp_number,
            'is_published': d.is_published,
        })

    return [
        {
            'id': str(ch.id),
            'name': ch.name,
            'slug': ch.slug,
            'order': ch.order,
            'lectures': lecs_by_chap.get(str(ch.id), []),
            'modules': mods_by_chap.get(str(ch.id), []),
            'short_notes': notes_by_chap.get(str(ch.id), []),
            'dpps': dpps_by_chap.get(str(ch.id), []),
        }
        for ch in chapters
    ]


class AdminChapterOrderingOverviewView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        classes = list(AcademicClass.objects.order_by('order', 'name').values('id', 'name', 'slug', 'order'))
        subjects = list(Subject.objects.select_related('academic_class').order_by('order', 'name'))

        subject_id = (request.query_params.get('subject_id') or '').strip()
        if not subject_id and subjects:
            subject_id = str(subjects[0].id)

        chapters = _build_subject_chapters_payload(subject_id) if subject_id else []
        latest_backup = (
            OrderBackupSnapshot.objects
            .filter(applied_at__isnull=False, restored_at__isnull=True)
            .order_by('-applied_at', '-created_at')
            .first()
        )

        return Response({
            'classes': [
                {'id': str(c['id']), 'name': c['name'], 'slug': c['slug'], 'order': c['order']}
                for c in classes
            ],
            'subjects': [
                {
                    'id': str(s.id),
                    'name': s.name,
                    'slug': s.slug,
                    'academic_class_id': str(s.academic_class_id) if s.academic_class_id else '',
                    'academic_class_name': s.academic_class.name if s.academic_class else '',
                }
                for s in subjects
            ],
            'selected_subject_id': subject_id,
            'chapters': chapters,
            'undo_available': bool(latest_backup),
            'latest_backup_id': str(latest_backup.id) if latest_backup else None,
        })


class AdminMoveChapterView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        chapter_id = request.data.get('chapter_id')
        raw_pos = request.data.get('position')
        if not chapter_id:
            return Response({'error': 'chapter_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            pos = int(raw_pos)
        except (TypeError, ValueError):
            return Response({'error': 'position must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)

        siblings = move_chapter(str(chapter_id), pos)
        subject_id = str(siblings[0].subject_id) if siblings else ''
        return Response({'chapters': _build_subject_chapters_payload(subject_id)})


class AdminReorderChaptersView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        subject_id = request.data.get('subject_id')
        ordered_ids = request.data.get('ordered_ids')
        if not subject_id:
            return Response({'error': 'subject_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        reorder_chapters(str(subject_id), ordered_ids)
        return Response({'chapters': _build_subject_chapters_payload(str(subject_id))})


class AdminMoveChapterContentView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        chapter_id = request.data.get('chapter_id')
        kind = request.data.get('kind')
        item_id = request.data.get('item_id')
        raw_pos = request.data.get('position')
        if not chapter_id or not kind or not item_id:
            return Response({'error': 'chapter_id, kind, and item_id are required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            pos = int(raw_pos)
        except (TypeError, ValueError):
            return Response({'error': 'position must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)

        move_chapter_content(str(chapter_id), str(kind), str(item_id), pos)
        chap = Chapter.objects.get(id=chapter_id)
        return Response({'chapters': _build_subject_chapters_payload(str(chap.subject_id))})


class AdminReorderChapterContentView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        chapter_id = request.data.get('chapter_id')
        kind = request.data.get('kind')
        ordered_ids = request.data.get('ordered_ids')
        if not chapter_id or not kind:
            return Response({'error': 'chapter_id and kind are required.'}, status=status.HTTP_400_BAD_REQUEST)
        reorder_chapter_content(str(chapter_id), str(kind), ordered_ids)
        chap = Chapter.objects.get(id=chapter_id)
        return Response({'chapters': _build_subject_chapters_payload(str(chap.subject_id))})


class AdminCleanupReportView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response(generate_order_report())


class AdminCleanupBackupView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        backup = create_order_backup(note='Manual JSON download')
        payload = json.dumps(backup.snapshot_data, indent=2)
        resp = HttpResponse(payload, content_type='application/json')
        resp['Content-Disposition'] = f'attachment; filename="chapter_order_backup_{backup.id}.json"'
        return resp


class AdminCleanupProposeView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response(propose_clean_order())


class AdminCleanupApplyView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        if not request.data.get('confirm'):
            return Response(
                {'error': 'confirm=true is required to apply cleanup.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        overrides = request.data.get('overrides') or {}
        backup = apply_clean_order(overrides=overrides, note='Admin Chapter Order cleanup')
        return Response({
            'ok': True,
            'backup_id': str(backup.id),
            'applied_at': backup.applied_at,
        })


class AdminCleanupUndoView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        backup_id = request.data.get('backup_id')
        backup = undo_order_backup(backup_id=str(backup_id) if backup_id else None)
        return Response({
            'ok': True,
            'restored_backup_id': str(backup.id),
            'restored_at': backup.restored_at,
        })
