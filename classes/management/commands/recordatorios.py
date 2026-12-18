from django.core.management.base import BaseCommand
from classes.packages import housekeeping
from classes.scheduling import send_reminders


class Command(BaseCommand):
    help = (
        "Envía los recordatorios de clases y citas que estén dentro del plazo, "
        "retira los créditos de paquetes vencidos avisa de los que están por vencer y genera las renovaciones de membresías."
    )

    def handle(self, **options):
        self.stdout.write(f"Recordatorios enviados: {send_reminders()}")
        users, notices, (renewals, ended) = housekeeping()
        self.stdout.write(f"Alumnos con paquetes vencidos: {users}")
        self.stdout.write(f"Avisos de vencimiento: {notices}")
        self.stdout.write(f"Renovaciones de membresía generadas: {renewals}")
        self.stdout.write(f"Membresías dadas de baja: {ended}")
