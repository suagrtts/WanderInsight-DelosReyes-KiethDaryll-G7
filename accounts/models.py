import re

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models


def validate_contact_number(value):
    """Ensure contact numbers include at least 7 numeric digits (ISS-11)."""
    if not value:
        return
    digits = re.sub(r"\D", "", value)
    if len(digits) < 7 or len(digits) > 15:
        raise ValidationError("Enter a valid contact number with 7 to 15 digits.")


class User(AbstractUser):
    """Custom user for WanderInsight with a role used for RBAC (SDD F-01 / BR-10)."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        CURATOR = "CURATOR", "Curator"
        VIEWER = "VIEWER", "Viewer"

    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.VIEWER)
    contact_number = models.CharField(
        max_length=20,
        blank=True,
        validators=[
            RegexValidator(r"^\+?[0-9\- ]{7,20}$", "Enter a valid contact number."),
            validate_contact_number,
        ],
    )
    organization = models.CharField(
        max_length=150, blank=True, help_text="Heritage site, office, or institution."
    )
    bio = models.TextField(blank=True)
    profile_photo = models.ImageField(upload_to="profile_photos/", blank=True, null=True)

    class Meta:
        db_table = "users"

    def save(self, *args, **kwargs):
        # Superusers created via createsuperuser are always Administrators.
        if self.is_superuser:
            self.role = self.Role.ADMIN
            self.is_staff = True
        else:
            # Synchronize staff status on both promotion and demotion (ISS-01).
            self.is_staff = self.role == self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def is_curator(self):
        return self.role == self.Role.CURATOR

    @property
    def is_viewer(self):
        return self.role == self.Role.VIEWER

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"
