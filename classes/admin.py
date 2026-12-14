from datetime import timedelta
from django import forms
from django.contrib import admin, messages
from django.conf import settings
from django.db import transaction
from django.shortcuts import redirect
from django.utils import timezone
from .models import (
    WEEKDAYS,
    Appointment,
    Availability,
    Booking,
    Lesson,
    Policy,
    Series,
    Service,
    Wallet,
    WaitlistEntry,
)
from .scheduling import (
    cancel_lesson,
    conflicts,
    notify,
    notify_change,
    promote_waitlist,
    sync_series,
    when,
)

admin.site.site_header = settings.STUDIO_NAME
admin.site.index_title = "Recepción"


@admin.register(Policy)
class PolicyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not Policy.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        return redirect("admin:classes_policy_change", Policy.current().pk)


class LessonForm(forms.ModelForm):
    class Meta:
        model = Lesson
        exclude = ["series", "cancelled"]

    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if (
            self.instance.pk
            and capacity < self.instance.bookings.filter(active=True).count()
        ):
            raise forms.ValidationError("El cupo debe cubrir las reservas activas.")
        return capacity

    def clean(self):
        data = super().clean()
        if all(data.get(f) for f in ("starts", "minutes", "room")):
            clash = conflicts(
                data["starts"],
                data["minutes"],
                data["room"],
                data.get("coach_account"),
                exclude=self.instance.pk,
            )
            if clash:
                raise forms.ValidationError(clash)
        return data


class WaitlistInline(admin.TabularInline):
    model = WaitlistEntry
    extra = 0
    readonly_fields = ("user", "created")
    can_delete = True

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    form = LessonForm
    list_display = ("title", "starts", "coach", "room", "capacity", "booked", "status")
    list_filter = ("cancelled", "mode", "coach", "series")
    date_hierarchy = "starts"
    inlines = [WaitlistInline]
    actions = ["cancel_selected"]

    @admin.display(description="Reservas")
    def booked(self, obj):
        return obj.bookings.filter(active=True).count()

    @admin.display(description="Estado")
    def status(self, obj):
        if obj.cancelled:
            return "Cancelada"
        return "Serie" + (" · modificada" if obj.custom else "") if obj.series_id else "Suelta"

    def get_readonly_fields(self, request, obj=None):
        return ("series_link",) if obj and obj.series_id else ()

    @admin.display(description="Serie")
    def series_link(self, obj):
        return str(obj.series)

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        before = Lesson.objects.get(pk=obj.pk) if change else None
        if change and obj.series_id and form.changed_data:
            obj.custom = obj.custom or bool(
                set(form.changed_data) - {"custom"}
            )
        super().save_model(request, obj, form, change)
        if before:
            notify_change(obj, before)
            if promote_waitlist(obj):
                self.message_user(request, "Se inscribió a alumnos en espera.")

    @admin.action(description="Cancelar clases, devolver créditos y avisar")
    @transaction.atomic
    def cancel_selected(self, request, queryset):
        refunded = sum(
            cancel_lesson(lesson)
            for lesson in queryset.filter(starts__gt=timezone.now())
        )
        self.message_user(
            request, f"Clases canceladas. Créditos devueltos: {refunded}."
        )


class SeriesForm(forms.ModelForm):
    days = forms.TypedMultipleChoiceField(
        label="Días",
        choices=WEEKDAYS,
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Series
        exclude = ["weekdays"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["days"] = self.instance.day_numbers()
        else:
            self.initial.setdefault("first_day", timezone.localdate())
            self.initial.setdefault(
                "last_day", timezone.localdate() + timedelta(weeks=12)
            )

    def clean(self):
        data = super().clean()
        first, last = data.get("first_day"), data.get("last_day")
        if first and last:
            if last < first:
                raise forms.ValidationError("La fecha final debe ser posterior.")
            if (last - first).days > 366:
                raise forms.ValidationError("Una serie puede durar hasta un año.")
        return data

    def save(self, commit=True):
        self.instance.weekdays = ",".join(str(d) for d in self.cleaned_data["days"])
        return super().save(commit)


@admin.register(Series)
class SeriesAdmin(admin.ModelAdmin):
    form = SeriesForm
    list_display = ("title", "schedule", "coach", "room", "first_day", "last_day", "upcoming")
    actions = ["resync"]
    fieldsets = [
        (None, {"fields": ["title", "mode", "coach", "coach_account", "room",
                           "capacity", "minutes", "online_url"]}),
        ("Repetición semanal", {"fields": ["days", "time", "first_day", "last_day"]}),
    ]

    @admin.display(description="Horario")
    def schedule(self, obj):
        return f"{obj.days_label()} · {obj.time:%H:%M}"

    @admin.display(description="Próximas clases")
    def upcoming(self, obj):
        return obj.lessons.filter(starts__gt=timezone.now(), cancelled=False).count()

    def report(self, request, result):
        self.message_user(
            request,
            f"Clases creadas: {result['created']}, actualizadas: {result['updated']}, "
            f"retiradas: {result['removed']}.",
        )
        for lesson in result["kept"]:
            self.message_user(
                request,
                f"{lesson} del {when(lesson.starts)} tiene reservas y sigue en la "
                "agenda. Cancélala desde Clases si corresponde.",
                messages.WARNING,
            )
        for skipped in result["skipped"]:
            self.message_user(request, f"No se programó {skipped}", messages.WARNING)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        self.report(request, sync_series(obj))

    @admin.action(description="Volver a generar las clases de la serie")
    def resync(self, request, queryset):
        for series in queryset:
            self.report(request, sync_series(series))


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


@admin.register(Availability)
class AvailabilityAdmin(admin.ModelAdmin):
    list_display = ("staff", "weekday", "start", "end")
    list_filter = ("staff", "weekday")


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "minutes", "credits", "active")
    list_filter = ("active",)
    filter_horizontal = ("staff",)


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("service", "starts", "staff", "user", "active", "attended")
    list_filter = ("active", "service", "staff")
    date_hierarchy = "starts"
    readonly_fields = ("service", "staff", "user", "starts", "minutes", "credits", "active")
    actions = ["cancel_selected"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Cancelar citas, devolver créditos y avisar")
    @transaction.atomic
    def cancel_selected(self, request, queryset):
        count = 0
        for appt in queryset.filter(active=True, starts__gt=timezone.now()):
            appt.active = False
            appt.save(update_fields=["active"])
            wallet, _ = Wallet.objects.get_or_create(user=appt.user)
            wallet.credits += appt.credits
            wallet.save(update_fields=["credits"])
            notify(
                appt.user,
                "Cita cancelada",
                f"El estudio canceló {appt.service.name} del {when(appt.starts)}. "
                f"Te devolvimos {appt.credits} crédito(s).",
            )
            count += 1
        self.message_user(request, f"Citas canceladas: {count}.")
