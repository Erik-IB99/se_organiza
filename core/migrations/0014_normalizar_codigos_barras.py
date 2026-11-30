from django.db import migrations


def normalizar_codigos_barras(apps, schema_editor):
    Produto = apps.get_model('core', 'Produto')

    for produto in Produto.objects.exclude(codigo_barras__isnull=True):
        codigo_normalizado = (produto.codigo_barras or '').strip() or None
        if produto.codigo_barras != codigo_normalizado:
            produto.codigo_barras = codigo_normalizado
            produto.save(update_fields=['codigo_barras'])


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0013_produto_codigo_barras_and_ordering'),
    ]

    operations = [
        migrations.RunPython(normalizar_codigos_barras, migrations.RunPython.noop),
    ]
