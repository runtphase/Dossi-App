"""Panel central de la plataforma: servicio, base de datos y cuentas propias.

Se arranca con DJANGO_SETTINGS_MODULE=plataforma.settings. No guarda datos de
alumnos: solo la ficha operativa y la marca de cada estudio."""

from studio.settings import *

INSTALLED_APPS = [app for app in INSTALLED_APPS if app != "classes"] + ["plataforma"]
ROOT_URLCONF = "plataforma.urls"
MIDDLEWARE = [name for name in MIDDLEWARE if not name.startswith("classes.")]
DATABASES["default"]["NAME"] = DATA_DIR / "plataforma.sqlite3"
TEMPLATES[0]["OPTIONS"]["context_processors"] = [
    name for name in TEMPLATES[0]["OPTIONS"]["context_processors"] if name != "classes.views.brand"
]
STATICFILES_DIRS = [BASE_DIR / "classes" / "static"]
TIME_ZONE = os.getenv("PLATFORM_TIMEZONE", "America/Mexico_City")
LOGIN_URL = "/entrar/"
LOGIN_REDIRECT_URL = LOGOUT_REDIRECT_URL = "/"
# Clave maestra de la que se deriva la clave de enlace de cada estudio.
PLATFORM_MASTER_KEY = os.getenv("PLATFORM_MASTER_KEY", "" if PRODUCTION else "local-master-key")
if PRODUCTION and len(PLATFORM_MASTER_KEY) < 40:
    raise ImproperlyConfigured("Configura PLATFORM_MASTER_KEY con al menos 40 caracteres.")
