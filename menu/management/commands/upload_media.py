"""Sube los archivos locales de ``media/`` al almacenamiento remoto configurado.

Se usa una sola vez (o cada vez que agregues imágenes nuevas en local) para que
las fotos que ya funcionan en tu computador también existan en Supabase Storage
y no se pierdan cuando Render reinicie el servicio.
"""

from pathlib import Path

from django.conf import settings
from django.core.files.base import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from menu.models import Product


class Command(BaseCommand):
    help = "Copia los archivos de media/ al almacenamiento remoto (Supabase Storage)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Muestra qué archivos se subirían, sin subir nada.",
        )
        parser.add_argument(
            "--overwrite",
            action="store_true",
            help="Reemplaza los archivos que ya existan en el almacenamiento remoto.",
        )

    def handle(self, *args, **options):
        backend = settings.STORAGES["default"]["BACKEND"]
        if backend.endswith("FileSystemStorage"):
            raise CommandError(
                "El almacenamiento remoto no está configurado. Define las variables "
                "SUPABASE_S3_ENDPOINT, SUPABASE_S3_ACCESS_KEY, SUPABASE_S3_SECRET_KEY "
                "y SUPABASE_STORAGE_BUCKET antes de ejecutar este comando."
            )

        media_root = Path(settings.MEDIA_ROOT)
        if not media_root.is_dir():
            raise CommandError(f"No existe la carpeta de media: {media_root}")

        files = sorted(path for path in media_root.rglob("*") if path.is_file())
        if not files:
            self.stdout.write("No hay archivos en media/ para subir.")
            return

        dry_run = options["dry_run"]
        overwrite = options["overwrite"]
        uploaded = skipped = failed = 0

        for path in files:
            name = path.relative_to(media_root).as_posix()
            exists = default_storage.exists(name)

            if exists and not overwrite:
                skipped += 1
                self.stdout.write(f"= ya existe: {name}")
                continue
            if dry_run:
                uploaded += 1
                self.stdout.write(f"+ se subiría: {name}")
                continue

            try:
                if exists:
                    default_storage.delete(name)
                with path.open("rb") as handle:
                    saved_name = default_storage.save(name, File(handle))
            except Exception as error:  # noqa: BLE001 - se reporta y se continúa
                failed += 1
                self.stderr.write(f"x error con {name}: {error}")
                continue

            uploaded += 1
            if saved_name != name:
                self.stderr.write(
                    f"! {name} se guardó como {saved_name}; revisa el nombre en la base de datos."
                )
            else:
                self.stdout.write(f"+ subido: {name}")

        if not dry_run:
            self._check_products()

        self.stdout.write(
            self.style.SUCCESS(
                f"Listo. Subidos: {uploaded}, ya existentes: {skipped}, errores: {failed}."
            )
        )

    def _check_products(self):
        """Avisa si algún producto apunta a una imagen que no está en el almacenamiento."""
        missing = [
            product.image.name
            for product in Product.objects.exclude(image="")
            if not default_storage.exists(product.image.name)
        ]
        if missing:
            self.stderr.write(
                "Estos productos siguen apuntando a imágenes que no existen en el "
                "almacenamiento remoto:"
            )
            for name in missing:
                self.stderr.write(f"  - {name}")
