from django.urls import path

from .views import ExcluirServicoView, ServicoListView, ServicoStatsView, cadastrar_servico, nota_servico

app_name = 'servico'

urlpatterns = [
    path('servico/', cadastrar_servico, name='Servico'),
    path('listar/', ServicoListView.as_view(), name='Lista_servico'),
    path('estatisticas/', ServicoStatsView.as_view(), name='estatisticas_servicos'),
    path('excluir/<int:pk>/', ExcluirServicoView.as_view(), name='excluir_servico'),
    path('nota/<int:servico_id>/', nota_servico, name='nota_servico'),
]
