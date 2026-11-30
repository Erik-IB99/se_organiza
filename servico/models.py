from django.conf import settings
from django.db import models
from django.utils import timezone
from core.models import ConfiguracaoEstabelecimento

class Servico(models.Model):
    servico_prestado = models.CharField(max_length=255)
    valor_cobrado = models.DecimalField(max_digits=10, decimal_places=2)
    data = models.DateField(default=timezone.localdate)
    grupo_servico = models.CharField(max_length=36, blank=True, null=True, db_index=True)
    cliente_nome = models.CharField(max_length=120, blank=True)
    cliente_documento = models.CharField(max_length=30, blank=True)
    cliente_contato = models.CharField(max_length=60, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    empresa = models.ForeignKey(ConfiguracaoEstabelecimento, on_delete=models.PROTECT, null=True, blank=True, related_name='servicos')

    def __str__(self):
        return self.servico_prestado
