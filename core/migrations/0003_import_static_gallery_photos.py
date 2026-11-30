from pathlib import Path

from django.conf import settings
from django.db import migrations


STATIC_GALLERY_PREFIX = "static/images/gallery/"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def import_static_gallery_photos(apps, schema_editor):
    GalleryPhoto = apps.get_model("core", "GalleryPhoto")
    database = schema_editor.connection.alias
    gallery_directory = settings.BASE_DIR / "static" / "images" / "gallery"

    if not gallery_directory.is_dir():
        raise RuntimeError(f"Gallery image directory not found: {gallery_directory}")

    images = sorted(
        (
            path
            for path in gallery_directory.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
        ),
        key=lambda path: (
            (0, int(path.stem))
            if path.stem.isdecimal()
            else (1, path.name.lower())
        ),
    )

    for order, image_path in enumerate(images, start=1):
        image_name = f"{STATIC_GALLERY_PREFIX}{image_path.name}"
        GalleryPhoto.objects.using(database).get_or_create(
            image=image_name,
            defaults={
                "title": f"Gallery photo {image_path.stem}",
                "alt_text": f"SEDS-Loyola gallery photo {image_path.stem}",
                "is_published": True,
                "order": order,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_galleryphoto"),
    ]

    operations = [
        migrations.RunPython(
            import_static_gallery_photos,
            migrations.RunPython.noop,
        ),
    ]
