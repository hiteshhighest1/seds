import os
from io import BytesIO

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage
from django.contrib.staticfiles.storage import staticfiles_storage
from django.utils.deconstruct import deconstructible
from PIL import Image, ImageOps


@deconstructible
class GalleryPhotoStorage(Storage):
    max_dimensions = (1920, 1920)
    static_gallery_prefix = "static/images/gallery/"

    def _uses_blob_storage(self):
        return any(
            os.environ.get(name)
            for name in (
                "BLOB_READ_WRITE_TOKEN",
                "VERCEL_BLOB_READ_WRITE_TOKEN",
                "VERCEL_OIDC_TOKEN",
                "BLOB_STORE_ID",
                "VERCEL",
                "VERCEL_ENV",
            )
        )

    def _local_storage(self):
        return FileSystemStorage(
            location=settings.MEDIA_ROOT,
            base_url=settings.MEDIA_URL,
        )

    def _static_storage(self):
        return FileSystemStorage(location=settings.BASE_DIR)

    def _is_static_gallery_image(self, name):
        return name.startswith(self.static_gallery_prefix)

    def _blob_client(self):
        from vercel.blob import sync

        return sync

    def _open(self, name, mode="rb"):
        if mode != "rb":
            raise ValueError("Gallery photos can only be opened for reading.")
        if self._is_static_gallery_image(name):
            return self._static_storage().open(name, mode)
        if not self._uses_blob_storage():
            return self._local_storage().open(name, mode)
        result = self._blob_client().get_blob(name, access="public")
        filename = name.rsplit("/", 1)[-1]
        return ContentFile(result.body, name=filename)

    def _save(self, name, content):
        with Image.open(content) as source:
            image = ImageOps.exif_transpose(source).copy()

        image.thumbnail(self.max_dimensions, Image.Resampling.LANCZOS)
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert(
                "RGBA" if "transparency" in image.info else "RGB"
            )

        optimized = BytesIO()
        image.save(
            optimized,
            format="WEBP",
            quality=82,
            method=5,
            icc_profile=image.info.get("icc_profile"),
        )
        if not self._uses_blob_storage():
            filename = name.rsplit("/", 1)[-1]
            return self._local_storage().save(
                name,
                ContentFile(optimized.getvalue(), name=filename),
            )

        result = self._blob_client().put_blob(
            name,
            optimized.getvalue(),
            access="public",
            content_type="image/webp",
            add_random_suffix=True,
            cache_control_max_age=31536000,
        )
        return result.url

    def delete(self, name):
        if self._is_static_gallery_image(name):
            return
        if not self._uses_blob_storage():
            self._local_storage().delete(name)
            return
        self._blob_client().delete_blob(name)

    def delete_many(self, names):
        names = [
            name for name in names if not self._is_static_gallery_image(name)
        ]
        if names and self._uses_blob_storage():
            self._blob_client().delete_blob(names)
        elif names:
            local_storage = self._local_storage()
            for name in names:
                local_storage.delete(name)

    def exists(self, name):
        if self._is_static_gallery_image(name):
            return self._static_storage().exists(name)
        if not self._uses_blob_storage():
            return self._local_storage().exists(name)
        try:
            self._blob_client().head_blob(name)
        except FileNotFoundError:
            return False
        return True

    def url(self, name):
        if self._is_static_gallery_image(name):
            return staticfiles_storage.url(name[len("static/"):])
        if self._uses_blob_storage():
            return name
        return self._local_storage().url(name)

    def get_available_name(self, name, max_length=None):
        # UUID upload paths avoid a network request for collision checks.
        if max_length and len(name) > max_length:
            raise SuspiciousFileOperation("Gallery photo upload path is too long.")
        return name
