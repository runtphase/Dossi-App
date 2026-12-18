# Backlog de la app de reservas

Fecha: 14 de diciembre de 2026. Cada entrega cubre las tres vistas: **alumno**, **coach** (quien crea o imparte la sesión) y **CRM del estudio** (recepción y administración). Se implementa en orden, con pruebas, y se publica en `main`. Railway construye y despliega `main` solo si pasan las pruebas y las migraciones.

## Investigación

Funciones que el mercado considera imprescindibles en 2026 para estudios de pilates y boutique:

- **Aforo y formatos:** aforo por equipo (reformers), clases grupales y sesiones privadas o en pareja en el mismo sistema, lista de espera automática. [Recess](https://www.recess.tv/blog-posts/pilates-studio-booking-software-2026-capacity-first) · [pilatesstudiosoftware.com](https://pilatesstudiosoftware.com/guides/features-of-pilates-studio-software/)
- **Autoservicio del alumno:** reserva web adaptada al celular y con la marca del estudio, sin descargar app. Pago y consentimiento digital antes de la primera visita. [Mindbody](https://www.mindbodyonline.com/business/education/blog/choose-right-software-pilates-studio) · [WellnessLiving](https://www.wellnessliving.com/blog/pilates-booking-software-how-to-streamline-your-scheduling/)
- **CRM:** ficha por alumno con historial de asistencia, notas internas fechadas y firmadas por quien las escribe, etiquetas y segmentos, embudo de interesados con siguiente acción, y alertas de abandono y renovación. [Zipper](https://www.joinzipper.com/features/crm) · [StudioGrowth](https://studiogrowth.com/features/fitness-crm/) · [Gleantap](https://gleantap.com/crm-for-fitness-studios-what-to-use-when-your-members-demand-more/)
- **Coach:** agenda y lista de alumnos actualizadas, solicitudes de suplencia dirigidas a coaches aprobados (la primera aceptación se queda la clase), tarifas por clase y por alumno, y nómina según quién impartió realmente. [Arketa](https://www.arketa.com/features/staff-management) · [Arketa · suplencias](https://help.arketa.com/team/scheduling/subbing) · [Momence](https://help.momence.com/en/articles/12030073-staff-accounts-teachers-faq-s) · [Mindbody](https://www.mindbodyonline.com/business/staff-management)
- **Retención:** recordatorios para reducir inasistencias, reportes de ocupación, abandono y retención por coach. [Nexibook](https://nexibookapp.com/en/blog/complete-guide-pilates-studio-software-2026/) · [Newage](https://newagesysit.com/blog/fitness-crm-must-have-features-for-us-gyms-personal-trainers-studio-owners/)

## Hecho

- [x] Agenda, reserva con créditos y cancelación con plazo.
- [x] Clases recurrentes, choques de sala y coach, cancelación por el estudio con devolución.
- [x] Lista de espera automática y ventana de reserva.
- [x] Citas 1:1 con disponibilidad por coach.
- [x] Recordatorios, inasistencias con penalización y bloqueo.
- [x] Widget embebible y correos transaccionales.

## Pendiente, en orden

1. [x] **Movimientos de créditos.** Registro inmutable de cada cargo, devolución, compra y ajuste: quién lo hizo, motivo y saldo resultante. Recepción ajusta saldos con motivo obligatorio y el alumno ve su historial. *Coach: sin cambios, no gestiona saldos.*
2. [x] **Ficha del alumno (CRM).** `/equipo/alumnos/`: búsqueda, ficha con contacto, etiquetas, notas internas con autor y fecha, observaciones físicas, historial de reservas, citas, inasistencias y movimientos. Desde la ficha recepción inscribe al alumno en una clase o cita, con el mismo inventario que la web. El coach ve las observaciones y las notas de los inscritos en sus clases. *Alumno: recibe por correo las inscripciones, citas y cancelaciones que hace recepción, y las ve en Mis reservas.*
3. [x] **Perfil del alumno.** Editar nombre, correo y teléfono. Recuperar la contraseña por correo. Historial de clases pasadas. Consentimiento y deslinde configurables por el estudio, aceptados antes de la primera reserva y guardados con fecha. *Coach: ve los consentimientos sin firmar y las observaciones que escribe el alumno. CRM: edita el texto, ve la fecha de aceptación y puede inscribir aunque falte.*
4. [x] **Paquetes y membresías.** Catálogo con créditos, precio y vigencia, o pase ilimitado por periodo. Recepción registra la venta con método de pago y referencia. Los créditos vencen y se consume primero lo que vence antes. El alumno ve el catálogo, sus compras y sus vencimientos, y recibe aviso antes de que venzan. El pago en línea queda preparado para conectar Mercado Pago. *Coach: ve qué alumnos vienen con pase y a quién se le acaban los créditos o se le vence todo en 3 días. Pago en línea: Checkout Pro de Mercado Pago con `MERCADOPAGO_ACCESS_TOKEN`; sin probar contra la cuenta real del estudio.*
5. [x] **Cambio de horario.** El alumno cambia una reserva a otra clase con lugar en un solo paso y sin perder el crédito. Si falla, conserva la reserva original. *Plazo: el mismo que para cancelar sin perder el crédito; fuera de plazo lo hace recepción. Coach: ve quién llegó por cambio de horario. CRM: cambia desde la ficha y ve el origen y el destino de cada reserva.*
6. [x] **Suplencias y nómina del coach.** El coach pide suplente y se avisa a los coaches habilitados; el primero que acepta se queda la clase y los alumnos reciben el aviso del cambio. Recepción configura la tarifa por clase y por alumno y ve la nómina del periodo según quién impartió. El coach ve sus clases impartidas y su liquidación. *Alumno: ve «suplente de …» en la clase y recibe el aviso del cambio de coach. La nómina se calcula con las tarifas vigentes, sin historial de tarifas.*
7. [x] **Reportes del estudio.** Ocupación por clase, coach y franja horaria, asistencias e inasistencias, altas, ventas, alumnos sin visitas en 30 días y paquetes por vencer. Exportación CSV. *Coach: «Mis números» con ocupación y asistencia de sus clases. Alumno: clases del mes, total y clase más frecuente en «Mi cuenta».*
8. [x] **Interesados y clase de prueba.** Formulario público de clase de prueba. Embudo con estado y siguiente acción en recepción. Conversión a alumno al registrarse con el mismo correo. *Recepción agenda la prueba creando la cuenta y, si quiere, regalando el crédito. Coach: ve «Clase de prueba» junto al alumno. También convierte la primera compra de paquete.*
9. [x] **Marca y contacto del estudio.** Nombre, color de acento, logotipo, dirección, WhatsApp e Instagram editables desde recepción, sin variables de entorno. Se reflejan en el portal y en los correos. *Recepción: `/equipo/marca/` con vista previa del botón y del pie de correo; también en la administración. Alumno: cabecera con logotipo o nombre, color en botones y selección, pie con dirección, mapa, WhatsApp, Instagram y correo, también en la agenda embebida. Coach: ve la misma marca; no tiene nada que configurar. `STUDIO_NAME` solo da el nombre inicial. Logotipo PNG, JPG o WebP de hasta 300 KB, comprobado por su contenido; sin SVG.*
10. [x] **Calendario.** Archivo `.ics` y enlace de suscripción para las reservas del alumno y la agenda del coach. *Alumno: «Añadir a mi calendario» por clase o cita y enlace personal de suscripción en `/cuenta/calendario/`. Coach: el mismo enlace incluye las clases que imparte (con ocupación) y las citas que da. Recepción: suscripción a la agenda completa del estudio (60 días) con permiso para ver clases; anula el enlace de un alumno desde su ficha. El enlace es secreto y se renueva; los eventos no muestran nombres de otros alumnos.*
11. [x] **Mensajes.** Recepción escribe a los inscritos de una clase o a una etiqueta. Queda registro del envío. *Recepción: `/equipo/mensajes/` con historial, detalle por destinatario (enviado, sin correo, no acepta novedades, leído) y accesos desde la clase y desde Alumnos filtrado por etiqueta; la ficha muestra los mensajes recibidos. Coach: escribe a los inscritos de sus clases desde hoy en adelante (o de ayer) y ve los mensajes enviados a esa clase. Alumno: «Mensajes» en el portal con aviso de no leídos y correo con respuesta al correo del estudio; puede desactivar las novedades (mensajes por etiqueta) en Mi cuenta; los avisos de sus clases llegan siempre.*
12. [x] **Elección de reformer.** Mapa de equipos por sala. El alumno elige su máquina y el coach ve quién está en cada una. *Alumno: en el detalle de la clase reservada toca un equipo libre (o lo quita) hasta que empieza; ve los demás como «Ocupado», sin nombres, y en Mis reservas ve su equipo o el aviso para elegirlo. Coach: mapa con el nombre en cada equipo y quién no tiene equipo. Recepción: el mismo mapa en la agenda y un selector por alumno (también durante la clase, con aviso por correo); `/equipo/equipos/` crea la cuadrícula de una sala y la administración mueve, renombra o pone en reparación cada equipo. Salas sin mapa funcionan igual que antes. Un equipo no puede tener dos alumnos activos en la misma clase (restricción en la base).*

## Siguiente etapa: app genérica de gimnasios

El inventario de funciones de referencia (Fitpass, TotalPass, Wellhub y proveedores de app marca blanca), lo que falta en backend y frontend, y las decisiones abiertas están en [Referencias de mercado para la app de gimnasios marca blanca](2026-12-18-referencias-app-gimnasios.md). Nada de ese documento está en este backlog hasta que se decida su orden.

## Reglas de cada entrega

- Pruebas nuevas para el flujo principal y los permisos de cada vista. `python manage.py test` y `makemigrations --check` en verde antes de publicar.
- Migraciones que no borren datos existentes.
- Revisión visual en las vistas locales de alumno, coach y recepción.
- README y este backlog actualizados en el mismo commit.
