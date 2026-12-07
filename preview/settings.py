"""Local previews only. This package is excluded from the production image."""

from studio.settings import *

if PRODUCTION:
    raise ImproperlyConfigured("Las vistas de muestra requieren un entorno local.")

DATABASES["default"]["NAME"] = BASE_DIR / "data" / "roles-demo.sqlite3"
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
TIME_ZONE = "Europe/Berlin"
ROLE = os.getenv("PILATES_PREVIEW_ROLE", "alumno")
SESSION_COOKIE_NAME = f"preview_session_{ROLE}"
CSRF_COOKIE_NAME = f"preview_csrf_{ROLE}"
MIDDLEWARE.append("preview.local.DemoIdentity")
TEMPLATES[0]["DIRS"] = [BASE_DIR / "preview" / "templates"]
TEMPLATES[0]["OPTIONS"]["context_processors"].append("preview.local.label")
if ROLE == "plataforma":
    ROOT_URLCONF = "preview.platform"
