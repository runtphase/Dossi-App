# Operación de la plataforma de marca blanca

## Cuatro vistas

| Rol | Alcance actual | Datos que necesita |
| --- | --- | --- |
| Alumno | Consultar, reservar y cancelar | Clases publicadas, reservas personales y saldo |
| Coach | Consultar su agenda y marcar asistencia el día de clase | Clases asignadas a su cuenta y nombres de sus inscritos |
| Recepción | Gestionar agenda, cupos, asistencia y créditos según sus permisos | Operación de su estudio |
| Super admin de plataforma | Panel central (`plataforma/`): directorio, ficha por estudio, marca blanca con publicación al portal, alta técnica, cobros, historial y equipo con roles | Dominio, marca, etapa de alta y estado de integración |

Recepción asigna la cuenta del coach al editar una clase. Dos coaches pueden tener el mismo nombre público. La cuenta asignada determina quién accede a la lista.

## Próximo entorno en Railway

1. Confirmar país, zona horaria y dominio del primer estudio. Crear un proyecto de pruebas y un servicio desde el repositorio, usando el Dockerfile. Asignar una réplica y montar el volumen de ese estudio en `/data` antes del primer arranque.
2. Definir en el servicio `SECRET_KEY`, `STUDIO_NAME` y `STUDIO_TIMEZONE`. La aplicación lee `PORT`, `RAILWAY_PUBLIC_DOMAIN` y `RAILWAY_VOLUME_MOUNT_PATH`. Si se usa dominio propio, añadirlo a `ALLOWED_HOSTS`. Configurar HTTPS y la ruta de salud `/health/`.
3. Crear el administrador del estudio en la consola del servicio con `python manage.py createsuperuser`. Crear cuentas y asignar permisos de recepción y clases al coach. Cargar datos ficticios en pruebas.
4. Validar reserva y cancelación desde móvil, aislamiento entre dos estudios, recepción de notificaciones de prueba y restauración de una copia del volumen. Al preparar producción usar otro volumen, otro secreto y las credenciales de cobro del ambiente correspondiente.

El dominio HTTPS de pruebas será la base de las URLs de retorno y notificación del proveedor. [Volúmenes de Railway](https://docs.railway.com/volumes) · [Configuración de despliegues](https://docs.railway.com/deployments)

## Mercado Pago para el piloto

Se propone vender paquetes de créditos mediante Checkout Pro. El alumno vuelve al portal del estudio después del checkout de Mercado Pago. La documentación enlazada es de México; confirmar el país de la cuenta vendedora y la moneda antes de darla de alta.

1. **Cuenta por estudio.** Para el piloto aislado, el titular crea su aplicación de Mercado Pago y configura credenciales de prueba en variables privadas de su servicio. Registrar el ambiente, identificador de vendedor y estado de conexión. Para altas autogestionadas en varios estudios, la plataforma registra su aplicación y cada vendedor autoriza mediante OAuth. El diseño debe contemplar correlación del retorno con el estudio, renovación y revocación de permisos. [Autorización del vendedor](https://www.mercadopago.com.mx/developers/es/docs/security/oauth/introduction)
2. **Compra.** El servidor obtiene el paquete desde el catálogo del estudio, guarda una orden pendiente con referencia única y crea una preferencia para ese vendedor. Incluir moneda, total y URLs HTTPS de retorno. El alumno abre el checkout y consulta el estado de su compra al volver. [Preferencias de Checkout Pro](https://www.mercadopago.com.mx/developers/es/docs/checkout-pro-preferences/create-payment-preference)
3. **Confirmación.** Configurar eventos de pago en una URL HTTPS del estudio. Verificar la firma con la clave del webhook y consultar el pago en Mercado Pago con la credencial de ese vendedor. Comparar vendedor, referencia, moneda y total con la orden. Tras aprobación, registrar el identificador de pago y acreditar el paquete en una misma transacción. Un aviso repetido o un retorno del navegador nunca debe sumar otro paquete. [Notificaciones de Checkout Pro](https://www.mercadopago.com.mx/developers/es/docs/checkout-pro-preferences/payment-notifications)
4. **Recepción y soporte.** Mostrar pendiente, aprobado, rechazado o reembolsado con una referencia para buscar la compra. Registrar los ajustes por devolución y derivar a revisión los paquetes ya consumidos. En pruebas cubrir abandono del checkout, notificación tardía o duplicada y aprobación para un vendedor distinto.

Estas rutas y la integración de pagos son trabajo pendiente. El MVP actual asigna créditos desde recepción.

## Plan del super admin

El panel interno tendrá su propio servicio, dominio, base de datos y autenticación del equipo. Cada estudio conserva su servicio de reservas, su volumen y su cuenta vendedora. El panel central almacenará configuración operativa y referencias a secretos. Cada servicio conservará los datos personales de sus alumnos.

| Entrega | Qué podrá hacer el equipo | Cuándo se acepta |
| --- | --- | --- |
| 1. Directorio y permisos | Entrar con MFA, crear un estudio en borrador, asignar responsable y consultar su estado. Soporte tiene lectura y operaciones puede editar. | Dos estudios tienen fichas independientes y cada modificación registra actor, fecha y cambio. |
| 2. Marca y configuración | Editar nombre público, logo, imágenes, acento, contacto, idioma, zona horaria, política de cancelación y módulos contratados. Previsualizar y publicar una versión con opción de restaurar la anterior. | Cambiar la marca o política del estudio A solo afecta su portal. |
| 3. Alta técnica | Asociar servicio, volumen, dominio, versión y entorno. Mostrar salud y resultados del alta. Comenzar con alta manual y automatizar después con tareas reintentables. | Un alta interrumpida se retoma sin duplicar servicio ni volumen. |
| 4. Cobros por estudio | Elegir el proveedor habilitado, iniciar la vinculación de la cuenta vendedora y revisar el estado de conexión, último evento y fallos. | Cada pago de prueba corresponde al vendedor correcto. Los tokens están protegidos y el panel muestra solo metadatos. |
| 5. Operación continua | Consultar incidencias, último respaldo y prueba de restauración. Archivar un estudio conservando su histórico y registrar el acceso de soporte. | El equipo identifica el estudio afectado y puede rastrear una incidencia a su evento. |

**Estado al 15 de diciembre de 2026.** Hecho: entrega 1 (directorio, roles de soporte, operaciones y administración, y registro de actor, fecha y cambio; falta MFA) y entrega 2 para marca y contacto (borrador, publicación firmada al portal, versiones y restauración). De la entrega 2 quedan como registro, sin aplicarse al portal: idioma, zona horaria, política de cancelación y módulos. Entregas 3 y 4: la ficha guarda los datos y comprueba la salud, con alta y vinculación manuales. Entrega 5: pendiente.

El primer incremento vendible es un estudio en pruebas que pueda vender un paquete y permitir una reserva con ese saldo. El primer incremento del panel central es el directorio persistente con permisos y auditoría.
