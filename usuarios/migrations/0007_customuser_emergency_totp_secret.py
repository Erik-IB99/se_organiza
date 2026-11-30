from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('usuarios', '0006_customuser_is_emergency_admin'),
    ]

    operations = [
        migrations.AddField(
            model_name='customuser',
            name='emergency_totp_secret',
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
    ]
