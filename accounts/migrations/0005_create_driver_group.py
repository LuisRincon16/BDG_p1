from django.db import migrations


def create_driver_group(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    database = schema_editor.connection.alias
    Group.objects.using(database).get_or_create(name="Domiciliarios")


def remove_driver_group(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    database = schema_editor.connection.alias
    Group.objects.using(database).filter(name="Domiciliarios").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_deliveryprofile"),
    ]

    operations = [
        migrations.RunPython(create_driver_group, remove_driver_group),
    ]
