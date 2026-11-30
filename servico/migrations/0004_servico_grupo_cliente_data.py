from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ('servico', '0003_rename_nome_servico_servico_servico_prestado'),
    ]

    operations = [
        migrations.AddField(
            model_name='servico',
            name='cliente_contato',
            field=models.CharField(blank=True, max_length=60),
        ),
        migrations.AddField(
            model_name='servico',
            name='cliente_documento',
            field=models.CharField(blank=True, max_length=30),
        ),
        migrations.AddField(
            model_name='servico',
            name='cliente_nome',
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name='servico',
            name='grupo_servico',
            field=models.CharField(blank=True, db_index=True, max_length=36, null=True),
        ),
        migrations.AlterField(
            model_name='servico',
            name='data',
            field=models.DateField(default=django.utils.timezone.localdate),
        ),
    ]
