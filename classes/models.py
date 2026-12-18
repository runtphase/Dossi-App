from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator


class Lesson(models.Model):
    MODES = [("reformer", "Reformer"), ("mat", "Mat")]
    title = models.CharField("Clase", max_length=100)
    mode = models.CharField("Modalidad", max_length=10, choices=MODES)
    coach = models.CharField("Coach", max_length=100)
    coach_account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Cuenta del coach",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="teaching_lessons",
    )
    room = models.CharField("Sala", max_length=60)
    starts = models.DateTimeField("Inicio")
    minutes = models.PositiveIntegerField(
        "Duración en minutos", default=50, validators=[MinValueValidator(1)]
    )
    capacity = models.PositiveIntegerField(
        "Plazas disponibles en sala", validators=[MinValueValidator(1)]
    )
    online_url = models.URLField("Enlace de la sesión en línea", blank=True)
    series = models.ForeignKey(
        "Series",
        verbose_name="Serie",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="lessons",
    )
    custom = models.BooleanField(
        "Modificada solo en esta fecha",
        default=False,
        help_text="Los cambios de la serie ya no se aplican a esta fecha.",
    )
    cancelled = models.BooleanField("Cancelada por el estudio", default=False)

    class Meta:
        ordering = ["starts"]
        verbose_name = "clase"

    def __str__(self):
        return self.title

    @property
    def ends(self):
        return self.starts + timedelta(minutes=self.minutes)

    @property
    def substitute_of(self):
        """Nombre del coach original si la clase la cubre un suplente."""
        request = self.sub_requests.filter(status="cubierta").order_by("-taken_at").first()
        return request.original_coach if request and request.taken_by_id == self.coach_account_id else ""


class Wallet(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name="Alumno", on_delete=models.CASCADE
    )
    credits = models.PositiveIntegerField("Créditos", default=0)

    class Meta:
        verbose_name = "saldo"

    def __str__(self):
        return self.user.get_username()


class Booking(models.Model):
    lesson = models.ForeignKey(
        Lesson, on_delete=models.PROTECT, related_name="bookings"
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    active = models.BooleanField("Activa", default=True)
    attended = models.BooleanField("Asistió", default=False)
    no_show = models.BooleanField("No se presentó", default=False)
    reminded_at = models.DateTimeField("Recordatorio enviado", null=True, blank=True)
    credits = models.PositiveSmallIntegerField("Créditos cobrados", default=1)
    purchase = models.ForeignKey(
        "Purchase",
        verbose_name="Pase",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bookings",
    )
    moved_from = models.ForeignKey(
        Lesson, verbose_name="Cambiada desde", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    moved_to = models.ForeignKey(
        Lesson, verbose_name="Cambiada a", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    spot = models.ForeignKey(
        "Spot", verbose_name="Equipo", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="bookings",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "lesson"], name="one_booking"),
            models.UniqueConstraint(
                fields=["lesson", "spot"], condition=models.Q(active=True, spot__isnull=False),
                name="un_alumno_por_equipo",
            ),
        ]
        verbose_name = "reserva"


class Policy(models.Model):
    """Reglas de reserva del estudio. Hay un único registro."""

    booking_opens_days = models.PositiveIntegerField(
        "Días de antelación con que abre la reserva",
        default=14,
        validators=[MinValueValidator(1)],
    )
    booking_closes_minutes = models.PositiveIntegerField(
        "Minutos antes del inicio en que cierra la reserva", default=0
    )
    class_cancel_hours = models.PositiveIntegerField(
        "Horas mínimas para cancelar una clase sin perder el crédito", default=6
    )
    appointment_cancel_hours = models.PositiveIntegerField(
        "Horas mínimas para cancelar una cita sin perder los créditos", default=24
    )
    waitlist_size = models.PositiveIntegerField(
        "Lugares en lista de espera por clase (0 la desactiva)", default=5
    )
    slot_minutes = models.PositiveIntegerField(
        "Intervalo entre horarios de citas en minutos",
        default=30,
        validators=[MinValueValidator(5)],
    )
    reminder_hours = models.PositiveIntegerField(
        "Horas antes del inicio para enviar el recordatorio (0 lo desactiva)",
        default=24,
    )
    no_show_credits = models.PositiveIntegerField(
        "Créditos adicionales que se descuentan por no presentarse", default=0
    )
    no_show_limit = models.PositiveIntegerField(
        "Inasistencias que bloquean nuevas reservas (0 desactiva el bloqueo)",
        default=3,
    )
    no_show_window_days = models.PositiveIntegerField(
        "Días en los que se cuentan las inasistencias",
        default=30,
        validators=[MinValueValidator(1)],
    )
    no_show_block_days = models.PositiveIntegerField(
        "Días de bloqueo de reservas", default=7, validators=[MinValueValidator(1)]
    )
    waiver_text = models.TextField(
        "Consentimiento y deslinde",
        blank=True,
        help_text="El alumno lo acepta antes de su primera reserva. Si cambias el "
        "texto, se le pide aceptarlo de nuevo. Vacío lo desactiva.",
    )
    waiver_updated = models.DateTimeField("Última versión", null=True, blank=True)
    trial_enabled = models.BooleanField(
        "Formulario público de clase de prueba", default=True,
        help_text="Muestra «Clase de prueba» a quien visita el portal sin cuenta.",
    )
    expiry_notice_days = models.PositiveIntegerField(
        "Días antes del vencimiento de un paquete para avisar al alumno (0 lo desactiva)",
        default=7,
    )
    renewal_notice_days = models.PositiveIntegerField(
        "Días antes del fin de ciclo para generar el cobro de la renovación de una membresía",
        default=5,
    )
    pause_max_days = models.PositiveIntegerField(
        "Días que el alumno puede pausar su membresía por su cuenta (0: solo recepción)",
        default=30,
    )

    class Meta:
        verbose_name = verbose_name_plural = "reglas de reserva"

    def __str__(self):
        return "Reglas de reserva"

    def save(self, *args, **kwargs):
        self.pk = 1
        previous = Policy.objects.filter(pk=1).values_list("waiver_text", flat=True).first()
        if self.waiver_text.strip() and self.waiver_text != (previous or ""):
            self.waiver_updated = timezone.now()
        super().save(*args, **kwargs)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


WEEKDAYS = [
    (0, "Lunes"),
    (1, "Martes"),
    (2, "Miércoles"),
    (3, "Jueves"),
    (4, "Viernes"),
    (5, "Sábado"),
    (6, "Domingo"),
]


class Series(models.Model):
    """Clase semanal recurrente. Genera una clase por cada fecha."""

    title = models.CharField("Clase", max_length=100)
    mode = models.CharField("Modalidad", max_length=10, choices=Lesson.MODES)
    coach = models.CharField("Coach", max_length=100)
    coach_account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Cuenta del coach",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    room = models.CharField("Sala", max_length=60)
    weekdays = models.CharField("Días", max_length=20)
    time = models.TimeField("Hora de inicio")
    minutes = models.PositiveIntegerField(
        "Duración en minutos", default=50, validators=[MinValueValidator(1)]
    )
    capacity = models.PositiveIntegerField(
        "Plazas disponibles en sala", validators=[MinValueValidator(1)]
    )
    online_url = models.URLField("Enlace de la sesión en línea", blank=True)
    first_day = models.DateField("Desde")
    last_day = models.DateField("Hasta")

    class Meta:
        verbose_name = "clase recurrente"
        verbose_name_plural = "clases recurrentes"

    def __str__(self):
        return f"{self.title} · {self.days_label()} {self.time:%H:%M}"

    def day_numbers(self):
        return sorted({int(d) for d in self.weekdays.split(",") if d.strip()})

    def days_label(self):
        names = dict(WEEKDAYS)
        return ", ".join(names[d][:3] for d in self.day_numbers())


class WaitlistEntry(models.Model):
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="waitlist")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["user", "lesson"], name="one_waitlist")
        ]
        verbose_name = "lugar en lista de espera"
        verbose_name_plural = "lista de espera"


class Service(models.Model):
    """Sesión individual que el alumno agenda según la disponibilidad del coach."""

    name = models.CharField("Servicio", max_length=100)
    description = models.TextField("Descripción", blank=True)
    minutes = models.PositiveIntegerField(
        "Duración en minutos", default=50, validators=[MinValueValidator(5)]
    )
    credits = models.PositiveIntegerField(
        "Créditos por cita", default=1, validators=[MinValueValidator(1)]
    )
    room = models.CharField("Sala", max_length=60, blank=True)
    staff = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name="Coaches", related_name="services"
    )
    active = models.BooleanField("Publicado", default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "servicio de citas"
        verbose_name_plural = "servicios de citas"

    def __str__(self):
        return self.name


class Availability(models.Model):
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Coach",
        on_delete=models.CASCADE,
        related_name="availability",
    )
    weekday = models.PositiveSmallIntegerField("Día", choices=WEEKDAYS)
    start = models.TimeField("Desde")
    end = models.TimeField("Hasta")

    class Meta:
        ordering = ["staff", "weekday", "start"]
        verbose_name = "disponibilidad"
        verbose_name_plural = "disponibilidad de coaches"

    def __str__(self):
        return f"{self.get_weekday_display()} {self.start:%H:%M}–{self.end:%H:%M}"

    def clean(self):
        if self.start and self.end and self.end <= self.start:
            raise ValidationError("La hora final debe ser posterior a la inicial.")


class Appointment(models.Model):
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name="appointments"
    )
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Coach",
        on_delete=models.PROTECT,
        related_name="appointments_given",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Alumno",
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    starts = models.DateTimeField("Inicio")
    minutes = models.PositiveIntegerField("Duración en minutos")
    credits = models.PositiveIntegerField("Créditos cobrados")
    active = models.BooleanField("Activa", default=True)
    attended = models.BooleanField("Asistió", default=False)
    no_show = models.BooleanField("No se presentó", default=False)
    reminded_at = models.DateTimeField("Recordatorio enviado", null=True, blank=True)

    class Meta:
        ordering = ["starts"]
        verbose_name = "cita"

    def __str__(self):
        return f"{self.service} · {self.starts:%d/%m %H:%M}"

    @property
    def ends(self):
        return self.starts + timedelta(minutes=self.minutes)


class Penalty(models.Model):
    """Inasistencia registrada. Recepción puede condonarla y devolver lo cobrado."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Alumno",
        on_delete=models.CASCADE,
        related_name="penalties",
    )
    booking = models.ForeignKey(
        Booking, null=True, blank=True, on_delete=models.CASCADE, related_name="penalties"
    )
    appointment = models.ForeignKey(
        Appointment,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="penalties",
    )
    credits = models.PositiveIntegerField("Créditos descontados", default=0)
    created = models.DateTimeField("Fecha", default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Registrada por",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    waived = models.BooleanField("Condonada", default=False)
    waived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Condonada por",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["-created"]
        verbose_name = "inasistencia"
        verbose_name_plural = "inasistencias"

    def __str__(self):
        return f"{self.user} · {self.session}"

    @property
    def session(self):
        if self.booking_id:
            return f"{self.booking.lesson} · {timezone.localtime(self.booking.lesson.starts):%d/%m %H:%M}"
        return str(self.appointment)


class CreditMovement(models.Model):
    """Registro inmutable de cada cambio de saldo."""

    KINDS = [
        ("apertura", "Saldo inicial"),
        ("ajuste", "Ajuste de recepción"),
        ("compra", "Compra"),
        ("reserva", "Reserva de clase"),
        ("devolucion", "Devolución de clase"),
        ("cita", "Reserva de cita"),
        ("devolucion_cita", "Devolución de cita"),
        ("inasistencia", "Penalización por inasistencia"),
        ("condonacion", "Condonación de inasistencia"),
        ("vencimiento", "Vencimiento de paquete"),
        ("anulacion", "Venta anulada"),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Alumno",
        on_delete=models.CASCADE,
        related_name="credit_movements",
    )
    kind = models.CharField("Tipo", max_length=20, choices=KINDS)
    delta = models.IntegerField("Créditos")
    balance = models.PositiveIntegerField("Saldo resultante")
    reason = models.CharField("Motivo", max_length=200, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Registrado por",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    booking = models.ForeignKey(
        Booking, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    appointment = models.ForeignKey(
        Appointment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created = models.DateTimeField("Fecha", default=timezone.now)

    class Meta:
        ordering = ["-created", "-pk"]
        verbose_name = "movimiento de créditos"
        verbose_name_plural = "movimientos de créditos"

    def __str__(self):
        return f"{self.user} {self.delta:+d} · {self.get_kind_display()}"

    @property
    def detail(self):
        if self.booking_id:
            lesson = self.booking.lesson
            return f"{lesson.title} · {timezone.localtime(lesson.starts):%d/%m %H:%M}"
        if self.appointment_id:
            return str(self.appointment)
        return self.reason


class Tag(models.Model):
    name = models.CharField("Etiqueta", max_length=40, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "etiqueta"

    def __str__(self):
        return self.name


class StudentProfile(models.Model):
    """Datos de contacto y seguimiento del alumno en el CRM del estudio."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="Alumno",
        on_delete=models.CASCADE,
        related_name="profile",
    )
    phone = models.CharField("Teléfono", max_length=30, blank=True)
    emergency_contact = models.CharField(
        "Contacto de emergencia", max_length=120, blank=True
    )
    observations = models.TextField(
        "Observaciones para el coach",
        blank=True,
        help_text="Lesiones, embarazo, ajustes o cuidados que el coach debe conocer.",
    )
    tags = models.ManyToManyField(Tag, verbose_name="Etiquetas", blank=True)
    created = models.DateTimeField("Alta", default=timezone.now)
    waiver_accepted_at = models.DateTimeField(
        "Consentimiento aceptado", null=True, blank=True
    )
    waiver_text = models.TextField("Texto aceptado", blank=True)
    accepts_news = models.BooleanField(
        "Recibir novedades del estudio por correo", default=True,
        help_text="Promociones y avisos generales. Los avisos de tus clases llegan siempre.",
    )
    email_reminders = models.BooleanField(
        "Recordatorios de clases y citas por correo", default=True,
        help_text="Siempre los verás en Avisos dentro del portal.",
    )
    email_notices = models.BooleanField(
        "Avisos de vencimiento y renovación por correo", default=True,
        help_text="Siempre los verás en Avisos dentro del portal.",
    )

    class Meta:
        verbose_name = "ficha de alumno"
        verbose_name_plural = "fichas de alumnos"

    def __str__(self):
        return self.user.get_full_name() or self.user.get_username()


class StaffNote(models.Model):
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Alumno",
        on_delete=models.CASCADE,
        related_name="staff_notes",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Autor",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    text = models.TextField("Nota")
    for_coach = models.BooleanField(
        "Visible para los coaches", default=False,
        help_text="Los coaches la ven en la lista de su clase.",
    )
    created = models.DateTimeField("Fecha", default=timezone.now)

    class Meta:
        ordering = ["-created", "-pk"]
        verbose_name = "nota interna"
        verbose_name_plural = "notas internas"


def amount_label(amount):
    return f"${amount:,.2f}"


def money(amount, currency=""):
    if not amount:
        return "Sin costo"
    return f"{amount_label(amount)} {currency or Studio.current().currency_code}"


class Package(models.Model):
    """Producto del catálogo: un paquete de créditos o un pase ilimitado."""

    name = models.CharField("Nombre", max_length=80)
    description = models.CharField("Descripción", max_length=200, blank=True)
    unlimited = models.BooleanField(
        "Pase ilimitado",
        default=False,
        help_text="Clases grupales sin descontar créditos durante la vigencia.",
    )
    credits = models.PositiveIntegerField("Créditos", default=0)
    price = models.DecimalField(
        "Precio", max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    validity_days = models.PositiveIntegerField(
        "Vigencia en días", default=30, help_text="0 significa que no vence."
    )
    active = models.BooleanField("A la venta", default=True)
    recurring = models.BooleanField(
        "Membresía que se renueva",
        default=False,
        help_text="Al terminar la vigencia se genera el cobro del siguiente ciclo para "
        "registrarlo en recepción. El alumno puede pausarla o darse de baja.",
    )
    position = models.PositiveIntegerField("Orden", default=0)

    class Meta:
        ordering = ["position", "price", "name"]
        verbose_name = "paquete"

    def __str__(self):
        return self.name

    def clean(self):
        if self.unlimited and not self.validity_days:
            raise ValidationError({"validity_days": "Un pase ilimitado necesita vigencia."})
        if self.recurring and not self.validity_days:
            raise ValidationError({"validity_days": "Una membresía necesita la duración de su ciclo."})
        if not self.unlimited and not self.credits:
            raise ValidationError({"credits": "Indica cuántos créditos incluye."})

    @property
    def price_label(self):
        return money(self.price)

    @property
    def summary(self):
        what = "Clases ilimitadas" if self.unlimited else (
            f"{self.credits} crédito{'s' if self.credits != 1 else ''}"
        )
        if self.recurring:
            return f"{what} · membresía que se renueva cada {self.validity_days} días"
        if self.validity_days:
            return f"{what} · vigencia de {self.validity_days} días"
        return f"{what} · sin vencimiento"


class Purchase(models.Model):
    """Una venta. Si incluye créditos, `remaining` es lo que queda por usar de ella:
    los cargos salen primero del paquete que vence antes."""

    METHODS = [
        ("efectivo", "Efectivo"),
        ("tarjeta", "Tarjeta en mostrador"),
        ("transferencia", "Transferencia"),
        ("en_linea", "Pago en línea"),
        ("cortesia", "Cortesía"),
    ]
    STATUSES = [
        ("pendiente", "Pendiente de pago"),
        ("pagada", "Pagada"),
        ("anulada", "Anulada"),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Alumno",
        on_delete=models.CASCADE,
        related_name="purchases",
    )
    package = models.ForeignKey(
        Package, verbose_name="Paquete", null=True, blank=True, on_delete=models.SET_NULL
    )
    name = models.CharField("Paquete", max_length=80)
    unlimited = models.BooleanField("Pase ilimitado", default=False)
    credits = models.PositiveIntegerField("Créditos", default=0)
    price = models.DecimalField("Precio", max_digits=10, decimal_places=2)
    currency = models.CharField("Moneda", max_length=3)
    method = models.CharField("Método de pago", max_length=20, choices=METHODS)
    reference = models.CharField("Referencia", max_length=100, blank=True)
    status = models.CharField("Estado", max_length=10, choices=STATUSES, default="pendiente")
    created = models.DateTimeField("Fecha", default=timezone.now)
    starts = models.DateTimeField("Desde", null=True, blank=True)
    expires = models.DateTimeField("Vence", null=True, blank=True)
    remaining = models.PositiveIntegerField("Créditos por usar", default=0)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Registrada por",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    payment_id = models.CharField("Pago en línea", max_length=64, blank=True)
    notified_at = models.DateTimeField("Aviso de vencimiento", null=True, blank=True)

    class Meta:
        ordering = ["-created", "-pk"]
        verbose_name = "venta"

    def __str__(self):
        return f"{self.name} · {self.user}"

    @property
    def price_label(self):
        return money(self.price, self.currency)

    @property
    def expired(self):
        return bool(self.expires and self.expires <= timezone.now())

    @property
    def usable(self):
        return (
            self.status == "pagada"
            and not self.expired
            and (self.unlimited or self.remaining > 0)
        )


class LotEntry(models.Model):
    """De qué paquete sale o a cuál vuelve cada parte de un movimiento."""

    movement = models.ForeignKey(
        CreditMovement, on_delete=models.CASCADE, related_name="lots"
    )
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="entries")
    credits = models.IntegerField()

    class Meta:
        verbose_name = "uso de paquete"


class CoachProfile(models.Model):
    """Datos de pago y suplencias de quien imparte clases o citas."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="Coach",
        on_delete=models.CASCADE,
        related_name="coach_profile",
    )
    active = models.BooleanField("Activo", default=True)
    substitutes = models.BooleanField("Puede cubrir suplencias", default=True)
    rate_class = models.DecimalField(
        "Pago por clase impartida", max_digits=8, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    rate_student = models.DecimalField(
        "Pago adicional por alumno", max_digits=8, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Por cada alumno inscrito que no faltó.",
    )
    rate_appointment = models.DecimalField(
        "Pago por cita", max_digits=8, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        verbose_name = "coach"
        verbose_name_plural = "coaches"

    def __str__(self):
        return self.user.get_full_name() or self.user.get_username()


class SubRequest(models.Model):
    """Solicitud de suplente para una clase. El primero que acepta se la queda."""

    STATUSES = [
        ("abierta", "Buscando suplente"),
        ("cubierta", "Cubierta"),
        ("retirada", "Retirada"),
    ]
    lesson = models.ForeignKey(
        Lesson, verbose_name="Clase", on_delete=models.CASCADE, related_name="sub_requests"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Pedida por", null=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    original_coach = models.CharField("Coach original", max_length=100)
    reason = models.CharField("Motivo", max_length=200, blank=True)
    status = models.CharField("Estado", max_length=10, choices=STATUSES, default="abierta")
    created = models.DateTimeField("Pedida", default=timezone.now)
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Suplente", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    taken_at = models.DateTimeField("Cubierta", null=True, blank=True)

    class Meta:
        ordering = ["lesson__starts", "pk"]
        verbose_name = "suplencia"
        constraints = [
            models.UniqueConstraint(
                fields=["lesson"], condition=models.Q(status="abierta"),
                name="one_open_sub_request",
            )
        ]

    def __str__(self):
        return f"{self.lesson} · {self.original_coach}"


class Lead(models.Model):
    """Persona interesada, normalmente desde el formulario de clase de prueba."""

    STATUSES = [
        ("nuevo", "Nuevo"),
        ("contactado", "Contactado"),
        ("agendado", "Clase de prueba agendada"),
        ("asistio", "Asistió a la prueba"),
        ("convertido", "Alumno"),
        ("perdido", "Perdido"),
    ]
    OPEN = ["nuevo", "contactado", "agendado", "asistio"]
    SOURCES = [
        ("web", "Formulario web"),
        ("recepcion", "Recepción"),
        ("telefono", "Teléfono o WhatsApp"),
        ("redes", "Redes sociales"),
        ("referido", "Recomendación"),
    ]
    name = models.CharField("Nombre", max_length=120)
    email = models.EmailField("Correo", blank=True)
    phone = models.CharField("Teléfono", max_length=30, blank=True)
    message = models.TextField("Mensaje", blank=True)
    preferred = models.ForeignKey(
        Lesson, verbose_name="Clase que le interesa", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    source = models.CharField("Origen", max_length=12, choices=SOURCES, default="web")
    status = models.CharField("Estado", max_length=12, choices=STATUSES, default="nuevo")
    next_action = models.CharField("Siguiente acción", max_length=160, blank=True)
    next_action_on = models.DateField("Fecha de la siguiente acción", null=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Cuenta", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="leads",
    )
    trial = models.ForeignKey(
        Booking, verbose_name="Clase de prueba", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    created = models.DateTimeField("Alta", default=timezone.now)
    updated = models.DateTimeField("Actualizado", auto_now=True)

    class Meta:
        ordering = ["-created", "-pk"]
        verbose_name = "interesado"

    def __str__(self):
        return self.name

    @property
    def overdue(self):
        return bool(
            self.next_action_on
            and self.status in self.OPEN
            and self.next_action_on < timezone.localdate()
        )


class LeadNote(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    text = models.TextField("Nota")
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created", "-pk"]
        verbose_name = "seguimiento"


HEX_COLOR = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Usa un color como #212320.")
HANDLE = RegexValidator(r"^[A-Za-z0-9._]{1,30}$", "Solo el usuario, sin @ ni enlace.")


class Studio(models.Model):
    """Marca y contacto del estudio. Hay un único registro."""

    name = models.CharField("Nombre del estudio", max_length=80)
    accent = models.CharField(
        "Color de acento", max_length=7, default="#212320", validators=[HEX_COLOR],
        help_text="Botones y selección. Formato #RRGGBB.",
    )
    logo = models.BinaryField("Logotipo", blank=True, null=True, editable=False)
    logo_type = models.CharField(max_length=20, blank=True, editable=False)
    logo_version = models.PositiveIntegerField(default=0, editable=False)
    address = models.CharField("Dirección", max_length=200, blank=True)
    maps_url = models.URLField("Enlace al mapa", blank=True)
    whatsapp = models.CharField(
        "WhatsApp", max_length=20, blank=True,
        validators=[RegexValidator(r"^\+?[0-9 ]{8,20}$", "Número con lada, por ejemplo +52 55 1234 5678.")],
    )
    instagram = models.CharField("Instagram", max_length=30, blank=True, validators=[HANDLE])
    email = models.EmailField("Correo de contacto", blank=True)
    phone = models.CharField("Teléfono", max_length=30, blank=True)
    # Lo fija el panel central. Sin valor, el portal usa sus variables de entorno
    # y ofrece todos los módulos, como antes de enlazarse.
    modules = models.JSONField("Módulos contratados", null=True, blank=True, editable=False)
    timezone_name = models.CharField("Zona horaria", max_length=40, blank=True, editable=False)
    currency = models.CharField("Moneda", max_length=3, blank=True, editable=False)
    max_members = models.PositiveIntegerField(
        "Alumnos activos incluidos", null=True, blank=True, editable=False)
    max_staff = models.PositiveIntegerField(
        "Cuentas del equipo incluidas", null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "marca y contacto"
        verbose_name_plural = "marca y contacto"

    def __str__(self):
        return self.name

    @classmethod
    def current(cls):
        """El registro del estudio, sin cargar los bytes del logotipo."""
        studio = cls.objects.defer("logo").filter(pk=1).first()
        if studio is None:
            cls.objects.get_or_create(pk=1, defaults={"name": settings.STUDIO_NAME})
            studio = cls.objects.defer("logo").get(pk=1)
        return studio

    def has(self, module):
        """Si el estudio tiene contratado el módulo. Sin plan fijado, todos."""
        return self.modules is None or module in self.modules

    def features(self):
        from studio.modules import KEYS
        return {key: self.has(key) for key in KEYS}

    @property
    def currency_code(self):
        return self.currency or settings.STUDIO_CURRENCY

    @property
    def whatsapp_url(self):
        digits = "".join(ch for ch in self.whatsapp if ch.isdigit())
        return f"https://wa.me/{digits}" if digits else ""

    @property
    def instagram_url(self):
        return f"https://www.instagram.com/{self.instagram}/" if self.instagram else ""

    @property
    def accent_text(self):
        """Blanco o casi negro, el que contraste más con el acento."""
        r, g, b = (int(self.accent[i:i + 2], 16) / 255 for i in (1, 3, 5))

        def channel(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        luminance = 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
        return "#ffffff" if (1.05 / (luminance + 0.05)) >= ((luminance + 0.05) / 0.05) else "#1b1c1a"

    def signature(self):
        """Pie de los correos con el nombre y los datos de contacto."""
        lines = [self.name]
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


class CalendarFeed(models.Model):
    """Enlace secreto para suscribirse a las reservas y la agenda desde un calendario."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="calendar_feed"
    )
    token = models.CharField(max_length=64, unique=True)
    created = models.DateTimeField("Creado", auto_now_add=True)
    reset_count = models.PositiveIntegerField("Veces renovado", default=0)

    class Meta:
        verbose_name = "enlace de calendario"
        verbose_name_plural = "enlaces de calendario"

    def __str__(self):
        return f"Calendario de {self.user}"


class Message(models.Model):
    """Mensaje de recepción o de un coach a los inscritos de una clase o a una etiqueta."""

    AUDIENCES = [("clase", "Inscritos de una clase"), ("etiqueta", "Alumnos con una etiqueta")]
    ROLES = [("recepcion", "Recepción"), ("coach", "Coach")]

    audience = models.CharField("Destinatarios", max_length=10, choices=AUDIENCES)
    lesson = models.ForeignKey(
        Lesson, verbose_name="Clase", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="messages",
    )
    tag = models.ForeignKey(
        Tag, verbose_name="Etiqueta", null=True, blank=True, on_delete=models.SET_NULL,
    )
    audience_label = models.CharField("A quién", max_length=200)
    subject = models.CharField("Asunto", max_length=120)
    body = models.TextField("Mensaje", max_length=2000)
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Enviado por", null=True,
        on_delete=models.SET_NULL, related_name="messages_sent",
    )
    role = models.CharField("Desde", max_length=10, choices=ROLES, default="recepcion")
    created = models.DateTimeField("Enviado", default=timezone.now)

    class Meta:
        ordering = ["-created"]
        verbose_name = "mensaje"
        verbose_name_plural = "mensajes"

    def __str__(self):
        return f"{self.subject} · {self.audience_label}"


class MessageRecipient(models.Model):
    STATUSES = [
        ("enviado", "Enviado por correo"),
        ("sin_correo", "Sin correo: solo en el portal"),
        ("no_acepta", "No acepta novedades"),
    ]

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="recipients")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Alumno", on_delete=models.CASCADE,
        related_name="messages_received",
    )
    email = models.CharField("Correo", max_length=254, blank=True)
    status = models.CharField("Estado", max_length=12, choices=STATUSES)
    read_at = models.DateTimeField("Leído", null=True, blank=True)

    class Meta:
        ordering = ["user__first_name", "user__username"]
        constraints = [
            models.UniqueConstraint(fields=["message", "user"], name="un_destinatario_por_mensaje")
        ]
        verbose_name = "destinatario"
        verbose_name_plural = "destinatarios"

    def __str__(self):
        return f"{self.user} · {self.get_status_display()}"


class Spot(models.Model):
    """Un equipo (reformer, cama, lugar de mat) en el mapa de una sala."""

    room = models.CharField(
        "Sala", max_length=60, help_text="Escríbela igual que en las clases, por ejemplo «Sala 1».",
    )
    label = models.CharField("Nombre", max_length=12, help_text="Lo que ve el alumno, por ejemplo R1.")
    kind = models.CharField("Tipo", max_length=40, default="Reformer")
    row = models.PositiveSmallIntegerField(
        "Fila", default=1, validators=[MinValueValidator(1)],
        help_text="1 es la fila más cercana al coach.",
    )
    column = models.PositiveSmallIntegerField("Columna", default=1, validators=[MinValueValidator(1)])
    active = models.BooleanField("Disponible", default=True, help_text="Desmárcalo si está en reparación.")

    class Meta:
        ordering = ["room", "row", "column"]
        constraints = [
            models.UniqueConstraint(fields=["room", "label"], name="nombre_de_equipo_unico"),
            models.UniqueConstraint(fields=["room", "row", "column"], name="un_equipo_por_posicion"),
        ]
        verbose_name = "equipo"
        verbose_name_plural = "mapa de equipos"

    def __str__(self):
        return f"{self.label} · {self.room}"


class AccessCode(models.Model):
    """Código corto que el alumno muestra en recepción o al coach para registrar su llegada."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="access_code"
    )
    code = models.CharField("Código", max_length=6, unique=True)
    expires = models.DateTimeField("Vence")

    class Meta:
        verbose_name = "código de acceso"
        verbose_name_plural = "códigos de acceso"

    def __str__(self):
        return f"{self.user} · {self.code}"


class CheckIn(models.Model):
    """Llegada registrada de un alumno a una clase."""

    METHODS = [
        ("codigo", "Código del alumno"),
        ("recepcion", "Marcado en recepción"),
        ("coach", "Marcado por el coach"),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="check_ins"
    )
    booking = models.OneToOneField(
        Booking, on_delete=models.PROTECT, related_name="check_in"
    )
    created = models.DateTimeField("Llegó", auto_now_add=True)
    method = models.CharField("Cómo", max_length=12, choices=METHODS, default="codigo")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Registró", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        ordering = ["-created"]
        verbose_name = "llegada"
        verbose_name_plural = "llegadas"

    def __str__(self):
        return f"{self.user} · {self.booking.lesson}"


class Membership(models.Model):
    """Un paquete que se renueva cada ciclo. El cobro de cada ciclo es una venta
    pendiente que recepción registra como pagada; no hay cargo automático."""

    STATUSES = [("activa", "Activa"), ("baja", "Dada de baja")]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Alumno", on_delete=models.CASCADE,
        related_name="memberships",
    )
    package = models.ForeignKey(Package, verbose_name="Membresía", on_delete=models.PROTECT)
    status = models.CharField("Estado", max_length=10, choices=STATUSES, default="activa")
    current = models.ForeignKey(
        "Purchase", verbose_name="Ciclo actual", null=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    renewal = models.ForeignKey(
        "Purchase", verbose_name="Renovación por pagar", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    cancel_at_end = models.BooleanField("Termina al final del ciclo", default=False)
    paused_from = models.DateTimeField("Pausa desde", null=True, blank=True)
    paused_until = models.DateTimeField("Pausa hasta", null=True, blank=True)
    created = models.DateTimeField("Alta", auto_now_add=True)
    ended = models.DateTimeField("Baja", null=True, blank=True)

    class Meta:
        ordering = ["status", "-created"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "package"], condition=models.Q(status="activa"),
                name="una_membresia_activa_por_paquete",
            )
        ]
        verbose_name = "membresía"
        verbose_name_plural = "membresías"

    def __str__(self):
        return f"{self.package} · {self.user}"

    @property
    def cycle_end(self):
        return self.current.expires if self.current_id else None

    def paused(self, now=None):
        now = now or timezone.now()
        return bool(self.paused_until and self.paused_until > now)

    def state(self, now=None):
        now = now or timezone.now()
        if self.status == "baja":
            return "Dada de baja"
        if self.paused(now):
            start = "En pausa" if self.paused_from <= now else "Pausa programada"
            return f"{start} hasta el {timezone.localtime(self.paused_until):%d/%m}"
        if self.cancel_at_end:
            return "Termina al final del ciclo"
        if self.renewal_id:
            return "Renovación por pagar"
        return "Activa"


class Notice(models.Model):
    """Aviso que el portal guarda para cada persona, además del correo."""

    KINDS = [
        ("general", "Reservas y cuenta"),
        ("recordatorio", "Recordatorio"),
        ("aviso", "Vencimiento o renovación"),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notices"
    )
    kind = models.CharField("Tipo", max_length=15, choices=KINDS, default="general")
    subject = models.CharField("Asunto", max_length=150)
    body = models.TextField("Texto")
    created = models.DateTimeField("Fecha", default=timezone.now)
    read_at = models.DateTimeField("Leído", null=True, blank=True)
    emailed = models.BooleanField("Enviado por correo", default=False)

    class Meta:
        ordering = ["-created", "-pk"]
        indexes = [models.Index(fields=["user", "read_at"])]
        verbose_name = "aviso"
        verbose_name_plural = "avisos"

    def __str__(self):
        return f"{self.subject} · {self.user}"
