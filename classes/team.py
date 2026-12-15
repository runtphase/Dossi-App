from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from datetime import date, timedelta
from django.urls import reverse
import csv
from django.contrib import messages
from django.http import HttpResponse
from .models import Appointment, Booking, Lead, Lesson, Spot, Studio, SubRequest, amount_label
from .crm import attach_coach_info
from .scheduling import set_attendance
from . import messaging, reports, spots, staffing
from .leads import trial_bookings
from .brand import StudioForm
from .booking import BookingError, choose_spot

RECEPTION_DAYS = 14


def attendance_param(request):
    """Acepta el estado nuevo o el formulario anterior de asistió sí/no."""
    state = request.POST.get("estado")
    if state:
        return state
    return "asistio" if request.POST.get("present") == "yes" else "pendiente"


@login_required
def coach_dashboard(request):
    if not staffing.is_coach(request.user):
        raise PermissionDenied
    assigned = request.user.teaching_lessons.filter(cancelled=False)
    given = request.user.appointments_given.filter(active=True)
    lessons = assigned.filter(starts__date__gte=timezone.localdate())
    appointments = given.filter(
        starts__date__gte=timezone.localdate()
    ).select_related("service", "user")
    class_id = request.GET.get("clase")
    if class_id is not None and not class_id.isdecimal():
        raise Http404
    selected = get_object_or_404(lessons, pk=class_id) if class_id else lessons.first()
    attendees = attach_coach_info(
        selected.bookings.filter(active=True).select_related("user", "spot") if selected else []
    )
    appointments = attach_coach_info(appointments)
    open_requests = SubRequest.objects.filter(
        status="abierta", lesson__starts__gt=timezone.now(), lesson__cancelled=False
    ).select_related("lesson", "requested_by")
    can_cover = request.user.coach_profile.substitutes if hasattr(
        request.user, "coach_profile"
    ) else False
    mine = {r.lesson_id: r for r in open_requests if r.requested_by_id == request.user.pk}
    for lesson in lessons:
        lesson.open_request = mine.get(lesson.pk)
    return render(
        request,
        "coach.html",
        {
            "lessons": lessons,
            "selected": selected,
            "selected_request": mine.get(selected.pk) if selected else None,
            "can_request": bool(selected and selected.starts > timezone.now()),
            "can_message": bool(
                selected and attendees and messaging.coach_can_write(request.user, selected)
            ),
            "class_messages": selected.messages.select_related("sender") if selected else [],
            "attendees": attendees,
            "seat_map": spots.seat_map(selected, bookings=attendees, names=True) if selected else None,
            "appointments": appointments,
            "availability": request.user.availability.all(),
            "to_cover": [
                r for r in open_requests
                if can_cover
                and r.requested_by_id != request.user.pk
                and staffing.free_for(r.lesson, request.user)
            ],
            "can_cover": can_cover,
        },
    )


@login_required
@require_POST
def coach_request_sub(request, pk):
    lesson = get_object_or_404(Lesson, pk=pk, coach_account=request.user)
    try:
        staffing.request_sub(lesson, request.user, request.POST.get("motivo", "").strip())
        messages.success(request, "Avisamos a los coaches disponibles. Te escribimos cuando alguien la tome.")
    except staffing.StaffingError as error:
        messages.error(request, str(error))
    return redirect(f"/coach/?clase={pk}")


@login_required
@require_POST
def coach_message(request, pk):
    lesson = get_object_or_404(Lesson, pk=pk, coach_account=request.user)
    if not messaging.coach_can_write(request.user, lesson):
        raise PermissionDenied
    form = messaging.MessageForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Escribe un asunto y un mensaje de hasta 2000 caracteres.")
        return redirect(f"/coach/?clase={pk}")
    try:
        sent = messaging.send(
            request.user, form.cleaned_data["subject"], form.cleaned_data["body"],
            lesson=lesson, role="coach",
        )
        messages.success(request, f"Enviamos tu mensaje a {sent.recipients.count()} alumno(s). Recepción lo ve en su historial.")
    except messaging.MessageError as error:
        messages.error(request, str(error))
    return redirect(f"/coach/?clase={pk}")


@login_required
@require_POST
def coach_withdraw_sub(request, pk):
    sub = get_object_or_404(SubRequest, pk=pk, requested_by=request.user)
    try:
        staffing.withdraw(sub, request.user)
        messages.success(request, "Retiraste la solicitud: la clase sigue a tu cargo.")
    except staffing.StaffingError as error:
        messages.error(request, str(error))
    return redirect(f"/coach/?clase={sub.lesson_id}")


@login_required
@require_POST
def coach_take_sub(request, pk):
    sub = get_object_or_404(SubRequest, pk=pk)
    try:
        lesson = staffing.take(sub, request.user)
        messages.success(request, f"La clase es tuya: {lesson.title}. Avisamos a los alumnos.")
        return redirect(f"/coach/?clase={lesson.pk}")
    except staffing.StaffingError as error:
        messages.error(request, str(error))
    return redirect("coach")


@login_required
def coach_pay(request):
    if not staffing.is_coach(request.user):
        raise PermissionDenied
    first, last = staffing.period(request.GET)
    sheets = staffing.payroll(first, last, coach=request.user)
    return render(
        request,
        "coach_pay.html",
        {"first": first, "last": last, "sheet": sheets[0] if sheets else None,
         **month_links(first)},
    )


def month_links(first):
    previous = (first.replace(day=1) - timedelta(days=1)).replace(day=1)
    following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return {
        "previous_month": previous.strftime("%Y-%m"),
        "next_month": following.strftime("%Y-%m")
        if following <= timezone.localdate()
        else None,
    }


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_coachprofile", raise_exception=True)
def payroll(request):
    first, last = staffing.period(request.GET)
    sheets = staffing.payroll(first, last)
    if request.GET.get("formato") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="nomina-{first}-{last}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Coach", "Fecha", "Sesión", "Detalle", "Alumnos", "Suplencia", "Importe"])
        for s in sheets:
            for line in s["lines"]:
                writer.writerow([
                    s["name"], timezone.localtime(line["starts"]).strftime("%Y-%m-%d %H:%M"),
                    line["what"], line["detail"], line["students"],
                    "sí" if line["substitute"] else "", f"{line['amount']:.2f}",
                ])
        return response
    return render(
        request,
        "payroll.html",
        {
            "first": first,
            "last": last,
            "sheets": sheets,
            "total": amount_label(sum((s["total"] for s in sheets), 0)),
            "query": request.GET.urlencode(),
            **month_links(first),
        },
    )


@login_required
@require_POST
@transaction.atomic
def coach_attendance(request, pk):
    booking = get_object_or_404(
        Booking,
        pk=pk,
        active=True,
        lesson__coach_account=request.user,
        lesson__starts__date=timezone.localdate(),
    )
    set_attendance(booking, attendance_param(request), request.user)
    return redirect(f"/coach/?clase={booking.lesson_id}")


@login_required
@require_POST
@transaction.atomic
def coach_appointment_attendance(request, pk):
    appointment = get_object_or_404(
        Appointment,
        pk=pk,
        active=True,
        staff=request.user,
        starts__date=timezone.localdate(),
    )
    set_attendance(appointment, attendance_param(request), request.user)
    return redirect("coach")


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_booking", raise_exception=True)
def dashboard(request):
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("dia", ""))
    except ValueError:
        day = today
    if not today - timedelta(days=RECEPTION_DAYS) <= day <= today + timedelta(days=30):
        day = today
    lessons = Lesson.objects.filter(starts__date=day, cancelled=False)
    selected = (
        get_object_or_404(lessons, pk=request.GET["clase"])
        if request.GET.get("clase", "").isdigit()
        else lessons.first()
    )
    attendees = list(
        selected.bookings.filter(active=True).select_related("user", "spot") if selected else []
    )
    seat_map = spots.seat_map(selected, bookings=attendees, names=True) if selected else None
    return render(
        request,
        "team.html",
        {
            "trials": trial_bookings([b.pk for b in attendees]),
            "open_leads": Lead.objects.filter(status__in=Lead.OPEN).count(),
            "sub_requests": SubRequest.objects.filter(
                status="abierta", lesson__starts__gt=timezone.now(), lesson__cancelled=False
            ).select_related("lesson"),
            "lessons": lessons,
            "selected": selected,
            "attendees": attendees,
            "seat_map": seat_map,
            "room_spots": [c["spot"] for c in seat_map["cells"]] if seat_map else [],
            "can_seat": bool(selected and timezone.now() < selected.starts + timedelta(minutes=selected.minutes)),
            "waiting": selected.waitlist.select_related("user") if selected else [],
            "appointments": Appointment.objects.filter(
                starts__date=day, active=True
            ).select_related("service", "staff", "user"),
            "day": day,
            "today": today,
            "previous": day - timedelta(days=1)
            if day > today - timedelta(days=RECEPTION_DAYS)
            else None,
            "next": day + timedelta(days=1),
            "can_mark": day <= today,
            "widget_url": request.build_absolute_uri(reverse("widget")),
        },
    )


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
@transaction.atomic
def attendance(request, pk):
    booking = get_object_or_404(
        Booking,
        pk=pk,
        active=True,
        lesson__starts__date__lte=timezone.localdate(),
        lesson__starts__date__gte=timezone.localdate() - timedelta(days=RECEPTION_DAYS),
    )
    set_attendance(booking, attendance_param(request), request.user)
    day = timezone.localdate(booking.lesson.starts)
    return redirect(f"/equipo/?dia={day.isoformat()}&clase={booking.lesson_id}")


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_appointment", raise_exception=True)
@require_POST
@transaction.atomic
def appointment_attendance(request, pk):
    appointment = get_object_or_404(
        Appointment,
        pk=pk,
        active=True,
        starts__date__lte=timezone.localdate(),
        starts__date__gte=timezone.localdate() - timedelta(days=RECEPTION_DAYS),
    )
    set_attendance(appointment, attendance_param(request), request.user)
    day = timezone.localdate(appointment.starts)
    return redirect(f"/equipo/?dia={day.isoformat()}")


def csv_response(filename, header, rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


def local(moment, pattern="%Y-%m-%d %H:%M"):
    return timezone.localtime(moment).strftime(pattern) if moment else ""


REPORT_CSV = {
    "ocupacion": "Ocupación",
    "asistencia": "Asistencia",
    "altas": "Altas",
    "ventas": "Ventas",
    "inactivos": "Sin visitas",
    "vencimientos": "Paquetes por vencer",
}


def report_csv(section, first, last, lessons):
    stamp = f"{first}-{last}"
    if section == "ocupacion":
        rows = []
        for label, key in [("Clase", reports.by_class), ("Coach", reports.by_coach),
                           ("Franja", reports.by_hour)]:
            rows += [[label, r["label"], r["lessons"], r["capacity"], r["booked"], r["rate"]]
                     for r in reports.occupancy(lessons, key)]
        return csv_response(f"ocupacion-{stamp}", ["Grupo", "Valor", "Clases", "Plazas",
                                                   "Reservas", "Ocupación %"], rows)
    if section == "asistencia":
        rows = [[local(lesson.starts), lesson.title, lesson.coach, lesson.booked, lesson.came,
                 lesson.missed, lesson.booked - lesson.came - lesson.missed]
                for lesson in lessons if lesson.starts <= timezone.now()]
        return csv_response(f"asistencia-{stamp}", ["Fecha", "Clase", "Coach", "Inscritos",
                                                    "Asistieron", "Faltaron", "Sin marcar"], rows)
    if section == "altas":
        rows = [[local(u.date_joined), u.get_username(), u.get_full_name(), u.email]
                for u in reports.signups(first, last)]
        return csv_response(f"altas-{stamp}", ["Alta", "Usuario", "Nombre", "Correo"], rows)
    if section == "ventas":
        rows = [[local(p.created), p.user.get_username(), p.name, f"{p.price:.2f}", p.currency,
                 p.get_method_display(), p.reference, p.actor.get_username() if p.actor else ""]
                for p in reports.sales(first, last)["list"]]
        return csv_response(f"ventas-{stamp}", ["Fecha", "Alumno", "Paquete", "Importe",
                                                "Moneda", "Método", "Referencia", "Registró"], rows)
    if section == "inactivos":
        rows = [[u.get_username(), u.get_full_name(), u.email,
                 getattr(getattr(u, "profile", None), "phone", ""), local(u.last_visit, "%Y-%m-%d"),
                 u.wallet.credits if hasattr(u, "wallet") else 0]
                for u in reports.inactive()]
        return csv_response("sin-visitas", ["Usuario", "Nombre", "Correo", "Teléfono",
                                            "Última visita", "Créditos"], rows)
    rows = [[p.user.get_username(), p.name, local(p.expires, "%Y-%m-%d"),
             "ilimitado" if p.unlimited else p.remaining]
            for p in reports.expiring()]
    return csv_response("por-vencer", ["Alumno", "Paquete", "Vence", "Créditos por usar"], rows)


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_booking", raise_exception=True)
def studio_reports(request):
    first, last = staffing.period(request.GET)
    lessons = list(reports.lessons_in(first, last))
    section = request.GET.get("csv")
    if section in REPORT_CSV:
        return report_csv(section, first, last, lessons)
    return render(
        request,
        "reports.html",
        {
            "first": first,
            "last": last,
            "query": request.GET.urlencode(),
            "sections": REPORT_CSV,
            "by_class": reports.occupancy(lessons, reports.by_class),
            "by_coach": reports.occupancy(lessons, reports.by_coach),
            "by_hour": reports.occupancy(lessons, reports.by_hour),
            "overall": reports.occupancy(lessons, lambda lesson: "Total"),
            "attendance": reports.attendance(lessons),
            "signups": reports.signups(first, last),
            "sales": reports.sales(first, last),
            "inactive": reports.inactive(),
            "expiring": reports.expiring(),
            "active_students": reports.active_students(),
            **month_links(first),
        },
    )


@login_required
def coach_reports(request):
    if not staffing.is_coach(request.user):
        raise PermissionDenied
    first, last = staffing.period(request.GET)
    lessons = list(reports.lessons_in(first, last, coach=request.user))
    return render(
        request,
        "coach_reports.html",
        {
            "first": first,
            "last": last,
            "by_class": reports.occupancy(lessons, reports.by_class),
            "by_hour": reports.occupancy(lessons, reports.by_hour),
            "overall": reports.occupancy(lessons, lambda lesson: "Total"),
            "attendance": reports.attendance(lessons),
            **month_links(first),
        },
    )


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_studio", raise_exception=True)
def studio_brand(request):
    studio = Studio.current()
    can_edit = request.user.has_perm("classes.change_studio")
    form = StudioForm(instance=studio)
    if request.method == "POST":
        if not can_edit:
            raise PermissionDenied
        form = StudioForm(request.POST, request.FILES, instance=studio)
        if form.is_valid():
            form.save()
            messages.success(request, "Guardamos la marca y los datos de contacto.")
            return redirect("studio_brand")
    return render(request, "brand.html", {"form": form, "can_edit": can_edit})


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
def seat(request, pk):
    booking = get_object_or_404(Booking.objects.select_related("lesson", "user"), pk=pk, active=True)
    value = request.POST.get("equipo", "")
    spot = get_object_or_404(Spot, pk=value) if value.isdecimal() else None
    try:
        choose_spot(booking, spot, request.user, by_staff=True)
        messages.success(request, f"{booking.user.first_name or booking.user.username}: "
                         + (f"{spot.label}." if spot else "sin equipo asignado."))
    except BookingError as error:
        messages.error(request, str(error))
    day = timezone.localtime(booking.lesson.starts).date()
    return redirect(f"/equipo/?dia={day.isoformat()}&clase={booking.lesson_id}")


class GridForm(forms.Form):
    room = forms.CharField(label="Sala", max_length=60,
                           widget=forms.TextInput(attrs={"list": "salas"}))
    kind = forms.CharField(label="Tipo de equipo", max_length=40, initial="Reformer")
    prefix = forms.CharField(label="Prefijo", max_length=4, initial="R", required=False,
                             help_text="R1, R2… Déjalo vacío para numerar solo con cifras.")
    rows = forms.IntegerField(label="Filas", min_value=1, max_value=10, initial=2)
    columns = forms.IntegerField(label="Equipos por fila", min_value=1, max_value=12, initial=5)


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_spot", raise_exception=True)
def equipment(request):
    form = GridForm(request.POST or None)
    if request.method == "POST":
        if not request.user.has_perm("classes.add_spot"):
            raise PermissionDenied
        if form.is_valid():
            data = form.cleaned_data
            created = spots.build_grid(data["room"].strip(), data["kind"].strip(),
                                       data["prefix"].strip(), data["rows"], data["columns"])
            messages.success(request, f"Creamos {created} equipo(s) en {data['room']}.")
            return redirect("equipment")
    maps = []
    for room in spots.rooms():
        room_spots = spots.room_spots(room)
        maps.append({
            "room": room,
            "map": {
                "cells": [{"spot": s, "booking": None, "taken": False, "mine": False} for s in room_spots],
                "columns": max((s.column for s in room_spots), default=1),
            } if room_spots else None,
            "inactive": Spot.objects.filter(room=room, active=False).count(),
        })
    return render(request, "equipment.html", {"form": form, "maps": maps, "rooms": spots.rooms()})
