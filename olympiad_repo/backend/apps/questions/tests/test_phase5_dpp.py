from datetime import timedelta
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import Chapter, Course, Enrollment, Subject, get_or_create_academic_class
from apps.accounts.models import User
from apps.progress.models import DPPAttempt
from apps.questions.models import DPP, DPPQuestion, Question, QuestionOption


class Phase5DPPPracticeTests(TestCase):
    def setUp(self):
        self.cls, _ = get_or_create_academic_class('Class 11', slug='class-11', code='class11')
        self.subj = Subject.objects.create(academic_class=self.cls, name='Math P5', slug='math-p5')
        self.chap = Chapter.objects.create(subject=self.subj, name='Conics P5', slug='conics-p5')
        self.course = Course.objects.create(title='Course P5', slug='course-p5', price=0, is_published=True)
        self.course.classes.add(self.cls)
        self.course.subjects.add(self.subj)

        self.student = User.objects.create_user(
            username='dpp_student', email='dpp_s@example.com', password='Password123!', role=User.Role.STUDENT
        )
        Enrollment.objects.create(user=self.student, course=self.course, status='ACTIVE')

        self.dpp = DPP.objects.create(
            course=self.course, chapter=self.chap, dpp_number=1, title='Conics DPP 1', duration_minutes=15, is_published=True
        )

        self.q_mcq = Question.objects.create(
            subject=self.subj, chapter=self.chap, question_text='2 + 2 = ?',
            question_type=Question.QuestionType.SINGLE_CHOICE, solution_text='2+2 is 4'
        )
        self.opt_wrong = QuestionOption.objects.create(question=self.q_mcq, option_text='3', is_correct=False)
        self.opt_right = QuestionOption.objects.create(question=self.q_mcq, option_text='4', is_correct=True)
        DPPQuestion.objects.create(dpp=self.dpp, question=self.q_mcq, order=1, positive_marks=4, negative_marks=1)

        self.q_num = Question.objects.create(
            subject=self.subj, chapter=self.chap, question_text='Value of pi (2 decimals)?',
            question_type=Question.QuestionType.NUMERICAL,
            numerical_lower_bound=Decimal('3.13'),
            numerical_upper_bound=Decimal('3.15'),
            solution_text='pi ~ 3.14',
        )
        DPPQuestion.objects.create(dpp=self.dpp, question=self.q_num, order=2, positive_marks=4, negative_marks=0)

        self.client = APIClient()
        self.client.force_authenticate(user=self.student)

    def test_questions_strip_answers_autosave_resumes_and_submit_grades_mcq_and_numerical(self):
        # 1. Start DPP -> answers stripped, IN_PROGRESS attempt created
        res_q = self.client.get(f'/api/questions/dpps/{self.dpp.id}/questions/?start=1')
        self.assertEqual(res_q.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_q.data['questions']), 2)
        self.assertNotIn('is_correct', str(res_q.data['questions']))
        self.assertNotIn('numerical_lower_bound', str(res_q.data['questions']))
        self.assertIsNotNone(res_q.data['in_progress_attempt'])

        # 2. Autosave partial answer + marked_for_review
        res_save = self.client.post(f'/api/questions/dpps/{self.dpp.id}/autosave/', {
            'answers': {str(self.q_mcq.id): str(self.opt_right.id)},
            'marked_for_review': [str(self.q_num.id)],
            'time_spent_by_question': {str(self.q_mcq.id): 12},
        }, format='json')
        self.assertEqual(res_save.status_code, status.HTTP_200_OK)
        self.assertTrue(res_save.data['saved'])

        # 3. Resume restores saved answer & marked list
        res_resume = self.client.get(f'/api/questions/dpps/{self.dpp.id}/questions/')
        self.assertEqual(
            res_resume.data['in_progress_attempt']['answers'][str(self.q_mcq.id)],
            str(self.opt_right.id),
        )
        self.assertEqual(
            res_resume.data['in_progress_attempt']['marked_for_review'],
            [str(self.q_num.id)],
        )

        # 4. Submit with both MCQ and Numerical correct
        res_sub = self.client.post(f'/api/questions/dpps/{self.dpp.id}/submit/', {
            'answers': {
                str(self.q_mcq.id): str(self.opt_right.id),
                str(self.q_num.id): '3.14',
            },
            'time_spent_by_question': {str(self.q_mcq.id): 15, str(self.q_num.id): 20},
        }, format='json')
        self.assertEqual(res_sub.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_sub.data['score'], 8)
        self.assertEqual(res_sub.data['correct'], 2)
        self.assertEqual(res_sub.data['incorrect'], 0)
        self.assertFalse(res_sub.data['timed_out'])
        self.assertIn(str(self.q_num.id), res_sub.data['solutions'])

        attempt = DPPAttempt.objects.get(id=res_sub.data['attempt_id'])
        self.assertEqual(attempt.status, DPPAttempt.Status.SUBMITTED)
