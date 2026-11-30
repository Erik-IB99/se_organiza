from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0015_venda_grupo_venda'),
    ]

    operations = [
        migrations.CreateModel(
            name='ConfiguracaoEstabelecimento',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nome', models.CharField(max_length=150)),
                ('documento', models.CharField(blank=True, max_length=30)),
                ('telefone', models.CharField(blank=True, max_length=30)),
                ('email', models.EmailField(blank=True, max_length=254)),
                ('endereco', models.CharField(blank=True, max_length=255)),
                ('cidade_estado', models.CharField(blank=True, max_length=120)),
                ('observacoes', models.TextField(blank=True)),
                ('atualizado_em', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Configuracao do estabelecimento',
                'verbose_name_plural': 'Configuracoes do estabelecimento',
            },
        ),
        migrations.AddField(
            model_name='venda',
            name='cliente_contato',
            field=models.CharField(blank=True, max_length=60),
        ),
        migrations.AddField(
            model_name='venda',
            name='cliente_documento',
            field=models.CharField(blank=True, max_length=30),
        ),
        migrations.AddField(
            model_name='venda',
            name='cliente_nome',
            field=models.CharField(blank=True, max_length=120),
        ),
    ]
