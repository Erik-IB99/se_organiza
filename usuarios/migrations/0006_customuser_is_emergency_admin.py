from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('usuarios', '0005_customuser_empresa'),
    ]

    operations = [
        migrations.AddField(
            model_name='customuser',
            name='is_emergency_admin',
            field=models.BooleanField(default=False),
        ),
    ]
