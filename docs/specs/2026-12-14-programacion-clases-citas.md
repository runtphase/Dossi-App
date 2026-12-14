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

## Pendiente respecto a la referencia

- Recordatorios automáticos antes de la clase: requieren una tarea programada en Railway.
- Generación automática de reuniones de Zoom mediante OAuth.
- Citas recurrentes y cancelación de la serie de citas.
- Penalizaciones adicionales por inasistencia más allá de consumir el crédito.
