from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils.html import format_html

from .models import GalleryPhoto


class GalleryPhotoAdminForm(forms.ModelForm):
    class Meta:
        model = GalleryPhoto
        fields = ("title", "alt_text", "image", "is_published", "order")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].label = "Photo name"
        self.fields["title"].help_text = (
            "A short name to help you recognize this photo."
        )
        self.fields["alt_text"].label = "Photo description"
        self.fields["alt_text"].help_text = (
            "Describe what people can see. Visitors who cannot see the "
            "photo will hear this description."
        )
        self.fields["image"].label = "Photo file"
        if self.instance.pk:
            self.fields["image"].help_text = (
                "Choose a new image to replace the current photo. Leave this "
                "empty to keep the current image."
            )
        else:
            self.fields["image"].help_text = (
                "Choose an image file. It will be optimized for the gallery."
            )
        self.fields["is_published"].label = "Show on public gallery"
        self.fields["is_published"].help_text = (
            "Turn this off to hide the photo without deleting it."
        )
        self.fields["order"].label = "Display position"
        self.fields["order"].help_text = (
            "Lower numbers appear first. Leave this at 0 for the default."
        )


class GalleryVisibilityFilter(admin.SimpleListFilter):
    title = "Gallery status"
    parameter_name = "visibility"

    def lookups(self, request, model_admin):
        return (
            ("shown", "Shown"),
            ("hidden", "Hidden"),
        )

    def queryset(self, request, queryset):
        if self.value() == "shown":
            return queryset.filter(is_published=True)
        if self.value() == "hidden":
            return queryset.filter(is_published=False)
        return queryset


admin.site.unregister(get_user_model())
admin.site.unregister(Group)
admin.site.site_header = "SEDS Loyola"
admin.site.site_title = "SEDS Loyola administration"
admin.site.index_title = "Gallery"
admin.site.index_template = "admin/gallery_index.html"


@admin.register(GalleryPhoto)
class GalleryPhotoAdmin(admin.ModelAdmin):
    form = GalleryPhotoAdminForm
    change_form_template = "admin/core/galleryphoto/change_form.html"
    change_list_template = "admin/core/galleryphoto/change_list.html"
    delete_confirmation_template = (
        "admin/core/galleryphoto/delete_confirmation.html"
    )
    save_on_top = False
    actions = None
    list_display = ("thumbnail", "title", "publication_status", "date_added")
    list_display_links = ("thumbnail", "title")
    list_filter = (GalleryVisibilityFilter,)
    search_fields = ("title", "alt_text")
    search_help_text = "Search photo names and descriptions."
    readonly_fields = ("preview",)
    fieldsets = (
        (
            "Photo details",
            {"fields": ("title", "alt_text", "image", "preview")},
        ),
        (
            "Gallery display",
            {"fields": ("is_published", "order")},
        ),
    )

    @admin.display(description="On public gallery")
    def publication_status(self, obj):
        status = "shown" if obj.is_published else "hidden"
        label = "Shown" if obj.is_published else "Hidden"
        return format_html(
            '<span class="gallery-status gallery-status--{}">{}</span>',
            status,
            label,
        )

    @admin.display(description="Date added", ordering="created_at")
    def date_added(self, obj):
        return obj.created_at

    def get_list_display(self, request):
        columns = list(super().get_list_display(request))
        if self.has_delete_permission(request):
            columns.append("delete_action")
        return columns

    @admin.display(description="Actions")
    def delete_action(self, obj):
        return format_html(
            '<a class="gallery-delete-action" aria-label="Delete photo: {}" href="{}">Delete</a>',
            obj.title,
            reverse("admin:core_galleryphoto_delete", args=(obj.pk,)),
        )

    def save_model(self, request, obj, form, change):
        previous_image = None
        if change:
            previous_image = self.model.objects.values_list(
                "image", flat=True
            ).get(pk=obj.pk)

        super().save_model(request, obj, form, change)

        if previous_image and previous_image != obj.image.name:
            obj.image.storage.delete(previous_image)

    def delete_model(self, request, obj):
        image_name = obj.image.name
        super().delete_model(request, obj)
        obj.image.storage.delete(image_name)

    def delete_queryset(self, request, queryset):
        image_names = list(queryset.values_list("image", flat=True))
        super().delete_queryset(request, queryset)
        self.model._meta.get_field("image").storage.delete_many(image_names)

    @admin.display(description="Preview")
    def thumbnail(self, obj):
        return format_html(
            '<img class="gallery-photo-thumbnail" src="{}" alt="" loading="lazy">',
            obj.image.url,
        )

    @admin.display(description="Photo preview")
    def preview(self, obj):
        if not obj or not obj.image:
            return "Upload an image to preview it here."
        return format_html(
            '<img class="gallery-photo-preview" src="{}" alt="">',
            obj.image.url,
        )
