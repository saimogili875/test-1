from rest_framework import serializers
from .models import Question, QuestionOption, PYQ, DPP, DPPQuestion

class QuestionOptionSerializer(serializers.ModelSerializer):
    image_url = serializers.CharField(source='effective_image_url', read_only=True)

    class Meta:
        model = QuestionOption
        fields = ['id', 'option_text', 'image_url', 'is_correct']

class QuestionSerializer(serializers.ModelSerializer):
    options = QuestionOptionSerializer(many=True, read_only=True)
    question_image_url = serializers.CharField(source='effective_question_image_url', read_only=True)
    solution_image_url = serializers.CharField(source='effective_solution_image_url', read_only=True)

    class Meta:
        model = Question
        fields = [
            'id', 'topic', 'subject', 'chapter', 'question_text', 'question_image_url',
            'solution_text', 'solution_image_url', 'solution_video_url', 'difficulty', 
            'question_type', 'multi_part_answers', 'symbolic_answer', 'options'
        ]

class DPPQuestionSerializer(serializers.ModelSerializer):
    question = QuestionSerializer(read_only=True)

    class Meta:
        model = DPPQuestion
        fields = ['id', 'order', 'positive_marks', 'negative_marks', 'question']

class DPPSerializer(serializers.ModelSerializer):
    question_count = serializers.SerializerMethodField()

    class Meta:
        model = DPP
        fields = [
            'id', 'chapter', 'dpp_number', 'title', 'description', 
            'duration_minutes', 'is_published', 'question_count'
        ]

    def get_question_count(self, obj):
        return obj.dpp_questions.count()
