from datetime import timedelta
from django import forms
from django.contrib import admin, messages
from django.db import transaction
from django.shortcuts import redirect
from django.utils.html import format_html, format_html_join
from django.utils import timezone
from .models import (
    WEEKDAYS,
    Appointment,
    Availability,
    Booking,
    CalendarFeed,
    CreditMovement,
    CoachProfile,
    Lead,
    LeadNote,
    Lesson,
    Message,
    MessageRecipient,
    Package,
    Penalty,
    Policy,
    Purchase,
    Spot,
    SubRequest,
    Series,
    Service,
    Studio,
    Tag,
    Wallet,
    WaitlistEntry,
)
from . import credits, ical, packages, staffing
from .brand import StudioForm
from .scheduling import (
    blocked_until,
    cancel_lesson,
    conflicts,
    notify,
    notify_change,
    promote_waitlist,
    sync_series,
    waive,
    when,
)

admin.site.index_title = "Recepción"
_each_context = admin.site.each_context


def studio_context(request):
    """Cabecera de la administración con el nombre que recepción eligió."""
    context = _each_context(request)
    name = Studio.current().name
    context.update(site_header=name, site_title=name)
    return context


admin.site.each_context = studio_context


@admin.register(Studio)
class StudioAdmin(admin.ModelAdmin):
    form = StudioForm
    fieldsets = [
        ("Marca", {"fields": ["name", "accent", "logo_file", "remove_logo"]}),
        ("Contacto", {"fields": ["address", "maps_url", "whatsapp", "instagram", "email", "phone"]}),
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        return redirect("admin:classes_studio_change", Studio.current().pk)


@admin.register(Policy)
class PolicyAdmin(admin.ModelAdmin):
    readonly_fields = ("waiver_updated",)
    fieldsets = [
        ("Reservas", {"fields": ["booking_opens_days", "booking_closes_minutes",
                                 "waitlist_size", "slot_minutes"]}),
        ("Cancelaciones", {"fields": ["class_cancel_hours", "appointment_cancel_hours"]}),
        ("Recordatorios", {"fields": ["reminder_hours", "expiry_notice_days"]}),
        ("Membresías", {"fields": ["renewal_notice_days", "pause_max_days"]}),
        ("Clase de prueba", {"fields": ["trial_enabled"]}),
        ("Inasistencias", {"fields": ["no_show_credits", "no_show_limit",
                                      "no_show_window_days", "no_show_block_days"]}),
        ("Consentimiento", {"fields": ["waiver_text", "waiver_updated"]}),
    ]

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
            staffing.close_if_reassigned(obj, request.user)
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


class WalletForm(forms.ModelForm):
    adjustment = forms.IntegerField(
        label="Ajuste de créditos",
        initial=0,
        help_text="Positivo para sumar, negativo para restar.",
    )
    reason = forms.CharField(label="Motivo", max_length=200, required=False)

    class Meta:
        model = Wallet
        fields = ["user"]

    def clean(self):
        data = super().clean()
        adjustment = data.get("adjustment") or 0
        if adjustment and not data.get("reason", "").strip():
            self.add_error("reason", "Indica el motivo del ajuste.")
        current = self.instance.credits if self.instance.pk else 0
        if current + adjustment < 0:
            self.add_error("adjustment", f"El saldo actual es {current}.")
        return data


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    form = WalletForm
    list_display = ("user", "credits", "attended", "no_shows", "blocked")
    search_fields = ("user__username", "user__email", "user__first_name", "user__last_name")

    @admin.display(description="Asistencias")
    def attended(self, obj):
        return (
            Booking.objects.filter(user=obj.user, attended=True).count()
            + Appointment.objects.filter(user=obj.user, attended=True).count()
        )

    @admin.display(description="Inasistencias vigentes")
    def no_shows(self, obj):
        policy = Policy.current()
        return Penalty.objects.filter(
            user=obj.user,
            waived=False,
            created__gte=timezone.now() - timedelta(days=policy.no_show_window_days),
        ).count()

    @admin.display(description="Reservas bloqueadas hasta")
    def blocked(self, obj):
        until = blocked_until(obj.user)
        return when(until) if until else "—"

    def get_readonly_fields(self, request, obj=None):
        return ("user", "credits", "history") if obj else ("credits",)

    def get_fields(self, request, obj=None):
        fields = ["user", "credits", "adjustment", "reason"]
        return fields + ["history"] if obj else fields

    @admin.display(description="Últimos movimientos")
    def history(self, obj):
        rows = CreditMovement.objects.filter(user=obj.user).select_related(
            "actor", "booking__lesson", "appointment__service"
        )[:30]
        if not rows:
            return "Sin movimientos"
        return format_html(
            "<table><tr><th>Fecha</th><th>Tipo</th><th>Créditos</th><th>Saldo</th>"
            "<th>Detalle</th><th>Por</th></tr>{}</table>",
            format_html_join(
                "",
                "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
                (
                    (
                        when(m.created), m.get_kind_display(), f"{m.delta:+d}", m.balance,
                        m.detail, m.actor or "Automático",
                    )
                    for m in rows
                ),
            ),
        )

    def has_delete_permission(self, request, obj=None):
        return False

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if not change:
            obj.credits = 0
            super().save_model(request, obj, form, change)
        adjustment = form.cleaned_data.get("adjustment") or 0
        credits.move(
            obj.user, adjustment, "ajuste", form.cleaned_data.get("reason", ""),
            actor=request.user,
        )
        obj.refresh_from_db()


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("lesson", "user", "active", "attended", "no_show")
    list_filter = ("active", "attended", "no_show", "lesson")
    search_fields = ("user__username",)
    readonly_fields = ("user", "lesson", "active", "attended", "no_show", "reminded_at")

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
    list_display = ("service", "starts", "staff", "user", "active", "attended", "no_show")
    list_filter = ("active", "no_show", "service", "staff")
    date_hierarchy = "starts"
    readonly_fields = ("service", "staff", "user", "starts", "minutes", "credits", "active",
                       "attended", "no_show", "reminded_at")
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
            credits.move(
                appt.user, appt.credits, "devolucion_cita",
                "Cita cancelada por el estudio", actor=request.user, appointment=appt,
            )
            notify(
                appt.user,
                "Cita cancelada",
                f"El estudio canceló {appt.service.name} del {when(appt.starts)}. "
                f"Te devolvimos {appt.credits} crédito(s).",
            )
            count += 1
        self.message_user(request, f"Citas canceladas: {count}.")


@admin.register(Penalty)
class PenaltyAdmin(admin.ModelAdmin):
    list_display = ("user", "session", "credits", "created", "created_by", "waived", "waived_by")
    list_filter = ("waived", "created")
    search_fields = ("user__username",)
    readonly_fields = ("user", "booking", "appointment", "credits", "created",
                       "created_by", "waived", "waived_by")
    actions = ["waive_selected"]

    @admin.display(description="Sesión")
    def session(self, obj):
        return obj.session

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Condonar y devolver los créditos descontados")
    def waive_selected(self, request, queryset):
        count = 0
        for penalty in queryset.filter(waived=False):
            waive(penalty, request.user)
            count += 1
        self.message_user(request, f"Inasistencias condonadas: {count}.")


@admin.register(CreditMovement)
class CreditMovementAdmin(admin.ModelAdmin):
    list_display = ("created", "user", "kind", "delta", "balance", "detail", "actor")
    list_filter = ("kind", "created")
    search_fields = ("user__username", "reason")
    date_hierarchy = "created"

    @admin.display(description="Detalle")
    def detail(self, obj):
        return obj.detail

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    list_display = ("name", "summary", "price_label", "active", "position")
    list_editable = ("active", "position")
    fields = ("name", "description", "unlimited", "credits", "validity_days", "recurring", "price",
              "active", "position")

    @admin.display(description="Incluye")
    def summary(self, obj):
        return obj.summary

    @admin.display(description="Precio")
    def price_label(self, obj):
        return obj.price_label

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    """Las ventas se registran desde la ficha del alumno para que los créditos
    pasen por el registro de movimientos. Aquí se consultan y se anulan."""

    list_display = ("created", "user", "name", "price_label", "method", "reference",
                    "status", "expires", "remaining", "actor")
    list_filter = ("status", "method", "unlimited", "created")
    search_fields = ("user__username", "user__email", "reference", "name", "payment_id")
    date_hierarchy = "created"
    actions = ["void_selected"]
    readonly_fields = ("user", "package", "name", "unlimited", "credits", "price",
                       "currency", "method", "status", "created", "starts", "expires",
                       "remaining", "actor", "payment_id", "notified_at")
    fields = readonly_fields + ("reference",)

    @admin.display(description="Precio")
    def price_label(self, obj):
        return obj.price_label

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Anular las ventas sin usar")
    def void_selected(self, request, queryset):
        done, kept = 0, 0
        for purchase in queryset.exclude(status="anulada"):
            try:
                packages.void(purchase, request.user, "Anulada por recepción")
                done += 1
            except packages.SaleError:
                kept += 1
        self.message_user(request, f"Ventas anuladas: {done}.")
        if kept:
            self.message_user(
                request, f"{kept} venta(s) ya se usaron y no se anularon.", messages.WARNING
            )


@admin.register(CoachProfile)
class CoachProfileAdmin(admin.ModelAdmin):
    list_display = ("__str__", "active", "substitutes", "rate_class", "rate_student",
                    "rate_appointment")
    list_editable = ("active", "substitutes")
    autocomplete_fields = ("user",)
    search_fields = ("user__username", "user__first_name", "user__last_name")


@admin.register(SubRequest)
class SubRequestAdmin(admin.ModelAdmin):
    list_display = ("lesson", "starts", "original_coach", "status", "taken_by", "reason")
    list_filter = ("status",)
    readonly_fields = ("lesson", "requested_by", "original_coach", "reason", "status",
                       "created", "taken_by", "taken_at")
    actions = ["withdraw_selected"]

    @admin.display(description="Fecha", ordering="lesson__starts")
    def starts(self, obj):
        return timezone.localtime(obj.lesson.starts).strftime("%d/%m/%Y %H:%M")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Retirar solicitudes abiertas (la clase sigue con su coach)")
    def withdraw_selected(self, request, queryset):
        count = 0
        for sub in queryset.filter(status="abierta"):
            staffing.withdraw(sub, request.user)
            count += 1
        self.message_user(request, f"Solicitudes retiradas: {count}.")


class LeadNoteInline(admin.TabularInline):
    model = LeadNote
    extra = 0
    readonly_fields = ("created", "author", "text")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone", "source", "status", "next_action",
                    "next_action_on", "created")
    list_filter = ("status", "source", "created")
    search_fields = ("name", "email", "phone")
    readonly_fields = ("user", "trial", "created", "updated")
    inlines = [LeadNoteInline]


@admin.register(CalendarFeed)
class CalendarFeedAdmin(admin.ModelAdmin):
    list_display = ("user", "created", "reset_count")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("user", "created", "reset_count")
    exclude = ("token",)
    actions = ["renew"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Anular y crear un enlace nuevo")
    def renew(self, request, queryset):
        for feed in queryset.select_related("user"):
            ical.reset(feed.user)
        self.message_user(request, f"Renovamos {queryset.count()} enlace(s).")


class MessageRecipientInline(admin.TabularInline):
    model = MessageRecipient
    extra = 0
    can_delete = False
    readonly_fields = ("user", "email", "status", "read_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("subject", "audience_label", "sender", "role", "created")
    list_filter = ("audience", "role")
    search_fields = ("subject", "body")
    readonly_fields = ("audience", "lesson", "tag", "audience_label", "subject", "body",
                       "sender", "role", "created")
    inlines = [MessageRecipientInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Spot)
class SpotAdmin(admin.ModelAdmin):
    list_display = ("label", "room", "kind", "row", "column", "active")
    list_editable = ("row", "column", "active")
    list_filter = ("room", "active")
    search_fields = ("label", "room")
