"""Consentimiento del estudio: se acepta antes de reservar y se guarda la versión."""

from django.utils import timezone
from .models import Policy, StudentProfile


def needs_waiver(user, policy=None):
    policy = policy or Policy.current()
    if not policy.waiver_text.strip():
        return False
    profile = StudentProfile.objects.filter(user=user).first()
    accepted = profile.waiver_accepted_at if profile else None
    return accepted is None or (
        policy.waiver_updated is not None and accepted < policy.waiver_updated
    )


def accept_waiver(user, policy=None):
    policy = policy or Policy.current()
    profile, _ = StudentProfile.objects.get_or_create(user=user)
    profile.waiver_accepted_at = timezone.now()
    profile.waiver_text = policy.waiver_text
    profile.save(update_fields=["waiver_accepted_at", "waiver_text"])
