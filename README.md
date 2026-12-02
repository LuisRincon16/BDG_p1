# Burger Dog Grill

Aplicación web para apoyar los pedidos a domicilio de Burger Dog Grill, en Garzón, Huila. Es un proyecto académico que sigue en desarrollo. Por ahora tiene registro de clientes e inicio de sesión.

**Sitio en línea:** https://burger-dog-grill.onrender.com/

> Está en el plan gratuito de Render: si nadie la ha abierto en un rato, la primera carga puede tardar cerca de un minuto.

## Tecnologías

- Python y Django
- HTML, CSS y JavaScript
- SQLite para trabajar localmente; PostgreSQL al desplegar

## Ejecutar en Windows

Abre una terminal en esta carpeta y ejecuta:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Después abre `http://127.0.0.1:8000/`. Django pide el correo y la contraseña del administrador en la terminal. Para crear cuentas de cajero o cocina, entra al panel `/admin/` y asígnales el grupo correspondiente.

Los cajeros entran a `/menu/gestionar/` para crear, editar y quitar productos y
categorías. En `/menu/pedidos/` revisan los pedidos: aprueban los nuevos y los
envían a preparación. La cocina ve allí los pedidos confirmados, los abre para
consultar productos, cantidades y especificaciones, y los marca como listos
para despacho. Las cuentas de cliente no pueden entrar a esas pantallas ni
gestionar el menú.

La configuración de despliegue está en `render.yaml`. Las claves y la dirección de la base de datos se agregan en Render; no se guardan en este repositorio.

Las imágenes de los productos se guardan en Supabase Storage cuando el proyecto
corre en Render. Para configurarlo y subir las fotos que ya existen, sigue
[`GUIA_IMAGENES_SUPABASE.md`](GUIA_IMAGENES_SUPABASE.md).
