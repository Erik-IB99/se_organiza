from django.contrib import admin

from .models import ConfiguracaoEstabelecimento, Produto, Venda


@admin.register(ConfiguracaoEstabelecimento)
class ConfiguracaoEstabelecimentoAdmin(admin.ModelAdmin):
    list_display = ('nome', 'documento', 'telefone', 'email', 'atualizado_em')


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = ('nome', 'quantidade', 'valor', 'codigo_barras')
    search_fields = ('nome', 'codigo_barras')


@admin.register(Venda)
class VendaAdmin(admin.ModelAdmin):
    list_display = ('id', 'numero_venda', 'produto', 'quantidade', 'valor_total', 'data_venda', 'cliente_nome', 'user')
    list_filter = ('data_venda',)
    search_fields = ('produto__nome', 'cliente_nome', 'cliente_documento', 'grupo_venda', 'numero_venda')


