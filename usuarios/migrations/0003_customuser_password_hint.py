from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('usuarios', '0002_customuser_authorization_password'),
    ]

    operations = [
        migrations.AddField(
            model_name='customuser',
            name='password_hint',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
