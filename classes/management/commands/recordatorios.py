from django.core.management.base import BaseCommand
from classes.scheduling import send_reminders


class Command(BaseCommand):
    help = "Envía los recordatorios de clases y citas que estén dentro del plazo."

    def handle(self, **options):
        self.stdout.write(f"Recordatorios enviados: {send_reminders()}")
