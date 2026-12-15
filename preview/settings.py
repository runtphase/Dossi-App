"""Local previews only. This package is excluded from the production image."""

import os

ROLE = os.getenv("PILATES_PREVIEW_ROLE", "alumno")
if ROLE == "plataforma":
    from plataforma.settings import *
else:
    from studio.settings import *
from studio.signing import derive_key

if PRODUCTION:
    raise ImproperlyConfigured("Las vistas de muestra requieren un entorno local.")

DEMO_MASTER_KEY = "local-master-key"
if ROLE == "plataforma":
    DATABASES["default"]["NAME"] = BASE_DIR / "data" / "plataforma-demo.sqlite3"
    PLATFORM_MASTER_KEY = DEMO_MASTER_KEY
else:
    DATABASES["default"]["NAME"] = BASE_DIR / "data" / "roles-demo.sqlite3"
    # El estudio de muestra queda enlazado con la ficha «centro» del panel de muestra.
    PLATFORM_KEY = derive_key(DEMO_MASTER_KEY, "centro", 1)
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
TIME_ZONE = "Europe/Berlin"
SESSION_COOKIE_NAME = f"preview_session_{ROLE}"
CSRF_COOKIE_NAME = f"preview_csrf_{ROLE}"
MIDDLEWARE.append("preview.local.DemoIdentity")
TEMPLATES[0]["OPTIONS"]["context_processors"].append("preview.local.label")
