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

## Programación de clases y citas

Recepción configura todo desde `/recepcion/`. El detalle funcional está en [Programación de clases y citas](docs/specs/2026-12-14-programacion-clases-citas.md).

- **Reglas de reserva**: cuándo abre y cierra la reserva, horas para cancelar clases y citas sin perder créditos, tamaño de la lista de espera e intervalo entre horarios de citas. Los valores por defecto son 14 días, 0 minutos, 6 horas, 24 horas, 5 lugares y 30 minutos.
- **Clases recurrentes**: días de la semana, hora y fechas de inicio y fin. Al guardar, se crean las clases futuras. Los cambios en la serie se aplican a las fechas no modificadas individualmente. Si una clase tiene reservas y sale de la serie, se mantiene y se emite un aviso.
- **Clases sueltas**: se rechazan los choques de sala o de coach con clases y citas. La acción «Cancelar clases» devuelve los créditos y avisa a los inscritos. Si cambia el horario, el coach, la sala o la duración, se avisa por correo.
- **Lista de espera**: si la clase está llena, el alumno se apunta sin costo. Si se libera un lugar, se inscribe al primero que tenga saldo o pase vigente, se cobra 1 crédito o el pase y se le avisa.
- **Citas individuales**: se definen servicios con duración, créditos y coaches, y la disponibilidad semanal de cada coach. El alumno elige servicio, coach, día y hora en `/citas/`. Solo se muestran los horarios libres, sin clases ni otras citas.
- **Widget**: `/widget/` muestra la agenda en vivo para insertarla con un iframe en la web del estudio. El código se copia desde `/equipo/`.
- **Recordatorios**: se envían a cada alumno antes de su clase o cita, por defecto 24 horas antes, con el horario vigente, la política de cancelación y el enlace en línea si lo hay. Si la reserva se hace dentro de ese plazo, la confirmación sustituye al recordatorio. Si cambia el horario, se vuelve a enviar. El servidor revisa los pendientes, y también los paquetes vencidos y por vencer, cada `REMINDER_INTERVAL_SECONDS` (300 por defecto; 0 lo desactiva). También se pueden enviar con `python manage.py recordatorios`.
- **Inasistencias**: el coach (el día de la clase) y recepción (hasta 14 días atrás) marcan «Asistió» o «No se presentó». Una inasistencia descuenta los créditos adicionales configurados, avisa al alumno y cuenta para el bloqueo: por defecto, 3 inasistencias en 30 días bloquean nuevas reservas y la lista de espera durante 7 días. «Deshacer» o la acción «Condonar» en Recepción › Inasistencias devuelve lo cobrado y registra quién lo hizo. En Saldos se ven las asistencias, las inasistencias vigentes y el bloqueo de cada alumno.
- **Movimientos de créditos**: cada cargo, devolución, penalización, condonación y ajuste queda registrado con autor, motivo y saldo resultante. En Recepción › Saldos el saldo no se edita a mano: se registra un ajuste positivo o negativo con motivo obligatorio, y la ficha muestra los últimos movimientos. El alumno consulta su historial en «Mis reservas › Ver movimientos». Al migrar, cada saldo existente queda como «Saldo inicial».
- **CRM de alumnos**: en `/equipo/alumnos/` recepción busca por nombre, usuario, correo, teléfono o etiqueta. La ficha reúne contacto, etiquetas, observaciones para el coach, notas internas con autor y fecha, saldo y movimientos, próximas reservas, historial con asistencias e inasistencias, y bloqueo. Desde la ficha recepción inscribe en clases y agenda citas con el mismo cupo que la web, aunque la reserva no esté abierta o el alumno esté bloqueado, nunca por encima del cupo ni sin saldo. También cancela con o sin devolución y ajusta créditos con motivo. El coach ve en su lista las observaciones, las etiquetas y las notas marcadas como visibles para coaches. Permisos: ver y cambiar fichas de alumnos, añadir notas internas, cambiar reservas, citas y saldos.
- **Cuenta del alumno**: en `/cuenta/` el alumno edita nombre, correo, teléfono, contacto de emergencia y lesiones o cuidados para su coach, ve su historial con asistencias y cambia su contraseña. Desde la pantalla de entrada puede recuperarla por correo con un enlace de un solo uso.
- **Consentimiento**: en Reglas de reserva › Consentimiento el estudio escribe su texto. El alumno lo acepta al registrarse o antes de su primera reserva o cita, y se guardan la fecha y el texto aceptado. Si el estudio cambia el texto, se pide de nuevo. Recepción ve el estado en la ficha y puede inscribir aunque esté pendiente; el coach ve «Consentimiento sin firmar» en su lista.
- **Cambio de horario**: en «Mis reservas › Cambiar de horario» el alumno pasa su reserva a otra clase con lugar y reserva abierta, en un solo paso y mientras aún podría cancelar sin perder el crédito. El crédito se devuelve y se cobra en la clase nueva en la misma operación; con pase ilimitado la nueva clase debe estar dentro de su vigencia o se cobra 1 crédito. Si la clase nueva se llena o no alcanza el saldo, no cambia nada y conserva la reserva original. El lugar liberado pasa a la lista de espera. Recepción cambia reservas desde la ficha del alumno hasta que empiece la clase, aunque esté fuera de plazo. El coach ve «Cambió de horario» junto al alumno y la ficha muestra de dónde viene cada reserva y a dónde se cambió.
- **Suplencias**: en «Mis clases» el coach pide suplente para una clase futura, con motivo opcional. Se avisa por correo a los coaches habilitados para suplencias y libres a esa hora, que la ven en «Suplencias disponibles». El primero que la toma queda como coach de la clase y los inscritos reciben el aviso del cambio; el titular recibe la confirmación. El titular puede retirar la solicitud mientras nadie la tome. Recepción ve las suplencias sin cubrir en `/equipo/` y puede asignar a otro coach desde la clase, lo que cierra la solicitud. El alumno ve «suplente de …» en la clase y en sus reservas.
- **Nómina de coaches**: en Recepción › Coaches se registra a cada coach con su pago por clase, por alumno inscrito que no faltó y por cita, y si cubre suplencias. `/equipo/nomina/` muestra la liquidación del mes o del periodo elegido según quién impartió cada sesión, con detalle y exportación CSV. Se calcula con las tarifas vigentes. El coach consulta sus clases impartidas y su liquidación en «Mis clases › Mi liquidación». Permiso: ver coaches.
- **Reportes**: `/equipo/reportes/` muestra para el mes o el periodo elegido la ocupación por clase, coach y franja horaria, las asistencias e inasistencias de las clases ya impartidas, las altas y las ventas por paquete y método de pago. A la fecha de hoy lista los alumnos sin visitas en 30 días y sin reservas próximas, y los paquetes por vencer. Cada sección se descarga en CSV. El coach ve la ocupación y la asistencia de sus clases en «Mis clases › Mis números» y el alumno ve sus clases del mes y en total en «Mi cuenta». Permiso: ver reservas.
- **Paquetes y membresías**: en Recepción › Paquetes se publica el catálogo: paquetes de créditos con precio y vigencia en días (0 no vence) o pases ilimitados por periodo, que cubren las clases grupales sin descontar créditos. Recepción registra la venta desde la ficha del alumno con método de pago (efectivo, tarjeta, transferencia o cortesía), referencia obligatoria con tarjeta o transferencia, y fecha de inicio opcional. Los créditos de cada venta vencen con ella: los cargos salen primero del paquete que vence antes y las devoluciones vuelven al paquete del que salieron, o al saldo sin vencimiento si ese paquete ya venció. Al vencer, lo que queda se retira con un movimiento «Vencimiento de paquete». Una venta sin usar se anula desde la ficha o en Recepción › Ventas. El alumno ve el catálogo en `/paquetes/`, sus paquetes vigentes y vencimientos en «Mis reservas» y sus compras en «Ver movimientos», y recibe un correo antes del vencimiento (7 días por defecto, en Reglas de reserva › Recordatorios). El coach ve en su lista a quién le quedan cero créditos o se le vence todo en 3 días, y qué alumnos vienen con pase. Moneda: `STUDIO_CURRENCY` (MXN por defecto). Permisos: ver, añadir y cambiar paquetes y ventas.
- **Pago en línea**: con `MERCADOPAGO_ACCESS_TOKEN` el catálogo ofrece «Comprar en línea» con Checkout Pro de Mercado Pago. La venta queda pendiente hasta que el aviso de Mercado Pago llega a `/pagos/mercadopago/` o el alumno vuelve del checkout; en ambos casos se consulta el pago a la API y solo se acredita si está aprobado, con el mismo importe y moneda. Sin el token, el catálogo indica que se compra en recepción.
- **Correos**: sin `EMAIL_HOST` se escriben en la consola. En producción, definir `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` y `DEFAULT_FROM_EMAIL`. Las cuentas nuevas piden correo al registrarse.

Los mockups y los requisitos están en docs/; lo pendiente está en [docs/specs/backlog.md](docs/specs/backlog.md).
