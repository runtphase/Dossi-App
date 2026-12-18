"""Pantallas de membresías: «Mi membresía» del alumno y la gestión en recepción."""

from datetime import date
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, permission_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import memberships
from .models import Membership, Policy, Purchase

DONE = {
    "pausar": "Pausa registrada.",
    "reanudar": "Membresía reanudada.",
    "baja": "La membresía terminará al final del ciclo.",
    "mantener": "La membresía seguirá renovándose.",
    "cobrar": "Pago de la renovación registrado.",
}


def _act(request, membership, by_staff):
    action = request.POST.get("accion", "")
    try:
        if action == "pausar":
            try:
                starts = date.fromisoformat(request.POST.get("desde", ""))
                days = int(request.POST.get("dias", ""))
            except ValueError:
                raise memberships.MembershipError("Indica desde qué día y cuántos días.")
            memberships.pause(membership, starts, days, request.user, by_staff=by_staff)
        elif action == "reanudar":
            memberships.resume(membership, request.user)
        elif action == "baja":
            memberships.cancel(membership, request.user)
        elif action == "mantener":
            memberships.keep(membership, request.user)
        elif action == "cobrar" and by_staff:
            memberships.pay_renewal(
                membership, request.POST.get("metodo", ""),
                request.POST.get("referencia", ""), request.user,
            )
        else:
            raise memberships.MembershipError("Acción no válida.")
        messages.success(request, DONE[action])
    except memberships.MembershipError as error:
        messages.error(request, str(error))


def decorate(items, now):
    for item in items:
        item.label = item.state(now)
        item.can_pause = item.status == "activa" and not item.paused(now)
    return items


@login_required
def mine(request):
    now = timezone.now()
    items = request.user.memberships.select_related("package", "current", "renewal")
    return render(
        request,
        "membership.html",
        {
            "items": decorate(list(items), now),
            "pause_max": Policy.current().pause_max_days,
            "today": timezone.localdate(),
        },
    )


@login_required
@require_POST
def act(request, pk):
    _act(request, get_object_or_404(Membership, pk=pk, user=request.user), by_staff=False)
    return redirect("my_membership")


desk = staff_member_required(login_url="/entrar/")


@desk
@permission_required("classes.change_purchase", raise_exception=True)
@require_POST
def staff_act(request, pk):
    membership = get_object_or_404(Membership, pk=pk)
    _act(request, membership, by_staff=True)
    if request.POST.get("volver") == "lista":
        return redirect("memberships")
    return redirect(f"/equipo/alumnos/{membership.user_id}/#membresias")


@desk
@permission_required("classes.view_purchase", raise_exception=True)
def listing(request):
    now = timezone.now()
    active = Membership.objects.filter(status="activa").select_related(
        "user", "package", "current", "renewal"
    )
    items = decorate(list(active), now)
    return render(
        request,
        "memberships.html",
        {
            "to_collect": sorted(
                [m for m in items if m.renewal_id], key=lambda m: m.cycle_end or now
            ),
            "paused": [m for m in items if m.paused(now)],
            "ending": [m for m in items if m.cancel_at_end],
            "active_count": len(items),
            "methods": [m for m in Purchase.METHODS if m[0] != "en_linea"],
            "now": now,
            "pause_max": memberships.STAFF_PAUSE_MAX,
            "today": timezone.localdate(),
        },
    )
