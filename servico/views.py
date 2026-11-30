import uuid
from decimal import Decimal

from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db.models import Count, Sum
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import DeleteView, ListView, TemplateView

from core.models import ConfiguracaoEstabelecimento

from .forms import ServicoForm
from .models import Servico

CARRINHO_SERVICO_SESSION_KEY = 'carrinho_servico'


def calcular_percentual_crescimento(valor_atual, valor_anterior):
    valor_atual = valor_atual or Decimal('0')
    valor_anterior = valor_anterior or Decimal('0')

    if valor_anterior == 0:
        if valor_atual == 0:
            return Decimal('0')
        return Decimal('100')

    return ((valor_atual - valor_anterior) / valor_anterior) * Decimal('100')


def nome_mes_pt_br(numero_mes):
    meses = [
        '',
        'Janeiro',
        'Fevereiro',
        'Março',
        'Abril',
        'Maio',
        'Junho',
        'Julho',
        'Agosto',
        'Setembro',
        'Outubro',
        'Novembro',
        'Dezembro',
    ]
    if 1 <= numero_mes < len(meses):
        return meses[numero_mes]
    return ''


def obter_anos_com_servicos(empresa):
    anos = [
        data.year
        for data in Servico.objects.filter(empresa=empresa).dates('data', 'year', order='DESC')
    ]
    ano_atual = timezone.localdate().year
    if ano_atual not in anos:
        anos.insert(0, ano_atual)
    return anos


def obter_configuracao_estabelecimento():
    return ConfiguracaoEstabelecimento.objects.order_by('id').first()


def obter_empresa_do_usuario(user):
    return getattr(user, 'empresa', None) if getattr(user, 'is_authenticated', False) else None


def obter_carrinho_servico(request):
    return request.session.get(CARRINHO_SERVICO_SESSION_KEY, [])


def salvar_carrinho_servico(request, carrinho):
    request.session[CARRINHO_SERVICO_SESSION_KEY] = carrinho
    request.session.modified = True


def limpar_carrinho_servico(request):
    if CARRINHO_SERVICO_SESSION_KEY in request.session:
        del request.session[CARRINHO_SERVICO_SESSION_KEY]
        request.session.modified = True


def calcular_total_carrinho(carrinho):
    total = Decimal('0')
    for item in carrinho:
        total += Decimal(item['valor_cobrado'])
    return total


def montar_contexto_servico(request, **kwargs):
    empresa = obter_empresa_do_usuario(request.user)
    contexto = {
        'form': kwargs.pop('form', ServicoForm(initial={'data': timezone.localdate()})),
        'hoje': timezone.localdate(),
        'carrinho': kwargs.pop('carrinho', obter_carrinho_servico(request)),
        'total_carrinho': kwargs.pop('total_carrinho', Decimal('0')),
        'configuracao_estabelecimento': empresa or obter_configuracao_estabelecimento(),
    }
    contexto.update(kwargs)
    return contexto


@login_required(login_url='usuarios:login')
def cadastrar_servico(request):
    carrinho = obter_carrinho_servico(request)
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    if request.method == 'POST':
        acao = request.POST.get('acao', 'adicionar')

        if acao == 'remover_item':
            indice_str = request.POST.get('item_indice')
            try:
                indice = int(indice_str)
                if 0 <= indice < len(carrinho):
                    carrinho.pop(indice)
                    salvar_carrinho_servico(request, carrinho)
            except (TypeError, ValueError):
                pass

            return render(request, 'Servico.html', montar_contexto_servico(
                request,
                carrinho=carrinho,
                total_carrinho=calcular_total_carrinho(carrinho),
                success_message='Serviço removido da lista em andamento.',
            ))

        if acao == 'cancelar_lista':
            limpar_carrinho_servico(request)
            return render(request, 'Servico.html', montar_contexto_servico(
                request,
                carrinho=[],
                total_carrinho=Decimal('0'),
                success_message='Lista de serviços cancelada.',
            ))

        if acao == 'finalizar_servico':
            if not carrinho:
                return render(request, 'Servico.html', montar_contexto_servico(
                    request,
                    carrinho=[],
                    total_carrinho=Decimal('0'),
                    error_message='Adicione pelo menos um serviço antes de finalizar.',
                ))

            cliente_nome = (request.POST.get('cliente_nome') or '').strip()
            cliente_documento = (request.POST.get('cliente_documento') or '').strip()
            cliente_contato = (request.POST.get('cliente_contato') or '').strip()
            grupo_servico = str(uuid.uuid4())
            servico_ids = []

            for item in carrinho:
                servico = Servico.objects.create(
                    servico_prestado=item['servico_prestado'],
                    valor_cobrado=Decimal(item['valor_cobrado']),
                    data=item['data'],
                    grupo_servico=grupo_servico,
                    cliente_nome=cliente_nome,
                    cliente_documento=cliente_documento,
                    cliente_contato=cliente_contato,
                    usuario=request.user,
                    empresa=empresa,
                )
                servico_ids.append(servico.id)

            limpar_carrinho_servico(request)
            return redirect('servico:nota_servico', servico_id=servico_ids[0])

        form = ServicoForm(request.POST)
        if form.is_valid():
            carrinho.append({
                'servico_prestado': form.cleaned_data['servico_prestado'],
                'valor_cobrado': str(form.cleaned_data['valor_cobrado']),
                'data': form.cleaned_data['data'].isoformat(),
            })
            salvar_carrinho_servico(request, carrinho)
            return render(request, 'Servico.html', montar_contexto_servico(
                request,
                form=ServicoForm(initial={'data': timezone.localdate()}),
                carrinho=carrinho,
                total_carrinho=calcular_total_carrinho(carrinho),
                success_message='Serviço adicionado à lista.',
            ))

        return render(request, 'Servico.html', montar_contexto_servico(
            request,
            form=form,
            carrinho=carrinho,
            total_carrinho=calcular_total_carrinho(carrinho),
            error_message='Revise os dados do serviço informado.',
        ))

    return render(request, 'Servico.html', montar_contexto_servico(
        request,
        carrinho=carrinho,
        total_carrinho=calcular_total_carrinho(carrinho),
    ))


@login_required(login_url='usuarios:login')
def nota_servico(request, servico_id):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    servico = get_object_or_404(Servico.objects.select_related('usuario'), id=servico_id, empresa=empresa)
    usuario_limitado = request.user.groups.filter(name='Limitados').exists()
    if request.user != servico.usuario and usuario_limitado:
        return HttpResponseForbidden("Você não tem permissão para visualizar esta nota.")

    servicos_relacionados = [servico]
    if servico.grupo_servico:
        servicos_relacionados = list(
            Servico.objects.select_related('usuario')
            .filter(grupo_servico=servico.grupo_servico, empresa=empresa)
            .order_by('id')
        )

    total_servico = sum((item.valor_cobrado for item in servicos_relacionados), Decimal('0'))

    return render(request, 'nota_servico.html', {
        'servico': servico,
        'servicos_relacionados': servicos_relacionados,
        'total_servico': total_servico,
        'configuracao_estabelecimento': empresa or obter_configuracao_estabelecimento(),
    })


class ServicoListView(LoginRequiredMixin, ListView):
    login_url = reverse_lazy('usuarios:login')
    model = Servico
    template_name = 'Lista_servico.html'
    context_object_name = 'servicos'
    ordering = ['-data', '-id']

    def get_queryset(self):
        empresa = obter_empresa_do_usuario(self.request.user)
        if empresa is None:
            return Servico.objects.none()

        queryset = Servico.objects.filter(empresa=empresa).select_related('usuario').order_by(*self.ordering)
        if self.request.user.is_superuser:
            return queryset
        return queryset.filter(usuario=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        servicos = context['servicos']
        hoje = timezone.localdate()
        context['valor_total'] = servicos.aggregate(total=Sum('valor_cobrado'))['total'] or 0
        context['quantidade_servicos_mes'] = servicos.filter(data__year=hoje.year, data__month=hoje.month).count()
        return context


class ServicoStatsView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    login_url = reverse_lazy('usuarios:login')
    template_name = 'estatisticas_servicos.html'

    def test_func(self):
        return not self.request.user.groups.filter(name='Limitados').exists()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        empresa = obter_empresa_do_usuario(self.request.user)
        if empresa is None:
            return context

        hoje = timezone.localdate()
        ano_atual = timezone.localdate().year
        ano_anterior = ano_atual - 1
        mes_atual = hoje.month
        ano_selecionado = self.request.GET.get('ano')
        try:
            ano_relatorio = int(ano_selecionado) if ano_selecionado else ano_atual
        except ValueError:
            ano_relatorio = ano_atual

        anos = obter_anos_com_servicos(empresa)
        if ano_relatorio not in anos:
            anos = sorted(set(anos + [ano_relatorio]), reverse=True)

        servicos = Servico.objects.filter(empresa=empresa).select_related('usuario').order_by('-data', '-id')
        faturamento_ano = servicos.filter(data__year=ano_atual).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
        faturamento_ano_anterior = servicos.filter(data__year=ano_anterior).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
        faturamento_mes = servicos.filter(data__year=ano_atual, data__month=mes_atual).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
        ano_mes_anterior = ano_atual if mes_atual > 1 else ano_atual - 1
        mes_anterior = mes_atual - 1 if mes_atual > 1 else 12
        faturamento_mes_anterior = servicos.filter(data__year=ano_mes_anterior, data__month=mes_anterior).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
        quantidade_ano = servicos.filter(data__year=ano_atual).count()
        quantidade_mes = servicos.filter(data__year=ano_atual, data__month=mes_atual).count()
        servicos_mes = servicos.filter(data__year=ano_atual, data__month=mes_atual)
        servicos_ano = servicos.filter(data__year=ano_relatorio)
        faturamento_relatorio_ano = servicos_ano.aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
        faturamento_relatorio_ano_anterior = servicos.filter(data__year=ano_relatorio - 1).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
        totais_por_mes = {
            item['data__month']: item['total'] or Decimal('0')
            for item in servicos.filter(data__year=ano_relatorio)
            .values('data__month')
            .annotate(total=Sum('valor_cobrado'))
        }
        servicos_mensais = [
            {
                'mes': indice,
                'nome_mes': nome_mes_pt_br(indice),
                'total': totais_por_mes.get(indice, Decimal('0')),
            }
            for indice in range(1, 13)
        ]
        totais_por_ano = list(
            servicos.values('data__year')
            .annotate(total=Sum('valor_cobrado'), quantidade=Count('id'))
            .order_by('data__year')
        )

        context.update({
            'anos': anos,
            'ano_atual': ano_atual,
            'ano_relatorio': ano_relatorio,
            'rotulo_mes_atual': f'{nome_mes_pt_br(mes_atual)} de {ano_atual}',
            'rotulo_mes_anterior': f'{nome_mes_pt_br(mes_anterior)} de {ano_mes_anterior}',
            'quantidade_total': servicos.count(),
            'quantidade_ano': quantidade_ano,
            'quantidade_mes': quantidade_mes,
            'faturamento_mes': faturamento_mes,
            'faturamento_mes_anterior': faturamento_mes_anterior,
            'faturamento_ano': faturamento_ano,
            'faturamento_ano_anterior': faturamento_ano_anterior,
            'faturamento_relatorio_ano': faturamento_relatorio_ano,
            'faturamento_relatorio_ano_anterior': faturamento_relatorio_ano_anterior,
            'percentual_crescimento_mensal': calcular_percentual_crescimento(faturamento_mes, faturamento_mes_anterior),
            'percentual_crescimento_anual': calcular_percentual_crescimento(faturamento_ano, faturamento_ano_anterior),
            'percentual_crescimento_relatorio_anual': calcular_percentual_crescimento(faturamento_relatorio_ano, faturamento_relatorio_ano_anterior),
            'servicos_mes': servicos_mes,
            'servicos_ano': servicos_ano,
            'servicos_mensais': servicos_mensais,
            'totais_por_ano': totais_por_ano,
            'mais_frequentes': servicos.values('servico_prestado').annotate(total=Count('id'), valor=Sum('valor_cobrado')).order_by('-total', 'servico_prestado')[:10],
            'por_usuario': servicos.values('usuario__username').annotate(total=Count('id'), valor=Sum('valor_cobrado')).order_by('-valor', 'usuario__username')[:10],
            'grafico_mensal_labels': [item['nome_mes'] for item in servicos_mensais],
            'grafico_mensal_valores': [float(item['total']) for item in servicos_mensais],
            'grafico_anual_labels': [str(item['data__year']) for item in totais_por_ano if item['data__year'] is not None],
            'grafico_anual_valores': [float(item['total'] or 0) for item in totais_por_ano if item['data__year'] is not None],
        })
        return context


class ExcluirServicoView(LoginRequiredMixin, UserPassesTestMixin, DeleteView):
    login_url = reverse_lazy('usuarios:login')
    model = Servico
    success_url = reverse_lazy('servico:Lista_servico')
    template_name = 'confirmar_exclusao.html'

    def test_func(self):
        return self.request.user.is_superuser

    def get_queryset(self):
        empresa = obter_empresa_do_usuario(self.request.user)
        if empresa is None:
            return Servico.objects.none()
        return super().get_queryset().filter(empresa=empresa)
