from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from studio.modules import MODULES  # noqa: F401  (lo usan formularios y vistas)
from studio.signing import derive_key

HEX_COLOR = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Usa el formato #RRGGBB.")
HANDLE = RegexValidator(r"^[A-Za-z0-9._]{1,30}$", "Solo el usuario, sin @ ni enlace.")
PHONE = RegexValidator(r"^\+?[0-9 ]{8,20}$", "Número con lada, por ejemplo +52 55 1234 5678.")

STAGES = [
    ("borrador", "Borrador"),
    ("alta", "En alta"),
    ("pruebas", "En pruebas"),
    ("activo", "Activo"),
    ("pausado", "Pausado"),
    ("archivado", "Archivado"),
]
BRAND_FIELDS = ["public_name", "accent", "address", "maps_url", "whatsapp", "instagram", "email", "phone"]
# Nombre de cada dato de marca en el portal del estudio.
PORTAL_NAMES = {"public_name": "name"}


class Tenant(models.Model):
    """Ficha de un estudio: operación, marca blanca, alta técnica y cobros."""

    name = models.CharField("Nombre interno", max_length=80)
    slug = models.SlugField("Identificador", max_length=40, unique=True,
                            help_text="Minúsculas y guiones. No cambia después del alta.")
    stage = models.CharField("Etapa", max_length=12, choices=STAGES, default="borrador")
    owner_name = models.CharField("Responsable del estudio", max_length=80, blank=True)
    owner_email = models.EmailField("Correo del responsable", blank=True)
    owner_phone = models.CharField("Teléfono del responsable", max_length=30, blank=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Responsable en la plataforma", null=True,
        blank=True, on_delete=models.SET_NULL, related_name="tenants",
    )
    notes = models.TextField("Notas internas", blank=True)
    created = models.DateTimeField(auto_now_add=True)

    public_name = models.CharField("Nombre público", max_length=80)
    accent = models.CharField("Color de acento", max_length=7, default="#212320",
                              validators=[HEX_COLOR])
    logo = models.BinaryField(blank=True, null=True, editable=False)
    logo_type = models.CharField(max_length=20, blank=True, editable=False)
    logo_version = models.PositiveIntegerField(default=0, editable=False)
    address = models.CharField("Dirección", max_length=200, blank=True)
    maps_url = models.URLField("Enlace al mapa", blank=True)
    whatsapp = models.CharField("WhatsApp", max_length=20, blank=True, validators=[PHONE])
    instagram = models.CharField("Instagram", max_length=30, blank=True, validators=[HANDLE])
    email = models.EmailField("Correo de contacto", blank=True)
    phone = models.CharField("Teléfono", max_length=30, blank=True)
    brand_changed = models.DateTimeField(null=True, blank=True, editable=False)
    brand_published = models.DateTimeField(null=True, blank=True, editable=False)

    timezone = models.CharField("Zona horaria", max_length=40, default="America/Mexico_City")
    currency = models.CharField("Moneda", max_length=3, default="MXN")
    language = models.CharField("Idioma", max_length=5, default="es",
                                choices=[("es", "Español"), ("en", "Inglés")])
    modules = models.JSONField("Módulos contratados", default=list, blank=True)
    max_members = models.PositiveIntegerField(
        "Alumnos activos incluidos", null=True, blank=True,
        help_text="Vacío: sin límite. Alumno activo: con una clase en los últimos 30 días o "
                  "más adelante, o una compra en los últimos 30 días. No bloquea a nadie.")
    max_staff = models.PositiveIntegerField(
        "Cuentas del equipo incluidas", null=True, blank=True,
        help_text="Vacío: sin límite. Al llegar al límite el estudio no puede dar acceso a "
                  "otra cuenta.")
    plan_changed = models.DateTimeField(null=True, blank=True, editable=False)
    plan_applied = models.DateTimeField(null=True, blank=True, editable=False)
    usage = models.JSONField(null=True, blank=True, editable=False)

    environment = models.CharField(
        "Entorno", max_length=12, default="pruebas",
        choices=[("pruebas", "Pruebas"), ("produccion", "Producción")],
    )
    service_url = models.URLField(
        "URL del portal", blank=True,
        help_text="Dirección HTTPS del servicio del estudio, sin ruta.",
    )
    custom_domain = models.CharField("Dominio propio", max_length=120, blank=True)
    service_ref = models.CharField("Servicio en Railway", max_length=80, blank=True)
    volume_ref = models.CharField("Volumen", max_length=80, blank=True)
    version = models.CharField("Versión desplegada", max_length=40, blank=True)
    key_version = models.PositiveIntegerField(default=1, editable=False)
    checked_at = models.DateTimeField(null=True, blank=True, editable=False)
    healthy = models.BooleanField(null=True, editable=False)
    check_detail = models.CharField(max_length=200, blank=True, editable=False)

    payment_provider = models.CharField(
        "Proveedor de cobro", max_length=12, default="ninguno",
        choices=[("ninguno", "Sin cobro en línea"), ("mercadopago", "Mercado Pago"),
                 ("stripe", "Stripe")],
    )
    payment_status = models.CharField(
        "Estado de la cuenta", max_length=16, default="sin_configurar",
        choices=[("sin_configurar", "Sin configurar"), ("pendiente", "Pendiente de vincular"),
                 ("conectado", "Conectada"), ("fallos", "Con fallos")],
    )
    seller_ref = models.CharField(
        "Identificador del vendedor", max_length=80, blank=True,
        help_text="Solo el identificador público. Los tokens viven en el servicio del estudio.",
    )
    payment_note = models.CharField("Último evento o fallo", max_length=200, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "estudio"

    def __str__(self):
        return self.name

    @property
    def link_key(self):
        return derive_key(settings.PLATFORM_MASTER_KEY, self.slug, self.key_version)

    @property
    def unpublished(self):
        return bool(self.brand_changed and (
            self.brand_published is None or self.brand_changed > self.brand_published
        ))

    @property
    def accent_text(self):
        """Blanco o casi negro, el que contraste más con el acento."""
        r, g, b = (int(self.accent[i:i + 2], 16) / 255 for i in (1, 3, 5))

        def channel(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        light = 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
        return "#ffffff" if (1.05 / (light + 0.05)) >= ((light + 0.05) / 0.05) else "#1b1c1a"

    def signature(self):
        lines = [self.public_name]
        if self.address:
            lines.append(self.address)
        contact = [
            part for part in [
                f"WhatsApp {self.whatsapp}" if self.whatsapp else "",
                f"Instagram @{self.instagram}" if self.instagram else "",
                self.email, self.phone,
            ] if part
        ]
        if contact:
            lines.append(" · ".join(contact))
        return "\n".join(lines)

    def brand_data(self):
        return {name: getattr(self, name) for name in BRAND_FIELDS}

    def plan_data(self):
        return {"modules": self.modules, "timezone": self.timezone, "currency": self.currency,
                "max_members": self.max_members, "max_staff": self.max_staff}

    @property
    def plan_pending(self):
        return bool(self.plan_changed and (
            self.plan_applied is None or self.plan_changed > self.plan_applied
        ))

    @property
    def over_plan(self):
        usage = self.usage or {}
        return bool(self.max_members is not None
                    and usage.get("active_members", 0) > self.max_members)

    @property
    def setup(self):
        """Avance de la puesta en marcha que reporta el portal con el uso."""
        return (self.usage or {}).get("setup")

    @property
    def setup_done(self):
        setup = self.setup
        return bool(setup and setup.get("done") == setup.get("total"))

    def module_labels(self):
        names = dict(MODULES)
        return [names[key] for key in self.modules if key in names]

    def checklist(self):
        """Pasos del alta, en orden, con su estado."""
        return [
            ("Responsable asignado", bool(self.owner_name and self.owner_email)),
            ("Portal enlazado", bool(self.service_url)),
            ("Portal responde", self.healthy is True),
            ("Marca publicada", bool(self.brand_published) and not self.unpublished),
            ("Plan aplicado", bool(self.plan_applied) and not self.plan_pending),
            ("Estudio puesto en marcha", self.setup_done),
            ("Cobros conectados", self.payment_status == "conectado"),
        ]

    def attention(self):
        """Lo que pide revisión en un estudio que ya debería estar operando."""
        items = []
        if self.stage in ("borrador", "archivado"):
            return items
        if self.service_url and self.healthy is False:
            items.append("El portal no responde")
        if not self.service_url:
            items.append("Sin portal enlazado")
        if self.unpublished:
            items.append("Marca con cambios sin publicar")
        if self.service_url and (self.plan_pending or not self.plan_applied):
            items.append("Plan sin aplicar en el portal")
        if self.over_plan:
            items.append("Más alumnos activos que los del plan")
        if self.payment_status == "fallos":
            items.append("Cobros con fallos")
        elif self.payment_provider != "ninguno" and self.payment_status != "conectado":
            items.append("Cobros sin vincular")
        return items


class BrandVersion(models.Model):
    """Marca tal como se publicó en el portal, para poder restaurarla."""

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="versions")
    created = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    data = models.JSONField()
    logo = models.BinaryField(blank=True, null=True)
    logo_type = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["-created", "-pk"]
        verbose_name = "versión de marca"
        verbose_name_plural = "versiones de marca"


class AuditEntry(models.Model):
    """Quién cambió qué y cuándo. No se edita ni se borra desde el panel."""

    tenant = models.ForeignKey(Tenant, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="audit")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    actor_name = models.CharField(max_length=150)
    created = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=60)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-created", "-pk"]
        verbose_name = "registro de actividad"
        verbose_name_plural = "registros de actividad"
        permissions = [("manage_team", "Puede gestionar el equipo de la plataforma")]
