from uuid import uuid4

from django.db import models

from .storage import GalleryPhotoStorage


class ContactMessage(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    subject = models.CharField(max_length=200)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class Newsletter(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField()
    issue_date = models.DateField()
    image = models.ImageField(upload_to="newsletters/")
    external_link = models.URLField(
        help_text="Link to read or download the newsletter"
    )


class TeamMember(models.Model):
    ROLE_CHOICES = [
        ("Mentor", "Mentor"),
        ("Advisor", "Advisor"),
        ("Executive", "Executive Member"),
    ]

    name = models.CharField(max_length=100)
    role = models.CharField(max_length=50, choices=ROLE_CHOICES)
    title_description = models.CharField(
        max_length=150, help_text="e.g., Department of Physics"
    )
    bio = models.TextField(blank=True)
    photo = models.ImageField(upload_to="team/", blank=True, null=True)
    order = models.PositiveIntegerField(
        default=0, help_text="Display ordering priority"
    )

    class Meta:
        ordering = ["order"]


def gallery_photo_upload_path(instance, filename):
    return f"gallery/{uuid4().hex}.webp"


class GalleryPhoto(models.Model):
    title = models.CharField(max_length=150)
    alt_text = models.CharField(
        max_length=250,
        help_text="Describe the photo for visitors using screen readers.",
    )
    image = models.ImageField(
        upload_to=gallery_photo_upload_path,
        storage=GalleryPhotoStorage(),
        max_length=500,
    )
    is_published = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "-created_at"]
        verbose_name = "gallery photo"
        verbose_name_plural = "gallery photos"

    def __str__(self):
        return self.title
