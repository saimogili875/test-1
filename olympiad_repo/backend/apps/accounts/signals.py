from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import StudentProfile, User
from .clerk_sync import sync_student_code_to_clerk


@receiver(post_save, sender=User)
def ensure_student_profile_and_code(sender, instance: User, created: bool, **kwargs):
    if instance.role != User.Role.STUDENT:
        return
    profile, profile_created = StudentProfile.objects.get_or_create(user_id=instance.pk)
    if instance.clerk_id and (created or profile_created):
        sync_student_code_to_clerk(instance, student_code=profile.student_code)

    from .lead_services import link_leads_for_user
    link_leads_for_user(instance)
