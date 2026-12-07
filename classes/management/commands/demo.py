from datetime import datetime, time, timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from classes.models import Lesson


class Command(BaseCommand):
    help = "Crea siete días de clases de muestra sin crear cuentas."

    @transaction.atomic
    def handle(self, **options):
        for offset in range(7):
            day = timezone.localdate() + timedelta(days=offset)
            for hour, title, coach, mode, capacity in [
                (9, "Reformer esencial", "Ana Ruiz", "reformer", 6),
                (11, "Mat suave", "Luis Vega", "mat", 10),
                (18, "Reformer flow", "Ana Ruiz", "reformer", 6),
            ]:
                Lesson.objects.get_or_create(
                    title=title,
                    starts=timezone.make_aware(datetime.combine(day, time(hour))),
                    defaults={
                        "coach": coach,
                        "mode": mode,
                        "room": "Sala 1",
                        "capacity": capacity,
                    },
                )
        self.stdout.write("Agenda de muestra preparada.")
