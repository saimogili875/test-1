from decimal import Decimal
from django.test import TestCase
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from apps.academics.models import Exam, AcademicClass, Subject, Chapter
from apps.questions.models import Question, QuestionOption, PYQ
from apps.adminpanel.serializers import AdminQuestionSerializer

User = get_user_model()


class QuestionBankRedesignTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email='admin_qb@test.com',
            username='admin_qb',
            password='Password123!',
            role=User.Role.ADMIN,
        )
        self.student = User.objects.create_user(
            email='student_qb@test.com',
            username='student_qb',
            password='Password123!',
            role=User.Role.STUDENT,
        )

        self.client_admin = APIClient()
        self.client_student = APIClient()
        self.client_anon = APIClient()

        self.client_admin.force_authenticate(user=self.admin)
        self.client_student.force_authenticate(user=self.student)

        # Hierarchy 1: Class 11 -> Physics -> Kinematics & Dynamics, Biology -> Cell Biology
        self.exam_jee, _ = Exam.objects.get_or_create(slug='jee-main', defaults={'name': 'JEE Main'})
        self.exam_neet, _ = Exam.objects.get_or_create(slug='neet', defaults={'name': 'NEET'})
        self.class_11, _ = AcademicClass.objects.get_or_create(slug='class-11', defaults={'name': 'Class 11', 'code': 'class11'})
        self.subj_phy, _ = Subject.objects.get_or_create(academic_class=self.class_11, slug='physics', defaults={'name': 'Physics'})
        self.chap_kin, _ = Chapter.objects.get_or_create(subject=self.subj_phy, slug='kinematics', defaults={'name': 'Kinematics'})
        self.chap_dyn, _ = Chapter.objects.get_or_create(subject=self.subj_phy, slug='dynamics', defaults={'name': 'Dynamics'})

        # Hierarchy 2: Class 12 -> Math -> Calculus
        self.class_12, _ = AcademicClass.objects.get_or_create(slug='class-12', defaults={'name': 'Class 12', 'code': 'class12'})
        self.subj_math, _ = Subject.objects.get_or_create(academic_class=self.class_12, slug='mathematics', defaults={'name': 'Mathematics'})
        self.chap_calc, _ = Chapter.objects.get_or_create(subject=self.subj_math, slug='calculus', defaults={'name': 'Calculus'})

        # Hierarchy 3: Class 11 -> Biology -> Cell Biology
        self.subj_bio, _ = Subject.objects.get_or_create(academic_class=self.class_11, slug='biology', defaults={'name': 'Biology'})
        self.chap_cell, _ = Chapter.objects.get_or_create(subject=self.subj_bio, slug='cell-biology', defaults={'name': 'Cell Biology'})

        # Create 5 distinct questions
        # Q1: SINGLE, EASY, Physics - Kinematics
        self.q1 = Question.objects.create(
            chapter=self.chap_kin,
            question_text='What is the acceleration due to gravity on Earth?',
            difficulty=Question.Difficulty.EASY,
            question_type=Question.QuestionType.SINGLE_CHOICE,
        )
        QuestionOption.objects.create(question=self.q1, option_text='9.8 m/s^2', is_correct=True)
        QuestionOption.objects.create(question=self.q1, option_text='8.9 m/s^2', is_correct=False)

        # Q2: MULTIPLE, MEDIUM, Physics - Kinematics
        self.q2 = Question.objects.create(
            chapter=self.chap_kin,
            question_text='Which of the following are vector quantities?',
            difficulty=Question.Difficulty.MEDIUM,
            question_type=Question.QuestionType.MULTIPLE_CHOICE,
        )
        QuestionOption.objects.create(question=self.q2, option_text='Velocity', is_correct=True)
        QuestionOption.objects.create(question=self.q2, option_text='Displacement', is_correct=True)
        QuestionOption.objects.create(question=self.q2, option_text='Speed', is_correct=False)

        # Q3: NUMERICAL, HARD, Physics - Dynamics
        self.q3 = Question.objects.create(
            chapter=self.chap_dyn,
            question_text='Find the net force in Newtons on a 5kg mass accelerating at 3 m/s^2.',
            difficulty=Question.Difficulty.HARD,
            question_type=Question.QuestionType.NUMERICAL,
            numerical_lower_bound=Decimal('15.0'),
            numerical_upper_bound=Decimal('15.0'),
        )
        QuestionOption.objects.create(question=self.q3, option_text='15', is_correct=True)

        # Q4: SINGLE, MEDIUM, Math - Calculus, with PYQ
        self.q4 = Question.objects.create(
            chapter=self.chap_calc,
            question_text='Derivative of sin(x) with respect to x is:',
            difficulty=Question.Difficulty.MEDIUM,
            question_type=Question.QuestionType.SINGLE_CHOICE,
        )
        QuestionOption.objects.create(question=self.q4, option_text='cos(x)', is_correct=True)
        QuestionOption.objects.create(question=self.q4, option_text='-cos(x)', is_correct=False)
        self.pyq4 = PYQ.objects.create(
            question=self.q4,
            exam=self.exam_jee,
            year=2024,
            shift_or_paper='Shift 1'
        )

        # Q5: SINGLE, EASY, Biology - Cell Biology
        self.q5 = Question.objects.create(
            chapter=self.chap_cell,
            question_text='Which organelle is the powerhouse of the cell?',
            difficulty=Question.Difficulty.EASY,
            question_type=Question.QuestionType.SINGLE_CHOICE,
        )
        QuestionOption.objects.create(question=self.q5, option_text='Mitochondria', is_correct=True)
        QuestionOption.objects.create(question=self.q5, option_text='Ribosome', is_correct=False)

    def test_admin_only_access(self):
        # Anonymous users rejected
        resp_anon = self.client_anon.get('/api/admin-panel/questions/')
        self.assertEqual(resp_anon.status_code, status.HTTP_401_UNAUTHORIZED)
        resp_anon_counts = self.client_anon.get('/api/admin-panel/questions/counts/')
        self.assertEqual(resp_anon_counts.status_code, status.HTTP_401_UNAUTHORIZED)

        # Students forbidden
        resp_student = self.client_student.get('/api/admin-panel/questions/')
        self.assertEqual(resp_student.status_code, status.HTTP_403_FORBIDDEN)
        resp_student_counts = self.client_student.get('/api/admin-panel/questions/counts/')
        self.assertEqual(resp_student_counts.status_code, status.HTTP_403_FORBIDDEN)

        # Admins permitted
        resp_admin = self.client_admin.get('/api/admin-panel/questions/')
        self.assertEqual(resp_admin.status_code, status.HTTP_200_OK)
        resp_admin_counts = self.client_admin.get('/api/admin-panel/questions/counts/')
        self.assertEqual(resp_admin_counts.status_code, status.HTTP_200_OK)

    def test_question_subject_equals_chapter_subject_validation(self):
        # 1. Model clean() rejects mismatching subject
        q = Question(
            chapter=self.chap_kin, # belongs to self.subj_phy
            subject=self.subj_math, # mismatch!
            question_text='Test mismatch',
            difficulty=Question.Difficulty.MEDIUM,
        )
        with self.assertRaises(ValidationError):
            q.full_clean()

        # 2. Saving with chapter auto-sets subject
        q2 = Question.objects.create(
            chapter=self.chap_kin,
            question_text='Test auto subject',
        )
        self.assertEqual(q2.subject_id, self.subj_phy.id)

        # 3. Serializer rejects mismatch
        data = {
            'chapter': str(self.chap_kin.id),
            'subject': self.subj_math.id,
            'question_text': 'Serializer mismatch test',
            'difficulty': 'MEDIUM',
            'question_type': 'SINGLE',
            'options': [
                {'option_text': 'A', 'is_correct': True},
                {'option_text': 'B', 'is_correct': False},
            ]
        }
        serializer = AdminQuestionSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('chapter', serializer.errors)

    def test_question_type_validation(self):
        # Single choice requires exactly 1 correct option
        data_single = {
            'chapter': str(self.chap_kin.id),
            'question_text': 'Single choice validation',
            'difficulty': 'MEDIUM',
            'question_type': 'SINGLE',
            'options': [
                {'option_text': 'A', 'is_correct': True},
                {'option_text': 'B', 'is_correct': True},
            ]
        }
        ser = AdminQuestionSerializer(data=data_single)
        self.assertFalse(ser.is_valid())
        self.assertIn('options', ser.errors)

        # Numerical: upper bound must be >= lower bound
        data_num = {
            'chapter': str(self.chap_kin.id),
            'question_text': 'Numerical validation',
            'difficulty': 'MEDIUM',
            'question_type': 'NUMERICAL',
            'numerical_lower_bound': 20.0,
            'numerical_upper_bound': 10.0, # invalid! upper < lower
        }
        ser_num = AdminQuestionSerializer(data=data_num)
        self.assertFalse(ser_num.is_valid())
        self.assertIn('numerical_upper_bound', ser_num.errors)

    def test_filter_by_question_type(self):
        resp = self.client_admin.get('/api/admin-panel/questions/?question_type=NUMERICAL')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.data.get('results', [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['id'], str(self.q3.id))

    def test_filter_by_difficulty(self):
        resp = self.client_admin.get('/api/admin-panel/questions/?difficulty=HARD')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.data.get('results', [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['id'], str(self.q3.id))

    def test_filter_by_exam_and_class(self):
        # Filter by PYQ Exam (JEE Main)
        resp_jee = self.client_admin.get(f'/api/admin-panel/questions/?exam={self.exam_jee.id}')
        self.assertEqual(resp_jee.status_code, status.HTTP_200_OK)
        results = resp_jee.data.get('results', [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['id'], str(self.q4.id))

        # Filter by Class 12
        resp_c12 = self.client_admin.get(f'/api/admin-panel/questions/?class={self.class_12.id}')
        self.assertEqual(resp_c12.status_code, status.HTTP_200_OK)
        results = resp_c12.data.get('results', [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['id'], str(self.q4.id))

    def test_filter_by_subject_and_chapter(self):
        # Subject Physics -> Q1, Q2, Q3
        resp_phy = self.client_admin.get(f'/api/admin-panel/questions/?subject={self.subj_phy.id}')
        self.assertEqual(resp_phy.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_phy.data.get('count'), 3)

        # Chapter Kinematics -> Q1, Q2
        resp_kin = self.client_admin.get(f'/api/admin-panel/questions/?chapter={self.chap_kin.id}')
        self.assertEqual(resp_kin.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_kin.data.get('count'), 2)

    def test_filter_by_pyq(self):
        resp_pyq = self.client_admin.get('/api/admin-panel/questions/?pyq=true')
        self.assertEqual(resp_pyq.status_code, status.HTTP_200_OK)
        results = resp_pyq.data.get('results', [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['id'], str(self.q4.id))

    def test_filter_by_search_query(self):
        resp_search = self.client_admin.get('/api/admin-panel/questions/?q=powerhouse')
        self.assertEqual(resp_search.status_code, status.HTTP_200_OK)
        results = resp_search.data.get('results', [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['id'], str(self.q5.id))

    def test_counts_endpoint(self):
        # Global counts
        resp = self.client_admin.get('/api/admin-panel/questions/counts/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        self.assertEqual(data['total'], 5)
        self.assertEqual(data['by_type']['SINGLE'], 3)
        self.assertEqual(data['by_type']['MULTIPLE'], 1)
        self.assertEqual(data['by_type']['NUMERICAL'], 1)
        self.assertEqual(data['by_difficulty']['EASY'], 2)
        self.assertEqual(data['by_difficulty']['MEDIUM'], 2)
        self.assertEqual(data['by_difficulty']['HARD'], 1)
        self.assertEqual(data['pyq'], 1)

        # Scoped counts under Physics
        resp_phy = self.client_admin.get(f'/api/admin-panel/questions/counts/?subject={self.subj_phy.id}')
        self.assertEqual(resp_phy.status_code, status.HTTP_200_OK)
        data_phy = resp_phy.data
        self.assertEqual(data_phy['total'], 3)
        self.assertEqual(data_phy['by_type']['SINGLE'], 1)
        self.assertEqual(data_phy['by_type']['MULTIPLE'], 1)
        self.assertEqual(data_phy['by_type']['NUMERICAL'], 1)
        self.assertEqual(data_phy['pyq'], 0)

    def test_tree_hierarchy_endpoint(self):
        resp = self.client_admin.get('/api/admin-panel/questions/tree/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        tree = resp.data
        self.assertIsInstance(tree, list)

        c11_node = next((node for node in tree if node['name'] == 'Class 11'), None)
        self.assertIsNotNone(c11_node)
        self.assertEqual(c11_node['questions_count'], 4) # Q1, Q2, Q3, Q5

        c12_node = next((node for node in tree if node['name'] == 'Class 12'), None)
        self.assertIsNotNone(c12_node)
        self.assertEqual(c12_node['questions_count'], 1) # Q4
