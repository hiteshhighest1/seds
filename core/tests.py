import os
import tempfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase
from django.test import override_settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.admin.sites import site
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile

from PIL import Image
from django.core.files.base import ContentFile

from .models import GalleryPhoto
from .storage import GalleryPhotoStorage


class GalleryViewTests(TestCase):
    def test_gallery_renders_static_photos_without_url_probes(self):
        response = self.client.get(reverse("gallery"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/static/images/gallery/1.jpeg")
        self.assertContains(response, 'loading="lazy"')
        self.assertNotContains(response, "MAX_SLOTS")
        self.assertEqual(
            GalleryPhoto.objects.filter(
                image__startswith="static/images/gallery/"
            ).count(),
            70,
        )

    def test_staff_can_access_gallery_admin_from_home_navigation(self):
        response = self.client.get(reverse("home"))
        admin_url = reverse("admin:core_galleryphoto_changelist")
        self.assertNotContains(response, admin_url)

        admin_user = get_user_model().objects.create_superuser(
            username="gallery-nav-admin",
            email="admin@example.com",
            password="test-password",
        )
        self.client.force_login(admin_user)

        for page_name in ("home", "gallery", "magazine", "contact"):
            with self.subTest(page=page_name):
                response = self.client.get(reverse(page_name))
                self.assertContains(response, admin_url)

    def test_gallery_only_displays_published_uploads(self):
        GalleryPhoto.objects.create(
            title="Moonrise",
            alt_text="The moon rising over the campus.",
            image="https://example.blob.vercel-storage.com/moonrise.webp",
        )
        GalleryPhoto.objects.create(
            title="Draft",
            alt_text="Unpublished photo.",
            image="https://example.blob.vercel-storage.com/draft.webp",
            is_published=False,
        )

        with patch.object(
            GalleryPhotoStorage, "_uses_blob_storage", return_value=True
        ):
            response = self.client.get(reverse("gallery"))

        self.assertContains(
            response, "https://example.blob.vercel-storage.com/moonrise.webp"
        )
        self.assertContains(response, 'alt="The moon rising over the campus."')
        self.assertNotContains(
            response, "https://example.blob.vercel-storage.com/draft.webp"
        )

    def test_gallery_photos_are_registered_in_admin(self):
        self.assertEqual(set(site._registry), {GalleryPhoto})


class GalleryPhotoAdminTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username="gallery-admin",
            email="admin@example.com",
            password="test-password",
        )
        self.client.force_login(admin_user)

    def test_dashboard_focuses_on_the_gallery_collection(self):
        response = self.client.get(reverse("admin:index"))
        add_url = reverse("admin:core_galleryphoto_add")
        list_url = reverse("admin:core_galleryphoto_changelist")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "admin/gallery_index.html")
        self.assertNotContains(response, "<h1>Gallery</h1>")
        self.assertContains(response, "Manage the gallery")
        self.assertContains(response, "Manage photos")
        self.assertEqual(response.content.count(f'href="{add_url}"'.encode()), 1)
        self.assertEqual(response.content.count(f'href="{list_url}"'.encode()), 1)
        self.assertNotContains(response, "Authentication and Authorization")

    def test_photo_forms_have_one_clear_save_button(self):
        add_response = self.client.get(reverse("admin:core_galleryphoto_add"))

        self.assertEqual(add_response.status_code, 200)
        self.assertTemplateUsed(
            add_response, "admin/core/galleryphoto/change_form.html"
        )
        self.assertContains(add_response, 'value="Add photo"')
        self.assertContains(add_response, "Photo description")
        self.assertContains(add_response, "Photo file")
        self.assertContains(
            add_response, "Show on public gallery"
        )
        self.assertContains(add_response, "Display position")
        self.assertContains(add_response, "Back to photos")
        for field_id in (
            "id_title",
            "id_alt_text",
            "id_image",
            "id_is_published",
            "id_order",
        ):
            self.assertContains(add_response, f'id="{field_id}"')
        self.assertEqual(add_response.content.count(b'name="_save"'), 1)
        self.assertNotContains(add_response, "Save and add another")
        self.assertNotContains(add_response, "Save and continue editing")
        self.assertNotContains(add_response, "Created at:")

        photo = GalleryPhoto.objects.create(
            title="Campus moonrise",
            alt_text="The moon rising over the campus.",
            image="https://example.blob.vercel-storage.com/moonrise.webp",
        )
        with patch.object(
            GalleryPhotoStorage, "_uses_blob_storage", return_value=True
        ):
            change_response = self.client.get(
                reverse("admin:core_galleryphoto_change", args=[photo.pk])
            )

        self.assertEqual(change_response.status_code, 200)
        self.assertContains(change_response, 'value="Save changes"')
        self.assertContains(change_response, "Delete photo")
        self.assertContains(
            change_response,
            "Choose a new image to replace the current photo.",
        )
        self.assertContains(
            change_response,
            "Leave this empty to keep the current image.",
        )
        for field_id in (
            "id_title",
            "id_alt_text",
            "id_image",
            "id_is_published",
            "id_order",
        ):
            self.assertContains(change_response, f'id="{field_id}"')
        self.assertEqual(change_response.content.count(b'name="_save"'), 1)
        self.assertEqual(
            change_response.content.count(b">Delete photo</a>"), 1
        )
        self.assertNotContains(change_response, "Save and add another")
        self.assertNotContains(change_response, "Save and continue editing")

    def test_staff_can_edit_all_photo_details_and_replace_the_image(self):
        old_image = "https://example.blob.vercel-storage.com/old-photo.webp"
        new_image = "https://example.blob.vercel-storage.com/new-photo.webp"
        photo = GalleryPhoto.objects.create(
            title="Old title",
            alt_text="Old description.",
            image=old_image,
            is_published=False,
            order=1,
        )
        source = BytesIO()
        Image.new("RGB", (40, 30), color="navy").save(source, format="JPEG")
        blob_client = Mock()
        blob_client.put_blob.return_value = SimpleNamespace(url=new_image)

        with (
            patch.object(
                GalleryPhotoStorage, "_uses_blob_storage", return_value=True
            ),
            patch.object(
                GalleryPhotoStorage, "_blob_client", return_value=blob_client
            ),
        ):
            response = self.client.post(
                reverse("admin:core_galleryphoto_change", args=[photo.pk]),
                {
                    "title": "Updated title",
                    "alt_text": "Updated description.",
                    "image": SimpleUploadedFile(
                        "updated.jpg",
                        source.getvalue(),
                        content_type="image/jpeg",
                    ),
                    "is_published": "on",
                    "order": "7",
                },
            )

        self.assertEqual(response.status_code, 302)
        photo.refresh_from_db()
        self.assertEqual(photo.title, "Updated title")
        self.assertEqual(photo.alt_text, "Updated description.")
        self.assertEqual(photo.image.name, new_image)
        self.assertTrue(photo.is_published)
        self.assertEqual(photo.order, 7)
        blob_client.put_blob.assert_called_once()
        blob_client.delete_blob.assert_called_once_with(old_image)

    def test_editing_photo_details_without_a_new_file_keeps_current_image(self):
        image_url = "https://example.blob.vercel-storage.com/current-photo.webp"
        photo = GalleryPhoto.objects.create(
            title="Current title",
            alt_text="Current description.",
            image=image_url,
        )
        blob_client = Mock()

        with (
            patch.object(
                GalleryPhotoStorage, "_uses_blob_storage", return_value=True
            ),
            patch.object(
                GalleryPhotoStorage, "_blob_client", return_value=blob_client
            ),
        ):
            response = self.client.post(
                reverse("admin:core_galleryphoto_change", args=[photo.pk]),
                {
                    "title": "Updated title",
                    "alt_text": "Updated description.",
                    "is_published": "on",
                    "order": "3",
                },
            )

        self.assertEqual(response.status_code, 302)
        photo.refresh_from_db()
        self.assertEqual(photo.title, "Updated title")
        self.assertEqual(photo.image.name, image_url)
        blob_client.put_blob.assert_not_called()
        blob_client.delete_blob.assert_not_called()

    def test_photo_list_has_a_delete_link_to_confirmation(self):
        photo = GalleryPhoto.objects.create(
            title="Campus moonrise",
            alt_text="The moon rising over the campus.",
            image="https://example.blob.vercel-storage.com/moonrise.webp",
        )
        delete_url = reverse("admin:core_galleryphoto_delete", args=[photo.pk])

        with patch.object(
            GalleryPhotoStorage, "_uses_blob_storage", return_value=True
        ):
            response = self.client.get(
                reverse("admin:core_galleryphoto_changelist")
            )
            confirmation = self.client.get(delete_url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response, "admin/core/galleryphoto/change_list.html"
        )
        self.assertContains(response, f'href="{delete_url}"')
        self.assertContains(response, 'aria-label="Delete photo: Campus moonrise"')
        self.assertContains(response, "Manage photos")
        self.assertContains(response, "Add a photo")
        self.assertNotContains(response, "Delete selected")
        self.assertEqual(
            response.content.count(
                f'href="{reverse("admin:core_galleryphoto_add")}"'.encode()
            ),
            1,
        )
        self.assertEqual(confirmation.status_code, 200)
        self.assertTemplateUsed(
            confirmation, "admin/core/galleryphoto/delete_confirmation.html"
        )
        self.assertContains(confirmation, "Delete this photo?")
        self.assertContains(confirmation, "Keep photo")
        self.assertEqual(
            confirmation.content.count(b"<h1>Delete this photo?</h1>"), 1
        )
        self.assertTrue(GalleryPhoto.objects.filter(pk=photo.pk).exists())

    def test_gallery_status_filter_shows_only_matching_photos(self):
        GalleryPhoto.objects.create(
            title="Shown photo",
            alt_text="A photo visible to visitors.",
            image="https://example.blob.vercel-storage.com/shown.webp",
        )
        GalleryPhoto.objects.create(
            title="Hidden photo",
            alt_text="A photo hidden from visitors.",
            image="https://example.blob.vercel-storage.com/hidden.webp",
            is_published=False,
        )

        with patch.object(
            GalleryPhotoStorage, "_uses_blob_storage", return_value=True
        ):
            response = self.client.get(
                reverse("admin:core_galleryphoto_changelist"),
                {"visibility": "hidden"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hidden photo")
        self.assertNotContains(response, "Shown photo")

    def test_delete_actions_are_hidden_without_delete_permission(self):
        viewer = get_user_model().objects.create_user(
            username="gallery-viewer",
            email="viewer@example.com",
            password="test-password",
            is_staff=True,
        )
        viewer.user_permissions.add(
            Permission.objects.get(codename="view_galleryphoto")
        )
        self.client.force_login(viewer)

        response = self.client.get(
            reverse("admin:core_galleryphoto_changelist")
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "field-delete_action")
        self.assertNotContains(response, "gallery-delete-action")

    def test_staff_can_upload_a_photo_from_django_admin(self):
        source = BytesIO()
        Image.new("RGB", (40, 30), color="navy").save(source, format="JPEG")
        blob_client = Mock()
        blob_client.put_blob.return_value = SimpleNamespace(
            url="https://example.blob.vercel-storage.com/uploaded.webp"
        )

        with (
            patch.object(
                GalleryPhotoStorage, "_uses_blob_storage", return_value=True
            ),
            patch.object(
                GalleryPhotoStorage, "_blob_client", return_value=blob_client
            ),
        ):
            response = self.client.post(
                reverse("admin:core_galleryphoto_add"),
                {
                    "title": "Campus moonrise",
                    "alt_text": "The moon rising over the campus.",
                    "image": SimpleUploadedFile(
                        "moonrise.jpg", source.getvalue(), content_type="image/jpeg"
                    ),
                    "is_published": "on",
                    "order": "0",
                },
            )

        self.assertEqual(response.status_code, 302)
        photo = GalleryPhoto.objects.get(title="Campus moonrise")
        self.assertEqual(
            photo.image.name,
            "https://example.blob.vercel-storage.com/uploaded.webp",
        )

    def test_staff_can_upload_locally_without_blob_credentials(self):
        source = BytesIO()
        Image.new("RGB", (40, 30), color="navy").save(source, format="JPEG")
        blob_environment = {
            name: ""
            for name in (
                "BLOB_READ_WRITE_TOKEN",
                "VERCEL_BLOB_READ_WRITE_TOKEN",
                "VERCEL_OIDC_TOKEN",
                "BLOB_STORE_ID",
                "VERCEL",
                "VERCEL_ENV",
            )
        }

        with tempfile.TemporaryDirectory() as media_root:
            with (
                override_settings(MEDIA_ROOT=media_root, MEDIA_URL="/media/"),
                patch.dict(os.environ, blob_environment),
            ):
                response = self.client.post(
                    reverse("admin:core_galleryphoto_add"),
                    {
                        "title": "Local moonrise",
                        "alt_text": "The moon rising over the campus.",
                        "image": SimpleUploadedFile(
                            "moonrise.jpg",
                            source.getvalue(),
                            content_type="image/jpeg",
                        ),
                        "is_published": "on",
                        "order": "0",
                    },
                )

                self.assertEqual(response.status_code, 302)
                photo = GalleryPhoto.objects.get(title="Local moonrise")
                self.assertEqual(photo.image.url, f"/media/{photo.image.name}")
                self.assertTrue(
                    Path(media_root, photo.image.name).is_file()
                )

    def test_deleting_a_photo_removes_its_blob(self):
        blob_url = "https://example.blob.vercel-storage.com/photo.webp"
        photo = GalleryPhoto.objects.create(
            title="Campus moonrise",
            alt_text="The moon rising over the campus.",
            image=blob_url,
        )
        blob_client = Mock()

        with (
            patch.object(
                GalleryPhotoStorage, "_uses_blob_storage", return_value=True
            ),
            patch.object(
                GalleryPhotoStorage, "_blob_client", return_value=blob_client
            ),
        ):
            response = self.client.post(
                reverse("admin:core_galleryphoto_delete", args=[photo.pk]),
                {"post": "yes"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(GalleryPhoto.objects.filter(pk=photo.pk).exists())
        blob_client.delete_blob.assert_called_once_with(blob_url)


class GalleryPhotoStorageTests(TestCase):
    def test_uploads_are_resized_and_stored_as_webp(self):
        source = BytesIO()
        Image.new("RGB", (2200, 1100), color="navy").save(
            source, format="JPEG", quality=90
        )
        client = Mock()
        client.put_blob.return_value = SimpleNamespace(
            url="https://example.blob.vercel-storage.com/photo.webp"
        )
        storage = GalleryPhotoStorage()

        with (
            patch.object(storage, "_uses_blob_storage", return_value=True),
            patch.object(storage, "_blob_client", return_value=client),
        ):
            url = storage._save(
                "gallery/photo.webp",
                ContentFile(source.getvalue(), name="photo.jpg"),
            )

        self.assertEqual(
            url, "https://example.blob.vercel-storage.com/photo.webp"
        )
        self.assertEqual(client.put_blob.call_args.kwargs["content_type"], "image/webp")
        uploaded = Image.open(BytesIO(client.put_blob.call_args.args[1]))
        self.assertEqual(uploaded.format, "WEBP")
        self.assertEqual(uploaded.size, (1920, 960))

    def test_local_uploads_work_without_blob_credentials(self):
        source = BytesIO()
        Image.new("RGB", (40, 30), color="navy").save(source, format="JPEG")
        blob_environment = {
            name: ""
            for name in (
                "BLOB_READ_WRITE_TOKEN",
                "VERCEL_BLOB_READ_WRITE_TOKEN",
                "VERCEL_OIDC_TOKEN",
                "BLOB_STORE_ID",
                "VERCEL",
                "VERCEL_ENV",
            )
        }

        with tempfile.TemporaryDirectory() as media_root:
            with (
                override_settings(MEDIA_ROOT=media_root, MEDIA_URL="/media/"),
                patch.dict(os.environ, blob_environment),
            ):
                storage = GalleryPhotoStorage()
                name = storage._save(
                    "gallery/photo.webp",
                    ContentFile(source.getvalue(), name="photo.jpg"),
                )

                self.assertTrue(storage.exists(name))
                self.assertEqual(storage.url(name), f"/media/{name}")

                with storage.open(name) as stored_photo:
                    self.assertEqual(Image.open(stored_photo).format, "WEBP")
