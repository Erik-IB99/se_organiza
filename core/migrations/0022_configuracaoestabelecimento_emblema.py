from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0021_anotacao'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracaoestabelecimento',
            name='emblema',
            field=models.ImageField(blank=True, null=True, upload_to='emblemas_empresas'),
        ),
    ]
