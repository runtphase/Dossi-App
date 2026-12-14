# Programación de clases y citas

Referencia analizada: la página de función «Programación de clases y citas» de Fitune (14 de diciembre de 2026). No se pudo abrir la página desde el entorno de trabajo. Las capacidades se reconstruyeron a partir de los resultados de búsqueda de esa página y de su centro de ayuda. Se replicó el comportamiento, no los textos ni el diseño, con la identidad de Dossi.

| Capacidad de la referencia | Implementación en Dossi | Dónde |
| --- | --- | --- |
| Clases recurrentes con patrones semanales y fechas futuras generadas | Serie con días, hora y rango de hasta un año. Al guardarla se crean, actualizan o retiran las fechas futuras. Una fecha editada a mano queda marcada y la serie ya no la modifica. | Recepción › Clases recurrentes |
| Control de aforo | El cupo se reserva por clase. No puede bajar de las reservas activas. Se rechazan choques de sala y de coach. | Recepción › Clases |
| Lista de espera con tamaño máximo y aviso al liberarse un lugar | Se apunta sin costo. Al cancelar otro alumno o subir el cupo, se inscribe al primero que tenga saldo, se descuenta 1 crédito y se le avisa por correo. | Detalle de la clase, Mis reservas |
| Ventana de reserva: cuándo abre y cuándo cierra | Reglas del estudio: días de antelación y minutos antes del inicio. La agenda permite navegar por semanas dentro de la ventana. | Recepción › Reglas de reserva |
| Política de cancelación distinta para clases y citas | Horas mínimas por separado. Fuera de plazo se consumen los créditos. | Reglas de reserva |
| Citas 1:1 en el mismo calendario, asignadas al staff y elegidas por el cliente | Servicios con duración, créditos y coaches. Disponibilidad semanal por coach. Los horarios libres excluyen las clases del coach y sus otras citas. | `/citas/`, Mis clases, `/equipo/` |
| Si se mueve o cancela una clase, se avisa a los inscritos | Correo por cambio de horario, coach, sala o duración. Cancelar la clase devuelve los créditos y vacía la lista de espera. | Recepción › Clases › acción |
| Reserva desde el celular | Vistas adaptadas a móvil, con selector de día y horarios. | Portal del alumno |
| Widget del horario para la web del estudio | `/widget/` admite iframe y abre la reserva en una pestaña nueva. | `/equipo/` muestra el código |
| Enlace para clases en línea (Zoom) | Campo de enlace en la clase o serie, visible solo para quien reservó. Sin conexión a la API de Zoom. | Clase, serie |

| Recordatorios antes de la sesión | Correo con el horario vigente. Se envía una vez y se repite si cambia la hora. Un proceso dentro del servidor lo revisa cada 5 minutos. | Reglas de reserva › Recordatorios |
| Penalizaciones por inasistencia | Inasistencia marcada por el coach o recepción. Descuenta créditos adicionales y bloquea las reservas al superar el límite configurado. Se puede condonar, y queda registrado quién lo hizo. | Coach, `/equipo/`, Recepción › Inasistencias |

## Qué recibe cada vista

| Función | Alumno | Coach | CRM del estudio (recepción) |
| --- | --- | --- | --- |
| Clases y series | Agenda, filtros y reserva | Su agenda personal | Programa series y clases sueltas, cancela y detecta choques |
| Lista de espera | Se apunta, ve su posición y entra automáticamente | — | Ve la cola de cada clase |
| Citas 1:1 | Elige servicio, coach y horario | Ve sus citas y su disponibilidad | Define servicios y disponibilidad, cancela con devolución |
| Recordatorios | Recibe el correo | — | Configura con cuánta antelación se envía |
| Inasistencias | Ve la política antes de reservar, su historial y el bloqueo | Marca asistencia o inasistencia el día de la clase | Marca hasta 14 días atrás, condona y ve el resumen por alumno |

## Pendiente respecto a la referencia

- Generación automática de reuniones de Zoom mediante OAuth.
- Citas recurrentes y cancelación de la serie de citas.
- Penalización por pagos pendientes, que llegará con los pagos en línea.
- Ficha completa del alumno en el CRM: datos de contacto, notas, historial de compras y etiquetas. Hoy el resumen está en Saldos.
