import logging
from decimal import Decimal
from django.utils import timezone
from django.db import models, transaction
from django.db.models import Avg, Count, Q
from django.core.cache import cache
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

logger = logging.getLogger(__name__)

from .models import (
    Test,
    TestSection,
    TestQuestion,
    TestAttempt,
    QuestionAttemptLog,
    TestAttemptAnalysis,
    TestSeries,
    TestCohortStats,
)
from apps.academics.models import Enrollment, Course
from apps.payments.models import Entitlement
from apps.progress.models import DPPAttempt
from .serializers import (
    TestListSerializer,
    QuestionReviewSerializer,
)
from .analysis import compute_test_attempt_analysis
from apps.questions.models import Question, QuestionOption


def _filter_tests_for_user_audience(queryset, user):
    """Filter Tests to only those the given user is allowed to see and write."""
    if not user or not user.is_authenticated:
        return queryset.none()
    if user.is_staff or getattr(user, 'role', '') == 'ADMIN':
        return queryset
    enrolled_course_ids = list(
        Enrollment.objects.filter(user=user, status='ACTIVE').values_list('course_id', flat=True)
    )
    return queryset.filter(
        Q(audience=Test.Audience.ALL_LOGGED_IN)
        | (Q(audience=Test.Audience.SELECTED_STUDENTS) & Q(audience_students=user))
        | (
            Q(audience=Test.Audience.SELECTED_COURSES)
            & (
                Q(audience_courses__in=enrolled_course_ids)
                | (Q(audience_courses__isnull=True) & Q(course_id__in=enrolled_course_ids))
                | (Q(audience_courses__isnull=True) & Q(test_series__course_id__in=enrolled_course_ids))
            )
        )
    ).distinct()


class TestListView(generics.ListAPIView):
    """
    List published tests with tabs: all | upcoming | available | attempted
    """
    permission_classes = [IsAuthenticated]
    serializer_class = TestListSerializer

    def get_queryset(self):
        user = self.request.user
        queryset = Test.objects.filter(is_published=True, is_deleted=False).select_related('exam', 'course').prefetch_related('test_questions')
        queryset = _filter_tests_for_user_audience(queryset, user)
        now = timezone.now()

        test_type = self.request.query_params.get('type')
        if test_type:
            queryset = queryset.filter(test_type=test_type)

        tab = self.request.query_params.get('status', 'all')
        if tab == 'upcoming':
            queryset = queryset.filter(start_time__gt=now)
        elif tab == 'available':
            queryset = queryset.filter(
                Q(start_time__isnull=True) | Q(start_time__lte=now),
                Q(end_time__isnull=True) | Q(end_time__gte=now)
            )
            # Exclude already submitted
            completed_test_ids = TestAttempt.objects.filter(
                user=user,
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            ).values_list('test_id', flat=True)
            queryset = queryset.exclude(id__in=completed_test_ids)
        elif tab == 'attempted':
            attempted_test_ids = TestAttempt.objects.filter(
                user=user,
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            ).values_list('test_id', flat=True)
            queryset = queryset.filter(id__in=attempted_test_ids)

        return queryset.order_by('-created_at')


class TestStartView(APIView):
    """
    Initializes or resumes a test attempt on the CBT exam runner.
    Sanitizes question data: Never leaks is_correct or solution_text to the browser during the exam!
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        test = Test.objects.filter(id=pk, is_published=True, is_deleted=False).first()
        if not test:
            return Response({'error': 'Test not found or not published.'}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_admin = bool(user.is_staff or getattr(user, 'role', '') == 'ADMIN')
        if not test.is_user_in_audience(user):
            return Response({'error': 'You are not part of the permitted audience for this exam.'}, status=status.HTTP_403_FORBIDDEN)

        now = timezone.now()
        if not is_admin and test.start_time and now < test.start_time:
            return Response({'error': 'This exam has not started yet.'}, status=status.HTTP_403_FORBIDDEN)
        if not is_admin and test.end_time and now > test.end_time:
            return Response({'error': 'This exam has expired.'}, status=status.HTTP_403_FORBIDDEN)

        # Check existing in-progress attempt
        attempt = TestAttempt.objects.filter(
            test=test,
            user=user,
            status=TestAttempt.Status.IN_PROGRESS
        ).first()

        if not attempt:
            # Check if user already submitted and test does not allow retakes
            completed = TestAttempt.objects.filter(
                test=test,
                user=user,
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            ).first()

            if completed:
                return Response({
                    'message': 'Test already completed.',
                    'already_submitted': True,
                    'attempt_id': str(completed.id)
                }, status=status.HTTP_200_OK)

            if not is_admin and test.end_time and now > test.end_time:
                return Response({'error': 'This exam window has closed.'}, status=status.HTTP_403_FORBIDDEN)

            # Create new attempt
            attempt = TestAttempt.objects.create(
                user=user,
                test=test,
                status=TestAttempt.Status.IN_PROGRESS,
                started_at=timezone.now(),
                answers={},
                question_states={}
            )

        # Build or fetch cached CBT layout (sections + sanitized questions)
        # Prevents high database load when hundreds of students launch the test at once
        cache_key = f"cbt_test_layout_{test.id}"
        cached_layout = cache.get(cache_key)

        if cached_layout:
            sections_data = cached_layout.get('sections', [])
            questions_data = cached_layout.get('questions', [])
        else:
            sections = list(test.sections.select_related('subject').order_by('order'))
            sections_data = [
                {
                    'id': str(s.id),
                    'name': s.name,
                    'subject_id': str(s.subject_id),
                    'subject_name': s.subject.name,
                    'order': s.order,
                    'instructions': s.instructions,
                }
                for s in sections
            ]

            test_questions = list(
                test.test_questions.select_related('question', 'section', 'question__subject')
                .prefetch_related('question__options')
                .order_by('order')
            )

            questions_data = []
            for tq in test_questions:
                q = tq.question
                # Secure options payload: never expose is_correct
                options = [
                    {
                        'id': str(opt.id),
                        'text': opt.option_text,
                        'image_url': opt.effective_image_url,
                    }
                    for opt in q.options.all()
                ]

                questions_data.append({
                    'id': str(q.id),
                    'test_question_id': str(tq.id),
                    'section_id': str(tq.section_id) if tq.section_id else (sections_data[0]['id'] if sections_data else None),
                    'order': tq.order,
                    'question_text': q.question_text,
                    'question_image_url': q.effective_question_image_url,
                    'question_type': q.question_type,
                    'difficulty': q.difficulty,
                    'positive_marks': float(tq.positive_marks),
                    'negative_marks': float(tq.negative_marks),
                    'options': options,
                })

            cache.set(cache_key, {'sections': sections_data, 'questions': questions_data}, timeout=3600)

        # Calculate time elapsed and remaining
        duration_seconds = test.duration_minutes * 60
        elapsed_seconds = max(0, int((timezone.now() - attempt.started_at).total_seconds()))
        if attempt.time_taken_seconds > elapsed_seconds:
            elapsed_seconds = attempt.time_taken_seconds

        time_remaining_seconds = max(0, duration_seconds - elapsed_seconds)

        student_name = user.get_full_name() or user.username
        student_code = getattr(getattr(user, 'student_profile', None), 'student_code', '') or ''
        watermark_text = f"{student_name} • {student_code}" if student_code else student_name

        return Response({
            'attempt_id': str(attempt.id),
            'test_id': str(test.id),
            'title': test.title,
            'duration_minutes': test.duration_minutes,
            'total_marks': test.total_marks,
            'instructions': test.instructions,
            'time_elapsed_seconds': elapsed_seconds,
            'time_remaining_seconds': time_remaining_seconds,
            'sections': sections_data,
            'questions': questions_data,
            'saved_answers': attempt.answers or {},
            'question_states': attempt.question_states or {},
            'watermark_text': watermark_text,
        }, status=status.HTTP_200_OK)


def _normalise_selected_options(ans_val) -> list:
    """
    Normalises ANY answer shape (list, dict with selected_options, comma string, empty)
    into an ordered, de-duplicated list of option-id strings.
    """
    if ans_val is None:
        return []
    if isinstance(ans_val, dict):
        if 'selected_options' in ans_val and ans_val['selected_options'] is not None:
            raw_items = ans_val['selected_options']
        else:
            raw_items = ans_val.get('text_answer', '')
    else:
        raw_items = ans_val

    tokens = []
    if isinstance(raw_items, (list, tuple)):
        for item in raw_items:
            if item is None:
                continue
            for part in str(item).split(','):
                s = part.strip()
                if s:
                    tokens.append(s)
    else:
        for part in str(raw_items).split(','):
            s = part.strip()
            if s:
                tokens.append(s)

    seen = set()
    ordered = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            ordered.append(tok)
    return ordered


class TestEventLogView(APIView):
    """
    Real-time interaction logger for the CBT interface:
    Captures per-question time spent, visits, answers, changes, and review marks.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        attempt = TestAttempt.objects.filter(id=pk, user=request.user).first()
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            return Response({'error': 'Attempt is already submitted.'}, status=status.HTTP_400_BAD_REQUEST)

        question_id = request.data.get('question_id')
        event_type = request.data.get('event_type') # 'visit', 'answer', 'clear', 'mark_review'
        raw_selected = request.data.get('selected_answer', '')
        if isinstance(raw_selected, (list, dict)):
            selected_answer = ','.join(_normalise_selected_options(raw_selected))
        else:
            selected_answer = str(raw_selected or '').strip()
        time_delta = max(0, int(request.data.get('time_spent_delta', 0)))

        if not question_id:
            return Response({'error': 'question_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        question = Question.objects.filter(id=question_id).first()
        if not question:
            return Response({'error': 'Question not found.'}, status=status.HTTP_404_NOT_FOUND)

        tq = TestQuestion.objects.filter(test=attempt.test, question=question).first()

        # Update or create log
        log, _ = QuestionAttemptLog.objects.get_or_create(
            attempt=attempt,
            question=question,
            defaults={
                'test_question': tq,
                'status': QuestionAttemptLog.Status.NOT_VISITED,
            }
        )

        if time_delta > 0:
            log.time_spent_seconds += time_delta
            attempt.time_taken_seconds += time_delta

        if event_type == 'visit':
            log.visit_count += 1
            if log.status == QuestionAttemptLog.Status.NOT_VISITED:
                log.status = QuestionAttemptLog.Status.SKIPPED

        elif event_type == 'answer':
            if selected_answer and selected_answer != log.selected_answer:
                if log.selected_answer:
                    log.answer_change_count += 1
                log.selected_answer = selected_answer
                if log.first_answer_time is None:
                    log.first_answer_time = attempt.time_taken_seconds
                log.final_answer_time = attempt.time_taken_seconds

                # State
                current_state = (attempt.question_states or {}).get(str(question_id))
                if current_state == 'MARKED_REVIEW' or request.data.get('mark_review'):
                    log.status = QuestionAttemptLog.Status.ANSWERED_AND_MARKED
                else:
                    log.status = QuestionAttemptLog.Status.CORRECT # provisional answered status

            # Save in attempt answers dictionary
            answers = attempt.answers or {}
            answers[str(question_id)] = selected_answer
            attempt.answers = answers

        elif event_type == 'clear':
            log.selected_answer = ''
            log.status = QuestionAttemptLog.Status.SKIPPED
            answers = attempt.answers or {}
            if str(question_id) in answers:
                del answers[str(question_id)]
            attempt.answers = answers

        elif event_type == 'mark_review':
            is_answered = bool(log.selected_answer)
            log.status = (
                QuestionAttemptLog.Status.ANSWERED_AND_MARKED
                if is_answered
                else QuestionAttemptLog.Status.MARKED_REVIEW
            )

        log.save()

        # Update palette state in attempt
        states = attempt.question_states or {}
        new_state = request.data.get('new_state')
        if new_state:
            states[str(question_id)] = new_state
            attempt.question_states = states

        attempt.save(update_fields=['answers', 'question_states', 'time_taken_seconds'])

        return Response({'status': 'ok', 'saved_state': new_state}, status=status.HTTP_200_OK)


class TestSubmitView(APIView):
    """
    Submits a test attempt (manually or auto-submit), scores all answers against the answer key,
    updates QuestionAttemptLogs, computes full TestAttemptAnalysis, and refreshes test ranks.
    Concurrency-safe via select_for_update() and transaction.atomic().
    """
    permission_classes = [IsAuthenticated]
    throttle_scope = 'test_submit'

    def post(self, request, pk):
        is_auto = bool(request.data.get('is_auto', False))
        final_answers = request.data.get('answers') or {}
        time_taken_param = request.data.get('time_taken_seconds')

        with transaction.atomic():
            attempt = TestAttempt.objects.select_for_update().filter(id=pk, user=request.user).first()
            if not attempt:
                return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

            # Idempotency guard: Return already submitted attempt without re-grading
            if attempt.status in [TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]:
                return Response({
                    'message': 'Attempt already submitted.',
                    'attempt_id': str(attempt.id),
                    'score': float(attempt.score),
                }, status=status.HTTP_200_OK)

            test = attempt.test
            now = timezone.now()
            max_duration_sec = (test.duration_minutes or 0) * 60
            if attempt.started_at and max_duration_sec > 0:
                server_elapsed = max(0, int((now - attempt.started_at).total_seconds()))
                # Allow 60s network grace; if exceeded, grade stored autosaved answers rather than late client edits
                if server_elapsed > (max_duration_sec + 60):
                    is_auto = True
                    if attempt.answers:
                        final_answers = attempt.answers
                time_taken = min(server_elapsed, max_duration_sec)
            else:
                time_taken = int(time_taken_param if time_taken_param is not None else (attempt.time_taken_seconds or 0))

            if not final_answers and attempt.answers:
                final_answers = attempt.answers
            test_questions = test.test_questions.select_related('question').prefetch_related('question__options')

            score = 0.0
            correct_count = 0
            incorrect_count = 0
            total_q = test_questions.count()

            for tq in test_questions:
                q = tq.question
                key_str = str(q.id)
                if key_str in final_answers and final_answers[key_str] is not None:
                    ans_val = final_answers[key_str]
                elif q.id in final_answers and final_answers[q.id] is not None:
                    ans_val = final_answers[q.id]
                else:
                    ans_val = ''
                is_multiple = q.question_type == Question.QuestionType.MULTIPLE_CHOICE
                sel_opts = []
                picked_ids = []
                if is_multiple:
                    picked_ids = _normalise_selected_options(ans_val)
                    user_ans = ','.join(picked_ids)
                elif isinstance(ans_val, dict):
                    sel_opts = ans_val.get('selected_options', [])
                    raw_text = ans_val.get('text_answer')
                    user_ans = str(sel_opts[0]) if sel_opts else ('' if raw_text is None else str(raw_text).strip())
                elif isinstance(ans_val, list):
                    sel_opts = ans_val
                    user_ans = str(sel_opts[0]) if sel_opts else ''
                else:
                    user_ans = '' if ans_val is None else str(ans_val).strip()

                log, _ = QuestionAttemptLog.objects.get_or_create(
                    attempt=attempt,
                    question=q,
                    defaults={'test_question': tq}
                )
                log.test_question = tq
                log.selected_answer = user_ans

                if isinstance(ans_val, dict):
                    time_val = ans_val.get('time_spent') or ans_val.get('time_spent_seconds')
                    if time_val is not None:
                        log.time_spent_seconds = int(time_val)
                    if 'visit_count' in ans_val:
                        log.visit_count = int(ans_val['visit_count'])
                    if 'status' in ans_val and ans_val['status']:
                        log.status = ans_val['status']

                if (is_multiple and not picked_ids) or (not is_multiple and user_ans == '' and not sel_opts):
                    log.is_correct = False
                    log.marks_awarded = Decimal('0.0')
                    log.status = QuestionAttemptLog.Status.SKIPPED
                    log.save()
                    continue

                # Evaluate correct answer based on question type
                is_correct = False
                if q.question_type == Question.QuestionType.NUMERICAL:
                    try:
                        user_float = float(user_ans)
                        if q.numerical_lower_bound is not None and q.numerical_upper_bound is not None:
                            is_correct = float(q.numerical_lower_bound) <= user_float <= float(q.numerical_upper_bound)
                        else:
                            correct_opt = q.options.filter(is_correct=True).first()
                            if correct_opt:
                                is_correct = abs(user_float - float(correct_opt.option_text.strip())) < 1e-4
                    except (ValueError, TypeError):
                        is_correct = False

                elif q.question_type == Question.QuestionType.MULTI_PART_NUMERICAL:
                    from apps.questions.evaluators import evaluate_multi_part_numerical
                    is_correct = evaluate_multi_part_numerical(q.multi_part_answers, ans_val.get('answer') if isinstance(ans_val, dict) and 'answer' in ans_val else user_ans)

                elif q.question_type == Question.QuestionType.SYMBOLIC_NUMERICAL:
                    from apps.questions.evaluators import evaluate_symbolic_numerical
                    is_correct = evaluate_symbolic_numerical(q.symbolic_answer, user_ans)

                elif is_multiple:
                    correct_ids = set(str(opt.id) for opt in q.options.all() if opt.is_correct)
                    is_correct = bool(correct_ids and set(picked_ids) == correct_ids)

                else:
                    # Single choice MCQ
                    for opt in q.options.all():
                        if opt.is_correct and (str(opt.id) == user_ans or opt.option_text.strip() == user_ans):
                            is_correct = True
                            break

                log.is_correct = is_correct
                if is_correct:
                    correct_count += 1
                    pos_m = float(tq.positive_marks)
                    score += pos_m
                    log.marks_awarded = Decimal(str(pos_m))
                    log.status = QuestionAttemptLog.Status.CORRECT
                else:
                    incorrect_count += 1
                    neg_m = float(tq.negative_marks)
                    score -= neg_m
                    log.marks_awarded = Decimal(str(-neg_m))
                    log.status = QuestionAttemptLog.Status.WRONG

                log.save()

            unattempted = max(0, total_q - (correct_count + incorrect_count))
            total_attempted = correct_count + incorrect_count
            accuracy = round((correct_count / total_attempted * 100), 2) if total_attempted > 0 else 0.0

            attempt.status = TestAttempt.Status.AUTO_SUBMITTED if is_auto else TestAttempt.Status.SUBMITTED
            attempt.is_completed = True
            attempt.score = Decimal(str(score))
            attempt.time_taken_seconds = time_taken
            attempt.correct_count = correct_count
            attempt.incorrect_count = incorrect_count
            attempt.unattempted_count = unattempted
            attempt.accuracy_percentage = Decimal(str(accuracy))
            attempt.submitted_at = timezone.now()
            attempt.completed_at = timezone.now()
            attempt.answers = final_answers
            attempt.save()

        # Trigger full performance analysis asynchronously via Celery (outside atomic transaction)
        from django.conf import settings
        from .tasks import compute_test_attempt_analysis_task
        analysis_data = {}
        redis_available = bool(getattr(settings, 'REDIS_URL', ''))
        always_eager = bool(getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False))

        if always_eager or not redis_available:
            analysis = compute_test_attempt_analysis(attempt)
            analysis_data = analysis.overview_data
        else:
            try:
                compute_test_attempt_analysis_task.delay(str(attempt.id))
            except Exception as e:
                logger.warning(f"Celery task dispatch failed or unavailable ({e}); running synchronously.")
                analysis = compute_test_attempt_analysis(attempt)
                analysis_data = analysis.overview_data

        return Response({
            'message': 'Test submitted successfully.',
            'status': 'PROCESSING' if not analysis_data else 'READY',
            'attempt_id': str(attempt.id),
            'test_id': str(test.id),
            'score': float(attempt.score),
            'total_marks': test.total_marks,
            'accuracy': float(accuracy),
            'correct_count': correct_count,
            'incorrect_count': incorrect_count,
            'unattempted_count': unattempted,
            'rank': attempt.rank,
            'percentile': float(attempt.percentile) if attempt.percentile is not None else None,
            'overview': analysis_data,
        }, status=status.HTTP_201_CREATED)


class TestResultView(APIView):
    """
    Returns full comprehensive result snapshot across all 8 tabs.
    Enforces authorization (student can only access their own results).
    Respects test schedule: if solutions are gated until test window closes, returns lock message.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        attempt = TestAttempt.objects.filter(id=pk).select_related('test').first()
        if not attempt:
            attempt = (
                TestAttempt.objects.filter(
                    test_id=pk,
                    user=request.user,
                    status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
                )
                .select_related('test')
                .order_by('-submitted_at', '-created_at')
                .first()
            )
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if attempt.user != user and not (user.is_staff or getattr(user, 'role', '') == 'ADMIN'):
            return Response({'error': 'You do not have permission to view this test attempt.'}, status=status.HTTP_403_FORBIDDEN)

        test = attempt.test
        now = timezone.now()

        # Check if solutions/results are locked until test window ends
        if not test.publish_results_immediately and test.end_time and now < test.end_time:
            return Response({
                'results_locked': True,
                'message': f"Detailed solutions and answer reviews will be unlocked after the test window closes on {test.end_time.strftime('%b %d, %Y at %I:%M %p')}.",
                'attempt_id': str(attempt.id),
                'test_title': test.title,
                'score': float(attempt.score),
                'total_marks': test.total_marks,
                'submitted_at': attempt.submitted_at,
            }, status=status.HTTP_200_OK)

        # Retrieve or compute snapshot
        analysis = getattr(attempt, 'analysis', None)
        if not analysis:
            analysis = compute_test_attempt_analysis(attempt)

        return Response({
            'results_locked': False,
            'attempt_id': str(attempt.id),
            'test_id': str(test.id),
            'test_title': test.title,
            'test_type': test.test_type,
            'overview': analysis.overview_data,
            'sections': analysis.sections_data,
            'chapters': analysis.chapters_data,
            'time_analysis': analysis.time_data,
            'attempt_strategy': analysis.strategy_data,
            'marks_analysis': analysis.marks_data,
            'comparison': analysis.comparison_data,
            'recommendations': analysis.recommendations_data,
            'score_distribution': analysis.score_distribution,
        }, status=status.HTTP_200_OK)


class TestQuestionsReviewView(APIView):
    """
    Returns detailed question-by-question review with student's answer, correct answer,
    LaTeX solution, difficulty, time spent, class statistics, and student reason tag.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        attempt = TestAttempt.objects.filter(id=pk).select_related('test').first()
        if not attempt:
            attempt = (
                TestAttempt.objects.filter(
                    test_id=pk,
                    user=request.user,
                    status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
                )
                .select_related('test')
                .order_by('-submitted_at', '-created_at')
                .first()
            )
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if attempt.user != user and not (user.is_staff or getattr(user, 'role', '') == 'ADMIN'):
            return Response({'error': 'Unauthorized.'}, status=status.HTTP_403_FORBIDDEN)

        logs = list(
            QuestionAttemptLog.objects.filter(attempt=attempt)
            .select_related('question', 'question__subject', 'question__chapter', 'test_question')
            .prefetch_related('question__options')
            .order_by('test_question__order', 'id')
        )

        # Class stats per question for this test
        all_logs = QuestionAttemptLog.objects.filter(
            attempt__test=attempt.test,
            attempt__status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
        ).values('question_id').annotate(
            total=Count('id'),
            correct=Count('id', filter=Q(is_correct=True)),
            avg_time=Avg('time_spent_seconds')
        )
        stats_map = {
            item['question_id']: {
                'accuracy': round((item['correct'] / item['total'] * 100), 1) if item['total'] > 0 else 0.0,
                'avg_time': round(float(item['avg_time'] or 0.0), 1)
            }
            for item in all_logs
        }

        serialized = []
        for log in logs:
            q = log.question
            options = [
                {
                    'id': str(opt.id),
                    'option_text': opt.option_text,
                    'image_url': opt.effective_image_url,
                    'is_correct': opt.is_correct,
                }
                for opt in q.options.all()
            ]
            correct_opts = [str(opt.id) for opt in q.options.all() if opt.is_correct]
            correct_ans = correct_opts[0] if correct_opts else ''

            st = stats_map.get(q.id, {'accuracy': 0.0, 'avg_time': 0.0})

            serialized.append({
                'log_id': str(log.id),
                'question_id': str(q.id),
                'order': log.test_question.order if log.test_question else 0,
                'section_id': str(log.test_question.section_id) if log.test_question and log.test_question.section_id else None,
                'question_text': q.question_text,
                'question_image_url': q.effective_question_image_url,
                'question_type': q.question_type,
                'difficulty': q.difficulty,
                'subject_name': q.subject.name if q.subject else '',
                'chapter_name': q.chapter.name if q.chapter else '',
                'selected_answer': log.selected_answer,
                'correct_answer': correct_ans,
                'correct_answers': correct_opts,
                'is_correct': log.is_correct,
                'status': log.status,
                'time_spent_seconds': log.time_spent_seconds,
                'class_avg_time_seconds': st['avg_time'],
                'class_accuracy_percentage': st['accuracy'],
                'visit_count': log.visit_count,
                'answer_change_count': log.answer_change_count,
                'marks_awarded': float(log.marks_awarded),
                'student_reason_tag': log.student_reason_tag,
                'is_bookmarked': log.is_bookmarked,
                'is_revised': log.is_revised,
                'solution_text': q.solution_text,
                'solution_image_url': q.effective_solution_image_url,
                'options': options,
            })

        return Response({'questions': serialized}, status=status.HTTP_200_OK)


from django.http import HttpResponse
import io
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from .analysis import compute_test_cohort_comparison


class TestAnalysisSectionView(APIView):
    """
    Returns section-specific analysis payload for the PERSONAL tab:
    overview, performance, potential, attempt, time, difficulty, journey, questions, recommendations
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, section):
        attempt = TestAttempt.objects.filter(id=pk).select_related('test').first()
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if attempt.user != user and not (user.is_staff or getattr(user, 'role', '') == 'ADMIN'):
            return Response({'error': 'Unauthorized.'}, status=status.HTTP_403_FORBIDDEN)

        analysis = getattr(attempt, 'analysis', None)
        if not analysis:
            analysis = compute_test_attempt_analysis(attempt)

        sec = section.lower()
        if sec == 'overview':
            return Response(analysis.overview_data, status=status.HTTP_200_OK)
        elif sec == 'performance':
            return Response(analysis.sections_data, status=status.HTTP_200_OK)
        elif sec == 'potential':
            return Response(analysis.marks_data, status=status.HTTP_200_OK)
        elif sec == 'attempt':
            return Response(analysis.strategy_data, status=status.HTTP_200_OK)
        elif sec == 'time':
            return Response(analysis.time_data, status=status.HTTP_200_OK)
        elif sec == 'difficulty':
            diff_data = (analysis.comparison_data or {}).get('difficulty_analysis', {})
            return Response(diff_data, status=status.HTTP_200_OK)
        elif sec == 'journey':
            q_journey = (analysis.comparison_data or {}).get('question_journey', [])
            return Response({'question_journey': q_journey}, status=status.HTTP_200_OK)
        elif sec == 'questions':
            return Response({
                'single_choice_grid': (analysis.comparison_data or {}).get('single_choice_grid', []),
                'numerical_grid': (analysis.comparison_data or {}).get('numerical_grid', []),
                'painful_questions': (analysis.comparison_data or {}).get('painful_questions', []),
            }, status=status.HTTP_200_OK)
        elif sec == 'recommendations':
            return Response({'recommendations': analysis.recommendations_data}, status=status.HTTP_200_OK)
        else:
            return Response({'error': f'Invalid section "{section}".'}, status=status.HTTP_400_BAD_REQUEST)


class TestAnalysisComparativeView(APIView):
    """
    Returns comparative cohort analytics (You, Top 10%ile, Top 25%ile, Average).
    If fewer than 10 submitted attempts exist, returns 'Not enough attempts yet'.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        attempt = TestAttempt.objects.filter(id=pk).select_related('test').first()
        if not attempt:
            attempt = (
                TestAttempt.objects.filter(
                    test_id=pk,
                    user=request.user,
                    status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
                )
                .select_related('test')
                .order_by('-submitted_at', '-created_at')
                .first()
            )
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if attempt.user != user and not (user.is_staff or getattr(user, 'role', '') == 'ADMIN'):
            return Response({'error': 'Unauthorized.'}, status=status.HTTP_403_FORBIDDEN)

        cohort_data = compute_test_cohort_comparison(attempt.test, attempt)
        return Response(cohort_data, status=status.HTTP_200_OK)


class TestNotesView(APIView):
    """
    Saves up to 3 personal learning notes for a test attempt.
    POST /api/tests/attempts/{pk}/notes/
    Payload: { "notes": ["Note 1", "Note 2", "Note 3"] }
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        attempt = TestAttempt.objects.filter(id=pk, user=request.user).first()
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        raw_notes = request.data.get('notes', [])
        if not isinstance(raw_notes, list):
            return Response({'error': 'Notes must be a list of strings.'}, status=status.HTTP_400_BAD_REQUEST)

        cleaned_notes = [str(n).strip() for n in raw_notes[:3] if str(n).strip()]
        attempt.notes = cleaned_notes
        attempt.save(update_fields=['notes'])

        if hasattr(attempt, 'analysis') and attempt.analysis:
            ov = attempt.analysis.overview_data or {}
            ov['notes'] = cleaned_notes
            attempt.analysis.overview_data = ov
            attempt.analysis.save(update_fields=['overview_data'])

        return Response({
            'message': 'Notes saved successfully.',
            'notes': cleaned_notes,
        }, status=status.HTTP_200_OK)


class TestReportPdfView(APIView):
    """
    Generates and downloads a clean, printable PDF report for the Test Attempt.
    GET /api/tests/attempts/{pk}/report.pdf
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        attempt = TestAttempt.objects.filter(id=pk).select_related('test', 'user').first()
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if attempt.user != user and not (user.is_staff or getattr(user, 'role', '') == 'ADMIN'):
            return Response({'error': 'Unauthorized.'}, status=status.HTTP_403_FORBIDDEN)

        test = attempt.test
        analysis = getattr(attempt, 'analysis', None)
        if not analysis:
            analysis = compute_test_attempt_analysis(attempt)

        ov = analysis.overview_data or {}

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Heading1'],
            fontSize=18,
            leading=22,
            textColor=colors.HexColor('#0F172A'),
            alignment=1,
            spaceAfter=6
        )
        subtitle_style = ParagraphStyle(
            'DocSubtitle',
            parent=styles['Normal'],
            fontSize=10,
            leading=14,
            textColor=colors.HexColor('#64748B'),
            alignment=1,
            spaceAfter=14
        )

        elements.append(Paragraph("ANKIT JEE - Comprehensive Test Analysis Report", title_style))
        elements.append(Paragraph(f"Test: <b>{test.title}</b> | Student: <b>{attempt.user.email}</b>", subtitle_style))
        elements.append(Spacer(1, 8))

        summary_data = [
            ['Metric', 'Your Result', 'Benchmark'],
            ['Score', f"{ov.get('score', 0)} / {ov.get('total_marks', 0)} ({ov.get('percentage', 0)}%)", f"Cutoff: {ov.get('cutoff_score', 0)}"],
            ['Rank', f"#{ov.get('rank', 'N/A')} of {ov.get('total_participants', 1)}", f"Topper: {ov.get('topper_score', 0)}"],
            ['Percentile', f"{ov.get('percentile', 'N/A')}%" if ov.get('percentile') is not None else 'Too few attempts', f"Avg Score: {ov.get('average_score', 0)}"],
            ['Accuracy', f"{ov.get('accuracy', 0)}%", f"Attempted: {ov.get('qs_attempted', 0)}/{ov.get('total_questions', 0)}"],
            ['Positive / Negative', f"+{ov.get('positive_score', 0)} / -{ov.get('negative_lost', 0)}", 'Marking: +4 / -1'],
            ['Time Taken', f"{round(ov.get('time_taken_seconds', 0) / 60, 1)} mins", f"Allowed: {test.duration_minutes} mins"],
        ]
        summary_table = Table(summary_data, colWidths=[170, 200, 170])
        summary_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0F172A')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 9),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#F8FAFC'), colors.white]),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
        ]))
        elements.append(summary_table)
        elements.append(Spacer(1, 14))

        sec_info = (analysis.sections_data or {})
        sections_list = sec_info.get('sections', []) if isinstance(sec_info, dict) else []
        if sections_list:
            elements.append(Paragraph("<b>Subject-wise Breakdown</b>", styles['Heading3']))
            sec_data = [['Subject', 'Score', 'Max Marks', 'Attempted', 'Correct', 'Wrong', 'Accuracy %']]
            for s in sections_list:
                sec_data.append([
                    s.get('subject_name', s.get('name', 'Subject')),
                    str(s.get('score', 0)),
                    str(s.get('max_marks', 0)),
                    str(s.get('attempted', 0)),
                    str(s.get('correct', 0)),
                    str(s.get('incorrect', 0)),
                    f"{s.get('accuracy', 0)}%"
                ])
            sec_table = Table(sec_data, colWidths=[130, 68, 68, 68, 68, 68, 70])
            sec_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E293B')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#F8FAFC'), colors.white]),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
            ]))
            elements.append(sec_table)
            elements.append(Spacer(1, 14))

        notes = ov.get('notes', [])
        if notes:
            elements.append(Paragraph("<b>Personal Key Learnings</b>", styles['Heading3']))
            for idx, n in enumerate(notes):
                elements.append(Paragraph(f"{idx + 1}. {n}", styles['Normal']))
                elements.append(Spacer(1, 3))

        doc.build(elements)
        buffer.seek(0)

        response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="Test_Analysis_{test.id}_{attempt.id}.pdf"'
        return response


class QuestionTagUpdateView(APIView):
    """
    Saves student reason tag (CONCEPT_GAP, SILLY, GUESS, etc.) and bookmark status.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        attempt = TestAttempt.objects.filter(id=pk, user=request.user).first()
        if not attempt:
            return Response({'error': 'Attempt not found.'}, status=status.HTTP_404_NOT_FOUND)

        question_id = request.data.get('question_id')
        log = QuestionAttemptLog.objects.filter(attempt=attempt, question_id=question_id).first()
        if not log:
            return Response({'error': 'Question attempt log not found.'}, status=status.HTTP_404_NOT_FOUND)

        reason_tag = request.data.get('student_reason_tag')
        if reason_tag and reason_tag in QuestionAttemptLog.ReasonTag.values:
            log.student_reason_tag = reason_tag

        if 'is_bookmarked' in request.data:
            log.is_bookmarked = bool(request.data['is_bookmarked'])

        if 'is_revised' in request.data:
            log.is_revised = bool(request.data['is_revised'])

        log.save()
        return Response({
            'message': 'Updated successfully.',
            'log_id': str(log.id),
            'student_reason_tag': log.student_reason_tag,
            'is_bookmarked': log.is_bookmarked,
            'is_revised': log.is_revised,
        }, status=status.HTTP_200_OK)


class TestSeriesListView(APIView):
    """
    Lists test series inside a course for students.
    Entitled/enrolled students receive full series and test cards with states.
    Non-entitled students receive LOCKED series:
    title, price, course_addon_id, tests_count only; no test details.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        course_id = request.query_params.get('course')
        if not course_id:
            return Response({'error': 'course query parameter is required.'}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Fetch published course
        course = Course.objects.filter(
            models.Q(id=course_id) | models.Q(slug=course_id),
            is_published=True
        ).first()
        if not course:
            return Response({'error': 'Course not found.'}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(request.user, 'role', '') == 'ADMIN' or request.user.is_staff
        is_course_enrolled = is_admin or Enrollment.objects.filter(
            user=request.user, course=course, status='ACTIVE'
        ).exists()

        entitled_addon_ids = set()
        if not is_course_enrolled:
            entitled_addon_ids = set(
                Entitlement.objects.filter(
                    user=request.user, course=course
                ).values_list('course_addon_id', flat=True)
            )

        # 2. Fetch published test series with tests prefetched
        series_qs = TestSeries.objects.filter(
            course=course,
            is_published=True
        ).select_related('course_addon').prefetch_related(
            models.Prefetch(
                'tests',
                queryset=Test.objects.filter(is_published=True).select_related('exam').order_by('priority', '-start_time', '-created_at')
            )
        ).order_by('order', 'created_at')

        # 3. Collect tests for entitled series to prefetch attempts in 1 query
        entitled_tests = []
        for s in series_qs:
            is_entitled = is_course_enrolled or (s.course_addon_id and s.course_addon_id in entitled_addon_ids)
            if is_entitled:
                entitled_tests.extend(list(s.tests.all()))

        test_ids = [t.id for t in entitled_tests]
        attempt_by_test_id = {}
        if test_ids:
            attempts = TestAttempt.objects.filter(
                user=request.user,
                test_id__in=test_ids
            ).order_by('-created_at')
            for att in attempts:
                if att.test_id not in attempt_by_test_id:
                    attempt_by_test_id[att.test_id] = att

        now = timezone.now()
        data = []
        for s in series_qs:
            is_entitled = is_course_enrolled or (s.course_addon_id and s.course_addon_id in entitled_addon_ids)
            tests_list = list(s.tests.all())
            tests_count = len(tests_list)

            if not is_entitled:
                data.append({
                    'id': str(s.id),
                    'title': s.title,
                    'description': s.description,
                    'order': s.order,
                    'price': str(s.price) if s.price else None,
                    'course_addon_id': str(s.course_addon_id) if s.course_addon_id else None,
                    'tests_count': tests_count,
                    'is_locked': True,
                    'lock_reason': 'not_enrolled',
                    'tests': [],
                })
            else:
                tests_data = []
                for t in tests_list:
                    att = attempt_by_test_id.get(t.id)
                    is_submitted = att and att.status in [TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
                    is_in_progress = att and att.status == TestAttempt.Status.IN_PROGRESS

                    if is_submitted:
                        state = 'View Result'
                    elif t.start_time and t.start_time > now:
                        state = 'Starts in'
                    elif t.end_time and t.end_time < now:
                        state = 'Expired'
                    else:
                        state = 'Resume' if is_in_progress else 'Start'

                    tests_data.append({
                        'id': str(t.id),
                        'title': t.title,
                        'test_type': t.test_type,
                        'duration_minutes': t.duration_minutes,
                        'total_marks': t.total_marks,
                        'start_time': t.start_time.isoformat() if t.start_time else None,
                        'end_time': t.end_time.isoformat() if t.end_time else None,
                        'state': state,
                        'priority': t.priority,
                        'exam_name': t.exam.name if t.exam else None,
                        'attempt': {
                            'id': str(att.id),
                            'status': att.status,
                            'score': float(att.score),
                            'rank': att.rank,
                            'percentile': float(att.percentile) if att.percentile is not None else None,
                        } if att else None,
                    })

                data.append({
                    'id': str(s.id),
                    'title': s.title,
                    'description': s.description,
                    'order': s.order,
                    'price': str(s.price) if s.price else None,
                    'course_addon_id': str(s.course_addon_id) if s.course_addon_id else None,
                    'tests_count': tests_count,
                    'is_locked': False,
                    'lock_reason': None,
                    'tests': tests_data,
                })

        return Response(data)


class ExamsListView(APIView):
    """
    Server-side classified exams list for students:
    - Present: live right now (or open-ended)
    - Upcoming: start in future
    - Completed: submitted by user or expired
    Card states: Start, Resume, View Result, Starts in, Expired.
    No N+1 queries.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        course_id = request.query_params.get('course')
        now = timezone.now()

        # 1. Fetch published tests visible to this student's audience
        tests_qs = Test.objects.filter(is_published=True, is_deleted=False).select_related('exam', 'course', 'test_series')
        tests_qs = _filter_tests_for_user_audience(tests_qs, request.user)
        if course_id:
            tests_qs = tests_qs.filter(
                Q(course_id=course_id)
                | Q(audience_courses=course_id)
                | Q(test_series__course_id=course_id)
                | Q(audience=Test.Audience.ALL_LOGGED_IN)
                | (Q(audience=Test.Audience.SELECTED_STUDENTS) & Q(audience_students=request.user))
            ).distinct()

        tests_list = list(tests_qs)
        test_ids = [t.id for t in tests_list]

        # 2. Fetch all student attempts for these tests in a single query (no N+1)
        attempts = TestAttempt.objects.filter(
            user=request.user,
            test_id__in=test_ids
        ).order_by('-created_at')

        attempt_by_test_id = {}
        for att in attempts:
            if att.test_id not in attempt_by_test_id:
                attempt_by_test_id[att.test_id] = att

        present = []
        upcoming = []
        completed = []

        for t in tests_list:
            att = attempt_by_test_id.get(t.id)
            is_submitted = att and att.status in [TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            is_in_progress = att and att.status == TestAttempt.Status.IN_PROGRESS

            # Determine state and bucket
            if is_submitted:
                state = 'View Result'
                bucket = completed
            elif t.start_time and t.start_time > now:
                state = 'Starts in'
                bucket = upcoming
            elif t.end_time and t.end_time < now:
                state = 'Expired'
                bucket = completed
            else:
                state = 'Resume' if is_in_progress else 'Start'
                bucket = present

            # Format card item
            card = {
                'id': str(t.id),
                'title': t.title,
                'test_type': t.test_type,
                'duration_minutes': t.duration_minutes,
                'total_marks': t.total_marks,
                'start_time': t.start_time.isoformat() if t.start_time else None,
                'end_time': t.end_time.isoformat() if t.end_time else None,
                'state': state,
                'priority': t.priority,
                'created_at': t.created_at.isoformat() if t.created_at else None,
                'exam_name': t.exam.name if t.exam else None,
                'series_title': t.test_series.title if t.test_series else None,
                'attempt': {
                    'id': str(att.id),
                    'status': att.status,
                    'score': float(att.score),
                    'rank': att.rank,
                    'percentile': float(att.percentile) if att.percentile is not None else None,
                } if att else None,
            }
            bucket.append((t, card))

        # Sort: newest start first, then Test.priority descending, then created_at descending
        def sort_key(item):
            t, _ = item
            start_ts = t.start_time.timestamp() if t.start_time else 0.0
            created_ts = t.created_at.timestamp() if t.created_at else 0.0
            return (start_ts, t.priority, created_ts)

        present.sort(key=sort_key, reverse=True)
        upcoming.sort(key=sort_key, reverse=True)
        completed.sort(key=sort_key, reverse=True)

        return Response({
            'present': [card for _, card in present],
            'upcoming': [card for _, card in upcoming],
            'completed': [card for _, card in completed],
        })


class TestRankBoardView(APIView):
    """
    Enforces backend gating for the test rank board / leaderboard:
    - Student must have submitted an attempt
    - Admin must have rank_board_enabled=True
    - Current time must be past rank_publish_time (if set)
    Returns student's own rank, percentile, and leaderboard.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        test = Test.objects.filter(id=pk, is_published=True, is_deleted=False).first()
        if not test:
            return Response({'error': 'Test not found or not published.'}, status=status.HTTP_404_NOT_FOUND)

        # 1. Require student submitted attempt
        attempt = TestAttempt.objects.filter(
            test=test, user=request.user,
            status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
        ).order_by('-score').first()

        if not attempt:
            return Response({
                'error': 'You must complete and submit this test to view the rank board.',
                'locked': True,
                'reason': 'NOT_SUBMITTED'
            }, status=status.HTTP_403_FORBIDDEN)

        # 2. Check admin gating flag
        if not test.rank_board_enabled:
            return Response({
                'error': 'Rank board is disabled for this test by the instructor.',
                'locked': True,
                'reason': 'DISABLED_BY_ADMIN'
            }, status=status.HTTP_403_FORBIDDEN)

        # 3. Check rank publish time
        now = timezone.now()
        if test.rank_publish_time and test.rank_publish_time > now:
            return Response({
                'error': 'Rank board will be published once the scheduled window closes.',
                'locked': True,
                'reason': 'SCHEDULED',
                'publish_time': test.rank_publish_time.isoformat()
            }, status=status.HTTP_403_FORBIDDEN)

        # 4. Generate rank board
        all_attempts = (
            TestAttempt.objects.filter(
                test=test,
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            )
            .select_related('user', 'user__student_profile')
            .order_by('-score', 'time_taken_seconds')
        )
        total_participants = all_attempts.count()

        leaderboard = []
        for idx, att in enumerate(all_attempts[:50]):
            name = (att.user.get_full_name() or att.user.username or 'Student').strip()
            # Mask student name for privacy (e.g., Ankit S. or S***r)
            parts = name.split()
            if len(parts) >= 2:
                masked_name = f"{parts[0]} {parts[1][0]}."
            elif len(name) > 2:
                masked_name = f"{name[0]}***{name[-1]}"
            else:
                masked_name = name

            is_own = (att.user_id == request.user.id)
            leaderboard.append({
                'rank': att.rank or (idx + 1),
                'name': name if is_own else masked_name,
                'is_current_user': is_own,
                'score': float(att.score),
                'percentile': float(att.percentile) if att.percentile is not None else None,
                'time_taken_seconds': att.time_taken_seconds,
            })

        # Cohort summary stats
        topper_score = float(all_attempts[0].score) if total_participants > 0 else 0.0
        avg_score = float(all_attempts.aggregate(avg=Avg('score'))['avg'] or 0.0)

        return Response({
            'test_id': str(test.id),
            'test_title': test.title,
            'total_marks': float(test.total_marks),
            'total_participants': total_participants,
            'own_rank': attempt.rank,
            'own_percentile': float(attempt.percentile) if attempt.percentile is not None else None,
            'own_score': float(attempt.score),
            'topper_score': topper_score,
            'average_score': round(avg_score, 2),
            'leaderboard': leaderboard,
        })


class StudentAnalyticsView(APIView):
    """
    Student-only dashboard graphs:
    - DPP attempt rate & accuracy
    - Time spent
    - Score trend across recent tests
    - Subject and chapter strength
    Scoped to the student's selected course.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        course_id = request.query_params.get('course')

        # 1. DPP analytics
        dpp_qs = DPPAttempt.objects.filter(user=user)
        if course_id:
            dpp_qs = dpp_qs.filter(dpp__course_id=course_id)

        dpp_count = dpp_qs.count()
        dpp_correct = sum(d.correct_count for d in dpp_qs)
        dpp_total_qs = sum(d.total_questions for d in dpp_qs)
        dpp_accuracy = round((dpp_correct / dpp_total_qs * 100), 1) if dpp_total_qs > 0 else 0.0

        # 2. Test attempts score trend
        test_attempts_qs = (
            TestAttempt.objects.filter(
                user=user,
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            )
            .select_related('test')
            .order_by('-submitted_at', '-completed_at')[:10]
        )
        if course_id:
            test_attempts_qs = test_attempts_qs.filter(test__course_id=course_id)

        score_trend = []
        for att in reversed(list(test_attempts_qs)):
            score_trend.append({
                'test_id': str(att.test.id),
                'test_title': att.test.title,
                'score': float(att.score),
                'total_marks': float(att.test.total_marks),
                'percentage': round((float(att.score) / float(att.test.total_marks) * 100), 1) if att.test.total_marks > 0 else 0.0,
                'date': (att.submitted_at or att.completed_at or att.created_at).strftime('%d %b'),
                'rank': att.rank,
                'accuracy': float(att.accuracy_percentage),
            })

        # 3. Subject strength
        logs_qs = QuestionAttemptLog.objects.filter(attempt__user=user).select_related('question__chapter__subject')
        if course_id:
            logs_qs = logs_qs.filter(attempt__test__course_id=course_id)

        subject_map = {}
        for log in logs_qs:
            subj_name = 'General'
            if log.question and log.question.chapter and log.question.chapter.subject:
                subj_name = log.question.chapter.subject.name

            if subj_name not in subject_map:
                subject_map[subj_name] = {'total': 0, 'correct': 0, 'time_seconds': 0}

            subject_map[subj_name]['total'] += 1
            if log.is_correct:
                subject_map[subj_name]['correct'] += 1
            subject_map[subj_name]['time_seconds'] += log.time_spent_seconds

        subject_strength = []
        for name, data in subject_map.items():
            acc = round((data['correct'] / data['total'] * 100), 1) if data['total'] > 0 else 0.0
            subject_strength.append({
                'subject': name,
                'accuracy': acc,
                'total_questions': data['total'],
                'avg_time_seconds': round(data['time_seconds'] / data['total'], 1) if data['total'] > 0 else 0,
            })

        return Response({
            'dpp': {
                'attempts_count': dpp_count,
                'total_questions': dpp_total_qs,
                'accuracy': dpp_accuracy,
            },
            'score_trend': score_trend,
            'subject_strength': subject_strength,
        })
