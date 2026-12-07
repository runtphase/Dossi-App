# Plataforma de reservas para estudios de pilates

Propuesta funcional para revisión · 8 de diciembre de 2026

Cada estudio debe poder publicar sus clases, venderlas y recibir a sus alumnos bajo su propia marca. Dar de alta al segundo estudio debe ser una tarea de configuración.

## Qué ofrece el mercado

| Referencia | Qué ofrece hoy | Qué tomar para el producto |
| --- | --- | --- |
| Momence | Limita plazas por equipo, ofrece lugares liberados a la lista de espera y vende clases, paquetes y membresías. Permite elegir un reformer y ofrece una app con la identidad del estudio. [Producto para pilates](https://www.momence.com/pilates-studio-software/) | Resolver en una misma visita «¿hay lugar?» y «¿con qué lo pago?». |
| bsport | Maneja clases recurrentes, sesiones privadas, varias sedes, sustituciones de coach y reservas por máquina. [Producto para pilates](https://pro.bsport.io/studios/pilates-studio-software) | Modelar coach, sala y equipo como recursos que pueden agotarse u ocuparse. |
| Stripe y Mercado Pago | Stripe documenta cobros directos en cuentas conectadas. Mercado Pago documenta la autorización de la cuenta de cada vendedor y ofrece suscripciones. [Stripe Connect](https://docs.stripe.com/connect/direct-charges) · [Mercado Pago para plataformas](https://www.mercadopago.com.mx/developers/es/docs/checkout-api-payments/how-tos/integrate-marketplace) · [Suscripciones](https://www.mercadopago.com.mx/developers/es/docs/getting-started) | Cada estudio conecta su propia cuenta. Validar país, moneda y cobros recurrentes antes de elegir la primera integración. |

## Primera versión propuesta

### F1. Dar de alta un estudio

El operador de la plataforma crea el estudio e invita a su administrador. El administrador elige nombre, logotipo, colores, enlace de reservas, contacto, zona horaria, moneda y políticas. Esa identidad aparece en el portal y en los correos. Cada estudio administra sus alumnos, personal, catálogo, saldos y cuenta de cobro.

**Listo cuando** dos estudios de prueba publican con marcas distintas sin cambiar código. Una persona que usa el mismo correo en ambos ve las compras de cada uno en su portal correspondiente. El personal de uno solo puede consultar y modificar los datos de su estudio, incluso si recibe un enlace al otro.

### F2. Publicar el horario y los coaches

El administrador registra coaches por nombre y configura salas, horarios, duración, nivel y modalidad (mat o reformer). Puede publicar una clase suelta o una serie semanal, cambiar solo una fecha y asignar un suplente. El cupo se limita por sala y, para reformer, por máquinas disponibles. El calendario impide asignar la misma sala o coach a dos clases simultáneas.

**Listo cuando** una sala con seis reformers permite publicar hasta seis lugares. Si cambia el coach de un martes, el alumno ve el nombre nuevo ese día y al titular el martes siguiente.

### F3. Encontrar una clase y reservar

Cualquier visitante puede consultar el horario desde el celular y filtrar por fecha, modalidad o coach. Antes de reservar ve sede, hora local, duración, nivel, coach, disponibilidad, precio y política de cancelación. Para confirmar, crea una cuenta o inicia sesión. Puede recuperar el acceso y consultar sus próximas clases.

**Listo cuando** un alumno reserva con un crédito válido y ve su confirmación. Si dos alumnos intentan tomar el último lugar, solo uno obtiene la plaza y al otro se le ofrece la lista de espera sin descontarle saldo.

### F4. Comprar y pagar en línea

El estudio configura clases sueltas, paquetes con número de créditos y vencimiento, y pases de vigencia fija. Define para qué clases sirven. El alumno ve el total, la moneda y la vigencia antes de pagar. Paga con el proveedor habilitado por el estudio, Mercado Pago o Stripe, y puede consultar su comprobante, saldo e historial.

Al pagar una clase concreta, el sistema aparta la plaza por un plazo visible. La aprobación del proveedor confirma la compra una sola vez. Un rechazo libera el lugar. Si la aprobación llega después de vencer el apartado y el lugar ya se ocupó, se informa al alumno y se tramita el reembolso.

**Listo cuando** un pago aprobado acredita exactamente una compra aun si el aviso llega dos veces. Un pago pendiente aparece como pendiente, y recepción puede localizar por referencia tanto una compra aprobada como un reembolso pendiente o completado.

### F5. Cancelar, cambiar o entrar en espera

Cada estudio fija con cuánta anticipación se puede reservar o cancelar y qué ocurre con el crédito por cancelación tardía o inasistencia. El alumno ve la consecuencia antes de confirmar. Puede cambiar de horario si hay lugar. Si una clase está llena, puede apuntarse a la lista de espera. Al liberarse una plaza, se ofrece por orden de inscripción y con un plazo para aceptarla.

**Listo cuando** una cancelación a tiempo devuelve el crédito correspondiente y avisa al primero en espera. Si la oferta vence, pasa al siguiente. Si un cambio de horario falla, el alumno conserva su reserva original.

### F6. Operar la clase desde recepción

Recepción puede inscribir a un alumno, consultar su saldo y registrar asistencia o inasistencia. El coach ve sus clases y su lista de alumnos. El administrador puede cancelar una sesión completa, avisar a los inscritos y gestionar la devolución de créditos o pagos. Los ajustes manuales guardan quién los hizo y el motivo.

**Listo cuando** una reserva hecha en recepción ocupa el mismo inventario que una hecha desde el celular. Si el estudio cancela una clase, cada inscrito recibe un aviso y puede consultar el estado de su devolución.

### F7. Recibir avisos y revisar la operación

El alumno recibe correos del estudio con su confirmación, recordatorio y cualquier cambio de hora, coach o cancelación. El administrador consulta por fecha y clase los lugares ofrecidos, reservas, asistencias, inasistencias, cobros y devoluciones.

**Listo cuando** el alumno recibe el recordatorio con el horario vigente, una reserva cancelada deja de generar recordatorios y el administrador puede rastrear una diferencia entre reservas y asistencias hasta la lista de la clase.

## Qué incorporaría después

| Función | Cuándo adelantarla |
| --- | --- |
| Membresías con renovación automática, pausa, baja y aviso de cobro fallido | Desde el lanzamiento si la mensualidad domiciliada es el producto principal del primer estudio. |
| Sesiones privadas o en pareja | Si se venden citas por disponibilidad individual del coach además de clases con horario fijo. |
| Varias sedes de una misma marca y paquetes compartidos entre ellas | Cuando un cliente necesite compartir alumnos o créditos entre sucursales. |
| Mapa para elegir reformer | Cuando importe qué máquina se ocupa, además de cuántas quedan. |
| Dominio propio y app publicada con el nombre de cada estudio | Cuando sea un requisito comercial del contrato de marca blanca. |
| Promociones de primera visita, referidos y campañas de regreso | Cuando el estudio quiera medir conversión y retención además de operar sus clases. |

## Supuestos y decisiones pendientes

- **Canal de lanzamiento.** Se propone un portal web pensado para celular, con enlace propio por estudio, y un panel de administración.
- **Cobros.** Se propone integrar primero un proveedor y añadir el segundo después. Falta confirmar el país del piloto, la cuenta de cobro que utiliza y si requiere renovación automática desde el primer día. La documentación de Mercado Pago consultada corresponde a México.
- **Reglas del piloto.** Falta confirmar qué se vende hoy, cuándo vence cada paquete, qué ocurre ante una cancelación tardía y cuánto dura una oferta de lista de espera. Son valores configurables por estudio.
- **Estado del proyecto.** El repositorio parte vacío de aplicación. Este documento define qué construir y cómo comprobar cada flujo cuando exista una versión de prueba.
