from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.models import Group
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from . import sync
from .apps import ROLES
from .forms import BrandForm, ConfigForm, MemberForm, NewTenantForm, PaymentsForm, TechForm
from .models import BRAND_FIELDS, STAGES, AuditEntry, BrandVersion, Tenant


def allowed(codename):
    def wrap(view):
        return login_required(
            permission_required(f"plataforma.{codename}", raise_exception=True)(view)
        )
    return wrap


def actor_name(user):
    return user.get_full_name() or user.username


def record(user, tenant, action, detail=""):
    AuditEntry.objects.create(
        tenant=tenant, actor=user, actor_name=actor_name(user), action=action, detail=detail
    )


def shown(form, name, value):
    field = form.fields[name]
    if value in (None, "", []):
        return "vacío"
    choices = dict(getattr(field, "choices", None) or [])
    if isinstance(value, (list, tuple)):
        return ", ".join(str(choices.get(item, item)) for item in value)
    if hasattr(field, "queryset"):
        found = field.queryset.filter(pk=getattr(value, "pk", value)).first()
        return actor_name(found) if found else "vacío"
    return str(choices.get(value, value))


def changes(form):
    """Texto «Campo: antes → después» de cada dato que cambió en el formulario."""
    lines = []
    for name in form.changed_data:
        if name not in form.fields or name in ("logo_file", "remove_logo"):
            continue
        old, new = form.initial.get(name), form.cleaned_data.get(name)
        if old == getattr(new, "pk", new):
            continue
        before, after = shown(form, name, old), shown(form, name, new)
        lines.append(f"{form.fields[name].label}: {before} → {after}")
    return "\n".join(lines)


def can_edit(user):
    return user.has_perm("plataforma.change_tenant")


def tenant_page(request, tenant, template, tab, **context):
    return render(request, template, {
        "tenant": tenant, "tab": tab, "can_edit": can_edit(request.user), **context,
    })


@allowed("view_tenant")
def directory(request):
    tenants = list(Tenant.objects.select_related("manager"))
    stage = request.GET.get("etapa", "")
    query = request.GET.get("q", "").strip()
    listed = Tenant.objects.select_related("manager")
    if stage in dict(STAGES):
        listed = listed.filter(stage=stage)
    elif stage != "todos":
        stage = ""
        listed = listed.exclude(stage="archivado")
    if query:
        listed = listed.filter(
            Q(name__icontains=query) | Q(public_name__icontains=query) | Q(slug__icontains=query)
            | Q(custom_domain__icontains=query) | Q(owner_name__icontains=query)
        )
    counts = {key: sum(1 for t in tenants if t.stage == key) for key, _ in STAGES}
    attention = [(t, t.attention()) for t in tenants if t.attention()]
    return render(request, "panel/directory.html", {
        "tenants": listed, "stage": stage, "query": query, "attention": attention,
        "stages": [(key, label, counts[key]) for key, label in STAGES],
        "total": len(tenants), "active": counts["activo"],
        "onboarding": counts["alta"] + counts["pruebas"] + counts["borrador"],
        "can_add": request.user.has_perm("plataforma.add_tenant"),
    })


@allowed("add_tenant")
def tenant_new(request):
    form = NewTenantForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        tenant = form.save()
        record(request.user, tenant, "Estudio creado", f"Borrador «{tenant.name}» ({tenant.slug}).")
        messages.success(request, "Creamos el estudio en borrador. Completa su marca y su alta.")
        return redirect("tenant", tenant.slug)
    return render(request, "panel/new.html", {"form": form})


@allowed("view_tenant")
def overview(request, slug):
    tenant = get_object_or_404(Tenant.objects.select_related("manager"), slug=slug)
    return tenant_page(request, tenant, "panel/overview.html", "resumen",
                       recent=tenant.audit.all()[:6], attention=tenant.attention())


SECTIONS = {
    "configuracion": (ConfigForm, "Configuración", "tenant_config",
                      "Datos del estudio, responsables, región y módulos contratados."),
    "cobros": (PaymentsForm, "Cobros", "tenant_payments",
               "Proveedor y estado de la cuenta vendedora del estudio. El panel guarda solo "
               "metadatos: las credenciales viven en el servicio del estudio."),
}


@allowed("view_tenant")
def section(request, slug, key):
    tenant = get_object_or_404(Tenant, slug=slug)
    form_class, title, route, intro = SECTIONS[key]
    form = form_class(instance=tenant)
    if request.method == "POST":
        if not can_edit(request.user):
            raise PermissionDenied
        action = request.POST.get("accion", "guardar")
        if key == "configuracion" and action in ("aplicar", "uso"):
            try:
                if action == "aplicar":
                    sync.apply_plan(tenant)
                    record(request.user, tenant, "Plan aplicado al portal", plan_summary(tenant))
                    messages.success(request, "El portal ya usa este plan.")
                else:
                    sync.refresh_usage(tenant)
                    messages.success(request, "Actualizamos el uso del portal.")
            except sync.SyncError as error:
                messages.error(request, f"No se pudo: {error}")
            return redirect(route, tenant.slug)
        form = form_class(request.POST, instance=tenant)
        if form.is_valid():
            detail = changes(form)
            plan_fields = set(PLAN_FIELDS) & set(form.changed_data)
            form.save()
            if key == "configuracion" and plan_fields:
                tenant.plan_changed = timezone.now()
                tenant.save(update_fields=["plan_changed"])
            if detail:
                record(request.user, tenant, f"{title} actualizada" if key == "configuracion"
                       else f"{title} actualizados", detail)
            messages.success(request, "Guardamos los cambios.")
            return redirect(route, tenant.slug)
    if not can_edit(request.user):
        for field in form.fields.values():
            field.disabled = True
    return tenant_page(request, tenant, "panel/section.html", key, form=form, title=title,
                       intro=intro, plan=key == "configuracion")


PLAN_FIELDS = ["modules", "timezone", "currency", "max_members", "max_staff"]


def plan_summary(tenant):
    limits = lambda value: "sin límite" if value is None else str(value)  # noqa: E731
    return (f"Módulos: {', '.join(tenant.module_labels()) or 'ninguno'}. "
            f"Zona {tenant.timezone}, moneda {tenant.currency}. "
            f"Alumnos activos: {limits(tenant.max_members)}; "
            f"cuentas del equipo: {limits(tenant.max_staff)}.")


@allowed("view_tenant")
def brand(request, slug):
    tenant = get_object_or_404(Tenant, slug=slug)
    form = BrandForm(instance=tenant)
    live = None
    if request.method == "POST":
        if not can_edit(request.user):
            raise PermissionDenied
        action = request.POST.get("accion", "guardar")
        if action == "guardar":
            form = BrandForm(request.POST, request.FILES, instance=tenant)
            if form.is_valid():
                detail = changes(form)
                if form.logo_changed():
                    detail = "\n".join(filter(None, [detail, "Logotipo: " + (
                        "nuevo archivo" if form.cleaned_data.get("logo_file") else "quitado")]))
                tenant = form.save(commit=False)
                if detail:
                    tenant.brand_changed = timezone.now()
                tenant.save()
                if detail:
                    record(request.user, tenant, "Marca editada", detail)
                    messages.success(request, "Guardamos el borrador. Publícalo para que llegue al portal.")
                return redirect("tenant_brand", tenant.slug)
        elif action == "publicar":
            try:
                sync.publish_brand(tenant, request.user)
                record(request.user, tenant, "Marca publicada",
                       f"«{tenant.public_name}», acento {tenant.accent}.")
                messages.success(request, "La marca ya está publicada en el portal del estudio.")
            except sync.SyncError as error:
                record(request.user, tenant, "Publicación fallida", str(error))
                messages.error(request, f"No se publicó: {error}")
            return redirect("tenant_brand", tenant.slug)
        elif action == "restaurar":
            version = get_object_or_404(BrandVersion, pk=request.POST.get("version") or 0,
                                        tenant=tenant)
            for name in BRAND_FIELDS:
                setattr(tenant, name, version.data.get(name, ""))
            tenant.logo, tenant.logo_type = version.logo, version.logo_type
            tenant.logo_version += 1
            tenant.brand_changed = timezone.now()
            tenant.save()
            record(request.user, tenant, "Versión de marca restaurada",
                   f"Versión del {timezone.localtime(version.created):%d/%m/%Y %H:%M} cargada "
                   "como borrador.")
            messages.success(request, "Cargamos esa versión como borrador. Publícala para aplicarla.")
            return redirect("tenant_brand", tenant.slug)
        elif action == "comparar":
            try:
                current = sync.live_brand(tenant)
                live = [
                    (form.fields[name].label, getattr(tenant, name), current[name],
                     getattr(tenant, name) == current[name])
                    for name in BRAND_FIELDS
                ]
            except sync.SyncError as error:
                messages.error(request, f"No se pudo leer el portal: {error}")
    if not can_edit(request.user):
        for field in form.fields.values():
            field.disabled = True
    return tenant_page(request, tenant, "panel/brand.html", "marca", form=form, live=live,
                       versions=tenant.versions.select_related("actor")[:8])


@allowed("view_tenant")
def logo(request, slug):
    tenant = get_object_or_404(Tenant, slug=slug)
    if not tenant.logo_type or not tenant.logo:
        raise Http404
    response = HttpResponse(bytes(tenant.logo), content_type=tenant.logo_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-cache"
    return response


@allowed("view_tenant")
def tech(request, slug):
    tenant = get_object_or_404(Tenant, slug=slug)
    form = TechForm(instance=tenant)
    key = None
    if request.method == "POST":
        if not can_edit(request.user):
            raise PermissionDenied
        action = request.POST.get("accion", "guardar")
        if action == "guardar":
            form = TechForm(request.POST, instance=tenant)
            if form.is_valid():
                detail = changes(form)
                form.save()
                if detail:
                    record(request.user, tenant, "Alta técnica actualizada", detail)
                messages.success(request, "Guardamos los cambios.")
                return redirect("tenant_tech", tenant.slug)
        elif action == "comprobar":
            if sync.check_health(tenant):
                messages.success(request, "El portal responde correctamente.")
            else:
                messages.error(request, f"El portal no responde: {tenant.check_detail}")
            record(request.user, tenant, "Salud comprobada", tenant.check_detail)
            return redirect("tenant_tech", tenant.slug)
        elif action == "revelar":
            key = tenant.link_key
            record(request.user, tenant, "Clave de enlace consultada",
                   f"Versión {tenant.key_version}.")
        elif action == "rotar":
            tenant.key_version += 1
            tenant.save(update_fields=["key_version"])
            record(request.user, tenant, "Clave de enlace rotada",
                   f"Versión {tenant.key_version}. El portal necesita la clave nueva.")
            messages.success(request, "Generamos una clave nueva. Cópiala al servicio del estudio: "
                             "hasta entonces no se puede publicar.")
            return redirect("tenant_tech", tenant.slug)
    if not can_edit(request.user):
        for field in form.fields.values():
            field.disabled = True
    return tenant_page(request, tenant, "panel/tech.html", "tecnica", form=form, key=key)


@allowed("view_auditentry")
def history(request, slug):
    tenant = get_object_or_404(Tenant, slug=slug)
    return tenant_page(request, tenant, "panel/history.html", "historial",
                       entries=tenant.audit.all()[:200])


@allowed("view_auditentry")
def activity(request):
    return render(request, "panel/activity.html", {
        "entries": AuditEntry.objects.select_related("tenant")[:200],
    })


def role_of(user):
    if user.is_superuser:
        return "Administración"
    names = set(user.groups.values_list("name", flat=True))
    return next((name for name in reversed(list(ROLES)) if name in names), "")


@allowed("manage_team")
def team(request):
    users = get_user_model().objects
    form = MemberForm()
    link = None
    if request.method == "POST":
        action = request.POST.get("accion", "invitar")
        if action == "invitar":
            form = MemberForm(request.POST)
            if form.is_valid():
                member = form.save()
                record(request.user, None, "Miembro añadido",
                       f"{actor_name(member)} ({member.username}) como {form.cleaned_data['role']}.")
                messages.success(request, "Añadimos la cuenta. Genera su enlace de acceso para "
                                 "que elija contraseña.")
                return redirect("team")
        else:
            member = get_object_or_404(users, pk=request.POST.get("miembro") or 0)
            if action == "enlace":
                link = (member, request.build_absolute_uri(reverse("access", args=[
                    urlsafe_base64_encode(force_bytes(member.pk)),
                    default_token_generator.make_token(member),
                ])))
                record(request.user, None, "Enlace de acceso generado", actor_name(member))
            elif member == request.user:
                messages.error(request, "No puedes cambiar tu propio rol ni desactivar tu cuenta.")
                return redirect("team")
            elif action == "rol" and request.POST.get("rol") in ROLES and not member.is_superuser:
                member.groups.set([Group.objects.get(name=request.POST["rol"])])
                record(request.user, None, "Rol cambiado",
                       f"{actor_name(member)}: {request.POST['rol']}.")
                return redirect("team")
            elif action == "estado":
                member.is_active = not member.is_active
                member.save(update_fields=["is_active"])
                record(request.user, None,
                       "Cuenta reactivada" if member.is_active else "Cuenta desactivada",
                       actor_name(member))
                return redirect("team")
    members = [(member, role_of(member)) for member in users.order_by("-is_active", "username")]
    return render(request, "panel/team.html", {
        "members": members, "form": form, "link": link, "roles": list(ROLES),
    })


def health(request):
    Tenant.objects.exists()
    return HttpResponse("ok", content_type="text/plain")
