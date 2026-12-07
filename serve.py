import os
import django
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from waitress import serve

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "studio.settings")
    django.setup()
    call_command("migrate", interactive=False)
    call_command("collectstatic", interactive=False, verbosity=0)
    application = get_wsgi_application()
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
