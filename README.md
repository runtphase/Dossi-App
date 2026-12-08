# Estudio de pilates

Portal de marca blanca en Django. Los alumnos consultan la agenda, crean una cuenta y reservan con créditos. Recepción publica clases, asigna saldo y registra asistencia. Cada cliente tiene un servicio y un volumen independientes.

## Desarrollo local en Windows

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py demo
.\.venv\Scripts\python manage.py createsuperuser
.\.venv\Scripts\python manage.py runserver
```

Abrir http://127.0.0.1:8000/. En /recepcion/ el administrador gestiona clases, cuentas y créditos. Las cuentas registradas empiezan con saldo cero. En /equipo/ el personal autorizado consulta la agenda y pasa asistencia. El comando demo es opcional y se puede repetir. Para ejecutar las pruebas, usar `python manage.py test` con el entorno virtual activo.

## Preparación para Railway

El servicio del piloto sigue la rama `main`. Cada push inicia la construcción del Dockerfile. La imagen comprueba las migraciones pendientes y ejecuta las pruebas antes de publicarse. Al arrancar, el servicio aplica las migraciones en el volumen, recoge los archivos estáticos y Railway comprueba `/health/`. Los demás estudios pueden usar la misma rama con sus propios servicios y volúmenes.

1. Al habilitar el entorno, elegir este repositorio como fuente de un servicio con el Dockerfile de la raíz. Usar una réplica con un volumen persistente montado en /data. La aplicación usa RAILWAY_VOLUME_MOUNT_PATH y aplica las migraciones al iniciar.
2. Configurar SECRET_KEY con un secreto aleatorio de al menos 40 caracteres mediante las variables privadas del servicio. Definir STUDIO_NAME y STUDIO_TIMEZONE (zona IANA). El puerto se toma de PORT.
3. Configurar la ruta de salud /health/. Generar un dominio HTTPS. El host de Railway se admite mediante RAILWAY_PUBLIC_DOMAIN. Para un dominio personalizado, añadirlo a ALLOWED_HOSTS (hosts separados por comas).
4. En la consola del servicio, ejecutar `python manage.py createsuperuser`. El administrador puede dar permisos de gestión de clases, reservas y saldos a las cuentas de personal. Programar copias del volumen desde Railway y probar su restauración antes de operar con alumnos.
5. Para un segundo estudio, repetir con otro servicio, volumen, secreto, dominio y nombre. La base SQLite serializa las escrituras de reservas y créditos. Esta configuración requiere una sola réplica por estudio.

[Dockerfile en Railway](https://docs.railway.com/builds/dockerfiles) · [Volúmenes persistentes](https://docs.railway.com/volumes)

## Alcance del primer corte

La vista del coach está en `/coach/`. Para habilitarla, asigna la cuenta correspondiente a sus clases en recepción. El plan de administración central y la configuración de pagos están en [Operación de la plataforma](docs/specs/2026-12-08-operacion-marca-blanca.md).

### Vistas locales de muestra

Desde la raíz y con el entorno virtual activo, ejecutar `python -m preview.run seed`. Iniciar en terminales separadas `python -m preview.run alumno`, `python -m preview.run coach`, `python -m preview.run recepcion` y `python -m preview.run plataforma`. Abrir respectivamente los puertos 8131 en `/`, 8132 en `/coach/`, 8133 en `/equipo/` y 8134 en `/` de 127.0.0.1. Los tres primeros comparten una base local de muestra y el cuarto presenta un directorio ficticio. La imagen Docker incluye únicamente la aplicación del estudio.

La cancelación devuelve un crédito hasta seis horas antes de la clase. La agenda muestra los próximos siete días en la zona horaria del estudio. Los pagos en línea, la lista de espera, los correos transaccionales y las membresías quedan para la siguiente etapa. Los mockups y los requisitos están en docs/.
