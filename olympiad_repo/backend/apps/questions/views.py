from decimal import Decimal, InvalidOperation
from django.core.exceptions import ValidationError
from django.db import models
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import Course, CourseChapter, Enrollment
from apps.progress.models import DPPAttempt
from .models import Question, QuestionOption, PYQ, DPP, DPPQuestion
from .serializers import QuestionSerializer, DPPSerializer, DPPQuestionSerializer


def _user_can_access_dpp(user, dpp: DPP):
    """
    Checks enrollment / admin access for course-scoped DPPs.
    """
    if not user or not user.is_authenticated:
        return False, Response({'error': 'Authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
    if user.is_staff or getattr(user, 'role', '') == 'ADMIN':
        return True, None

    if dpp.course_id:
        is_enrolled = Enrollment.objects.filter(
            user=user,
            course_id=dpp.course_id,
            status='ACTIVE',
        ).exists()
        if not is_enrolled:
            return False, Response(
                {'error': 'Enrollment in this course is required to access its DPPs.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return True, None

    # If chapter is explicitly linked to courses, require active enrollment in one of them
    linked_course_ids = list(
        CourseChapter.objects.filter(chapter_id=dpp.chapter_id).values_list('course_id', flat=True)
    )
    if linked_course_ids:
        is_enrolled = Enrollment.objects.filter(
            user=user,
            course_id__in=linked_course_ids,
            status='ACTIVE',
        ).exists()
        if not is_enrolled:
            return False, Response(
                {'error': 'Enrollment in an eligible course is required to access this DPP.'},
                status=status.HTTP_403_FORBIDDEN,
            )
    return True, None

class DPPListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DPPSerializer

    def get_queryset(self):
        queryset = DPP.objects.filter(is_published=True)
        chapter_param = self.request.query_params.get('chapter', None)
        subject_param = self.request.query_params.get('subject', None)
        course_param = self.request.query_params.get('course', None)

        if course_param:
            queryset = queryset.filter(
                models.Q(course_id=course_param) | models.Q(course__isnull=True)
            )

        if chapter_param:
            try:
                queryset = queryset.filter(
                    models.Q(chapter_id=chapter_param) |
                    models.Q(chapter__slug=chapter_param)
                )
            except (ValidationError, ValueError):
                queryset = queryset.filter(chapter__slug=chapter_param)

        if subject_param:
            try:
                queryset = queryset.filter(
                    models.Q(chapter__subject_id=subject_param) |
                    models.Q(chapter__subject__slug=subject_param) |
                    models.Q(chapter__category__subject_id=subject_param) |
                    models.Q(chapter__category__subject__slug=subject_param)
                )
            except (ValidationError, ValueError):
                queryset = queryset.filter(
                    models.Q(chapter__subject__slug=subject_param) |
                    models.Q(chapter__category__subject__slug=subject_param)
                )

        return queryset.order_by('dpp_number', 'title')

class DPPQuestionsView(APIView):
    """
    Returns DPP question metadata for practice quiz execution.
    Answers and explanations are intentionally stripped to prevent client-side inspection leakage.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        dpp = get_object_or_404(DPP, id=pk, is_published=True)
        allowed, err_resp = _user_can_access_dpp(request.user, dpp)
        if not allowed:
            return err_resp

        dpp_questions = dpp.dpp_questions.select_related('question').prefetch_related('question__options').all().order_by('order')
        dpp_data = DPPSerializer(dpp).data

        questions_list = []
        for dq in dpp_questions:
            q = dq.question
            options_list = []
            if q.question_type not in (
                Question.QuestionType.NUMERICAL,
                Question.QuestionType.MULTI_PART_NUMERICAL,
                Question.QuestionType.SYMBOLIC_NUMERICAL,
            ):
                for opt in q.options.all():
                    options_list.append({
                        'id': str(opt.id),
                        'text': opt.option_text,
                        'image_url': opt.effective_image_url,
                    })

            multi_part_labels = []
            if q.question_type == Question.QuestionType.MULTI_PART_NUMERICAL and isinstance(q.multi_part_answers, dict):
                multi_part_labels = list(q.multi_part_answers.keys())

            questions_list.append({
                'id': str(q.id),
                'questionText': q.question_text,
                'question_type': q.question_type,
                'question_image_url': q.effective_question_image_url,
                'ideal_time_seconds': q.ideal_time_seconds,
                'options': options_list,
                'multi_part_labels': multi_part_labels,
                'positive_marks': dq.positive_marks,
                'negative_marks': dq.negative_marks,
            })

        # Fetch or initialize in-progress attempt for resume & server-enforced timer
        in_progress = DPPAttempt.objects.filter(
            user=request.user, dpp=dpp, status=DPPAttempt.Status.IN_PROGRESS
        ).order_by('-started_at', '-created_at').first()

        if not in_progress and request.query_params.get('start') in ('1', 'true', 'True'):
            in_progress = DPPAttempt.objects.create(
                user=request.user,
                dpp=dpp,
                status=DPPAttempt.Status.IN_PROGRESS,
                started_at=timezone.now(),
                total_questions=len(questions_list),
            )

        remaining_seconds = (dpp.duration_minutes or 20) * 60
        if in_progress and in_progress.started_at:
            elapsed = max(0, int((timezone.now() - in_progress.started_at).total_seconds()))
            remaining_seconds = max(0, ((dpp.duration_minutes or 20) * 60) - elapsed)

        student_name = request.user.get_full_name() or request.user.username
        student_code = getattr(getattr(request.user, 'student_profile', None), 'student_code', '') or ''
        dpp_data['watermark_text'] = f"{student_name} • {student_code}" if student_code else student_name
        dpp_data['questions'] = questions_list
        dpp_data['in_progress_attempt'] = {
            'attempt_id': str(in_progress.id),
            'answers': in_progress.answers or {},
            'marked_for_review': in_progress.marked_for_review or [],
            'time_spent_by_question': in_progress.time_spent_by_question or {},
            'remaining_seconds': remaining_seconds,
        } if in_progress else None
        return Response(dpp_data)


class DPPAttemptAutosaveView(APIView):
    """
    Autosaves student responses, marked-for-review list, and per-question time for an active DPP attempt.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        dpp = get_object_or_404(DPP, id=pk, is_published=True)
        allowed, err_resp = _user_can_access_dpp(request.user, dpp)
        if not allowed:
            return err_resp

        attempt = DPPAttempt.objects.filter(
            user=request.user, dpp=dpp, status=DPPAttempt.Status.IN_PROGRESS
        ).order_by('-started_at', '-created_at').first()

        if not attempt:
            attempt = DPPAttempt.objects.create(
                user=request.user,
                dpp=dpp,
                status=DPPAttempt.Status.IN_PROGRESS,
                started_at=timezone.now(),
                total_questions=dpp.dpp_questions.count(),
            )

        answers = request.data.get('answers')
        if isinstance(answers, dict):
            attempt.answers = answers
        marked = request.data.get('marked_for_review')
        if isinstance(marked, list):
            attempt.marked_for_review = marked
        time_spent = request.data.get('time_spent_by_question')
        if isinstance(time_spent, dict):
            attempt.time_spent_by_question = time_spent
        attempt.save(update_fields=['answers', 'marked_for_review', 'time_spent_by_question', 'updated_at'])

        elapsed = max(0, int((timezone.now() - (attempt.started_at or attempt.created_at)).total_seconds()))
        remaining_seconds = max(0, ((dpp.duration_minutes or 20) * 60) - elapsed)
        return Response({
            'attempt_id': str(attempt.id),
            'remaining_seconds': remaining_seconds,
            'saved': True,
        }, status=status.HTTP_200_OK)


class DPPSubmitView(APIView):
    """
    Submits student responses for grading (supports SINGLE, MULTIPLE, and NUMERICAL).
    Enforces server-side timer and persists results in DPPAttempt.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        dpp = get_object_or_404(DPP, id=pk, is_published=True)
        allowed, err_resp = _user_can_access_dpp(request.user, dpp)
        if not allowed:
            return err_resp

        attempt = DPPAttempt.objects.filter(
            user=request.user, dpp=dpp, status=DPPAttempt.Status.IN_PROGRESS
        ).order_by('-started_at', '-created_at').first()

        timed_out = False
        if attempt and attempt.started_at and dpp.duration_minutes:
            elapsed = (timezone.now() - attempt.started_at).total_seconds()
            # Allow 30s network grace; if exceeded, grade stored autosaved answers rather than late client edits
            if elapsed > (dpp.duration_minutes * 60 + 30):
                timed_out = True

        answers = (attempt.answers if (timed_out and attempt and attempt.answers) else request.data.get('answers', {})) or {}
        time_spent = request.data.get('time_spent_by_question') or (attempt.time_spent_by_question if attempt else {})
        marked = request.data.get('marked_for_review') or (attempt.marked_for_review if attempt else [])

        dpp_questions = dpp.dpp_questions.select_related('question').prefetch_related('question__options').all().order_by('order')

        correct = 0
        incorrect = 0
        score = 0
        total = dpp_questions.count()
        solutions = {}
        per_question = []

        for dq in dpp_questions:
            q = dq.question
            raw_ans = answers.get(str(q.id), answers.get(q.id, ''))
            user_ans = '' if raw_ans is None else str(raw_ans).strip()

            correct_opts = [str(opt.id) for opt in q.options.all() if opt.is_correct]
            correct_ans_id = correct_opts[0] if correct_opts else ''
            solutions[str(q.id)] = {
                'question_type': q.question_type,
                'correctAnswerId': correct_ans_id,
                'correctOptions': correct_opts,
                'correctNumericalLower': str(q.numerical_lower_bound) if q.numerical_lower_bound is not None else None,
                'correctNumericalUpper': str(q.numerical_upper_bound) if q.numerical_upper_bound is not None else None,
                'correctMultiPartAnswers': q.multi_part_answers,
                'correctSymbolicAnswer': q.symbolic_answer or None,
                'explanation': q.solution_text or 'Detailed step-by-step solution provided.',
                'solution_image_url': q.effective_solution_image_url,
            }

            if (isinstance(raw_ans, list) and len(raw_ans) == 0) or (isinstance(raw_ans, dict) and not any(str(v).strip() for v in raw_ans.values())) or (not isinstance(raw_ans, dict) and not user_ans):
                per_question.append({
                    'question_id': str(q.id),
                    'status': 'UNATTEMPTED',
                    'time_spent_seconds': int((time_spent or {}).get(str(q.id), 0) or 0),
                })
                continue

            is_correct = False
            if q.question_type == Question.QuestionType.NUMERICAL:
                try:
                    num_val = Decimal(user_ans)
                    low = q.numerical_lower_bound
                    high = q.numerical_upper_bound if q.numerical_upper_bound is not None else low
                    if low is not None and high is not None and low <= num_val <= high:
                        is_correct = True
                except (InvalidOperation, ValueError):
                    is_correct = False
            elif q.question_type == Question.QuestionType.MULTI_PART_NUMERICAL:
                from apps.questions.evaluators import evaluate_multi_part_numerical
                is_correct = evaluate_multi_part_numerical(q.multi_part_answers, raw_ans)
            elif q.question_type == Question.QuestionType.SYMBOLIC_NUMERICAL:
                from apps.questions.evaluators import evaluate_symbolic_numerical
                is_correct = evaluate_symbolic_numerical(q.symbolic_answer, user_ans)
            elif q.question_type == Question.QuestionType.MULTIPLE_CHOICE:
                selected_set = set(x.strip() for x in (raw_ans if isinstance(raw_ans, list) else user_ans.split(',')) if x.strip())
                is_correct = bool(correct_opts) and selected_set == set(correct_opts)
            else:
                for opt in q.options.all():
                    if opt.is_correct and (str(opt.id) == user_ans or opt.option_text == user_ans):
                        is_correct = True
                        break

            if is_correct:
                correct += 1
                score += dq.positive_marks
                q_status = 'CORRECT'
            else:
                incorrect += 1
                score -= dq.negative_marks
                q_status = 'INCORRECT'

            per_question.append({
                'question_id': str(q.id),
                'status': q_status,
                'time_spent_seconds': int((time_spent or {}).get(str(q.id), 0) or 0),
            })

        unattempted = max(0, total - (correct + incorrect))
        accuracy = round((correct / (correct + incorrect)) * 100, 2) if (correct + incorrect) > 0 else 0.0

        if attempt:
            attempt.status = DPPAttempt.Status.SUBMITTED
            attempt.score = score
            attempt.total_questions = total
            attempt.correct_count = correct
            attempt.incorrect_count = incorrect
            attempt.unattempted_count = unattempted
            attempt.accuracy_percentage = accuracy
            attempt.answers = answers
            attempt.marked_for_review = marked if isinstance(marked, list) else []
            attempt.time_spent_by_question = time_spent if isinstance(time_spent, dict) else {}
            attempt.completed_at = timezone.now()
            attempt.save()
        else:
            attempt = DPPAttempt.objects.create(
                user=request.user,
                dpp=dpp,
                status=DPPAttempt.Status.SUBMITTED,
                started_at=timezone.now(),
                score=score,
                total_questions=total,
                correct_count=correct,
                incorrect_count=incorrect,
                unattempted_count=unattempted,
                accuracy_percentage=accuracy,
                answers=answers,
                marked_for_review=marked if isinstance(marked, list) else [],
                time_spent_by_question=time_spent if isinstance(time_spent, dict) else {},
            )

        return Response({
            'attempt_id': str(attempt.id),
            'dpp_id': str(dpp.id),
            'dpp_title': dpp.title,
            'total': total,
            'score': score,
            'correct': correct,
            'incorrect': incorrect,
            'unattempted': unattempted,
            'accuracy': accuracy,
            'timed_out': timed_out,
            'completed_at': attempt.completed_at,
            'per_question': per_question,
            'solutions': solutions,
        }, status=status.HTTP_201_CREATED)
