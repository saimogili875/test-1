from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from apps.academics.models import Exam, AcademicClass, Subject, Category, Chapter, get_or_create_academic_class
from apps.questions.models import DPP, Question, QuestionOption, DPPQuestion

User = get_user_model()

class DPPAnswerLeakageSecurityTests(TestCase):
    """
    Audit Finding S5 & S6:
    Verify that GET /api/questions/dpps/<id>/questions/ does NOT leak answers or explanations,
    requires authentication (401), and that solutions are only returned upon POST /submit/.
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email='student.dpp@adepteduverse.com',
            username='studentdpp',
            password='TestPassword123!',
            role=User.Role.STUDENT,
        )

        self.exam = Exam.objects.create(name='JEE Main S5', slug='jee-main-s5')
        self.academic_class, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        self.subject = Subject.objects.create(
            academic_class=self.academic_class,
            name='Physics',
            slug='physics'
        )
        self.category = Category.objects.create(
            subject=self.subject,
            name='Mechanics',
            slug='mechanics'
        )
        self.chapter = Chapter.objects.create(
            subject=self.subject,
            category=self.category,
            name='Kinematics',
            slug='kinematics',
            order=1
        )
        self.dpp = DPP.objects.create(
            chapter=self.chapter,
            title='Kinematics DPP 01',
            dpp_number=1,
            duration_minutes=30,
            is_published=True
        )

        self.q1 = Question.objects.create(
            chapter=self.chapter,
            question_text='What is the acceleration due to gravity on Earth?',
            solution_text='The standard acceleration due to gravity is approximately 9.8 m/s^2.',
            difficulty=Question.Difficulty.EASY
        )
        self.opt1 = QuestionOption.objects.create(question=self.q1, option_text='9.8 m/s^2', is_correct=True)
        self.opt2 = QuestionOption.objects.create(question=self.q1, option_text='15 m/s^2', is_correct=False)

        DPPQuestion.objects.create(
            dpp=self.dpp,
            question=self.q1,
            order=1,
            positive_marks=4,
            negative_marks=1
        )

    def test_anonymous_access_returns_401(self):
        url = f'/api/questions/dpps/{self.dpp.id}/questions/'
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_dpp_questions_endpoint_strips_answers_and_explanations(self):
        self.client.force_authenticate(user=self.user)
        url = f'/api/questions/dpps/{self.dpp.id}/questions/'
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        questions = response.data.get('questions', [])
        self.assertEqual(len(questions), 1)

        q_data = questions[0]
        # Verify answer leakage fields are completely absent
        self.assertNotIn('correctAnswerId', q_data)
        self.assertNotIn('explanation', q_data)
        self.assertNotIn('solution_text', q_data)

        # Verify options do not expose is_correct
        options = q_data.get('options', [])
        self.assertEqual(len(options), 2)
        for opt in options:
            self.assertNotIn('is_correct', opt)

    def test_dpp_submit_endpoint_grades_and_returns_solutions(self):
        self.client.force_authenticate(user=self.user)
        url = f'/api/questions/dpps/{self.dpp.id}/submit/'
        payload = {
            'answers': {
                str(self.q1.id): str(self.opt1.id)
            }
        }
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data.get('correct'), 1)
        self.assertEqual(response.data.get('score'), 4)

        # Verify solutions map is returned upon submission
        solutions = response.data.get('solutions')
        self.assertIsNotNone(solutions)
        self.assertIn(str(self.q1.id), solutions)
        self.assertEqual(solutions[str(self.q1.id)]['correctAnswerId'], str(self.opt1.id))
        self.assertIn('9.8 m/s^2', solutions[str(self.q1.id)]['explanation'])


class Phase2DPPNoPdfAndEnrollmentTests(TestCase):
    """Phase 2: Course-scoped DPPs require enrollment and expose no PDF download/export URLs."""

    def setUp(self):
        self.client = APIClient()
        self.enrolled = User.objects.create_user(
            email='dpp_enrolled@example.com',
            username='dpp_enrolled',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        self.unenrolled = User.objects.create_user(
            email='dpp_unenrolled@example.com',
            username='dpp_unenrolled',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        from apps.academics.models import Course, Enrollment

        self.cls11, _ = get_or_create_academic_class('Class 11', slug='class-11', code='11')
        self.subject = Subject.objects.create(academic_class=self.cls11, name='DPP Physics', slug='dpp-physics')
        self.chapter = Chapter.objects.create(subject=self.subject, name='DPP Laws of Motion', slug='dpp-lom', order=1)
        self.course = Course.objects.create(title='DPP Paid Course', slug='dpp-paid-course', price=1999, is_published=True)
        self.dpp = DPP.objects.create(
            course=self.course,
            chapter=self.chapter,
            title='LOM Interactive DPP 1',
            dpp_number=1,
            duration_minutes=20,
            is_published=True,
        )
        self.q1 = Question.objects.create(
            chapter=self.chapter,
            question_text='A force of 10N acts on 2kg mass. Acceleration?',
            solution_text='a = F/m = 5 m/s^2',
            difficulty=Question.Difficulty.EASY,
        )
        self.opt_ok = QuestionOption.objects.create(question=self.q1, option_text='5 m/s^2', is_correct=True)
        self.opt_bad = QuestionOption.objects.create(question=self.q1, option_text='20 m/s^2', is_correct=False)
        DPPQuestion.objects.create(dpp=self.dpp, question=self.q1, order=1, positive_marks=4, negative_marks=1)
        Enrollment.objects.create(user=self.enrolled, course=self.course, status='ACTIVE')

    def test_course_scoped_dpp_requires_enrollment_and_has_no_pdf_fields(self):
        # Unenrolled student gets 403 on questions & submit
        self.client.force_authenticate(user=self.unenrolled)
        self.assertEqual(
            self.client.get(f'/api/questions/dpps/{self.dpp.id}/questions/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                f'/api/questions/dpps/{self.dpp.id}/submit/',
                {'answers': {str(self.q1.id): str(self.opt_ok.id)}},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Enrolled student gets interactive questions (no pdf / download_url) and can submit
        self.client.force_authenticate(user=self.enrolled)
        res_q = self.client.get(f'/api/questions/dpps/{self.dpp.id}/questions/')
        self.assertEqual(res_q.status_code, status.HTTP_200_OK)
        self.assertNotIn('pdf', res_q.data)
        self.assertNotIn('download_url', res_q.data)
        self.assertEqual(len(res_q.data['questions']), 1)

        res_sub = self.client.post(
            f'/api/questions/dpps/{self.dpp.id}/submit/',
            {'answers': {str(self.q1.id): str(self.opt_ok.id)}},
            format='json',
        )
        self.assertEqual(res_sub.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_sub.data['correct'], 1)

