import logging
import os
import threading
import time
import django
import django.apps
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from waitress import serve


def reminders(interval):
    """Envía recordatorios, vence paquetes y avisa de vencimientos periódicamente. El estudio usa una sola réplica, y cada
    envío queda marcado en la base, así que un reinicio no duplica avisos."""
    from django.db import close_old_connections
    from classes.packages import housekeeping
    from classes.features import activate_studio_timezone
    from classes.scheduling import send_reminders

    while True:
        try:
            activate_studio_timezone()
            send_reminders()
        except Exception:
            logging.exception("Fallo al enviar recordatorios")
        try:
            housekeeping()
        except Exception:
            logging.exception("Fallo al vencer paquetes")
        finally:
            close_old_connections()
        time.sleep(interval)


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "studio.settings")
    django.setup()
    call_command("migrate", interactive=False)
    try:
        call_command("crear_admin")
    except Exception:
        logging.exception("No se pudo crear el administrador inicial")
    call_command("collectstatic", interactive=False, verbosity=0)
    application = get_wsgi_application()
    interval = int(os.getenv("REMINDER_INTERVAL_SECONDS", "300"))
    # El panel central (plataforma.settings) no tiene clases ni recordatorios.
    if interval > 0 and django.apps.apps.is_installed("classes"):
        threading.Thread(target=reminders, args=(interval,), daemon=True).start()
    proxy = (
        {"trusted_proxy": "*", "trusted_proxy_headers": {"x-forwarded-proto"}}
        if os.getenv("RAILWAY_ENVIRONMENT")
        else {}
    )
    serve(
        application,
        host=os.getenv("BIND_HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        **proxy
    )
