from django.db import migrations


def backfill_book_academic_classes(apps, schema_editor):
    from apps.books.class_linking import match_academic_class_for_book

    BookProduct = apps.get_model('books', 'BookProduct')
    AcademicClass = apps.get_model('academics', 'AcademicClass')
    all_classes = list(AcademicClass.objects.all().order_by('order', 'name'))
    if not all_classes:
        return

    for book in BookProduct.objects.prefetch_related('academic_classes').all():
        if book.academic_classes.exists():
            continue
        matched = match_academic_class_for_book(book.title, book.class_label, all_classes)
        if matched is not None:
            book.academic_classes.add(matched)


class Migration(migrations.Migration):

    dependencies = [
        ('books', '0005_bookproduct_academic_classes'),
    ]

    operations = [
        migrations.RunPython(backfill_book_academic_classes, migrations.RunPython.noop),
    ]
