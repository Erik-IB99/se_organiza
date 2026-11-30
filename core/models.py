from django.contrib.auth import get_user_model
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.core.exceptions import ValidationError


class ConfiguracaoEstabelecimento(models.Model):
    nome = models.CharField(max_length=150)
    documento = models.CharField(max_length=30, blank=True, null=True, unique=True)
    telefone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    endereco = models.CharField(max_length=255, blank=True)
    cidade_estado = models.CharField(max_length=120, blank=True)
    observacoes = models.TextField(blank=True)
    emblema = models.ImageField(upload_to='emblemas_empresas', blank=True, null=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuracao do estabelecimento'
        verbose_name_plural = 'Configuracoes do estabelecimento'

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        if self.documento is not None:
            self.documento = (self.documento or '').strip() or None
        return super().save(*args, **kwargs)


def normalizar_codigo_barras(codigo_barras):
    codigo_barras = (codigo_barras or '').strip()
    return codigo_barras or None


class Produto(models.Model):
    nome = models.CharField(max_length=100)
    quantidade = models.IntegerField()
    valor = models.DecimalField(max_digits=10, decimal_places=2)
    descricao = models.TextField(blank=True)
    codigo_barras = models.CharField(max_length=64, blank=True, null=True)
    foto = models.ImageField(upload_to='core/static/fotos_produtos', blank=True, null=True)
    empresa = models.ForeignKey(ConfiguracaoEstabelecimento, on_delete=models.PROTECT, null=True, blank=True, related_name='produtos')

    class Meta:
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['empresa', 'codigo_barras'],
                condition=Q(codigo_barras__isnull=False),
                name='uniq_produto_empresa_codigo_barras',
            )
        ]

    def save(self, *args, **kwargs):
        self.codigo_barras = normalizar_codigo_barras(self.codigo_barras)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nome


class Venda(models.Model):
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE)
    numero_venda = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    quantidade = models.PositiveIntegerField()
    data_venda = models.DateField(default=timezone.now)
    valor_total = models.DecimalField(max_digits=10, decimal_places=2)
    desconto_valor = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    desconto_percentual = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    grupo_venda = models.CharField(max_length=36, blank=True, null=True, db_index=True)
    cliente_nome = models.CharField(max_length=120, blank=True)
    cliente_documento = models.CharField(max_length=30, blank=True)
    cliente_contato = models.CharField(max_length=60, blank=True)
    user = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)
    vendedor_nome = models.CharField(max_length=150, blank=True)
    empresa = models.ForeignKey(ConfiguracaoEstabelecimento, on_delete=models.PROTECT, null=True, blank=True, related_name='vendas')
    foto = models.ImageField(upload_to='core/static/fotos_produtos', blank=True, null=True)

    def __str__(self):
        return f'{self.produto.nome} - {self.data_venda}'


class Anotacao(models.Model):
    titulo = models.CharField(max_length=120, blank=True)
    conteudo = models.TextField(blank=True)
    user = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name='anotacoes')
    empresa = models.ForeignKey(
        ConfiguracaoEstabelecimento,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='anotacoes',
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-atualizado_em', '-id']
        verbose_name = 'Anotacao'
        verbose_name_plural = 'Anotacoes'

    def clean(self):
        if not (self.titulo or self.conteudo):
            raise ValidationError('Informe um titulo ou o conteudo da anotacao.')

    def __str__(self):
        return self.titulo or f'Anotacao {self.pk}'
