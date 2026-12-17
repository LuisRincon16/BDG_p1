# Burger Dog Grill · Sistema de pedidos a domicilio

**Sitio en línea:** https://burger-dog-grill-gsyt.onrender.com

> Está en el plan gratuito de Render. Si nadie la ha abierto en un rato, la primera carga puede tardar cerca de un minuto.

## Contexto del proyecto

Este es el proyecto final de la materia **Ingeniería de Software**. Lo desarrolla el equipo **2.8**, de 5 integrantes, con una empresa real: **Burger Dog Grill**. El objetivo es aplicar el ciclo completo de la ingeniería de software: levantamiento de requisitos, historias de usuario, metodologías ágiles, diseño, desarrollo, pruebas y despliegue.

### La empresa

Burger Dog Grill es un restaurante de comidas rápidas en Garzón, Huila. Vende hamburguesas, perros calientes premium, papas y otras especialidades. Su hamburguesa Tropical Pork fue ganadora del Burger Master 2026.

| | |
|---|---|
| Dirección | Calle 5 N° 7, esquina, barrio Centro, Garzón (Huila) |
| Domicilios | WhatsApp 313 395 4463 |
| Instagram | [@burgerdog.co](https://www.instagram.com/burgerdog.co/) |

### El problema

Hoy los domicilios se toman por WhatsApp. El pedido pasa por una persona que lo escribe y lo repite en la cocina, y en ese camino se cometen errores de digitación, hay información incompleta y el cliente no sabe en qué va su pedido.

### La solución

Una aplicación web para gestionar los domicilios de punta a punta:

- El **cliente** ve el menú, arma su pedido, lo envía y consulta su estado.
- El **cajero** recibe el pedido en su panel, lo revisa y lo aprueba antes de que pase a cocina. También administra el menú.
- La **cocina** ve los pedidos ya aprobados, con sus especificaciones, para empezar a preparar. Cuando termina, los marca como listos para despacho.

Flujo del pedido:

```
Cliente solicita  →  Cajero revisa y aprueba  →  Cocina prepara y marca listo  →  En camino  →  Entregado
   (Recibido)           (En preparación)            (Listo para despacho)
```

## Qué hace el sistema

### Cliente

- **Registro e inicio de sesión** con correo y contraseña. Guarda nombre, celular y dirección de entrega para no pedirlos en cada pedido.
- **Menú** con 50 productos en 7 categorías, buscador y filtro por categoría. Muestra precio de promoción y marca los productos agotados.
- **Carrito** con cantidades editables. Valida que haya al menos un producto y que los datos obligatorios estén completos.
- **Especificaciones por producto** (opcional, hasta 120 caracteres), por ejemplo "sin cebolla, salsa aparte". Llegan hasta la cocina.
- **Pedido a domicilio** con pago en efectivo contra entrega o pago en línea con Mercado Pago. Con pago en línea, el pedido llega al restaurante solo cuando el pago se aprueba, y si el pago falla el cliente puede reintentarlo.
- **Seguimiento:** el detalle del pedido muestra su estado actual.
- **Mis datos:** el cliente edita su información y cambia su contraseña.

### Cajero

- **Panel de pedidos** agrupado por estado (Nuevos, En preparación, Listos para despacho, En camino, Entregados). Se actualiza solo cada 30 segundos.
- **Revisión del pedido** con productos, total, celular, dirección y método de pago.
- **Aprobación:** al aprobar, el pedido pasa a "En preparación" y el cliente ve el cambio. Un pedido no se puede aprobar dos veces.
- **Gestión del menú:** crear, editar y eliminar productos y categorías; poner precio de promoción; marcar un producto como agotado; marcar los productos que solo se venden en el local.

### Cocina

- **Pedidos pendientes:** ve solo los pedidos que el cajero ya aprobó, del más antiguo al más reciente, con su hora de ingreso.
- **Detalle del pedido:** abre cada pedido y ve los productos, las cantidades y las especificaciones del cliente.
- **Listo para despacho:** al terminar, marca el pedido como listo y sale de su lista. Un pedido no se puede marcar dos veces.
- No puede aprobar pedidos ni editar el menú.

### Reglas de negocio importantes

- Algunos productos (las Burgers Cheddar y las Papas premium) **no aplican para domicilio**. Salen con la etiqueta "Solo en el local" y no se pueden agregar al carrito.
- El precio y el total del pedido los calcula el servidor. El cliente no puede modificarlos.
- El pedido guarda una copia del nombre y el precio de cada producto. Si el producto cambia o se elimina después, el historial no se altera.
- Tras 5 intentos fallidos de inicio de sesión, el correo queda bloqueado 15 minutos.

## Metodología

Trabajamos con **Scrum** y **historias de usuario** con criterios de aceptación en formato Dado / Cuando / Entonces. El Product Backlog tiene 10 historias. El Sprint 1 incluye HU01, HU05, HU06, HU08 y HU09, y las cinco están hechas.

| ID | Historia | Estado |
|---|---|---|
| HU01 | Solicitar pedido | Hecha |
| HU02 | Generar una comanda | Hecha: comanda de cocina en PDF, edición por cajero y cocina, factura con logo y PDF de facturas del día |
| HU03 | Pago en línea | Hecha (Mercado Pago; probada con credenciales de prueba) |
| HU04 | Ver menú | Hecha |
| HU05 | Gestionar menú | Hecha |
| HU06 | Autorizar el pedido | Hecha |
| HU07 | Elegir método de pago | Hecha: efectivo o pago en línea |
| HU08 | Informar pedido en cocina | Hecha |
| HU09 | Registro de cliente | Hecha |
| HU10 | Consultar estado de pedido | Hecha: seguimiento del pedido para el cliente |

Editar pedido: **Hecha**. El cliente edita o cancela su pedido en efectivo durante los primeros 3 minutos, mientras está en «Recibido». Después, o con pago en línea, el sistema lo bloquea y muestra un mensaje. Puede salir y volver a entrar a editar mientras dure la ventana; al guardar los cambios ya no puede editar de nuevo (sí cancelar). El cajero ve la hora del cambio en el detalle del pedido.

Anular pedido: **Hecha**. Pasados los 3 minutos, el cajero anula un pedido en efectivo en «Recibido» o «En preparación», con un motivo obligatorio. El cliente ve el motivo y el pedido no se reasigna a un domiciliario.

Cada historia se desarrolla en su propia rama (`feature/...`), se revisa con las pruebas automáticas y entra a `main` por Pull Request.

## Diseño técnico

### Tecnologías

| Parte | Herramienta |
|---|---|
| Lenguaje y framework | Python 3.12 y Django 5.2 |
| Interfaz | HTML, CSS y JavaScript, con diseño pensado primero para celular |
| Base de datos | SQLite en local; PostgreSQL (Supabase) en producción |
| Imágenes de productos | Supabase Storage |
| Despliegue | Render, con `render.yaml` |
| Archivos estáticos | WhiteNoise |
| Automatización | GitHub Actions |

### Estructura

```
burgerdog/   Configuración del proyecto, rutas y ruta de salud (/salud/)
accounts/    Usuarios, roles, registro, inicio de sesión y perfil del cliente
menu/        Catálogo, carrito, pedidos, panel del cajero y gestión del menú
templates/   Plantillas HTML
static/      CSS, JavaScript, fuentes e imágenes
```

### Modelo de datos

```
User ─┬─ CustomerProfile (celular, dirección)
      └─< Order ─< OrderItem >─ Product >─ Category
```

- **User:** inicia sesión con correo. Su rol depende del grupo: Clientes, Cajeros o Cocina.
- **Order:** cliente, estado, método de pago, celular, dirección, total, fecha y las horas en que el cajero lo confirmó y la cocina lo dejó listo.
- **OrderItem:** copia del nombre, el precio y la cantidad de cada producto del pedido, más las especificaciones del cliente.
- **Product:** nombre, descripción, precio, precio de promoción, imagen, disponibilidad y si aplica para domicilio.

### Rutas principales

| Ruta | Para quién | Qué hace |
|---|---|---|
| `/` | Todos | Menú |
| `/cuenta/registro/` | Visitantes | Crear cuenta de cliente |
| `/cuenta/ingresar/` | Todos | Iniciar sesión |
| `/menu/carrito/` | Clientes | Carrito y confirmación del pedido |
| `/menu/pedido/<id>/` | Dueño del pedido y personal | Resumen y estado |
| `/menu/pedido/<id>/pagar/` | Dueño del pedido | Lleva a Mercado Pago para pagar o reintentar el pago |
| `/menu/carrito/datos/` y `/menu/carrito/cambiar/<id>/` | Cliente | Datos del carrito en JSON y cambio de cantidades para el panel lateral |
| `/menu/pedidos/<id>/comanda/` | Cajero y cocina | Comanda de cocina en PDF: solo productos y detalles, sin precios (desde los 3 minutos) |
| `/menu/pedidos/<id>/factura/` | Cajero y cocina | Factura en PDF con logo, datos del cliente, precios y total, para llevar con el domicilio |
| `/menu/pedidos/<id>/editar-comanda/` | Cajero | Cambia productos y cantidades antes de aprobar el pedido |
| `/menu/pedidos/facturas/` | Cajero | PDF con todas las facturas del día (o del rango de fechas) y el total vendido, para el cierre de caja |
| `/menu/pedido/<id>/editar/` | Dueño del pedido | Cambia dirección, cantidades y especificaciones (3 minutos, estado «Recibido») |
| `/menu/pedido/<id>/cancelar/` | Dueño del pedido | Cancela el pedido (3 minutos, estado «Recibido») |
| `/menu/pedidos/<id>/anular/` | Cajero | Anula el pedido con motivo (desde los 3 minutos, efectivo, «Recibido» o «En preparación») |
| `/menu/pago/retorno/<id>/` | Dueño del pedido | A donde vuelve el cliente desde Mercado Pago |
| `/menu/pago/notificaciones/` | Mercado Pago | Recibe el aviso de pago; el servidor consulta el pago a Mercado Pago antes de aceptarlo |
| `/menu/pedidos/` | Cajero y cocina | Panel del cajero con todos los pedidos; la cocina ve solo los aprobados |
| `/menu/pedidos/<id>/` | Cajero y cocina | Detalle del pedido y aprobación |
| `/menu/pedidos/<id>/listo/` | Cocina | Marca el pedido como listo para despacho |
| `/menu/gestionar/` | Cajero | Gestión del menú |
| `/salud/` | Automática | Consulta la base de datos |

### Pruebas

El proyecto tiene 205 pruebas automáticas que cubren los criterios de aceptación de las historias, los permisos por rol y las validaciones.

```bat
pip install -r requirements-dev.txt
python manage.py test
```

`requirements-dev.txt` agrega `pypdf`, que solo usan las pruebas para leer los PDF de las comandas.

### Base de datos siempre activa

Supabase pausa los proyectos gratuitos tras 7 días sin actividad. Un flujo de GitHub Actions (`.github/workflows/keep-alive.yml`) llama a `/salud/` los lunes y los jueves. Esa ruta hace una consulta a la base de datos y la mantiene activa.

### Pago en línea (Mercado Pago)

- El cliente elige "Pago en línea" en el carrito y la aplicación lo lleva a Mercado Pago (Checkout Pro). Los datos de la tarjeta nunca pasan por este servidor.
- El resultado se confirma de dos formas: cuando el cliente vuelve al sitio y con el aviso de pago de Mercado Pago. En ambos casos el servidor consulta el pago a la API de Mercado Pago con su propia llave y revisa que la referencia y el monto coincidan con el pedido. Nunca confía solo en lo que llega en el aviso.
- Un pedido pagado en línea solo aparece al cajero y a la cocina cuando el pago está aprobado. Si el pago se rechaza, el cliente puede reintentarlo desde su pedido.
- Variable en Render: `MERCADOPAGO_ACCESS_TOKEN`. Sin ella la opción de pago en línea no aparece y el sistema solo ofrece efectivo.
- Con las credenciales de prueba de Mercado Pago no se mueve dinero real.

### Modo demostración

- Se activa con la variable `DEMO_CLIENT_PASSWORD` en Render. Sin ella, nada de esto existe.
- Al desplegar, `python manage.py crear_demo` crea la cuenta `cliente.demo@burgerdog.test` con esa clave y una dirección de prueba en Garzón.
- El cliente marca en un mapa el punto de entrega al hacer el pedido (opcional). La ruta se calcula por calles con OSRM (`OSRM_URL`, por defecto el servidor público) desde el restaurante (Calle 5 # 7, Centro, Garzón). Si OSRM falla, se usa una línea recta.
- En la pantalla del domiciliario aparece el botón "Simular recorrido": envía una ruta fija de ejemplo cada 3 segundos por el mismo flujo de ubicación real, y el cliente ve moverse el punto en su mapa.

## Despliegue

La aplicación está desplegada en Render. Cada cambio que entra a `main` se publica solo. La configuración está en `render.yaml`. Las claves y la dirección de la base de datos se guardan en Render, no en este repositorio.

Las fotos de los productos se guardan en Supabase Storage. La guía está en [`GUIA_IMAGENES_SUPABASE.md`](GUIA_IMAGENES_SUPABASE.md).

## Próximos pasos

- Pasar el pago en línea a producción con la cuenta de Mercado Pago del restaurante.
- Estados "En camino" y "Entregado" desde el panel, con el despacho del pedido.
- Fotos de todos los productos del menú.
