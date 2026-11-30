from django.conf import settings
from django.conf.urls.static import static
from django.urls import path



from .views import (anotacoes, buscar_produto, cadastrar_produto,
                    cancelar_venda, configuracao_estabelecimento,
                    cadastro_empresa, catalogo,
                    catalogo_publico,
                    deletar_produto, estatisticas_anuais, estatisticas_globais,
                    estatisticas_mensais, estatisticas_vendas, excluir_venda,
                    index, listar_produto,
                    menu_estatisticas, modificar_produto, nota_venda,
                    produtos_estoque, produto, realizar_venda, vendas_concluidas)

urlpatterns = [
    path('', index, name='index'),
    path('anotacoes/', anotacoes, name='anotacoes'),
    path('cadastro_empresa/', cadastro_empresa, name='cadastro_empresa'),
    path('produto/<int:pk>/', produto, name='produto'),
    path('configuracao_estabelecimento/', configuracao_estabelecimento, name='configuracao_estabelecimento'),
    path('cadastrar_produto/', cadastrar_produto, name='cadastrar_produto'),
    path('listar_produto/', listar_produto, name='listar_produto'),
    path('catalogo/', catalogo, name='catalogo'),
    path('catalogo/publico/<str:token>/', catalogo_publico, name='catalogo_publico'),
    path('vendas_concluidas/', vendas_concluidas, name='vendas_concluidas'),
    path('buscar_produto/', buscar_produto, name='buscar_produto'),
    path('modificar_produto/<int:produto_id>/', modificar_produto, name='modificar_produto'),
    path('realizar_venda/', realizar_venda, name='realizar_venda'),
    path('deletar_produto/<int:produto_id>/', deletar_produto, name='deletar_produto'),
    path('produtos_estoque/', produtos_estoque, name='produtos_estoque'),
    path('estatisticas_vendas/', estatisticas_vendas, name='estatisticas_vendas'),
    path('menu_estatisticas/', menu_estatisticas, name='menu_estatisticas'),
    path('estatisticas_globais/', estatisticas_globais, name='estatisticas_globais'),
    path('excluir_venda/<int:venda_id>/', excluir_venda, name='excluir_venda'),
    path('estatisticas_anuais/', estatisticas_anuais, name='estatisticas_anuais'),
    path('estatisticas_mensais/', estatisticas_mensais, name='estatisticas_mensais'),
    path('cancelar_venda/<int:venda_id>/', cancelar_venda, name='cancelar_venda'),
    path('nota_venda/<int:venda_id>/', nota_venda, name='nota_venda'),

]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
