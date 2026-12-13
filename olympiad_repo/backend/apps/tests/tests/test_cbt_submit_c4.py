from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from apps.academics.models import Subject, Chapter, Category, Exam, AcademicClass
from apps.questions.models import Question, QuestionOption
from apps.tests.models import Test, TestSection, TestQuestion, TestAttempt

User = get_user_model()

class CBTTestSubmitC4Tests(TestCase):
    """
    Audit Finding C4:
    Verify that TestSubmitView is concurrency-safe, idempotent on multiple submits,
    and accurately grades Single Choice, Multiple Choice, and Numerical questions.
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email='cbt.student@adepteduverse.com',
            username='cbtstudent',
            password='TestPassword123!',
            role=User.Role.STUDENT,
        )
        self.client.force_authenticate(user=self.user)

        self.exam = Exam.objects.create(name='JEE Main CBT', slug='jee-main-cbt')
        self.academic_class = AcademicClass.objects.create(name='Class 12', slug='class-12', code='12')
        self.subject = Subject.objects.create(academic_class=self.academic_class, name='Chemistry CBT', slug='chem-cbt')
        self.category = Category.objects.create(subject=self.subject, name='Physical', slug='physical-cbt')
        self.chapter = Chapter.objects.create(subject=self.subject, category=self.category, name='Thermodynamics', slug='thermo-cbt', order=1)

        self.test = Test.objects.create(
            exam=self.exam,
            title='JEE Main Full Test 01',
            total_marks=12,
            duration_minutes=60,
            is_published=True
        )
        self.section = TestSection.objects.create(
            test=self.test,
            subject=self.subject,
            name='Section A',
            order=1
        )

        # 1. Single Choice Question
        self.q_single = Question.objects.create(
            chapter=self.chapter,
            question_text='What is the first law of thermodynamics?',
            question_type=Question.QuestionType.SINGLE_CHOICE
        )
        self.opt_single_correct = QuestionOption.objects.create(question=self.q_single, option_text='Energy conservation', is_correct=True)
        self.opt_single_wrong = QuestionOption.objects.create(question=self.q_single, option_text='Entropy increase', is_correct=False)
        self.tq_single = TestQuestion.objects.create(
            test=self.test,
            section=self.section,
            question=self.q_single,
            order=1,
            positive_marks=4,
            negative_marks=1
        )

        # 2. Numerical Question with bounds [10.0, 10.5]
        self.q_num = Question.objects.create(
            chapter=self.chapter,
            question_text='Calculate work done in Joules (between 10.0 and 10.5)',
            question_type=Question.QuestionType.NUMERICAL,
            numerical_lower_bound=Decimal('10.0'),
            numerical_upper_bound=Decimal('10.5')
        )
        self.tq_num = TestQuestion.objects.create(
            test=self.test,
            section=self.section,
            question=self.q_num,
            order=2,
            positive_marks=4,
            negative_marks=0
        )

        # 3. Multiple Choice Question
        self.q_multi = Question.objects.create(
            chapter=self.chapter,
            question_text='Select all state functions',
            question_type=Question.QuestionType.MULTIPLE_CHOICE
        )
        self.opt_multi_1 = QuestionOption.objects.create(question=self.q_multi, option_text='Enthalpy', is_correct=True)
        self.opt_multi_2 = QuestionOption.objects.create(question=self.q_multi, option_text='Internal Energy', is_correct=True)
        self.opt_multi_3 = QuestionOption.objects.create(question=self.q_multi, option_text='Work', is_correct=False)
        self.tq_multi = TestQuestion.objects.create(
            test=self.test,
            section=self.section,
            question=self.q_multi,
            order=3,
            positive_marks=4,
            negative_marks=1
        )

        self.attempt = TestAttempt.objects.create(
            user=self.user,
            test=self.test,
            status=TestAttempt.Status.IN_PROGRESS
        )

    def test_submit_grades_all_types_correctly_and_idempotently(self):
        url = f'/api/tests/attempts/{self.attempt.id}/submit/'
        payload = {
            'answers': {
                str(self.q_single.id): str(self.opt_single_correct.id),
                str(self.q_num.id): '10.25',
                str(self.q_multi.id): {
                    'selected_options': [str(self.opt_multi_1.id), str(self.opt_multi_2.id)]
                }
            },
            'time_taken_seconds': 1800
        }

        # 1. Initial submission
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data.get('correct_count'), 3)
        self.assertEqual(response.data.get('score'), 12.0)

        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.status, TestAttempt.Status.SUBMITTED)
        self.assertEqual(self.attempt.score, Decimal('12'))

        # 2. Resubmission idempotency: verify 200 OK without re-grading or error
        re_response = self.client.post(url, payload, format='json')
        self.assertEqual(re_response.status_code, status.HTTP_200_OK)
        self.assertIn('already submitted', re_response.data.get('message', ''))
        self.assertEqual(re_response.data.get('score'), 12.0)

    def test_student_attempt_and_result_screen_shows_maths_and_solution_image(self):
        """
        Verify student launch endpoint provides question maths and question image,
        and results review endpoint provides question maths, question image, solution maths, and solution image.
        """
        # Create a question with maths & images
        math_q = Question.objects.create(
            chapter=self.chapter,
            question_text=r'Solve for $x$: $x^2 - 4 = 0$',
            question_image_url='https://pub-cdn.adepteduverse.com/assets/images/quad_curve.webp',
            solution_text=r'$$\implies (x-2)(x+2) = 0 \implies x = \pm 2$$',
            solution_image_url='https://pub-cdn.adepteduverse.com/assets/images/quad_sol.webp',
            question_type=Question.QuestionType.SINGLE_CHOICE
        )
        opt_correct = QuestionOption.objects.create(
            question=math_q,
            option_text=r'$x = \pm 2$',
            image_url='https://pub-cdn.adepteduverse.com/assets/images/opt_pm2.webp',
            is_correct=True
        )
        opt_wrong = QuestionOption.objects.create(
            question=math_q,
            option_text=r'$x = 4$',
            image_url='',
            is_correct=False
        )
        TestQuestion.objects.create(
            test=self.test,
            section=self.section,
            question=math_q,
            order=4,
            positive_marks=4,
            negative_marks=1
        )

        # Clear launch cache to load updated test questions
        from django.core.cache import cache
        cache.delete(f"cbt_test_layout_{self.test.id}")

        # 1. Test student launch endpoint
        launch_res = self.client.post(f'/api/tests/{self.test.id}/start/')
        self.assertEqual(launch_res.status_code, status.HTTP_200_OK)
        questions = launch_res.data['questions']
        target_q = next((q for q in questions if q['id'] == str(math_q.id)), None)
        self.assertIsNotNone(target_q)
        self.assertIn(r'$x^2 - 4 = 0$', target_q['question_text'])
        self.assertEqual(target_q['question_image_url'], 'https://pub-cdn.adepteduverse.com/assets/images/quad_curve.webp')
        target_opt = next((o for o in target_q['options'] if o['id'] == str(opt_correct.id)), None)
        self.assertIsNotNone(target_opt)
        self.assertEqual(target_opt['image_url'], 'https://pub-cdn.adepteduverse.com/assets/images/opt_pm2.webp')

        # 2. Test student result review serializer contains solution image & maths
        from apps.tests.models import QuestionAttemptLog
        from apps.tests.serializers import QuestionReviewSerializer

        log = QuestionAttemptLog.objects.create(
            attempt=self.attempt,
            question=math_q,
            selected_answer=str(opt_correct.id),
            is_correct=True,
            status=QuestionAttemptLog.Status.CORRECT,
            marks_awarded=Decimal('4.00')
        )
        ser = QuestionReviewSerializer(log)
        self.assertIn(r'$x^2 - 4 = 0$', ser.data['question_text'])
        self.assertEqual(ser.data['question_image_url'], 'https://pub-cdn.adepteduverse.com/assets/images/quad_curve.webp')
        self.assertIn(r'$$\implies (x-2)(x+2) = 0 \implies x = \pm 2$$', ser.data['solution_text'])
        self.assertEqual(ser.data['solution_image_url'], 'https://pub-cdn.adepteduverse.com/assets/images/quad_sol.webp')
        opts = ser.data['options']
        self.assertEqual(len(opts), 2)
        correct_ser_opt = next(o for o in opts if o['id'] == str(opt_correct.id))
        self.assertEqual(correct_ser_opt['image_url'], 'https://pub-cdn.adepteduverse.com/assets/images/opt_pm2.webp')

        # Also test via the review endpoint
        review_res = self.client.get(f'/api/tests/attempts/{self.attempt.id}/questions/')
        self.assertEqual(review_res.status_code, status.HTTP_200_OK)
        review_questions = review_res.data['questions']
        review_target_q = next((rq for rq in review_questions if rq['question_id'] == str(math_q.id)), None)
        self.assertIsNotNone(review_target_q)
        self.assertEqual(review_target_q['solution_image_url'], 'https://pub-cdn.adepteduverse.com/assets/images/quad_sol.webp')
        self.assertIn(r'$$\implies (x-2)(x+2) = 0 \implies x = \pm 2$$', review_target_q['solution_text'])

    def test_numeric_zero_answer_is_graded_and_negative_score_not_clamped(self):
        q_zero = Question.objects.create(
            chapter=self.chapter,
            question_text='Find value of sin(0)',
            question_type=Question.QuestionType.NUMERICAL,
            numerical_lower_bound=Decimal('0'),
            numerical_upper_bound=Decimal('0'),
        )
        TestQuestion.objects.create(
            test=self.test,
            section=self.section,
            question=q_zero,
            order=5,
            positive_marks=4,
            negative_marks=1,
        )
        # Wrong answer on single choice (-1), integer 0 on q_zero (+4) -> +3
        res_zero = self.client.post(
            f'/api/tests/attempts/{self.attempt.id}/submit/',
            {
                'answers': {
                    str(q_zero.id): 0,
                },
                'time_taken_seconds': 60,
            },
            format='json',
        )
        self.assertIn(res_zero.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(res_zero.data['correct_count'], 1)
        self.assertEqual(res_zero.data['score'], 4.0)

        # New attempt with only wrong answers -> net negative score preserved
        neg_attempt = TestAttempt.objects.create(
            user=self.user,
            test=self.test,
            status=TestAttempt.Status.IN_PROGRESS,
        )
        wrong_opt = self.q_single.options.filter(is_correct=False).first()
        res_neg = self.client.post(
            f'/api/tests/attempts/{neg_attempt.id}/submit/',
            {
                'answers': {
                    str(self.q_single.id): str(wrong_opt.id),
                },
                'time_taken_seconds': 30,
            },
            format='json',
        )
        self.assertIn(res_neg.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(res_neg.data['incorrect_count'], 1)
        self.assertLess(res_neg.data['score'], 0)

    def test_multiple_choice_grading_exact_set(self):
        # 1. All correct selected -> correct
        res_all = self.client.post(
            f'/api/tests/attempts/{self.attempt.id}/submit/',
            {
                'answers': {
                    str(self.q_multi.id): {
                        'selected_options': [str(self.opt_multi_1.id), str(self.opt_multi_2.id)]
                    },
                },
                'time_taken_seconds': 30,
            },
            format='json',
        )
        self.assertIn(res_all.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(res_all.data['correct_count'], 1)
        self.assertEqual(res_all.data['incorrect_count'], 0)

        # 2. One missing -> incorrect
        attempt_missing = TestAttempt.objects.create(
            user=self.user,
            test=self.test,
            status=TestAttempt.Status.IN_PROGRESS,
        )
        res_missing = self.client.post(
            f'/api/tests/attempts/{attempt_missing.id}/submit/',
            {
                'answers': {
                    str(self.q_multi.id): {
                        'selected_options': [str(self.opt_multi_1.id)]
                    },
                },
                'time_taken_seconds': 30,
            },
            format='json',
        )
        self.assertIn(res_missing.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(res_missing.data['correct_count'], 0)
        self.assertEqual(res_missing.data['incorrect_count'], 1)

        # 3. Extra wrong -> incorrect
        attempt_extra = TestAttempt.objects.create(
            user=self.user,
            test=self.test,
            status=TestAttempt.Status.IN_PROGRESS,
        )
        res_extra = self.client.post(
            f'/api/tests/attempts/{attempt_extra.id}/submit/',
            {
                'answers': {
                    str(self.q_multi.id): {
                        'selected_options': [
                            str(self.opt_multi_1.id),
                            str(self.opt_multi_2.id),
                            str(self.opt_multi_3.id),
                        ]
                    },
                },
                'time_taken_seconds': 30,
            },
            format='json',
        )
        self.assertIn(res_extra.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(res_extra.data['correct_count'], 0)
        self.assertEqual(res_extra.data['incorrect_count'], 1)

    def test_multiple_choice_review_and_notebook_return_correct_answers(self):
        from apps.tests.serializers import QuestionReviewSerializer
        from apps.tests.models import QuestionAttemptLog

        # Submit with partial selection so it is wrong and also appears in notebook
        res_sub = self.client.post(
            f'/api/tests/attempts/{self.attempt.id}/submit/',
            {
                'answers': {
                    str(self.q_multi.id): {
                        'selected_options': [str(self.opt_multi_1.id)]
                    },
                },
                'time_taken_seconds': 25,
            },
            format='json',
        )
        self.assertIn(res_sub.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])

        expected_ids = {str(self.opt_multi_1.id), str(self.opt_multi_2.id)}

        # 1. QuestionReviewSerializer
        log = QuestionAttemptLog.objects.get(attempt=self.attempt, question=self.q_multi)
        ser_data = QuestionReviewSerializer(log).data
        self.assertEqual(ser_data['correct_answer'], str(self.opt_multi_1.id))
        self.assertEqual(set(ser_data['correct_answers']), expected_ids)

        # 2. TestQuestionsReviewView
        res_review = self.client.get(f'/api/tests/attempts/{self.attempt.id}/questions/')
        self.assertEqual(res_review.status_code, status.HTTP_200_OK)
        review_list = res_review.data.get('questions', res_review.data)
        multi_items = [q for q in review_list if q['question_id'] == str(self.q_multi.id)]
        self.assertEqual(len(multi_items), 1)
        self.assertEqual(set(multi_items[0]['correct_answers']), expected_ids)
        self.assertTrue(multi_items[0]['correct_answer'])

        # 3. NotebookListView (AnalyticsNotebookView)
        res_nb = self.client.get('/api/analytics/notebook/')
        self.assertEqual(res_nb.status_code, status.HTTP_200_OK)
        nb_list = res_nb.data.get('items', res_nb.data) if isinstance(res_nb.data, dict) else res_nb.data
        nb_items = [q for q in nb_list if q['question_id'] == str(self.q_multi.id)]
        self.assertEqual(len(nb_items), 1)
        self.assertEqual(set(nb_items[0]['correct_answers']), expected_ids)
        self.assertTrue(nb_items[0]['correct_answer'])

    def test_multiple_choice_all_shapes_and_autosubmit_fallback(self):
        from apps.tests.models import QuestionAttemptLog

        # Add a 3rd correct option to q_multi so we test 3 correct ids
        opt_multi_4 = QuestionOption.objects.create(
            question=self.q_multi, option_text='Entropy', is_correct=True
        )
        three_ids = [str(self.opt_multi_1.id), str(self.opt_multi_2.id), str(opt_multi_4.id)]

        # 1. List of 3 correct ids -> correct and ALL 3 saved
        att_list = TestAttempt.objects.create(
            user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS
        )
        r_list = self.client.post(
            f'/api/tests/attempts/{att_list.id}/submit/',
            {'answers': {str(self.q_multi.id): three_ids}, 'time_taken_seconds': 20},
            format='json',
        )
        self.assertIn(r_list.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(r_list.data['correct_count'], 1)
        log_list = QuestionAttemptLog.objects.get(attempt=att_list, question=self.q_multi)
        self.assertTrue(log_list.is_correct)
        self.assertEqual(log_list.selected_answer.split(','), three_ids)

        # 2. Comma string "id1,id2,id3" in different order -> correct
        reversed_csv = ','.join(reversed(three_ids))
        att_csv = TestAttempt.objects.create(
            user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS
        )
        r_csv = self.client.post(
            f'/api/tests/attempts/{att_csv.id}/submit/',
            {'answers': {str(self.q_multi.id): reversed_csv}, 'time_taken_seconds': 20},
            format='json',
        )
        self.assertIn(r_csv.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(r_csv.data['correct_count'], 1)
        log_csv = QuestionAttemptLog.objects.get(attempt=att_csv, question=self.q_multi)
        self.assertEqual(set(log_csv.selected_answer.split(',')), set(three_ids))

        # 3. Autosave + empty payload auto-submit fallback -> correct and all 3 saved
        att_auto = TestAttempt.objects.create(
            user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS
        )
        r_ev = self.client.post(
            f'/api/tests/attempts/{att_auto.id}/event/',
            {
                'question_id': str(self.q_multi.id),
                'event_type': 'answer',
                'selected_answer': ','.join(three_ids),
            },
            format='json',
        )
        self.assertEqual(r_ev.status_code, status.HTTP_200_OK)
        r_auto = self.client.post(
            f'/api/tests/attempts/{att_auto.id}/submit/',
            {'is_auto': True, 'answers': {}, 'time_taken_seconds': 20},
            format='json',
        )
        self.assertIn(r_auto.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(r_auto.data['correct_count'], 1)
        log_auto = QuestionAttemptLog.objects.get(attempt=att_auto, question=self.q_multi)
        self.assertTrue(log_auto.is_correct)
        self.assertEqual(set(log_auto.selected_answer.split(',')), set(three_ids))

        # 4. One missing -> incorrect
        att_miss = TestAttempt.objects.create(
            user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS
        )
        r_miss = self.client.post(
            f'/api/tests/attempts/{att_miss.id}/submit/',
            {'answers': {str(self.q_multi.id): three_ids[:2]}, 'time_taken_seconds': 15},
            format='json',
        )
        self.assertEqual(r_miss.data['correct_count'], 0)
        self.assertEqual(r_miss.data['incorrect_count'], 1)

        # 5. Extra wrong -> incorrect
        att_extra = TestAttempt.objects.create(
            user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS
        )
        r_extra = self.client.post(
            f'/api/tests/attempts/{att_extra.id}/submit/',
            {'answers': {str(self.q_multi.id): three_ids + [str(self.opt_multi_3.id)]}, 'time_taken_seconds': 15},
            format='json',
        )
        self.assertEqual(r_extra.data['correct_count'], 0)
        self.assertEqual(r_extra.data['incorrect_count'], 1)

        # 6. Empty -> SKIPPED
        att_empty = TestAttempt.objects.create(
            user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS
        )
        r_empty = self.client.post(
            f'/api/tests/attempts/{att_empty.id}/submit/',
            {'answers': {str(self.q_multi.id): []}, 'time_taken_seconds': 10},
            format='json',
        )
        self.assertEqual(r_empty.data['correct_count'], 0)
        self.assertEqual(r_empty.data['incorrect_count'], 0)
        log_empty = QuestionAttemptLog.objects.get(attempt=att_empty, question=self.q_multi)
        self.assertEqual(log_empty.status, QuestionAttemptLog.Status.SKIPPED)

    def test_exam_creation_conditions_and_student_visibility(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.academics.models import Course, Enrollment

        admin = User.objects.create_user(
            email='examadmin@adepteduverse.com',
            username='examadmin',
            password='Password123!',
            role=User.Role.ADMIN,
        )
        other_student = User.objects.create_user(
            email='other.exam@adepteduverse.com',
            username='otherexam',
            password='Password123!',
            role=User.Role.STUDENT,
        )
        course = Course.objects.create(title='Exam Course', slug='exam-course', exam=self.exam, is_published=True)
        Enrollment.objects.create(user=self.user, course=course, status='ACTIVE')

        self.client.force_authenticate(user=admin)

        # 1. ALL_LOGGED_IN published exam
        r_all = self.client.post(
            '/api/admin-panel/tests/',
            {
                'title': 'Exam All Students',
                'test_type': 'MOCK',
                'duration_minutes': 60,
                'total_marks': 4,
                'is_published': True,
                'audience': 'ALL_LOGGED_IN',
                'question_ids': [str(self.q_single.id)],
            },
            format='json',
        )
        self.assertEqual(r_all.status_code, status.HTTP_201_CREATED)

        # 2. SELECTED_COURSES published exam
        r_course = self.client.post(
            '/api/admin-panel/tests/',
            {
                'title': 'Exam Course Only',
                'test_type': 'MOCK',
                'duration_minutes': 60,
                'total_marks': 4,
                'is_published': True,
                'audience': 'SELECTED_COURSES',
                'audience_courses': [str(course.id)],
                'question_ids': [str(self.q_single.id)],
            },
            format='json',
        )
        self.assertEqual(r_course.status_code, status.HTTP_201_CREATED)

        # 3. SELECTED_STUDENTS published exam (only self.user)
        r_stud = self.client.post(
            '/api/admin-panel/tests/',
            {
                'title': 'Exam Selected Student',
                'test_type': 'MOCK',
                'duration_minutes': 60,
                'total_marks': 4,
                'is_published': True,
                'audience': 'SELECTED_STUDENTS',
                'audience_students': [str(self.user.id)],
                'question_ids': [str(self.q_single.id)],
            },
            format='json',
        )
        self.assertEqual(r_stud.status_code, status.HTTP_201_CREATED)

        # 4. Upcoming exam (future start_time)
        future_start = (timezone.now() + timedelta(days=2)).isoformat()
        r_up = self.client.post(
            '/api/admin-panel/tests/',
            {
                'title': 'Exam Upcoming',
                'test_type': 'MOCK',
                'duration_minutes': 60,
                'total_marks': 4,
                'is_published': True,
                'audience': 'ALL_LOGGED_IN',
                'start_time': future_start,
                'question_ids': [str(self.q_single.id)],
            },
            format='json',
        )
        self.assertEqual(r_up.status_code, status.HTTP_201_CREATED)

        # 5. Draft exam (is_published=False)
        r_draft = self.client.post(
            '/api/admin-panel/tests/',
            {
                'title': 'Exam Draft',
                'test_type': 'MOCK',
                'duration_minutes': 60,
                'total_marks': 4,
                'is_published': False,
                'audience': 'ALL_LOGGED_IN',
            },
            format='json',
        )
        self.assertEqual(r_draft.status_code, status.HTTP_201_CREATED)

        # Enrolled/targeted student sees All + Course + Selected, NOT Upcoming or Draft under available
        self.client.force_authenticate(user=self.user)
        r_avail = self.client.get('/api/tests/?status=available')
        self.assertEqual(r_avail.status_code, status.HTTP_200_OK)
        avail_titles = {t['title'] for t in (r_avail.data.get('results', r_avail.data) if isinstance(r_avail.data, dict) else r_avail.data)}
        self.assertIn('Exam All Students', avail_titles)
        self.assertIn('Exam Course Only', avail_titles)
        self.assertIn('Exam Selected Student', avail_titles)
        self.assertNotIn('Exam Upcoming', avail_titles)
        self.assertNotIn('Exam Draft', avail_titles)

        r_up_list = self.client.get('/api/tests/?status=upcoming')
        up_titles = {t['title'] for t in (r_up_list.data.get('results', r_up_list.data) if isinstance(r_up_list.data, dict) else r_up_list.data)}
        self.assertIn('Exam Upcoming', up_titles)

        # /api/tests/exams/?course=<id> must ALSO include ALL_LOGGED_IN and SELECTED_STUDENTS
        r_exams_page = self.client.get(f'/api/tests/exams/?course={course.id}')
        self.assertEqual(r_exams_page.status_code, status.HTTP_200_OK)
        present_titles = {t['title'] for t in r_exams_page.data['present']}
        self.assertIn('Exam All Students', present_titles)
        self.assertIn('Exam Course Only', present_titles)
        self.assertIn('Exam Selected Student', present_titles)

        # Other student sees ONLY Exam All Students (cannot see or start Course Only or Selected Student)
        self.client.force_authenticate(user=other_student)
        r_other = self.client.get('/api/tests/?status=available')
        other_titles = {t['title'] for t in (r_other.data.get('results', r_other.data) if isinstance(r_other.data, dict) else r_other.data)}
        self.assertIn('Exam All Students', other_titles)
        self.assertNotIn('Exam Course Only', other_titles)
        self.assertNotIn('Exam Selected Student', other_titles)

        r_start_forbidden = self.client.post(f"/api/tests/{r_course.data['id']}/start/")
        self.assertEqual(r_start_forbidden.status_code, status.HTTP_403_FORBIDDEN)

    def test_tough_mixed_exam_boundaries_and_invalid_question_ids(self):
        import uuid as _uuid

        admin = User.objects.create_user(
            email='toughadmin@adepteduverse.com',
            username='toughadmin',
            password='Password123!',
            role=User.Role.ADMIN,
        )
        self.client.force_authenticate(user=admin)

        # Invalid question_id returns 400 (never 500 IntegrityError)
        r_bad_q = self.client.post(
            '/api/admin-panel/tests/',
            {
                'title': 'Bad Q Exam',
                'test_type': 'MOCK',
                'duration_minutes': 30,
                'total_marks': 4,
                'question_ids': [str(_uuid.uuid4())],
            },
            format='json',
        )
        self.assertEqual(r_bad_q.status_code, status.HTTP_400_BAD_REQUEST)

        # Numerical question with 0.0 lower bound and 10.5 upper bound + non-numeric answer test
        self.q_num.numerical_lower_bound = Decimal('0.0')
        self.q_num.numerical_upper_bound = Decimal('10.5')
        self.q_num.save()

        self.client.force_authenticate(user=self.user)
        # Mixed submit: single correct (+4), num="0" exact boundary (+4), multi partial (-1) => score = 7.0
        att1 = TestAttempt.objects.create(user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS)
        r1 = self.client.post(
            f'/api/tests/attempts/{att1.id}/submit/',
            {
                'answers': {
                    str(self.q_single.id): str(self.opt_single_correct.id),
                    str(self.q_num.id): '0',
                    str(self.q_multi.id): [str(self.opt_multi_1.id)],
                },
                'time_taken_seconds': 120,
            },
            format='json',
        )
        self.assertIn(r1.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(r1.data['correct_count'], 2)
        self.assertEqual(r1.data['incorrect_count'], 1)
        self.assertEqual(r1.data['score'], 7.0)

        # Non-numeric string for NUMERICAL does not crash and scores incorrect
        att2 = TestAttempt.objects.create(user=self.user, test=self.test, status=TestAttempt.Status.IN_PROGRESS)
        r2 = self.client.post(
            f'/api/tests/attempts/{att2.id}/submit/',
            {
                'answers': {str(self.q_num.id): 'not-a-number'},
                'time_taken_seconds': 10,
            },
            format='json',
        )
        self.assertIn(r2.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(r2.data['correct_count'], 0)
        self.assertEqual(r2.data['incorrect_count'], 1)
