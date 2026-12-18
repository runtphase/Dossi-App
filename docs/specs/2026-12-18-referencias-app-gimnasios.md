# Referencias de mercado para la app de gimnasios marca blanca

Fecha: 18 de diciembre de 2026. Estado: registro para el pipeline. Nada de este documento está implementado por el hecho de aparecer aquí.

## Para qué sirve

Dossi es una aplicación genérica con la que se crean aplicaciones de gimnasio o estudio con marca propia. Ya hay un primer cliente. El objetivo inmediato es una versión alfa canónica: backend y frontend funcionales de la idea central, sobre la que después se trabaja la marca y el frontend definitivo.

Este documento registra, a nivel de funciones, qué hacen los productos de referencia y qué falta en Dossi para cubrirlo. También deja anotadas las decisiones visuales, de frontend, de bibliotecas y de UX que siguen abiertas.

**Fuera de alcance por ahora:** conectar dominios propios y conectar pagos en línea. Las funciones que dependen de ellos se registran, pero se marcan como «espera conexión».

## Qué se revisó y con qué confianza

| Referencia | Qué es | Confianza de lo registrado |
| --- | --- | --- |
| Fitpass (México) | Membresía mensual para reservar clases en una red de estudios. Hoy se opera dentro del ecosistema de TotalPass. | Media-baja: ficha de tienda, nota de prensa de 2019 y material de terceros. |
| TotalPass | Beneficio corporativo: la empresa contrata, el colaborador elige un plan y entra a una red de gimnasios. | Media: sitio oficial y guías para colaboradores. Poco sobre el portal del gimnasio. |
| Wellhub (antes Gympass) | Mismo modelo que TotalPass. Es el que mejor documenta el lado del gimnasio. | Alta para check-in, validación, pagos e integraciones: academia y centro de ayuda de partners. |
| Fitune | Software de gestión para estudios y gimnasios con sitio web y app de socios con la marca del estudio, incluidos en todos los planes. Es el modelo que se toma como referencia. | Media: blog y ficha de funciones de Fitune y reseñas de terceros; precios contradictorios entre fuentes. |
| Glofox, Virtuagym, Trainerize, Zenoti, Gymdesk | Software de gestión con app de marca propia por suscripción. Mismo modelo que Fitune. | Media: casi todo es material comercial de los propios proveedores. |

Solo se usaron páginas públicas. No se abrió ninguna cuenta ni se inspeccionó tráfico de las apps, así que los flujos internos (pantallas exactas, reglas de pago por visita de Fitpass y TotalPass) quedan como inferencia razonable, no como hecho.

**Modelo de referencia principal:** [Fitune](https://www.fitune.io/es/precios-planes). Su sitio no se pudo abrir desde el entorno de trabajo (la red no lo permite), así que lo registrado sale de su blog, de su ficha de funciones en inglés y de reseñas de terceros. Ver la sección «Fitune, el modelo a seguir».

## Dos modelos distintos

Las referencias mezclan dos negocios. Conviene no confundirlos al priorizar.

1. **Agregador (Fitpass, TotalPass, Wellhub).** Una sola app y una sola marca, la del agregador. El usuario paga un plan y entra a muchos gimnasios. El gimnasio es proveedor: valida visitas y cobra por cada una. Hay un tercer actor, la empresa que paga el beneficio.
2. **Marca blanca (Glofox, Virtuagym, Trainerize).** Cada gimnasio tiene su propia app con su marca. El proveedor cobra una suscripción al gimnasio. El socio solo ve a su gimnasio.

Dossi es el modelo 2, igual que Fitune. Fitune además se integra con Wellhub y TotalPass, y su blog compara opciones para México: un estudio que usa Fitune recibe a los socios de los agregadores sin capturarlos dos veces. Del modelo 1 interesan dos cosas: las funciones de experiencia del socio que ya son estándar (búsqueda, check-in, reseñas) y la capacidad de que un estudio de Dossi reciba visitas de agregadores sin doble captura.

## Fitune, el modelo a seguir

### Qué ofrece

- **Sitio web y app de socios con la marca del estudio**, incluidos en todos los planes, también en el gratuito. Un artículo anterior de su blog mencionaba un cargo de 99 USD por la app; su página principal dice hoy que es gratuita.
- **Reservas:** clases y citas con aforo, ventana de reserva, política de cancelación, sedes, precio y enlace de transmisión en vivo por clase. Recepción inscribe a mano en cualquier clase o evento.
- **Formatos:** clases presenciales y en línea, eventos, cursos y video bajo demanda.
- **Cobros:** membresías, paquetes de clases, renovaciones y cobro recurrente automático con reintentos de pagos fallidos.
- **Equipo:** permisos por rol; nómina del personal en el plan más alto.
- **Entrada:** kiosco de autoservicio para el check-in y elección de lugar en la clase, ambos en el plan más alto.
- **Marketing:** constructor de sitio y páginas de aterrizaje, herramientas de marketing e integración con Mailchimp.
- **Integraciones:** Wellhub y TotalPass, Reserve with Google, Stripe, Zoom, Google Calendar y Facebook.
- **Marca de Fitune:** se retira del sitio y la app del estudio solo en el plan más alto.

### Planes

Las fuentes no coinciden en importes ni moneda. La versión más completa (blog de Shopify):

| Plan | Precio | Límite principal | Qué añade |
| --- | --- | --- | --- |
| Free Forever | 0 €/mes | 20 clientes activos | Sitio y app con marca incluidos |
| Pro | 59 €/mes | 50 clientes activos | — |
| Plus | 119 €/mes | 100 clientes activos y 2 personas más del equipo | — |
| Ultra | 219 €/mes | 5 personas más del equipo | Automatizaciones, nómina, reportes avanzados, elección de lugar, kiosco, sin marca de Fitune |

Otras fuentes dan rangos de 0 a 199 y de 0 a 249 USD al mes. Facturación mensual salvo plan anual.

### Qué toma Dossi de Fitune

1. **El negocio se cobra por clientes activos y por tamaño del equipo**, no por estudio. Afecta D-05 y D-06: los módulos se activan por plan y el plan tiene límites medibles.
2. **La app con marca no se cobra aparte.** Es la puerta de entrada, también en el plan gratuito. Afecta DA-03: la web instalable lo hace barato; una app nativa por estudio no.
3. **Las funciones avanzadas suben de plan**: kiosco, elección de lugar, nómina, reportes avanzados y quitar la marca del proveedor. Dossi ya tiene elección de lugar, nómina y reportes; falta decidir en qué plan van (DV-04 para la marca).
4. **Integración con agregadores** desde el inicio en el mercado mexicano. Sube la prioridad de BE-12.
5. **Lo que Fitune tiene y Dossi no:** sitio web del estudio (F-01), cobro recurrente (A-09, espera conexión), kiosco de entrada (A-10), video y cursos (A-17, F-02), enlace en vivo por clase (F-03), Reserve with Google (F-04), Mailchimp (F-05) y sedes (A-23).

| ID | Función nueva por Fitune | Vista | Estado en Dossi |
| --- | --- | --- | --- |
| F-01 | Sitio web público del estudio con constructor de páginas | CRM y plataforma | Parcial (portal con agenda pública y widget; sin páginas editables) |
| F-02 | Cursos y eventos además de clases | Alumno, coach y CRM | Falta |
| F-03 | Enlace de transmisión en vivo por clase | Alumno y coach | Hecho (campo «Enlace de la sesión en línea» en la clase) |
| F-04 | Aparecer en Reserve with Google | CRM | Espera conexión |
| F-05 | Sincronizar contactos con una herramienta de correo masivo | CRM | Falta |
| F-06 | Límites por plan (clientes activos, personas del equipo) aplicados en el portal | Plataforma y CRM | Hecho: el límite de cuentas bloquea; el de alumnos activos avisa |

## Inventario de funciones

Leyenda de estado en Dossi: **Hecho**, **Parcial** (existe una parte, se indica cuál), **Falta**, **Espera conexión** (depende de pagos o dominios).

Las vistas siguen la regla del proyecto: alumno o socio, coach, y CRM del estudio. Se añaden la plataforma (equipo de Dossi) y, solo para el modelo agregador, la empresa.

### A. Socio o alumno

| ID | Función | Quién la tiene | Estado en Dossi |
| --- | --- | --- | --- |
| A-01 | Registro, acceso y recuperación de contraseña | Todas | Hecho |
| A-02 | Agenda de clases con cupo y detalle | Todas | Hecho |
| A-03 | Reservar, cancelar con plazo y cambiar de horario | Fitpass, Wellhub, marca blanca | Hecho |
| A-04 | Lista de espera con aviso cuando se libera un lugar | Glofox | Hecho |
| A-05 | Elegir lugar o equipo en la sala | Software boutique | Hecho |
| A-06 | Citas individuales con un coach | Marca blanca | Hecho |
| A-07 | Ver planes, paquetes, saldo y vencimientos | Todas | Hecho |
| A-08 | Comprar plan o paquete dentro de la app | Todas | Espera conexión |
| A-09 | Membresía recurrente con cobro automático, pausa y baja | Glofox, Virtuagym, agregadores | Parcial (18 de diciembre): membresía con ciclo, renovación que se registra en recepción, pausa y baja. El cobro automático espera conexión |
| A-10 | Check-in al llegar: código QR, token numérico o geolocalización | TotalPass, Wellhub, Glofox | Parcial: código numérico de 6 dígitos que vence en 5 minutos, en «Mi pase» (18 de diciembre). Falta QR y geolocalización |
| A-11 | Penalización por no asistir sin cancelar | Fitpass (cargo fijo), Dossi | Hecho con créditos y bloqueo; el cargo en dinero espera conexión |
| A-12 | Consentimiento y deslinde antes de la primera reserva | Marca blanca | Hecho |
| A-13 | Mensajes del estudio y avisos de sus clases | Todas | Hecho por correo y dentro del portal |
| A-14 | Notificaciones push | Glofox, Virtuagym, agregadores | Falta |
| A-15 | Añadir reservas al calendario | Varias | Hecho |
| A-16 | Historial y estadísticas personales | Varias | Hecho (clases del mes, total, más frecuente) |
| A-17 | Contenido bajo demanda: videos, artículos, enlaces | Glofox, TotalPass (meditaciones) | Falta |
| A-18 | Rutinas de entrenamiento y seguimiento de progreso | Trainerize, Virtuagym | Falta |
| A-19 | Planes de alimentación | Trainerize, TotalPass | Falta |
| A-20 | Retos, logros y comunidad | Virtuagym | Falta |
| A-21 | Tienda de productos | Glofox | Falta |
| A-22 | Reseñas y calificación de clases o coaches | Wellhub | Falta |
| A-23 | Elegir sede y reservar en cualquiera | Glofox, Zenoti | Falta (un portal es un estudio) |
| A-24 | Invitados, dependientes y cuentas familiares | TotalPass | Falta |
| A-25 | Buscar gimnasios por mapa, cercanía y actividad | Agregadores | No aplica en marca blanca; ver sección G |
| A-26 | App instalable y acceso desde reloj | TotalPass | Falta (hoy es web adaptada a celular) |

### B. Coach

| ID | Función | Quién la tiene | Estado en Dossi |
| --- | --- | --- | --- |
| B-01 | Agenda propia y lista de inscritos | Todas las de gestión | Hecho |
| B-02 | Pasar asistencia | Todas | Hecho |
| B-03 | Ver observaciones físicas y notas del alumno | Software boutique | Hecho |
| B-04 | Pedir y aceptar suplencias | Arketa, Momence | Hecho |
| B-05 | Liquidación y números propios | Varias | Hecho |
| B-06 | Escribir a los inscritos de sus clases | Varias | Hecho |
| B-07 | Marcar su propia disponibilidad para citas | Varias | Parcial (la configura recepción) |
| B-08 | Validar el check-in del socio desde su teléfono | Wellhub (portal) | Hecho: el coach captura el código en su clase de hoy |
| B-09 | Asignar rutinas y dar seguimiento a un alumno | Trainerize | Falta; va con A-18 |
| B-10 | Publicar contenido bajo demanda | Glofox | Falta; va con A-17 |

### C. CRM del estudio

| ID | Función | Quién la tiene | Estado en Dossi |
| --- | --- | --- | --- |
| C-01 | Clases, series, salas, citas y reglas de reserva | Todas | Hecho |
| C-02 | Ficha del alumno con notas, etiquetas e historial | Todas | Hecho |
| C-03 | Embudo de interesados y clase de prueba | Glofox, boutique | Hecho |
| C-04 | Catálogo de paquetes y registro de ventas | Todas | Hecho |
| C-05 | Mensajes a una clase o a un segmento | Todas | Hecho |
| C-06 | Automatizaciones: bienvenida, inactivos, renovación | Glofox | Parcial (recordatorios, avisos de vencimiento y de renovación de membresía; sin reglas configurables) |
| C-07 | Nómina de coaches | Varias | Hecho |
| C-08 | Reportes de ocupación, ventas y retención, con exportación | Todas | Hecho |
| C-09 | Predicción de abandono | Glofox (lo anuncia) | Falta; hoy hay lista de alumnos sin visitas en 30 días |
| C-10 | Cuentas del equipo con permisos por área | Todas | Hecho |
| C-11 | Marca del estudio: nombre, color, logotipo, contacto | Marca blanca | Hecho |
| C-12 | Recepción de check-ins en vivo y control de acceso por puerta | Glofox con Kisi, GymMaster | Parcial: pantalla «Llegadas» con captura del código, por llegar y llegados hoy. Falta control de puerta |
| C-13 | Varias sedes en un mismo estudio | Glofox, Zenoti | Falta |
| C-14 | Cobros recurrentes, reintentos y morosidad | Todas | Espera conexión |
| C-15 | Punto de venta y productos | Glofox | Falta |
| C-16 | Recibir socios de agregadores y validar sus visitas | Wellhub (más de 50 integraciones), TotalPass | Falta; ver sección G |
| C-17 | Widget de agenda para el sitio del estudio | Mindbody | Hecho |

### D. Plataforma (equipo de Dossi)

| ID | Función | Quién la tiene | Estado en Dossi |
| --- | --- | --- | --- |
| D-01 | Directorio de estudios con etapa y salud | Proveedores marca blanca | Hecho |
| D-02 | Marca por estudio con borrador, publicación y versiones | Proveedores marca blanca | Hecho |
| D-03 | Roles internos y registro de actividad | — | Hecho |
| D-04 | Alta de un estudio nuevo sin intervención técnica | Glofox («días, no meses») | Parcial: el alta se registra y la titular sigue «Pon en marcha tu estudio», cuyo avance ve el panel (18 de diciembre). Crear el servicio del portal sigue siendo manual |
| D-05 | Módulos activables por estudio y por plan | Todas | Hecho: el panel aplica el plan y el portal oculta lo no incluido en las tres vistas |
| D-06 | Cobro de la suscripción al estudio, planes y límites | Todas | Espera conexión |
| D-07 | Publicación en tiendas de apps a nombre del estudio | Trainerize, Virtuagym | Falta; ver decisiones |
| D-08 | Plantillas de inicio por tipo de negocio (pilates, box, gimnasio) | Varias | Falta |
| D-09 | Dominio propio por estudio | Todas | Espera conexión |
| D-10 | Acceso con segundo factor para el equipo interno | — | Falta |

### E. Empresa (solo modelo agregador)

Se registra para tener el mapa completo. No se propone construirlo en la alfa.

| ID | Función | Quién la tiene |
| --- | --- | --- |
| E-01 | La empresa contrata y da de alta a sus colaboradores | TotalPass, Wellhub |
| E-02 | El colaborador elige entre varios niveles de plan | TotalPass (10 planes), Wellhub |
| E-03 | Dependientes del colaborador | TotalPass |
| E-04 | Reportes de uso para recursos humanos | TotalPass, Wellhub |
| E-05 | Red de descuentos y bienestar integral (nutrición, mente) | TotalPass |

## Capacidades de backend que faltan

Agrupadas por lo que desbloquean. El orden es una propuesta, no una decisión.

| ID | Capacidad | Desbloquea | Notas |
| --- | --- | --- | --- |
| BE-01 | Varios estudios en una misma instalación, o aprovisionamiento automático de una instalación por estudio | D-04, D-08 | Decisión de arquitectura abierta; ver más abajo |
| BE-02 | API para clientes distintos del portal web | A-26, D-07, frontend definitivo | Hoy las vistas devuelven HTML |
| BE-03 | Check-in: emisión y validación de código de un solo uso, con ventana de tiempo y registro | A-10, B-08, C-12 | Hecho el 18 de diciembre: ventana de 60 minutos antes a 30 después del inicio; deshacer la asistencia borra la llegada |
| BE-04 | Membresías recurrentes: ciclo, renovación, pausa, baja, estado de pago | A-09, C-14 | Hecho el 18 de diciembre sin cobro automático: la renovación es una venta pendiente que recepción registra |
| BE-05 | Módulos por estudio aplicados de verdad en el portal | D-05 | Hecho el 18 de diciembre |
| BE-06 | Sedes dentro de un estudio | A-23, C-13 | Afecta salas, clases, reportes y permisos |
| BE-07 | Notificaciones por más canales: push y mensajería | A-14, C-06 | Parcial (18 de diciembre): cada aviso se guarda en el portal además del correo, con tipo y preferencias. Push y WhatsApp esperan DF-07 y proveedor |
| BE-08 | Reglas de automatización configurables por el estudio | C-06, C-09 | |
| BE-09 | Contenido: biblioteca de videos y artículos con acceso por plan | A-17, B-10 | El alojamiento de video es decisión aparte |
| BE-10 | Entrenamiento: ejercicios, rutinas, asignación y progreso | A-18, B-09 | |
| BE-11 | Reseñas con moderación | A-22 | |
| BE-12 | Entrada de reservas y check-ins de agregadores | C-16 | Reservas aceptadas automáticamente salvo cupo lleno; visita sin reserva no cuenta |
| BE-13 | Productos, inventario y punto de venta | A-21, C-15 | |
| BE-14 | Cuentas vinculadas: invitados y familia | A-24 | |
| BE-15 | Zona horaria y moneda por estudio aplicadas en el portal | Operar fuera de una sola región | Hecho el 18 de diciembre |

## Superficies de frontend que faltan

| ID | Superficie | Vista | Depende de |
| --- | --- | --- | --- |
| FE-01 | Inicio del socio: próxima clase, saldo, avisos | Alumno | Hecho el 18 de diciembre, arriba de la agenda |
| FE-02 | Pase de entrada con código y estado | Alumno | BE-03 · Hecho |
| FE-03 | Lector o validación de entrada | Coach y recepción | BE-03 · Hecho (captura manual; lector QR pendiente) |
| FE-04 | Tablero de llegadas en vivo | Recepción | BE-03 · Hecho (se actualiza cada minuto) |
| FE-05 | Mi membresía: ciclo, pausa, baja | Alumno | BE-04 · Hecho; recepción tiene «Membresías» y la sección en la ficha |
| FE-06 | Biblioteca de contenido y reproductor | Alumno | BE-09 |
| FE-07 | Rutina del día y registro de progreso | Alumno y coach | BE-10 |
| FE-08 | Selector de sede | Alumno | BE-06 |
| FE-09 | Asistente de alta del estudio con vista previa de su app | Plataforma y estudio | BE-01 · Parcial: lista de puesta en marcha en Administración y en el panel |
| FE-10 | Editor de marca con vista previa en vivo de varias pantallas | Estudio y plataforma | Hecho en el portal (agenda, inicio y pie de correos); el panel ya tenía vista previa en vivo |
| FE-11 | Constructor de automatizaciones | Recepción | BE-08 |
| FE-12 | Centro de notificaciones y preferencias | Alumno | BE-07 · Hecho: «Avisos» para alumno, coach y recepción; recepción ve en la ficha qué se le avisó a cada alumno |
| FE-13 | Experiencia instalable: icono, pantalla de inicio, sin conexión básica | Alumno | Decisión de app |

## Flujos de referencia

Lo que conviene copiar de cada modelo, descrito como recorrido.

**Alta del socio (marca blanca).** Llega por enlace o código del estudio, crea su cuenta, acepta el deslinde, elige plan o clase de prueba y reserva. En Dossi ya existe salvo el pago en línea.

**Entrada (agregadores).** El socio abre su pase en la app; elige la sede; genera el check-in. El gimnasio lo confirma en su portal o su sistema lo confirma solo. Sin confirmación dentro de la ventana, la visita no cuenta. Si el sistema falló, el gimnasio pide una corrección con el identificador del socio y la hora.

**No asistencia (Fitpass).** Reserva sin cancelar ni asistir genera un cargo fijo en la siguiente mensualidad. Dossi lo resuelve con créditos y bloqueo temporal, que no necesita cobro.

**Alta del gimnasio (marca blanca).** Contrata un plan, entrega logotipo y colores, el proveedor configura y entrega la app en días. En Dossi el panel central ya cubre marca y seguimiento del alta; falta que el aprovisionamiento no sea manual.

**Embudo comercial de la plataforma.** Interesado, demostración, alta, pruebas, activo. El directorio del panel central ya modela estas etapas para cada estudio.

## Decisiones abiertas

Ninguna está tomada. Cada una indica qué bloquea y una recomendación inicial para discutir.

### Arquitectura

| ID | Decisión | Opciones | Recomendación inicial |
| --- | --- | --- | --- |
| DA-01 | Un estudio por instalación o varios estudios en una | Seguir con una instalación por estudio y automatizar el alta; o migrar a varios estudios en una base | Mantener una por estudio en la alfa y automatizar el alta. Aísla datos y ya funciona. Revisar al llegar a unas decenas de estudios |
| DA-02 | Cómo se sirve el frontend definitivo | Seguir con plantillas del servidor; o API más cliente separado | Depende de DA-03 |
| DA-03 | Web instalable o apps nativas en tiendas | Solo web instalable; apps nativas por estudio; un contenedor nativo que carga la marca | Web instalable en la alfa. Publicar en tiendas a nombre de cada estudio implica cuentas de desarrollador, revisiones y mantenimiento por estudio |
| DA-04 | Base de datos | Seguir con SQLite por estudio; pasar a PostgreSQL | SQLite alcanza con una instalación por estudio. Cambiar si se elige varios estudios en una |

### Frontend y bibliotecas

| ID | Decisión | Opciones | Recomendación inicial |
| --- | --- | --- | --- |
| DF-01 | Capa de interacción | Plantillas con HTML parcial (htmx o similar); React o Vue con API | Si se queda en web: plantillas con HTML parcial, sin paso de compilación. Si hay apps nativas: API y cliente aparte |
| DF-02 | Sistema de estilos | CSS propio con variables, como hoy; Tailwind; biblioteca de componentes | CSS propio con variables: la marca por estudio ya se inyecta así |
| DF-03 | Componentes | Propios; biblioteca accesible sin estilos | Propios mientras sean pocos; revisar al construir calendario, selector de fecha y reproductor |
| DF-04 | Iconos | Juego único de trazo fino; emojis; mezcla | Un solo juego de iconos de trazo, embebido |
| DF-05 | Tipografía | Una familia fija; familia configurable por estudio | Lista corta de familias aprobadas que el estudio elige |
| DF-06 | Video bajo demanda | Alojamiento propio; servicio de video; enlaces externos | Enlaces externos primero; servicio de video cuando haya demanda |
| DF-07 | Push | Web push; servicio de notificaciones; solo correo y mensajería | Decidir junto con DA-03 |
| DF-08 | Lectura de códigos de entrada | Cámara del navegador; token numérico tecleado; ambos | Token numérico primero: no pide permisos de cámara |

### Visuales y de marca

| ID | Decisión | Qué hay que definir |
| --- | --- | --- |
| DV-01 | Qué puede cambiar un estudio | Hoy: nombre, color de acento, logotipo y contacto. Falta decidir si también tipografía, forma de botones, modo oscuro, imagen de portada e icono de la app. *Para la alfa se mantiene lo de hoy (18 de diciembre)* |
| DV-02 | Garantía de contraste | Si el color del estudio no da contraste suficiente, se ajusta solo, se avisa o se rechaza |
| DV-03 | Modo oscuro | Si existe, si lo decide el estudio o el dispositivo |
| DV-04 | Identidad de Dossi | Si la app muestra «hecho con Dossi» y dónde; cómo se ve el panel central frente a los portales |
| DV-05 | Plantillas por tipo de negocio | Cuántas, y qué cambia entre pilates, box, yoga y gimnasio de piso |
| DV-06 | Fotografía e ilustración | Si el estudio sube fotos de clases y coaches, con qué proporciones y límites |
| DV-07 | Estados vacíos, carga y error | Un criterio único para las tres vistas |
| DV-08 | Movimiento | Si hay transiciones y con qué límites |

### UX

| ID | Decisión | Qué hay que definir |
| --- | --- | --- |
| DU-01 | Navegación del socio | Qué va en la barra inferior del celular y qué pasa a «Más» cuando se activen contenido, rutinas y pase |
| DU-02 | Pantalla de inicio | Agenda directa, como hoy, o un inicio con la próxima clase y el saldo |
| DU-03 | Reserva en un toque | Cuántos pasos se aceptan entre abrir la app y quedar inscrito |
| DU-04 | Modelo de acceso | Clases con reserva, acceso libre con check-in, o ambos en el mismo estudio. Un gimnasio de piso no reserva; un estudio sí. *Adoptado por ahora (18 de diciembre): solo clases con reserva; el acceso libre queda pendiente* |
| DU-05 | Créditos o membresía | Cómo se explica al socio cuando conviven paquetes, pases y membresía recurrente |
| DU-06 | Idiomas | Solo español o varios, y quién traduce los textos del estudio |
| DU-07 | Accesibilidad | Nivel objetivo y cómo se comprueba en cada entrega |
| DU-08 | Avisos | Qué se manda por cada canal y cómo evita el estudio saturar al socio |
| DU-09 | Sin conexión | Qué debe verse sin red: al menos el pase de entrada y las reservas del día |

## Propuesta de orden para el pipeline

Pensada para llegar a una alfa canónica sin pagos ni dominios.

1. **DA-01 y DA-03.** Sin ellas no se puede estimar nada de lo demás. *Para avanzar se adoptan las recomendaciones iniciales (18 de diciembre): una instalación por estudio y web instalable. Se pueden revisar sin rehacer lo construido.*
2. **Hecho: BE-05, BE-15 y F-06.** El panel fija módulos, zona horaria, moneda y límites, y el portal los obedece, como en Fitune. Es lo que convierte a Dossi en genérica.
3. **Hecho: BE-03, FE-02, FE-03, FE-04** (módulo «Check-in con código»); DU-04 adoptado solo con reserva. Check-in. Es la función que distingue un gimnasio de un estudio y la más repetida en las referencias.
4. **Hecho: BE-04 y FE-05.** Membresía recurrente sin cobro: ciclo, pausa y baja, con el pago registrado a mano.
5. **BE-01 y FE-09.** Alta de un estudio sin intervención técnica. *Hecho lo que no depende de infraestructura: puesta en marcha guiada y su avance en el panel. Crear el servicio del portal desde el panel necesita un token de Railway y decidir BE-01; queda para cuando el dueño lo autorice.*
6. **Hecho: FE-01 y FE-10; DV-01 se mantiene como hoy para la alfa.** Inicio del socio y editor de marca con vista previa.
7. **Hecho en parte: BE-07 y FE-12.** Más canales de aviso: el canal del portal y sus preferencias están listos; push y WhatsApp quedan para cuando se decida DF-07 y haya proveedor.
8. Después: sedes, contenido, entrenamiento, reseñas, agregadores, tienda.

## Fuentes

- Fitpass: [ficha en App Store](https://apps.apple.com/MX/app/id1125584170) · [Forbes México, 2019](https://forbes.com.mx/?p=538926)
- TotalPass: [sitio en México](https://www.totalpass.com/mx/) · [planes](https://totalpass.com/mx/planes/) · [colaboradores](https://totalpass.com/mx/colaboradores/) · [empresas](https://totalpass.com/mx/para-empresas/) · [check-in por geolocalización, Brasil](https://totalpass.com/br/blog/sala-de-imprensa/check-in-por-geolocalizacao-aprenda-a-validar-na-academia) · [guía para colaboradores publicada por un tercero](https://wiki.zebrands.mx/files/2.TOTAL%20PASS.pdf)
- Wellhub: [partners](https://wellhub.com/es-mx/partners/) · [proceso de check-in](https://wellhub.com/es-cl/partner-academy/proceso-check-in/) · [cómo se calculan los pagos](https://wellhub.com/es-cl/partner-academy/como-calculan-sus-pagos/) · [check-ins retroactivos](https://support.gympass.com/hc/es-419/articles/17136654747411--C%C3%B3mo-funcionan-los-check-ins-retroactivos-para-gimnasios-y-estudios-asociados) · [tipos de integración](https://digital.gympass.com/partnerbase/uk/types-of-integration) · [integración con bsport](https://intercom.help/bsport-helpcenter/en/articles/9943521-wellhub-integration) · [check-ins adicionales](https://wellhub.com/es-mx/recursos/extra-check-in/)
- Fitune: [precios y planes](https://www.fitune.io/es/precios-planes) (no se pudo abrir desde el entorno) · [página principal](https://www.fitune.io/welcome) · [reservas](https://www.fitune.io/features/booking-management) · [Fitune frente a Fityso](https://www.fitune.io/es/post/fitune-vs-fityso-cual-es-mejor-para-tu-estudio) · [Shopify, software de reservas para gimnasios](https://www.shopify.com/es/blog/software-de-reservas-para-gimnasios) · [reseña de iTechGuides](https://www.itechguides.com/products/fitune/) · [G2, precios](https://www.g2.com/products/fitune/pricing)
- Marca blanca: [Glofox, app de marca](https://www.glofox.com/features/custom-branded-app/) · [Glofox, funciones](https://www.glofox.com/features/) · [Virtuagym, precios](https://business.virtuagym.com/our-prices) · [Trainerize, planes](https://trainerize.com/pricing) · [WellnessLiving, app marca blanca](https://www.wellnessliving.com/blog/?p=32930) · [Gymdesk, comparación](https://gymdesk.com/es/blog/best-gym-management-software) · [Zenoti](https://www.zenoti.com/es/fitness-center-membership-software)
