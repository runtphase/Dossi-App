from django.core.management.base import BaseCommand
from classes.packages import housekeeping
from classes.scheduling import send_reminders


class Command(BaseCommand):
    help = (
        "Envía los recordatorios de clases y citas que estén dentro del plazo, "
        "retira los créditos de paquetes vencidos y avisa de los que están por vencer."
    )

    def handle(self, **options):
        self.stdout.write(f"Recordatorios enviados: {send_reminders()}")
        users, notices = housekeeping()
        self.stdout.write(f"Alumnos con paquetes vencidos: {users}")
        self.stdout.write(f"Avisos de vencimiento: {notices}")
