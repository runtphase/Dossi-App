from django import forms
from django.contrib import admin
from django.conf import settings
from .models import Lesson, Wallet, Booking

admin.site.site_header = settings.STUDIO_NAME
admin.site.index_title = "Recepción"


class LessonForm(forms.ModelForm):
    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if (
            self.instance.pk
            and capacity < self.instance.bookings.filter(active=True).count()
        ):
            raise forms.ValidationError("El cupo debe cubrir las reservas activas.")
        return capacity


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    form = LessonForm
    list_display = ("title", "starts", "coach", "room", "capacity")
    list_filter = ("mode", "coach")


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ("user", "credits")
    search_fields = ("user__username",)

    def get_readonly_fields(self, request, obj=None):
        return ("user",) if obj else ()


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("lesson", "user", "active", "attended")
    list_filter = ("active", "lesson")
    readonly_fields = ("user", "lesson", "active")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
