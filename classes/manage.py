"""Administración del estudio en /equipo/administracion/: clases, series, reglas,
catálogo, coaches y cuentas del equipo, con los mismos permisos por modelo."""

from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import timedelta
from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.formats import date_format
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_POST
from . import packages, staffing
from .admin import LessonForm, SeriesForm
from .booking import BookingError, cancel_appointment, staff_name
from .models import (
    Appointment, Availability, Booking, CoachProfile, CreditMovement, Lesson, Package,
    Penalty, Policy, Purchase, Series, Service, Spot, Studio, SubRequest, Tag,
)
from .features import staff_full, usage
from .scheduling import cancel_lesson, notify_change, promote_waitlist, sync_series, waive, when

DATETIME = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


def cell(text, small="", pill=None):
    return {"text": text, "small": small, "pill": pill}


def yes_no(value, yes="Sí", no="No"):
    return cell(yes if value else no, pill="ok" if value else "")


def local(moment, fmt="d/m/Y H:i"):
    return date_format(timezone.localtime(moment), fmt) if moment else "—"


def people():
    return get_user_model().objects.filter(is_active=True).order_by("first_name", "username")


class PersonChoice(forms.ModelChoiceField):
    def label_from_instance(self, user):
        return f"{staff_name(user)} ({user.username})" if user.get_full_name() else user.username


class PeopleChoice(forms.ModelMultipleChoiceField):
    label_from_instance = PersonChoice.label_from_instance


class ManagedLessonForm(LessonForm):
    coach_account = PersonChoice(label="Cuenta del coach", queryset=people(), required=False,
                                 help_text="Quien ve la lista y pasa asistencia.")

    class Meta(LessonForm.Meta):
        widgets = {"starts": DATETIME}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["coach_account"].queryset = people()
        self.fields["starts"].input_formats = ["%Y-%m-%dT%H:%M"]
        if not (self.instance.pk and self.instance.series_id):
            del self.fields["custom"]


class ManagedSeriesForm(SeriesForm):
    coach_account = PersonChoice(label="Cuenta del coach", queryset=people(), required=False)

    class Meta(SeriesForm.Meta):
        widgets = {
            "time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "first_day": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "last_day": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["coach_account"].queryset = people()


class PackageForm(forms.ModelForm):
    class Meta:
        model = Package
        fields = ["name", "description", "unlimited", "credits", "validity_days", "recurring", "price",
                  "active", "position"]


class ServiceForm(forms.ModelForm):
    staff = PeopleChoice(label="Coaches", queryset=people(), widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Service
        fields = ["name", "description", "minutes", "credits", "room", "staff", "active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["staff"].queryset = people()


class AvailabilityForm(forms.ModelForm):
    staff = PersonChoice(label="Coach", queryset=people())

    class Meta:
        model = Availability
        fields = ["staff", "weekday", "start", "end"]
        widgets = {"start": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "end": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["staff"].queryset = people()


class CoachForm(forms.ModelForm):
    user = PersonChoice(label="Cuenta", queryset=people())

    class Meta:
        model = CoachProfile
        fields = ["user", "active", "substitutes", "rate_class", "rate_student",
                  "rate_appointment"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = people()
        if self.instance.pk:
            self.fields["user"].disabled = True


class TagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ["name"]


class SpotForm(forms.ModelForm):
    class Meta:
        model = Spot
        fields = ["room", "label", "kind", "row", "column", "active"]


class PolicyForm(forms.ModelForm):
    GROUPS = [
        ("Reservas", ["booking_opens_days", "booking_closes_minutes", "waitlist_size",
                      "slot_minutes"]),
        ("Cancelaciones", ["class_cancel_hours", "appointment_cancel_hours"]),
        ("Recordatorios", ["reminder_hours", "expiry_notice_days"]),
        ("Membresías", ["renewal_notice_days", "pause_max_days"]),
        ("Clase de prueba", ["trial_enabled"]),
        ("Inasistencias", ["no_show_credits", "no_show_limit", "no_show_window_days",
                           "no_show_block_days"]),
        ("Consentimiento", ["waiver_text"]),
    ]

    class Meta:
        model = Policy
        exclude = ["waiver_updated"]
        widgets = {"waiver_text": forms.Textarea(attrs={"rows": 8})}

    def groups(self):
        return [(title, [self[name] for name in names]) for title, names in self.GROUPS]


@dataclass
class Action:
    label: str
    perm: str
    run: callable
    when: callable = lambda obj: True
    confirm: str = ""


@dataclass
class Section:
    key: str
    title: str
    singular: str
    group: str
    intro: str
    model: type
    columns: list
    view: str
    add: str = ""
    change: str = ""
    delete: str = ""
    form: type = None
    queryset: callable = None
    scopes: list = field(default_factory=list)
    search: tuple = ()
    actions: dict = field(default_factory=dict)
    save: callable = None
    extra: callable = None
    link: callable = None

    def allows(self, user, what):
        codename = getattr(self, what)
        return bool(codename) and user.has_perm(f"classes.{codename}")

    def rows(self):
        return self.queryset() if self.queryset else self.model.objects.all()


def save_lesson(request, form, creating):
    with transaction.atomic():
        before = None if creating else Lesson.objects.get(pk=form.instance.pk)
        lesson = form.save(commit=False)
        if before and lesson.series_id and set(form.changed_data) - {"custom"}:
            lesson.custom = True
        lesson.save()
        if before:
            notify_change(lesson, before)
            staffing.close_if_reassigned(lesson, request.user)
            if promote_waitlist(lesson):
                messages.info(request, "Se inscribió a alumnos en espera.")
    return lesson


def report_series(request, result):
    messages.success(
        request, f"Clases creadas: {result['created']}, actualizadas: {result['updated']}, "
        f"retiradas: {result['removed']}."
    )
    for lesson in result["kept"]:
        messages.warning(
            request, f"{lesson} del {when(lesson.starts)} tiene reservas y sigue en la agenda. "
            "Cancélala desde Clases si corresponde."
        )
    for skipped in result["skipped"]:
        messages.warning(request, f"No se programó {skipped}")


def save_series(request, form, creating):
    series = form.save()
    report_series(request, sync_series(series))
    return series


def do_cancel_lesson(request, lesson):
    refunded = cancel_lesson(lesson)
    return f"Clase cancelada. Créditos devueltos: {refunded}. Avisamos a los inscritos."


def do_cancel_appointment(request, appointment):
    cancel_appointment(appointment, request.user, refund=True,
                       reason="Cita cancelada por el estudio")
    return "Cita cancelada. Devolvimos los créditos y avisamos al alumno y al coach."


def do_void(request, purchase):
    try:
        packages.void(purchase, request.user, "Anulada por recepción")
    except packages.SaleError as error:
        raise BookingError(str(error))
    return "Venta anulada."


def do_waive(request, penalty):
    waive(penalty, request.user)
    return "Inasistencia condonada. Devolvimos lo descontado."


def do_withdraw(request, sub):
    staffing.withdraw(sub, request.user)
    return "Solicitud retirada. La clase sigue con su coach."


def do_resync(request, series):
    report_series(request, sync_series(series))


def lesson_state(lesson):
    if lesson.cancelled:
        return cell("Cancelada", pill="bad")
    if lesson.series_id:
        return cell("Serie · modificada" if lesson.custom else "Serie", pill="")
    return cell("Suelta", pill="")


def lesson_extra(lesson):
    return {
        "waitlist": lesson.waitlist.select_related("user"),
        "booked": lesson.bookings.filter(active=True).count(),
        "day": timezone.localtime(lesson.starts).date(),
        "open_request": lesson.sub_requests.filter(status="abierta").first(),
    }


def future(name="starts"):
    return lambda qs: qs.filter(**{f"{name}__gte": timezone.now()})


def past(name="starts"):
    return lambda qs: qs.filter(**{f"{name}__lt": timezone.now()}).order_by(f"-{name}")


SECTIONS = [
    Section(
        "clases", "Clases", "clase", "Agenda",
        "Clases sueltas y fechas de cada serie. Al cambiar horario, coach, sala o duración se "
        "avisa a los inscritos.",
        Lesson,
        [("Clase", lambda o: cell(o.title, f"{o.room} · {o.minutes} min")),
         ("Inicio", lambda o: cell(local(o.starts, "D d/m/Y H:i"))),
         ("Coach", lambda o: cell(o.coach, "" if o.coach_account_id else "Sin cuenta asignada")),
         ("Reservas", lambda o: cell(f"{o.booked} de {o.capacity}")), ("Estado", lesson_state)],
        "view_lesson", "add_lesson", "change_lesson", form=ManagedLessonForm,
        queryset=lambda: Lesson.objects.annotate(
            booked=Count("bookings", filter=Q(bookings__active=True))),
        scopes=[("proximas", "Próximas", lambda qs: future()(qs).filter(cancelled=False)),
                ("pasadas", "Pasadas", past()),
                ("canceladas", "Canceladas", lambda qs: qs.filter(cancelled=True).order_by("-starts"))],
        search=("title", "coach", "room"), save=save_lesson, extra=lesson_extra,
        actions={"cancelar": Action(
            "Cancelar", "change_lesson", do_cancel_lesson,
            lambda o: not o.cancelled and o.starts > timezone.now(),
            "Se devuelven los créditos y se avisa a los inscritos.")},
    ),
    Section(
        "series", "Clases recurrentes", "clase recurrente", "Agenda",
        "Una serie crea una clase por cada fecha. Los cambios se aplican a las fechas que no se "
        "modificaron una a una.",
        Series,
        [("Clase", lambda o: cell(o.title, f"{o.room} · {o.minutes} min")),
         ("Horario", lambda o: cell(f"{o.days_label()} · {o.time:%H:%M}")),
         ("Coach", lambda o: cell(o.coach)),
         ("Vigencia", lambda o: cell(f"{o.first_day:%d/%m/%Y} – {o.last_day:%d/%m/%Y}")),
         ("Próximas", lambda o: cell(
             o.lessons.filter(starts__gt=timezone.now(), cancelled=False).count()))],
        "view_series", "add_series", "change_series", form=ManagedSeriesForm,
        search=("title", "coach"), save=save_series,
        actions={"regenerar": Action("Volver a generar", "change_series", do_resync)},
    ),
    Section(
        "citas", "Citas", "cita", "Agenda",
        "Citas individuales agendadas. Se agendan desde la ficha del alumno o desde el portal.",
        Appointment,
        [("Servicio", lambda o: cell(o.service.name, f"{o.minutes} min · {o.credits} crédito(s)")),
         ("Inicio", lambda o: cell(local(o.starts, "D d/m/Y H:i"))),
         ("Coach", lambda o: cell(staff_name(o.staff))),
         ("Alumno", lambda o: cell(staff_name(o.user))),
         ("Estado", lambda o: cell("Cancelada", pill="bad") if not o.active else cell(
             "No se presentó", pill="wait") if o.no_show else cell(
             "Asistió", pill="ok") if o.attended else cell("Agendada", pill=""))],
        "view_appointment", change="change_appointment",
        queryset=lambda: Appointment.objects.select_related("service", "staff", "user"),
        scopes=[("proximas", "Próximas", lambda qs: future()(qs).filter(active=True)),
                ("pasadas", "Pasadas", past()),
                ("canceladas", "Canceladas", lambda qs: qs.filter(active=False).order_by("-starts"))],
        search=("user__username", "user__first_name", "service__name"),
        link=lambda o: reverse("student", args=[o.user_id]),
        actions={"cancelar": Action(
            "Cancelar", "change_appointment", do_cancel_appointment,
            lambda o: o.active and o.starts > timezone.now(),
            "Se devuelven los créditos y se avisa al alumno y al coach.")},
    ),
    Section(
        "suplencias", "Suplencias", "suplencia", "Agenda",
        "Solicitudes de suplente de los coaches. Para asignar a alguien, cambia el coach de la clase.",
        SubRequest,
        [("Clase", lambda o: cell(o.lesson.title, local(o.lesson.starts, "D d/m/Y H:i"))),
         ("Coach original", lambda o: cell(o.original_coach, o.reason)),
         ("Estado", lambda o: cell(o.get_status_display(), pill={
             "abierta": "wait", "cubierta": "ok"}.get(o.status, ""))),
         ("Suplente", lambda o: cell(staff_name(o.taken_by) if o.taken_by else "—"))],
        "view_subrequest", change="change_subrequest",
        queryset=lambda: SubRequest.objects.select_related("lesson", "taken_by").order_by(
            "-lesson__starts"),
        scopes=[("abiertas", "Sin cubrir", lambda qs: qs.filter(status="abierta")),
                ("todas", "Todas", lambda qs: qs)],
        link=lambda o: reverse("manage_edit", args=["clases", o.lesson_id]),
        actions={"retirar": Action("Retirar", "change_subrequest", do_withdraw,
                                   lambda o: o.status == "abierta")},
    ),
    Section(
        "paquetes", "Paquetes", "paquete", "Catálogo y ventas",
        "Lo que el alumno ve en Paquetes. Un paquete que ya no se vende se desactiva; las ventas "
        "hechas conservan sus condiciones.",
        Package,
        [("Paquete", lambda o: cell(o.name, o.description)), ("Incluye", lambda o: cell(o.summary)),
         ("Precio", lambda o: cell(o.price_label)),
         ("A la venta", lambda o: yes_no(o.active)), ("Orden", lambda o: cell(o.position))],
        "view_package", "add_package", "change_package", form=PackageForm,
    ),
    Section(
        "ventas", "Ventas", "venta", "Catálogo y ventas",
        "Todas las ventas. Se registran desde la ficha del alumno o en línea; aquí se consultan "
        "y se anulan las que no se han usado.",
        Purchase,
        [("Fecha", lambda o: cell(local(o.created, "d/m/Y"))),
         ("Alumno", lambda o: cell(staff_name(o.user))),
         ("Paquete", lambda o: cell(o.name, o.price_label)),
         ("Pago", lambda o: cell(o.get_method_display(), o.reference)),
         ("Estado", lambda o: cell(o.get_status_display(), pill={
             "pagada": "ok", "pendiente": "wait", "anulada": "bad"}[o.status])),
         ("Vence", lambda o: cell(local(o.expires, "d/m/Y"),
                                  "" if o.unlimited else f"{o.remaining} por usar"))],
        "view_purchase", change="change_purchase",
        queryset=lambda: Purchase.objects.select_related("user"),
        scopes=[("todas", "Todas", lambda qs: qs),
                ("pendientes", "Pendientes de pago", lambda qs: qs.filter(status="pendiente")),
                ("anuladas", "Anuladas", lambda qs: qs.filter(status="anulada"))],
        search=("user__username", "user__first_name", "user__email", "reference", "name"),
        link=lambda o: reverse("student", args=[o.user_id]),
        actions={"anular": Action("Anular", "change_purchase", do_void,
                                  lambda o: o.status != "anulada",
                                  "Solo se anula una venta sin usar.")},
    ),
    Section(
        "servicios", "Servicios de citas", "servicio", "Catálogo y ventas",
        "Sesiones individuales que el alumno agenda en Citas, con su duración, créditos y coaches.",
        Service,
        [("Servicio", lambda o: cell(o.name, o.room)),
         ("Duración", lambda o: cell(f"{o.minutes} min")),
         ("Créditos", lambda o: cell(o.credits)),
         ("Coaches", lambda o: cell(", ".join(staff_name(u) for u in o.staff.all()) or "Sin coaches")),
         ("Publicado", lambda o: yes_no(o.active))],
        "view_service", "add_service", "change_service", form=ServiceForm,
    ),
    Section(
        "disponibilidad", "Disponibilidad de coaches", "horario", "Catálogo y ventas",
        "Franjas semanales en las que cada coach da citas. Las clases y otras citas se descuentan solas.",
        Availability,
        [("Coach", lambda o: cell(staff_name(o.staff))),
         ("Día", lambda o: cell(o.get_weekday_display())),
         ("Horario", lambda o: cell(f"{o.start:%H:%M} – {o.end:%H:%M}"))],
        "view_availability", "add_availability", "change_availability", "delete_availability",
        form=AvailabilityForm, queryset=lambda: Availability.objects.select_related("staff"),
    ),
    Section(
        "coaches", "Coaches", "coach", "Personas",
        "Tarifas para la nómina y quién puede cubrir suplencias.",
        CoachProfile,
        [("Coach", lambda o: cell(str(o), o.user.username)),
         ("Activo", lambda o: yes_no(o.active)),
         ("Suplencias", lambda o: yes_no(o.substitutes, "Cubre", "No cubre")),
         ("Por clase", lambda o: cell(o.rate_class)), ("Por alumno", lambda o: cell(o.rate_student)),
         ("Por cita", lambda o: cell(o.rate_appointment))],
        "view_coachprofile", "add_coachprofile", "change_coachprofile", form=CoachForm,
        queryset=lambda: CoachProfile.objects.select_related("user").order_by("user__first_name"),
    ),
    Section(
        "inasistencias", "Inasistencias", "inasistencia", "Personas",
        "Faltas registradas por coaches y recepción. Condonar devuelve lo descontado y deja de "
        "contar para el bloqueo.",
        Penalty,
        [("Alumno", lambda o: cell(staff_name(o.user))), ("Sesión", lambda o: cell(o.session)),
         ("Fecha", lambda o: cell(local(o.created, "d/m/Y"),
                                  f"Por {staff_name(o.created_by)}" if o.created_by else "")),
         ("Créditos", lambda o: cell(f"−{o.credits}" if o.credits else "0")),
         ("Estado", lambda o: cell(
             "Condonada", f"Por {staff_name(o.waived_by)}" if o.waived_by else "", "ok")
             if o.waived else cell("Vigente", pill="wait"))],
        "view_penalty", change="change_penalty",
        queryset=lambda: Penalty.objects.select_related(
            "user", "booking__lesson", "appointment__service", "created_by", "waived_by"),
        scopes=[("vigentes", "Sin condonar", lambda qs: qs.filter(waived=False)),
                ("todas", "Todas", lambda qs: qs)],
        search=("user__username", "user__first_name"),
        link=lambda o: reverse("student", args=[o.user_id]),
        actions={"condonar": Action("Condonar", "change_penalty", do_waive,
                                    lambda o: not o.waived)},
    ),
    Section(
        "etiquetas", "Etiquetas", "etiqueta", "Personas",
        "Etiquetas para agrupar alumnos, filtrarlos y escribirles.",
        Tag,
        [("Etiqueta", lambda o: cell(o.name)), ("Alumnos", lambda o: cell(o.students))],
        "view_tag", "add_tag", "change_tag", "delete_tag", form=TagForm,
        queryset=lambda: Tag.objects.annotate(students=Count("studentprofile")),
    ),
    Section(
        "lugares", "Equipos de sala", "equipo", "Estudio",
        "Cada reformer o lugar del mapa. Desmarca «Disponible» si está en reparación.",
        Spot,
        [("Equipo", lambda o: cell(o.label, o.kind)), ("Sala", lambda o: cell(o.room)),
         ("Posición", lambda o: cell(f"Fila {o.row}, columna {o.column}")),
         ("Disponible", lambda o: yes_no(o.active, "Sí", "En reparación"))],
        "view_spot", "add_spot", "change_spot", form=SpotForm, search=("label", "room"),
    ),
    Section(
        "reservas", "Reservas", "reserva", "Registro",
        "Todas las reservas de clases. Para inscribir, cambiar o cancelar, abre la ficha del alumno.",
        Booking,
        [("Alumno", lambda o: cell(staff_name(o.user))),
         ("Clase", lambda o: cell(o.lesson.title, local(o.lesson.starts, "D d/m/Y H:i"))),
         ("Estado", lambda o: cell("Cancelada", pill="bad") if not o.active else cell(
             "No se presentó", pill="wait") if o.no_show else cell(
             "Asistió", pill="ok") if o.attended else cell("Activa", pill="")),
         ("Equipo", lambda o: cell(o.spot.label if o.spot else "—"))],
        "view_booking",
        queryset=lambda: Booking.objects.select_related("user", "lesson", "spot").order_by(
            "-lesson__starts", "pk"),
        search=("user__username", "user__first_name", "lesson__title"),
        link=lambda o: reverse("student", args=[o.user_id]),
    ),
    Section(
        "movimientos", "Movimientos de créditos", "movimiento", "Registro",
        "Cada cargo, devolución, penalización y ajuste, con autor, motivo y saldo resultante.",
        CreditMovement,
        [("Fecha", lambda o: cell(local(o.created))), ("Alumno", lambda o: cell(staff_name(o.user))),
         ("Tipo", lambda o: cell(o.get_kind_display(), o.detail)),
         ("Créditos", lambda o: cell(f"{o.delta:+d}")), ("Saldo", lambda o: cell(o.balance)),
         ("Por", lambda o: cell(staff_name(o.actor) if o.actor else "Automático"))],
        "view_wallet",
        queryset=lambda: CreditMovement.objects.select_related(
            "user", "actor", "booking__lesson", "appointment__service"),
        search=("user__username", "user__first_name", "reason"),
        link=lambda o: reverse("student", args=[o.user_id]),
    ),
]
BY_KEY = {section.key: section for section in SECTIONS}
# Secciones que solo existen con un módulo contratado.
SECTION_MODULES = {
    "citas": "citas", "servicios": "citas", "disponibilidad": "citas",
    "paquetes": "paquetes", "ventas": "paquetes", "lugares": "mapa_equipos",
}


def offered(key, studio=None):
    module = SECTION_MODULES.get(key)
    return module is None or (studio or Studio.current()).has(module)


def section_or_404(request, key, what="view"):
    section = BY_KEY.get(key)
    if section is None or not offered(key):
        raise Http404
    if not section.allows(request.user, what):
        raise PermissionDenied
    return section


def staff(view):
    return staff_member_required(login_url="/entrar/")(view)


def setup_steps(studio):
    from .setup import steps

    items = steps(studio)
    return None if all(item["done"] for item in items) else {
        "items": items, "done": sum(item["done"] for item in items), "total": len(items)}


@staff
def hub(request):
    user = request.user
    studio = Studio.current()
    groups = {}
    for section in SECTIONS:
        if section.allows(user, "view") and offered(section.key, studio):
            groups.setdefault(section.group, []).append(
                (section.title, section.intro, reverse("manage_list", args=[section.key])))
    extra = [
        ("Agenda", "view_policy", "Reglas de reserva",
         "Ventana de reserva, cancelaciones, recordatorios, inasistencias y consentimiento.",
         "", "manage_policy"),
        ("Personas", "view_studentprofile", "Alumnos",
         "Fichas, saldos, reservas, notas y ventas de cada alumno.", "", "students"),
        ("Personas", "view_lead", "Interesados",
         "Embudo de clase de prueba y seguimiento.", "interesados", "leads"),
        ("Estudio", "view_studio", "Marca y contacto",
         "Nombre, color, logotipo y datos de contacto del portal.", "", "studio_brand"),
        ("Estudio", "view_spot", "Mapa de equipos",
         "Crear la cuadrícula de una sala y ver su mapa.", "mapa_equipos", "equipment"),
    ]
    for group, perm, title, intro, module, route in extra:
        if (not module or studio.has(module)) and user.has_perm(f"classes.{perm}"):
            groups.setdefault(group, []).append((title, intro, reverse(route)))
    if user.is_superuser:
        groups.setdefault("Estudio", []).append(
            ("Cuentas del equipo", "Quién entra a recepción y qué puede ver o cambiar.",
             reverse("manage_accounts")))
    order = ["Agenda", "Catálogo y ventas", "Personas", "Estudio", "Registro"]
    return render(request, "manage.html", {
        "groups": [(name, groups[name]) for name in order if name in groups],
        "plan": usage(studio) if user.is_superuser else None,
        "setup": setup_steps(studio) if user.is_superuser else None,
    })


@staff
def listing(request, key):
    section = section_or_404(request, key)
    rows = section.rows()
    scope = request.GET.get("ver", "")
    if section.scopes:
        chosen = next((item for item in section.scopes if item[0] == scope), section.scopes[0])
        scope, rows = chosen[0], chosen[2](rows)
    query = request.GET.get("q", "").strip()
    if query and section.search:
        match = Q()
        for name in section.search:
            match |= Q(**{f"{name}__icontains": query})
        rows = rows.filter(match)
    if not rows.ordered:
        rows = rows.order_by(*(section.model._meta.ordering or ["pk"]))
    page = Paginator(rows, 40).get_page(request.GET.get("pagina"))
    user = request.user
    table = []
    for obj in page:
        acts = [(name, action) for name, action in section.actions.items()
                if user.has_perm(f"classes.{action.perm}") and action.when(obj)]
        link = (reverse("manage_edit", args=[key, obj.pk]) if section.form
                and (section.allows(user, "change") or section.allows(user, "view"))
                else section.link(obj) if section.link else "")
        table.append((obj, [fn(obj) for _, fn in section.columns], link, acts))
    params = request.GET.copy()
    params.pop("pagina", None)
    return render(request, "manage_list.html", {
        "section": section, "table": table, "page": page, "scope": scope, "query": query,
        "headers": [label for label, _ in section.columns],
        "can_add": bool(section.form) and section.allows(user, "add"),
        "has_actions": bool(section.actions), "params": params.urlencode(),
    })


@staff
def edit(request, key, pk=None):
    section = section_or_404(request, key)
    if section.form is None:
        raise Http404
    obj = get_object_or_404(section.model, pk=pk) if pk else None
    can_save = section.allows(request.user, "change" if obj else "add")
    if obj is None and not can_save:
        raise PermissionDenied
    form = section.form(request.POST or None, instance=obj)
    if request.method == "POST":
        if not can_save:
            raise PermissionDenied
        # No admitir reservas entre la validación del nuevo cupo y su escritura.
        with transaction.atomic() if section.model is Lesson else nullcontext():
            if form.is_valid():
                saved = section.save(request, form, obj is None) if section.save else form.save()
                messages.success(request, f"Guardamos {section.singular}: {saved}.")
                return redirect("manage_list", key)
    elif not can_save:
        for item in form.fields.values():
            item.disabled = True
    return render(request, "manage_form.html", {
        "section": section, "form": form, "obj": obj, "can_save": can_save,
        "can_delete": bool(obj) and section.allows(request.user, "delete"),
        "extra": section.extra(obj) if obj and section.extra else None,
        "actions": [(name, action) for name, action in section.actions.items()
                    if obj and request.user.has_perm(f"classes.{action.perm}") and action.when(obj)],
    })


@staff
@require_POST
def act(request, key, pk, name):
    section = section_or_404(request, key)
    obj = get_object_or_404(section.model, pk=pk)
    if name == "eliminar":
        if not section.allows(request.user, "delete"):
            raise PermissionDenied
        label = str(obj)
        try:
            obj.delete()
            messages.success(request, f"Eliminamos {section.singular}: {label}.")
        except ProtectedError:
            messages.error(request, "No se puede eliminar porque tiene registros asociados.")
        return redirect("manage_list", key)
    action = section.actions.get(name)
    if action is None:
        raise Http404
    if not request.user.has_perm(f"classes.{action.perm}"):
        raise PermissionDenied
    if not action.when(obj):
        messages.error(request, "Esa acción ya no aplica a este registro.")
    else:
        try:
            done = action.run(request, obj)
            if done:
                messages.success(request, done)
        except BookingError as error:
            messages.error(request, str(error))
    back = request.POST.get("volver", "")
    return redirect(back if back.startswith("/equipo/") else reverse("manage_list", args=[key]))


@staff
def policy(request):
    if not request.user.has_perm("classes.view_policy"):
        raise PermissionDenied
    can_save = request.user.has_perm("classes.change_policy")
    current = Policy.current()
    form = PolicyForm(request.POST or None, instance=current)
    if request.method == "POST":
        if not can_save:
            raise PermissionDenied
        if form.is_valid():
            form.save()
            messages.success(request, "Guardamos las reglas de reserva.")
            return redirect("manage_policy")
    elif not can_save:
        for item in form.fields.values():
            item.disabled = True
    return render(request, "manage_policy.html", {
        "form": form, "can_save": can_save, "policy": current,
    })


# Cuentas del equipo: niveles de acceso por área en lugar de permisos sueltos.
AREAS = [
    ("agenda", "Agenda, clases y citas",
     ["view_lesson", "view_series", "view_appointment", "view_service", "view_availability",
      "view_subrequest", "view_policy"],
     ["add_lesson", "change_lesson", "add_series", "change_series", "change_appointment",
      "add_service", "change_service", "add_availability", "change_availability",
      "delete_availability", "change_subrequest", "change_policy"]),
    ("alumnos", "Alumnos, reservas y saldos",
     ["view_studentprofile", "view_booking", "view_wallet", "view_tag", "view_penalty"],
     ["change_studentprofile", "add_staffnote", "change_booking", "change_wallet", "add_tag",
      "change_tag", "delete_tag", "change_penalty"]),
    ("ventas", "Paquetes y ventas", ["view_package", "view_purchase"],
     ["add_package", "change_package", "add_purchase", "change_purchase"]),
    ("coaches", "Coaches y nómina", ["view_coachprofile"],
     ["add_coachprofile", "change_coachprofile"]),
    ("interesados", "Interesados", ["view_lead"], ["add_lead", "change_lead"]),
    ("mensajes", "Mensajes", ["view_message"], ["add_message"]),
    ("estudio", "Marca y mapa de equipos", ["view_studio", "view_spot"],
     ["change_studio", "add_spot", "change_spot"]),
]
LEVELS = [("nada", "Sin acceso"), ("consulta", "Consulta"), ("gestion", "Gestión")]
FULL = ("El plan del estudio ya tiene todas sus cuentas del equipo en uso. Desactiva una "
        "o pide al equipo de Dossi ampliar el plan.")


def area_level(codenames, view, manage):
    held_view = sum(1 for name in view if name in codenames)
    held_manage = sum(1 for name in manage if name in codenames)
    if held_view == len(view) and held_manage == len(manage):
        return "gestion"
    if held_view == len(view) and held_manage == 0:
        return "consulta"
    return "nada" if held_view + held_manage == 0 else "mixto"


def own_codenames(user):
    return set(user.user_permissions.filter(content_type__app_label="classes")
               .values_list("codename", flat=True))


class AccountForm(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ["username", "first_name", "last_name", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True


def owner(view):
    def wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return staff(wrapped)


@owner
def accounts(request):
    users = get_user_model().objects
    form = AccountForm(request.POST or None)
    if request.method == "POST":
        existing = users.filter(username=request.POST.get("existente", "").strip()).first()
        if request.POST.get("accion") == "existente":
            if existing is None:
                messages.error(request, "No hay ninguna cuenta con ese usuario.")
            elif not existing.is_staff and staff_full():
                messages.error(request, FULL)
            else:
                existing.is_staff = True
                existing.save(update_fields=["is_staff"])
                return redirect("manage_account", existing.pk)
        elif staff_full():
            messages.error(request, FULL)
        elif form.is_valid():
            member = form.save(commit=False)
            member.is_staff = True
            member.set_unusable_password()
            member.save()
            messages.success(request, "Creamos la cuenta. Elige su acceso y envíale su enlace.")
            return redirect("manage_account", member.pk)
    team = []
    for member in users.filter(Q(is_staff=True) | Q(is_superuser=True)).order_by("username"):
        held = own_codenames(member)
        team.append((member, "Todo" if member.is_superuser else ", ".join(
            title for _, title, view, manage in AREAS
            if area_level(held, view, manage) != "nada") or "Sin áreas"))
    return render(request, "manage_accounts.html", {"team": team, "form": form,
                                                    "plan": usage(), "full": staff_full()})


@owner
def account(request, pk):
    member = get_object_or_404(get_user_model(), pk=pk)
    locked = member.is_superuser or member == request.user
    link = None
    if request.method == "POST":
        action = request.POST.get("accion", "guardar")
        if action == "enlace":
            link = request.build_absolute_uri(reverse("password_reset_confirm", args=[
                urlsafe_base64_encode(force_bytes(member.pk)),
                default_token_generator.make_token(member),
            ]))
        elif locked:
            raise PermissionDenied
        else:
            wants_staff = request.POST.get("staff") == "on"
            wants_active = request.POST.get("activa") == "on"
            counted = member.is_staff and member.is_active
            if wants_staff and wants_active and not counted and staff_full():
                messages.error(request, FULL)
                return redirect("manage_account", member.pk)
            member.is_staff = wants_staff
            member.is_active = wants_active
            member.save(update_fields=["is_staff", "is_active"])
            for key, _, view, manage in AREAS:
                level = request.POST.get(f"area_{key}", "mixto")
                if level not in dict(LEVELS):
                    continue
                wanted = {"nada": [], "consulta": view, "gestion": view + manage}[level]
                found = Permission.objects.filter(content_type__app_label="classes")
                member.user_permissions.remove(*found.filter(codename__in=view + manage))
                member.user_permissions.add(*found.filter(codename__in=wanted))
            messages.success(request, f"Guardamos el acceso de {staff_name(member)}.")
            return redirect("manage_accounts")
    held = own_codenames(member)
    return render(request, "manage_account.html", {
        "member": member, "locked": locked, "link": link, "levels": LEVELS,
        "areas": [(key, title, area_level(held, view, manage)) for key, title, view, manage in AREAS],
    })
