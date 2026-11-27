from django.db import migrations


def create_sections(apps, schema_editor):
    Section = apps.get_model("sop", "Section")
    for number in range(1, 7):
        Section.objects.get_or_create(number=number)


class Migration(migrations.Migration):
    dependencies = [("sop", "0001_initial")]
    operations = [migrations.RunPython(create_sections, migrations.RunPython.noop)]
