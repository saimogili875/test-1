# Generated manually for multi_part_numerical and symbolic_numerical support

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('questions', '0007_alter_dpp_options_dpp_order'),
    ]

    operations = [
        migrations.AlterField(
            model_name='question',
            name='question_type',
            field=models.CharField(
                choices=[
                    ('SINGLE', 'Single Choice MCQ'),
                    ('MULTIPLE', 'Multiple Choice MCQ'),
                    ('NUMERICAL', 'Numerical / Integer'),
                    ('multi_part_numerical', 'Multi-Part Numerical'),
                    ('symbolic_numerical', 'Symbolic Numerical'),
                ],
                default='SINGLE',
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name='question',
            name='multi_part_answers',
            field=models.JSONField(
                blank=True,
                help_text='Ordered dictionary or list of numerical part answers for multi_part_numerical questions',
                null=True,
            ),
        ),
        migrations.AddField(
            model_name='question',
            name='symbolic_answer',
            field=models.TextField(
                blank=True,
                default='',
                help_text='Exact LaTeX/symbolic answer for symbolic_numerical questions',
            ),
        ),
    ]
