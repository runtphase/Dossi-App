import os
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "Crea el administrador inicial con ADMIN_USERNAME y ADMIN_PASSWORD (y ADMIN_EMAIL "
        "opcional). Si la cuenta ya existe no la modifica: nunca cambia una contraseña. "
        "Sin esas variables no hace nada. Se ejecuta en cada arranque."
    )

    def handle(self, **options):
        username = os.getenv("ADMIN_USERNAME", "").strip()
        password = os.getenv("ADMIN_PASSWORD", "")
        if not username or not password:
            return
        users = get_user_model().objects
        if users.filter(username=username).exists():
            self.stdout.write(f"El administrador {username} ya existe; no se modifica.")
            return
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError("ADMIN_PASSWORD no es válida: " + " ".join(error.messages))
        users.create_superuser(username, os.getenv("ADMIN_EMAIL", "").strip(), password)
        self.stdout.write(f"Administrador {username} creado. Quita ADMIN_PASSWORD de las variables.")
