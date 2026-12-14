from datetime import timedelta
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator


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

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "lesson"], name="one_booking")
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
