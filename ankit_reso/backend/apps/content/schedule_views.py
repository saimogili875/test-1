from datetime import timedelta
from django.utils import timezone
from django.db.models import Q
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.academics.models import Enrollment
from .models import ScheduleEvent, Notification
from .serializers import (
    ScheduleEventSerializer,
    NotificationSerializer,
)


class ScheduleListView(APIView):
    """
    Student schedule endpoint returning items belonging to the student's enrolled courses
    or explicitly assigned to the student personally.
    Supports tab grouping: Today, Upcoming (next 30 days), and Past.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        enrolled_course_ids = list(
            Enrollment.objects.filter(user=user, status='ACTIVE').values_list('course_id', flat=True)
        )

        now = timezone.localtime(timezone.now())
        start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_today = start_of_today + timedelta(days=1)
        next_30_days = end_of_today + timedelta(days=30)

        target_filter = Q(student=user)
        if enrolled_course_ids:
            target_filter |= Q(course_id__in=enrolled_course_ids)

        events_qs = ScheduleEvent.objects.filter(
            target_filter,
            is_published=True
        ).select_related(
            'course', 'student', 'subject', 'chapter', 'test', 'dpp', 'lecture', 'recording_video'
        )

        if not enrolled_course_ids and not events_qs.exists():
            return Response({
                'enrolled_courses_count': 0,
                'today': [],
                'upcoming': [],
                'past': [],
                'message': 'Enroll in a course to see your schedule.'
            }, status=status.HTTP_200_OK)

        course_id = request.query_params.get('course')
        if course_id:
            events_qs = events_qs.filter(course_id=course_id)

        setattr(request, '_enrolled_course_ids', set(enrolled_course_ids))

        # 1. Today items (events starting or active today)
        today_events = events_qs.filter(
            Q(start_time__range=(start_of_today, end_of_today)) |
            Q(start_time__lte=now, end_time__gte=now)
        ).order_by('start_time')

        # 2. Upcoming items (events starting after today up to 30 days)
        upcoming_events = events_qs.filter(
            start_time__gte=end_of_today,
            start_time__lte=next_30_days
        ).order_by('start_time')

        # 3. Past items (events before today)
        past_events = events_qs.filter(
            start_time__lt=start_of_today
        ).order_by('-start_time')[:50]

        context = {'request': request}

        return Response({
            'enrolled_courses_count': len(enrolled_course_ids),
            'today': ScheduleEventSerializer(today_events, many=True, context=context).data,
            'upcoming': ScheduleEventSerializer(upcoming_events, many=True, context=context).data,
            'past': ScheduleEventSerializer(past_events, many=True, context=context).data,
        }, status=status.HTTP_200_OK)


class ScheduleTodayView(APIView):
    """
    Returns today's schedule items.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        enrolled_course_ids = list(
            Enrollment.objects.filter(user=user, status='ACTIVE').values_list('course_id', flat=True)
        )

        now = timezone.localtime(timezone.now())
        start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_today = start_of_today + timedelta(days=1)

        setattr(request, '_enrolled_course_ids', set(enrolled_course_ids))

        target_filter = Q(student=user)
        if enrolled_course_ids:
            target_filter |= Q(course_id__in=enrolled_course_ids)

        today_events = ScheduleEvent.objects.filter(
            target_filter,
            is_published=True
        ).filter(
            Q(start_time__range=(start_of_today, end_of_today)) |
            Q(start_time__lte=now, end_time__gte=now)
        ).select_related('course', 'student', 'subject', 'chapter', 'recording_video').order_by('start_time')

        context = {'request': request}

        # Find active live class right now
        live_now_event = today_events.filter(
            event_type=ScheduleEvent.EventType.LIVE_CLASS,
            start_time__lte=now
        ).filter(
            Q(end_time__gte=now) | Q(end_time__isnull=True, start_time__gte=now - timedelta(minutes=60))
        ).first()

        return Response({
            'events': ScheduleEventSerializer(today_events, many=True, context=context).data,
            'live_now': ScheduleEventSerializer(live_now_event, context=context).data if live_now_event else None,
        }, status=status.HTTP_200_OK)


class NotificationListView(APIView):
    """
    Returns notifications for the current authenticated student, with unread count.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        notifications = Notification.objects.filter(
            Q(user=user) | Q(user__isnull=True)
        ).order_by('-created_at')[:30]

        unread_count = Notification.objects.filter(
            Q(user=user) | Q(user__isnull=True),
            is_read=False
        ).count()

        serializer = NotificationSerializer(notifications, many=True)
        return Response({
            'unread_count': unread_count,
            'notifications': serializer.data
        }, status=status.HTTP_200_OK)


class NotificationMarkReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk=None):
        if pk == 'all' or request.data.get('mark_all'):
            Notification.objects.filter(
                Q(user=request.user) | Q(user__isnull=True)
            ).update(is_read=True)
            return Response({'message': 'All notifications marked as read.'}, status=status.HTTP_200_OK)

        notification = Notification.objects.filter(
            Q(id=pk) & (Q(user=request.user) | Q(user__isnull=True))
        ).first()
        if not notification:
            return Response({'error': 'Notification not found.'}, status=status.HTTP_404_NOT_FOUND)

        notification.is_read = True
        notification.save()
        return Response({'message': 'Notification marked as read.'}, status=status.HTTP_200_OK)
