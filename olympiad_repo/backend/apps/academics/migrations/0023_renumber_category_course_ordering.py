from django.db import migrations


def renumber_ordering_forward(apps, schema_editor):
    CourseCategory = apps.get_model('academics', 'CourseCategory')
    Course = apps.get_model('academics', 'Course')

    categories = list(CourseCategory.objects.order_by('order', 'created_at', 'id'))
    cat_updates = []
    for idx, cat in enumerate(categories, start=1):
        if cat.order != idx:
            cat.order = idx
            cat_updates.append(cat)
    if cat_updates:
        CourseCategory.objects.bulk_update(cat_updates, ['order'])

    # Renumber courses 1..n within each category, plus uncategorized (category_id=None)
    category_ids = list(Course.objects.values_list('category_id', flat=True).distinct())
    course_updates = []
    for cat_id in category_ids:
        courses = list(
            Course.objects.filter(category_id=cat_id).order_by('display_order', 'created_at', 'id')
        )
        for idx, course in enumerate(courses, start=1):
            if course.display_order != idx:
                course.display_order = idx
                course_updates.append(course)
    if course_updates:
        Course.objects.bulk_update(course_updates, ['display_order'])


def renumber_ordering_reverse(apps, schema_editor):
    # Idempotent data normalization; no-op on reverse.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0022_coursecategory_access_label_and_more'),
    ]

    operations = [
        migrations.RunPython(renumber_ordering_forward, renumber_ordering_reverse),
    ]
