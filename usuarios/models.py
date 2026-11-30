from django.db import models
from django.contrib.auth.models import AbstractUser
import re

class CustomUser(AbstractUser):
    cpf = models.CharField(max_length=11, unique=True, blank=True, null=True)
    empresa = models.ForeignKey('core.ConfiguracaoEstabelecimento', on_delete=models.PROTECT, null=True, blank=True, related_name='usuarios')
    authorization_password = models.CharField(max_length=255, blank=True, null=True)
    password_hint = models.CharField(max_length=255, blank=True, null=True)
    is_emergency_admin = models.BooleanField(default=False)
    emergency_totp_secret = models.CharField(max_length=64, blank=True, null=True)

    def save(self, *args, **kwargs):
        if self.cpf:
            self.cpf = re.sub(r'\D', '', self.cpf) or None
        super().save(*args, **kwargs)
