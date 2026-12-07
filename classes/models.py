from django.conf import settings
from django.db import models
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

    class Meta:
        ordering = ["starts"]
        verbose_name = "clase"

    def __str__(self):
        return self.title


class Wallet(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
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

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "lesson"], name="one_booking")
        ]
        verbose_name = "reserva"
