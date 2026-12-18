"""Módulos que se contratan por estudio. Lo comparten el panel central y el portal."""

MODULES = [
    ("citas", "Citas individuales"),
    ("paquetes", "Paquetes y membresías"),
    ("pago_en_linea", "Pago en línea"),
    ("mapa_equipos", "Elección de reformer"),
    ("mensajes", "Mensajes"),
    ("interesados", "Interesados y clase de prueba"),
    ("nomina", "Nómina de coaches"),
    ("reportes", "Reportes"),
    ("widget", "Agenda embebida"),
    ("acceso", "Check-in con código"),
]
KEYS = [key for key, _ in MODULES]
