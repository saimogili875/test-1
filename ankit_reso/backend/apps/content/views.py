from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.conf import settings
import io
import tempfile
import os
import re
import math
import uuid
import logging
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle
from rest_framework.pagination import PageNumberPagination
from django.utils.html import strip_tags
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from storage.service import storage_service
from apps.academics.models import Lecture
from apps.accounts.permissions import IsAdminRole
from .models import (
    Video, HeroSlide, QuickAccessItem, Announcement, Doubt, VideoPlaybackStat,
    LandingBanner, LandingBannerSettings, StudentResult, OrphanedStorageKey,
    VideoLike, VideoComment,
)
from .serializers import (
    VideoSerializer,
    HeroSlideSerializer,
    QuickAccessItemSerializer,
    AnnouncementSerializer,
    DoubtSerializer,
    LandingBannerSerializer,
    LandingBannerSettingsSerializer,
    StudentResultSerializer,
)
from .chatbot_service import generate_chatbot_response

logger = logging.getLogger(__name__)


def _user_can_access_lecture(user, lecture, video):
    """
    Returns (allowed: bool, error_response: Response | None) for lecture video endpoints.
    Checks admin role, free preview, and active enrollment in any course containing the lecture's subject/class.
    """
    is_admin = bool(user and user.is_authenticated and (user.is_staff or getattr(user, 'role', '') == 'ADMIN'))
    if is_admin or (video and video.is_free_preview):
        return True, None

    if lecture:
        from apps.academics.models import Course, Enrollment
        course_filter = Q()
        if getattr(lecture, 'course_id', None):
            course_filter |= Q(id=lecture.course_id)
        if lecture.chapter:
            if not getattr(lecture, 'course_id', None):
                course_filter |= Q(course_chapters__chapter=lecture.chapter, course_chapters__is_published=True)
            subject = getattr(lecture.chapter, 'subject', None) or (
                getattr(lecture.chapter.category, 'subject', None) if getattr(lecture.chapter, 'category', None) else None
            )
            if subject and not getattr(lecture, 'course_id', None):
                course_filter |= Q(subjects=subject)
                if getattr(subject, 'academic_class_id', None):
                    course_filter |= Q(classes=subject.academic_class_id)
        if not user or not user.is_authenticated:
            return False, Response(
                {'error': 'Authentication required to access course lecture video.'},
                status=status.HTTP_401_UNAUTHORIZED
            )
        if course_filter:
            courses = Course.objects.filter(course_filter).distinct()
            if courses.exists():
                is_enrolled = Enrollment.objects.filter(
                    user=user,
                    course__in=courses,
                    status='ACTIVE'
                ).exists()
                if not is_enrolled:
                    return False, Response(
                        {'error': 'You must be enrolled in this course to access lecture video playback.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
                return True, None
        return False, Response(
            {'error': 'You must be enrolled in this course to access lecture video playback.'},
            status=status.HTTP_403_FORBIDDEN
        )
    return True, None


class LectureVideoView(APIView):
    def get(self, request, pk):
        video = None
        lecture = None
        try:
            lecture = Lecture.objects.select_related(
                'course', 'video', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
            ).filter(id=pk).first()
            if lecture:
                video = lecture.effective_video
            if not video:
                video = Video.objects.filter(id=pk).first()
                if video and not lecture:
                    lecture = Lecture.objects.select_related(
                        'course', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
                    ).filter(video=video).first()
        except (ValidationError, ValueError):
            video = None

        if not video:
            if lecture:
                return Response({
                    'id': None,
                    'lecture_id': str(lecture.id),
                    'title': lecture.title,
                    'video_url': None,
                    'message': 'No video uploaded yet for this lecture.',
                }, status=status.HTTP_404_NOT_FOUND)
            return Response({'error': 'Video or Lecture not found'}, status=status.HTTP_404_NOT_FOUND)

        allowed, err_resp = _user_can_access_lecture(request.user, lecture, video)
        if not allowed:
            return err_resp

        play_url = None
        if video.video_source_type == Video.VideoSourceType.CLOUD and (video.hls_manifest_key or video.r2_object_key or video.original_key):
            media_key = video.hls_manifest_key or video.r2_object_key or video.original_key
            play_url = storage_service.get_secure_video_url(media_key)
        elif video.youtube_video_id:
            vid = video.youtube_video_id.strip()
            if vid.startswith('http'):
                play_url = vid
            else:
                play_url = f"https://www.youtube.com/watch?v={vid}"

        serializer_data = VideoSerializer(video).data
        serializer_data['video_url'] = play_url

        return Response(serializer_data, status=status.HTTP_200_OK)


class LecturePlaybackView(APIView):
    """
    Secure HLS playback endpoint for students and admins.
    - Checks course enrollment for students (returns 403 Forbidden if not enrolled and not free preview).
    - Generates short-lived cryptographically signed token (HMAC-SHA256, 6 hours expiry).
    - Returns master.m3u8 HLS URL, thumbnail WebVTT URL, poster URL, student's resume position (VideoProgress),
      and video renditions metadata.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        user = request.user
        lecture = Lecture.objects.filter(id=pk).select_related(
            'course', 'video', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
        ).first()
        video = None
        if lecture:
            video = lecture.effective_video
        else:
            video = Video.objects.filter(id=pk).first()
            if video:
                lecture = Lecture.objects.filter(video=video).select_related(
                    'course', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
                ).first()

        if not video:
            return Response({'error': 'Video or Lecture not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Enforce enrollment check (Admins bypass; free previews bypass)
        allowed, err_resp = _user_can_access_lecture(user, lecture, video)
        if not allowed:
            return err_resp

        # Fetch student resume progress
        from apps.progress.models import VideoProgress
        prog = VideoProgress.objects.filter(user=user, video=video).first()
        if not prog and lecture:
            prog = VideoProgress.objects.filter(user=user, lecture=lecture).first()

        last_pos = prog.last_position_seconds if prog else 0
        watched_sec = prog.watched_seconds if prog else 0
        completed = prog.completed if prog else False
        completion_pct = float(prog.completion_percent) if prog else 0.0

        # Build secure streaming URLs
        from .streaming import build_playback_urls
        stream_data = build_playback_urls(video, user)

        fallback_url = None
        if (
            video.status == Video.Status.READY
            and not stream_data.get('manifest_url')
            and not video.youtube_video_id
        ):
            media_key = video.r2_object_key or video.original_key or ''
            lower_key = media_key.lower().split('?')[0]
            if media_key and lower_key.endswith(('.mp4', '.m4v', '.webm')):
                fallback_url = storage_service.get_secure_video_url(media_key)

        return Response({
            'video_id': str(video.id),
            'lecture_id': str(lecture.id) if lecture else None,
            'title': video.title,
            'description': video.description,
            'duration_seconds': video.duration_seconds,
            'video_source_type': video.video_source_type,
            'status': video.status,
            'playback_state': stream_data.get('playback_state', 'ready'),
            'error_message': video.error_message,
            'youtube_video_id': video.youtube_video_id,
            'manifest_url': stream_data['manifest_url'],
            'fallback_url': fallback_url,
            'vtt_url': stream_data['vtt_url'],
            'poster_url': stream_data['poster_url'],
            'token': stream_data['token'],
            'expires_in_seconds': stream_data['expires_in_seconds'],
            'renditions': video.renditions or [],
            'last_position_seconds': last_pos,
            'watched_seconds': watched_sec,
            'completed': completed,
            'completion_percent': completion_pct,
            'is_free_preview': video.is_free_preview,
            'likes_count': video.likes.count(),
            'user_liked': video.likes.filter(user=user).exists(),
        }, status=status.HTTP_200_OK)


class VideoCommentThrottle(UserRateThrottle):
    rate = '30/hour'


class VideoCommentPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50


def _resolve_video_and_lecture(pk):
    video = Video.objects.filter(id=pk).first()
    lecture = None
    if video:
        lecture = Lecture.objects.select_related(
            'course', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
        ).filter(video=video).first()
    else:
        lecture = Lecture.objects.select_related(
            'course', 'video', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
        ).filter(id=pk).first()
        if lecture:
            video = lecture.effective_video
    return video, lecture


def _serialize_comment(comment: VideoComment, request_user) -> dict:
    is_admin = bool(request_user and request_user.is_authenticated and (request_user.is_staff or getattr(request_user, 'role', '') == 'ADMIN'))
    author_name = (comment.user.full_name or comment.user.username or 'Student').strip()
    return {
        'id': str(comment.id),
        'video_id': str(comment.video_id),
        'parent_id': str(comment.parent_id) if comment.parent_id else None,
        'author_name': author_name,
        'author_role': comment.user.role,
        'body': '[Comment removed by moderator]' if comment.is_moderated else comment.body,
        'is_moderated': comment.is_moderated,
        'can_delete': bool(request_user and (comment.user_id == request_user.id or is_admin)),
        'can_moderate': is_admin,
        'created_at': comment.created_at.isoformat(),
        'replies': [
            _serialize_comment(r, request_user)
            for r in comment.replies.filter(is_deleted=False).select_related('user').order_by('created_at')
        ] if comment.parent_id is None else [],
    }


class VideoLikeToggleView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        video, lecture = _resolve_video_and_lecture(pk)
        if not video:
            return Response({'error': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)
        allowed, err_resp = _user_can_access_lecture(request.user, lecture, video)
        if not allowed:
            return err_resp

        existing = VideoLike.objects.filter(user=request.user, video=video).first()
        if existing:
            existing.delete()
            liked = False
        else:
            VideoLike.objects.create(user=request.user, video=video)
            liked = True
        return Response({'liked': liked, 'likes_count': video.likes.count()}, status=status.HTTP_200_OK)


class VideoCommentListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        if self.request.method == 'POST':
            return [VideoCommentThrottle()]
        return []

    def get(self, request, pk):
        video, lecture = _resolve_video_and_lecture(pk)
        if not video:
            return Response({'error': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)
        allowed, err_resp = _user_can_access_lecture(request.user, lecture, video)
        if not allowed:
            return err_resp

        qs = VideoComment.objects.filter(
            video=video, parent__isnull=True, is_deleted=False
        ).select_related('user').prefetch_related('replies__user').order_by('-created_at')

        paginator = VideoCommentPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        data = [_serialize_comment(c, request.user) for c in page]
        return paginator.get_paginated_response(data)

    def post(self, request, pk):
        video, lecture = _resolve_video_and_lecture(pk)
        if not video:
            return Response({'error': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)
        allowed, err_resp = _user_can_access_lecture(request.user, lecture, video)
        if not allowed:
            return err_resp

        raw_body = request.data.get('body') or ''
        clean_body = strip_tags(str(raw_body)).strip()
        if not clean_body:
            return Response({'error': 'Comment cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(clean_body) > 2000:
            return Response({'error': 'Comment cannot exceed 2000 characters.'}, status=status.HTTP_400_BAD_REQUEST)

        parent = None
        parent_id = request.data.get('parent_id')
        if parent_id:
            parent = VideoComment.objects.filter(id=parent_id, video=video, is_deleted=False, parent__isnull=True).first()
            if not parent:
                return Response({'error': 'Parent comment not found.'}, status=status.HTTP_400_BAD_REQUEST)

        comment = VideoComment.objects.create(
            video=video,
            lecture=lecture,
            user=request.user,
            parent=parent,
            body=clean_body,
        )
        return Response(_serialize_comment(comment, request.user), status=status.HTTP_201_CREATED)


class VideoCommentDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        comment = get_object_or_404(VideoComment, id=pk, is_deleted=False)
        is_admin = bool(request.user.is_staff or getattr(request.user, 'role', '') == 'ADMIN')
        if comment.user_id != request.user.id and not is_admin:
            return Response({'error': 'You can only delete your own comments.'}, status=status.HTTP_403_FORBIDDEN)
        comment.is_deleted = True
        comment.save(update_fields=['is_deleted', 'updated_at'])
        return Response({'deleted': True}, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        comment = get_object_or_404(VideoComment, id=pk, is_deleted=False)
        is_admin = bool(request.user.is_staff or getattr(request.user, 'role', '') == 'ADMIN')
        if not is_admin:
            return Response({'error': 'Only admins can moderate comments.'}, status=status.HTTP_403_FORBIDDEN)
        comment.is_moderated = bool(request.data.get('is_moderated', True))
        comment.save(update_fields=['is_moderated', 'updated_at'])
        return Response(_serialize_comment(comment, request.user), status=status.HTTP_200_OK)


class VideoMultipartInitiateInputSerializer(serializers.Serializer):
    filename = serializers.CharField(max_length=255)
    file_size = serializers.IntegerField(min_value=1, max_value=5 * 1024 * 1024 * 1024)
    content_type = serializers.CharField(max_length=120, required=False, default='video/mp4')
    title = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    lecture_id = serializers.UUIDField(required=False, allow_null=True)


class VideoMultipartPartUrlInputSerializer(serializers.Serializer):
    key = serializers.CharField(max_length=512)
    upload_id = serializers.CharField(max_length=2048)
    part_number = serializers.IntegerField(min_value=1, max_value=10000)


class VideoMultipartPartItemSerializer(serializers.Serializer):
    PartNumber = serializers.IntegerField(min_value=1, max_value=10000)
    ETag = serializers.CharField(min_length=1, max_length=255)


class VideoMultipartCompleteInputSerializer(serializers.Serializer):
    video_id = serializers.UUIDField()
    key = serializers.CharField(max_length=512)
    upload_id = serializers.CharField(max_length=2048)
    parts = VideoMultipartPartItemSerializer(many=True, allow_empty=False)
    lecture_id = serializers.UUIDField(required=False, allow_null=True)


class VideoMultipartAbortInputSerializer(serializers.Serializer):
    video_id = serializers.UUIDField(required=False, allow_null=True)
    key = serializers.CharField(max_length=512, required=False, allow_blank=True, default='')
    upload_id = serializers.CharField(max_length=2048, required=False, allow_blank=True, default='')


class VideoMultipartUploadInitiateView(APIView):
    """
    Admin endpoint to initiate an S3/R2 multipart upload for large original video files (up to 5 GB).
    Creates a Video asset in UPLOADED state and returns upload credentials.
    """
    permission_classes = [IsAdminRole]

    def post(self, request):
        serializer = VideoMultipartInitiateInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'errors': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        filename = data['filename'].strip()
        file_size = data['file_size']
        content_type = (data.get('content_type') or 'video/mp4').strip().lower()
        title = (data.get('title') or '').strip() or filename
        lecture_id = data.get('lecture_id')

        clean_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', os.path.basename(filename)).lstrip('.')
        if not clean_filename:
            clean_filename = f"video_{uuid.uuid4().hex[:8]}.mp4"

        upload_id, object_key = storage_service.initiate_multipart_upload(
            'originals', clean_filename, content_type=content_type
        )
        if not upload_id:
            return Response(
                {'error': 'Failed to initiate multipart upload on Cloudflare R2.'},
                status=status.HTTP_502_BAD_GATEWAY
            )

        try:
            with transaction.atomic():
                video = Video.objects.create(
                    title=title,
                    video_source_type=Video.VideoSourceType.CLOUD,
                    status=Video.Status.UPLOADED,
                    original_key=object_key,
                    multipart_upload_id=upload_id,
                    file_size=file_size,
                    processing_progress=0,
                )
        except Exception as exc:
            storage_service.abort_multipart_upload(object_key, upload_id)
            logger.error("Failed to create Video record after R2 initiate for %s: %s", object_key, exc)
            return Response(
                {'error': f'Failed to initialize video upload record: {exc}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        PART_SIZE = 10 * 1024 * 1024 # 10 MB per part
        num_parts = max(1, math.ceil(file_size / PART_SIZE)) if file_size > 0 else 1

        return Response({
            'upload_id': upload_id,
            'key': object_key,
            'video_id': str(video.id),
            'part_size': PART_SIZE,
            'estimated_parts': num_parts,
        }, status=status.HTTP_200_OK)


class VideoMultipartPartUrlView(APIView):
    """
    Issues a presigned PUT URL for uploading a specific part chunk in an in-progress multipart upload.
    """
    permission_classes = [IsAdminRole]

    def post(self, request):
        serializer = VideoMultipartPartUrlInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'errors': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        key = serializer.validated_data['key'].strip()
        upload_id = serializer.validated_data['upload_id'].strip()
        part_number = serializer.validated_data['part_number']

        url = storage_service.get_multipart_part_presigned_url(key, upload_id, part_number)
        if not url:
            return Response({'error': 'Failed to generate part upload URL.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({
            'upload_url': url,
            'part_number': part_number,
        }, status=status.HTTP_200_OK)


class VideoMultipartUploadCompleteView(APIView):
    """
    Completes multipart upload on Cloudflare R2 and enqueues video for HLS transcoding in Celery.
    """
    permission_classes = [IsAdminRole]

    def post(self, request):
        serializer = VideoMultipartCompleteInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'errors': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        video_id = serializer.validated_data['video_id']
        key = serializer.validated_data['key'].strip()
        upload_id = serializer.validated_data['upload_id'].strip()
        parts = serializer.validated_data['parts']
        lecture_id = serializer.validated_data.get('lecture_id')

        video = Video.objects.filter(id=video_id).first()
        if not video:
            return Response({'error': 'Video record not found.'}, status=status.HTTP_404_NOT_FOUND)

        if key != video.original_key:
            return Response(
                {'error': 'Upload key does not match the initiated video record.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        res = storage_service.complete_multipart_upload(video.original_key, upload_id, parts)
        if not res:
            return Response({'error': 'Failed to complete multipart upload on Cloudflare R2.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        with transaction.atomic():
            video.status = Video.Status.QUEUED
            video.save(update_fields=['status'])
            if lecture_id:
                lecture = Lecture.objects.filter(id=lecture_id).first()
                if lecture:
                    lecture.video = video
                    lecture.save(update_fields=['video'])

        # Enqueue HLS transcode task on dedicated 'video' queue
        warning_msg = None
        try:
            from .tasks import transcode_video_hls_task
            transcode_video_hls_task.delay(str(video.id))
        except Exception as exc:
            logger.error("Failed to enqueue HLS transcoding task for video %s: %s", video.id, exc)
            warning_msg = 'Could not enqueue transcoding job; use Reprocess once the worker is running.'
            video.error_message = warning_msg
            video.save(update_fields=['error_message'])

        payload = {
            'status': 'QUEUED',
            'message': 'Video successfully assembled on R2 and queued for HLS transcoding.',
            'video_id': str(video.id),
        }
        if warning_msg:
            payload['warning'] = warning_msg

        return Response(payload, status=status.HTTP_200_OK)


class VideoMultipartUploadAbortView(APIView):
    """
    Cancels an in-progress multipart upload on R2.
    """
    permission_classes = [IsAdminRole]

    def post(self, request):
        serializer = VideoMultipartAbortInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'errors': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        key = (serializer.validated_data.get('key') or '').strip()
        upload_id = (serializer.validated_data.get('upload_id') or '').strip()
        video_id = serializer.validated_data.get('video_id')

        if key and upload_id:
            storage_service.abort_multipart_upload(key, upload_id)

        if video_id:
            Video.objects.filter(id=video_id, status=Video.Status.UPLOADED).delete()

        return Response({'status': 'aborted', 'message': 'Upload aborted.'}, status=status.HTTP_200_OK)


class VideoReprocessView(APIView):
    """
    Triggers re-transcoding of an existing video asset. Admin only.
    """
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        video = get_object_or_404(Video, id=pk)
        if not video.original_key:
            return Response({'error': 'No original video source key available to reprocess.'}, status=status.HTTP_400_BAD_REQUEST)

        video.status = Video.Status.QUEUED
        video.processing_progress = 0
        video.error_message = ''
        video.save(update_fields=['status', 'processing_progress', 'error_message'])

        from .tasks import transcode_video_hls_task
        transcode_video_hls_task.delay(str(video.id))

        return Response({
            'status': 'QUEUED',
            'message': f"Video '{video.title}' re-queued for transcoding.",
            'video_id': str(video.id),
        }, status=status.HTTP_200_OK)


class VideoDetailDeleteView(APIView):
    """
    Admin endpoint to view, edit or delete a Video asset.
    Deleting removes the database record AND purges all associated R2 objects
    (original MP4, master playlist, rendition playlists, .ts segments, poster, thumbnails).
    """
    permission_classes = [IsAdminRole]

    def delete(self, request, pk):
        video = get_object_or_404(Video, id=pk)

        # Safeguard: Block deletion while video is in use across course content or lectures
        from apps.adminpanel.serializers import get_video_used_in
        used_in = get_video_used_in(video)
        if used_in:
            return Response(
                {
                    'detail': f"Cannot delete video '{video.title}'. It is currently used in {len(used_in)} course item(s).",
                    'used_in': used_in,
                },
                status=status.HTTP_409_CONFLICT
            )

        # 1. Purge R2 HLS directory (videos/{id}/)
        hls_prefix = f"videos/{video.id}/"
        prefix_res = storage_service.delete_prefix(hls_prefix)
        deleted_count = int(prefix_res.get('deleted', 0))
        failed_keys = list(prefix_res.get('failed', []))

        # 2. Purge original MP4 if exists
        if video.original_key:
            orig_res = storage_service.delete_object(video.original_key)
            deleted_count += int(orig_res.get('deleted', 0))
            failed_keys.extend(orig_res.get('failed', []))

        video_title = video.title
        if failed_keys:
            with transaction.atomic():
                OrphanedStorageKey.objects.bulk_create([
                    OrphanedStorageKey(key=k, reason=f"Failed R2 delete for video {video.id}")
                    for k in failed_keys
                ])
                video.delete()
            return Response({
                'status': 'deleted_with_warnings',
                'warning': f"{len(failed_keys)} files queued for cleanup",
                'deleted_count': deleted_count,
                'failed_count': len(failed_keys),
            }, status=status.HTTP_200_OK)

        video.delete()

        return Response({
            'status': 'deleted',
            'message': f"Video '{video_title}' and {deleted_count} cloud objects deleted successfully.",
        }, status=status.HTTP_200_OK)


class VideoPlaybackStatView(APIView):
    """
    Collects student player Quality of Experience (QoE) metrics:
    time to first frame, startup time, rebuffering events, errors, selected quality.
    """
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _sanitize_device_info(raw) -> dict:
        if not isinstance(raw, dict):
            return {}
        allowed_top = {'userAgent', 'screen', 'error'}
        allowed_err = {'kind', 'code', 'httpStatus', 'urlHost', 'urlExt', 'message'}
        cleaned = {}
        for k in allowed_top:
            if k not in raw:
                continue
            val = raw[k]
            if k == 'error' and isinstance(val, dict):
                err_clean = {}
                for ek in allowed_err:
                    if ek in val and val[ek] is not None:
                        ev = val[ek]
                        if isinstance(ev, (int, float)) and not isinstance(ev, bool):
                            err_clean[ek] = ev
                        else:
                            err_clean[ek] = str(ev)[:200]
                cleaned['error'] = err_clean
            elif val is not None:
                cleaned[k] = str(val)[:200]
        return cleaned

    def post(self, request, pk):
        video = Video.objects.filter(id=pk).first()
        if not video:
            return Response({'error': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)

        stat = VideoPlaybackStat.objects.create(
            user=request.user,
            video=video,
            lecture=Lecture.objects.filter(video=video).first(),
            time_to_first_frame_ms=request.data.get('time_to_first_frame_ms'),
            startup_time_ms=request.data.get('startup_time_ms'),
            rebuffer_count=int(request.data.get('rebuffer_count', 0)),
            total_rebuffer_duration_ms=int(request.data.get('total_rebuffer_duration_ms', 0)),
            selected_quality=str(request.data.get('selected_quality', ''))[:200],
            errors=request.data.get('errors', []),
            device_info=self._sanitize_device_info(request.data.get('device_info', {})),
        )

        return Response({'status': 'ok', 'id': str(stat.id)}, status=status.HTTP_201_CREATED)


class VideoListView(generics.ListAPIView):
    serializer_class = VideoSerializer
    queryset = Video.objects.all()


class HeroSlideListView(generics.ListAPIView):
    serializer_class = HeroSlideSerializer
    pagination_class = None

    def get_queryset(self):
        return HeroSlide.objects.filter(is_active=True).order_by('order', '-created_at')


class QuickAccessListView(generics.ListAPIView):
    serializer_class = QuickAccessItemSerializer
    pagination_class = None

    def get_queryset(self):
        return QuickAccessItem.objects.filter(is_visible=True).order_by('order', 'title')


class AnnouncementListView(generics.ListAPIView):
    serializer_class = AnnouncementSerializer
    pagination_class = None

    def get_queryset(self):
        return Announcement.objects.filter(is_active=True).order_by('-created_at')


class StudentDoubtListView(generics.ListCreateAPIView):
    serializer_class = DoubtSerializer
    pagination_class = None

    def get_queryset(self):
        return Doubt.objects.filter(student=self.request.user).order_by('-created_at')

    def perform_create(self, serializer):
        serializer.save(student=self.request.user)


class StudentDoubtUploadThrottle(SimpleRateThrottle):
    """
    Throttles student image uploads to 10 per minute per authenticated user,
    preventing storage abuse, image flooding, and denial-of-service.
    """
    scope = 'doubt_upload'
    rate = '10/minute'

    def get_rate(self):
        rates = getattr(settings, 'REST_FRAMEWORK', {}).get('DEFAULT_THROTTLE_RATES', {})
        return rates.get(self.scope, self.rate)

    def get_cache_key(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return None
        return self.cache_format % {'scope': self.scope, 'ident': f"user_{request.user.pk}"}


class StudentDoubtImageUploadView(APIView):
    """
    Student-scoped endpoint to upload an image/diagram for a doubt.
    - Requires authenticated student user.
    - Rate limited via StudentDoubtUploadThrottle (10 requests/minute).
    - Enforces 5 MB max size check.
    - Validates genuine magic bytes (JPG, PNG, WebP) and Pillow verification.
    - Converts to WebP quality 85.
    - Stored under a per-user prefix: 'images/doubts/{user.id}/{uuid}.webp'
    - Returns {'image_url': permanent_url, 'success': True}
    - Ensures students cannot overwrite or list other users' files.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [StudentDoubtUploadThrottle]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        uploaded_file = request.FILES.get('image') or request.FILES.get('file')
        if not uploaded_file:
            return Response({'error': 'No image file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        # 1. File size check (5 MB)
        MAX_SIZE = 5 * 1024 * 1024
        file_size = getattr(uploaded_file, 'size', None)
        if file_size is None:
            try:
                uploaded_file.seek(0, io.SEEK_END)
                file_size = uploaded_file.tell()
                uploaded_file.seek(0)
            except Exception:
                file_size = 0
        if file_size > MAX_SIZE:
            return Response(
                {'error': f'Image file size cannot exceed 5 MB ({file_size / (1024*1024):.2f} MB).'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 2. Magic byte check
        header = uploaded_file.read(16)
        uploaded_file.seek(0)
        is_jpeg = header.startswith(b'\xff\xd8\xff')
        is_png = header.startswith(b'\x89PNG\r\n\x1a\n')
        is_webp = header.startswith(b'RIFF') and b'WEBP' in header[:16]
        if not (is_jpeg or is_png or is_webp):
            return Response(
                {'error': 'Invalid image format. Allowed formats are JPG, PNG, and WebP with valid magic bytes.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 3. Pillow verification & format check
        try:
            from PIL import Image
            uploaded_file.seek(0)
            img = Image.open(uploaded_file)
            img.verify()
            uploaded_file.seek(0)
            img = Image.open(uploaded_file)
        except Exception as e:
            logger.warning("Invalid doubt image upload: %s", e)
            return Response({'error': 'Uploaded file is not a valid or readable image.'}, status=status.HTTP_400_BAD_REQUEST)

        allowed_formats = {'JPEG', 'PNG', 'WEBP'}
        img_format = (img.format or '').upper()
        if img_format not in allowed_formats:
            return Response({'error': f'Unsupported image format: {img_format}. Allowed: JPG, PNG, WebP.'}, status=status.HTTP_400_BAD_REQUEST)

        # 4. Resize to max 1600px width with Lanczos
        if img.width > 1600:
            ratio = 1600.0 / float(img.width)
            new_height = max(1, int(round(float(img.height) * ratio)))
            img = img.resize((1600, new_height), Image.Resampling.LANCZOS)

        # 5. Convert to WebP & strip EXIF
        if img.mode in ('RGBA', 'LA'):
            converted_img = img
        elif img.mode != 'RGB':
            converted_img = img.convert('RGB')
        else:
            converted_img = img

        buffer = io.BytesIO()
        converted_img.save(buffer, format='WEBP', quality=85, method=6)
        webp_bytes = buffer.getvalue()

        # 6. Per-user prefix storage: images/doubts/{user.id}/{uuid}.webp
        unique_name = f"{uuid.uuid4().hex}.webp"
        user_prefix = str(request.user.id)
        object_key = f"images/doubts/{user_prefix}/{unique_name}"

        with tempfile.NamedTemporaryFile(suffix=".webp", delete=True) as temp_dest:
            temp_dest.write(webp_bytes)
            temp_dest.flush()

            uploaded = storage_service.upload_public_file(temp_dest.name, object_key, content_type="image/webp")
            if not uploaded:
                if not settings.DEBUG:
                    logger.error("R2 upload failed for doubt image %s in production", object_key)
                    return Response({'error': 'File storage (R2) is not configured. Add the R2_* environment variables.'}, status=status.HTTP_400_BAD_REQUEST)
                # Local dev fallback
                media_doubts_dir = os.path.join(settings.MEDIA_ROOT, 'doubts', user_prefix)
                os.makedirs(media_doubts_dir, exist_ok=True)
                local_path = os.path.join(media_doubts_dir, unique_name)
                with open(local_path, "wb") as f:
                    f.write(webp_bytes)
                image_url = f"{settings.MEDIA_URL.rstrip('/')}/doubts/{user_prefix}/{unique_name}"
                return Response({'image_url': image_url, 'success': True}, status=status.HTTP_200_OK)

        image_url = storage_service.get_public_url(object_key)
        return Response({'image_url': image_url, 'success': True}, status=status.HTTP_200_OK)


class UploadPresignedUrlView(APIView):
    """
    Admin endpoint allowing client to get a presigned PUT upload URL from R2 storage_service.
    Protected by IsAdminRole and enforces strict filename sanitization and category whitelist.
    """
    permission_classes = [IsAdminRole]

    ALLOWED_CATEGORIES = {'video', 'thumbnail', 'material', 'image'}

    def post(self, request):
        category = str(request.data.get('category', 'video')).strip().lower()
        if category not in self.ALLOWED_CATEGORIES:
            return Response(
                {'error': f"Invalid category. Allowed categories are: {', '.join(sorted(self.ALLOWED_CATEGORIES))}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        raw_filename = str(request.data.get('filename', '')).strip()
        filename = os.path.basename(raw_filename)
        filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', filename).lstrip('.')

        if not filename:
            return Response(
                {'error': 'A valid filename is required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        upload_url, object_key = storage_service.get_upload_presigned_url(category, filename)
        if not upload_url:
            return Response(
                {'error': 'File storage (R2) is not configured or failed to generate presigned URL.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        return Response({
            'upload_url': upload_url,
            'file_key': object_key,
            'category': category
        }, status=status.HTTP_200_OK)


class LandingBannerListView(APIView):
    """
    Public AllowAny endpoint returning active landing banners within valid schedule window,
    plus the landing display_count configuration (1 or 2).
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        now = timezone.now()
        banners = LandingBanner.objects.filter(is_active=True).filter(
            Q(show_from__isnull=True) | Q(show_from__lte=now),
            Q(show_until__isnull=True) | Q(show_until__gte=now)
        ).order_by('order', '-created_at')

        settings = LandingBannerSettings.load()
        serializer = LandingBannerSerializer(banners, many=True, context={'request': request})

        return Response({
            'display_count': settings.display_count,
            'banners': serializer.data
        }, status=status.HTTP_200_OK)


class ChatbotView(APIView):
    """
    Public AllowAny endpoint for the Swecha assistant.
    Takes { message: str, history: list }.
    Hardened with chatbot rate throttling, message size bounds, and history sanitization.
    """
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = 'chatbot'

    def post(self, request):
        message = str(request.data.get('message', '')).strip()
        if not message:
            return Response({'error': 'Message content is required.'}, status=status.HTTP_400_BAD_REQUEST)

        if len(message) > 500:
            return Response({'error': 'Message too long. Maximum 500 characters allowed.'}, status=status.HTTP_400_BAD_REQUEST)

        raw_history = request.data.get('history', [])
        sanitized_history = []
        if isinstance(raw_history, list):
            # Limit history to the last 6 turns
            total_chars = 0
            for item in raw_history[-6:]:
                if isinstance(item, dict):
                    role = str(item.get('role', '')).strip().lower()
                    content = str(item.get('content', '')).strip()
                    if role in ('user', 'assistant') and content:
                        total_chars += len(content)
                        if total_chars > 3000:
                            break
                        sanitized_history.append({'role': role, 'content': content[:1000]})

        reply = generate_chatbot_response(message, sanitized_history)
        return Response({'reply': reply}, status=status.HTTP_200_OK)


class StudentResultListView(generics.ListAPIView):
    """
    Public API returning verified student achievements.
    Strictly filters for is_published=True AND consent_flag=True.
    No minor's result is served without parental/student consent on file.
    """
    serializer_class = StudentResultSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        return StudentResult.objects.filter(
            is_published=True,
            consent_flag=True
        ).order_by('display_order', '-year', 'created_at')


