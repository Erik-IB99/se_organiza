import logging
import uuid
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core import signing
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, F, Max, Sum
from django.db.models.functions import Lower
from django.http import Http404, HttpResponseForbidden
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from servico.models import Servico

from .forms import CadastroEmpresaComAdminForm, ConfiguracaoEstabelecimentoForm, ProdutoForm
from .models import Anotacao, ConfiguracaoEstabelecimento, Produto, Venda, normalizar_codigo_barras
from .tenant import is_emergency_admin

logger = logging.getLogger(__name__)
CARRINHO_VENDA_SESSION_KEY = 'carrinho_venda'
MESES_PT_BR = [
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


def is_not_limited(user):
    return user.is_authenticated and not user.groups.filter(name='Limitados').exists()


def calcular_percentual_crescimento(valor_atual, valor_anterior):
    valor_atual = valor_atual or Decimal('0')
    valor_anterior = valor_anterior or Decimal('0')

    if valor_anterior == 0:
        if valor_atual == 0:
            return Decimal('0')
        return Decimal('100')

    return ((valor_atual - valor_anterior) / valor_anterior) * Decimal('100')


def obter_referencia_mes_anterior(ano, mes):
    if mes == 1:
        return ano - 1, 12
    return ano, mes - 1


def nome_mes_pt_br(numero_mes):
    if 1 <= numero_mes < len(MESES_PT_BR):
        return MESES_PT_BR[numero_mes]
    return ''


def buscar_produto_por_codigo(codigo_barras, empresa=None):
    codigo_barras = normalizar_codigo_barras(codigo_barras)
    if not codigo_barras:
        return None

    queryset = Produto.objects
    if empresa is not None:
        queryset = queryset.filter(empresa=empresa)

    try:
        return queryset.get(codigo_barras=codigo_barras)
    except Produto.DoesNotExist:
        return None


def ordenar_produtos_alfabeticamente(produtos):
    return sorted(
        produtos,
        key=lambda produto: (
            unicodedata.normalize('NFKD', produto.nome or '')
            .encode('ascii', 'ignore')
            .decode('ascii')
            .casefold(),
            produto.id,
        )
    )


def gerar_token_catalogo_publico(empresa):
    return signing.dumps(str(empresa.id), salt='catalogo-publico')


def obter_empresa_do_token_catalogo(token):
    try:
        empresa_id = signing.loads(token, salt='catalogo-publico')
        return ConfiguracaoEstabelecimento.objects.get(id=empresa_id)
    except (signing.BadSignature, ConfiguracaoEstabelecimento.DoesNotExist, TypeError, ValueError):
        raise Http404('Catálogo não encontrado.')


def montar_contexto_catalogo(request, empresa, publico=False):
    produtos = ordenar_produtos_alfabeticamente(
        Produto.objects.filter(empresa=empresa, quantidade__gte=1)
    )
    mensagem = "Nenhum produto disponível no catálogo." if not produtos else None
    catalogo_publico_url = request.build_absolute_uri(
        reverse('catalogo_publico', args=[gerar_token_catalogo_publico(empresa)])
    )

    return {
        'produtos': produtos,
        'mensagem': mensagem,
        'configuracao_estabelecimento': empresa,
        'usuario_limitado': request.user.groups.filter(name='Limitados').exists() if getattr(request.user, 'is_authenticated', False) else False,
        'catalogo_publico_url': catalogo_publico_url,
        'publico': publico,
        'can_manage_catalogo': getattr(request.user, 'is_authenticated', False) and not publico,
    }


def obter_carrinho_venda(request):
    return request.session.get(CARRINHO_VENDA_SESSION_KEY, [])


def salvar_carrinho_venda(request, carrinho):
    request.session[CARRINHO_VENDA_SESSION_KEY] = carrinho
    request.session.modified = True


def limpar_carrinho_venda(request):
    if CARRINHO_VENDA_SESSION_KEY in request.session:
        del request.session[CARRINHO_VENDA_SESSION_KEY]
        request.session.modified = True


def calcular_total_carrinho(carrinho):
    total = Decimal('0')
    for item in carrinho:
        total += Decimal(item['valor_total'])
    return total


def montar_contexto_venda(user=None, **kwargs):
    empresa = obter_empresa_do_usuario(user)
    contexto = {
        'produtos': Produto.objects.none() if empresa is None else Produto.objects.filter(empresa=empresa).order_by(Lower('nome'), 'id'),
        'hoje': timezone.localdate(),
        'carrinho': kwargs.pop('carrinho', []),
        'total_carrinho': kwargs.pop('total_carrinho', Decimal('0')),
        'configuracao_estabelecimento': obter_empresa_do_usuario(user) or obter_configuracao_estabelecimento(),
    }
    contexto.update(kwargs)
    return contexto


def obter_configuracao_estabelecimento():
    return ConfiguracaoEstabelecimento.objects.order_by('id').first()


def obter_empresa_do_usuario(user):
    return getattr(user, 'empresa', None) if getattr(user, 'is_authenticated', False) else None


def proximo_numero_venda_empresa(empresa):
    ConfiguracaoEstabelecimento.objects.select_for_update().filter(id=empresa.id).first()
    ultimo_numero = (
        Venda.objects.filter(empresa=empresa)
        .aggregate(ultimo=Max('numero_venda'))
        .get('ultimo')
        or 0
    )
    return ultimo_numero + 1


def index(request):
    user = request.user
    is_limited_user = user.is_authenticated and user.groups.filter(name='Limitados').exists()
    configuracao_estabelecimento = obter_empresa_do_usuario(user)

    if user.is_authenticated and user.is_superuser and configuracao_estabelecimento is None and not is_emergency_admin(user):
        return redirect('cadastro_empresa')

    return render(request, 'index.html', {
        'is_limited_user': is_limited_user,
        'configuracao_estabelecimento': configuracao_estabelecimento,
    })


@login_required(login_url='usuarios:login')
def anotacoes(request):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    if request.method == 'POST':
        def redirecionar_anotacoes(fragmento=''):
            destino = reverse('anotacoes')
            if fragmento:
                destino = f'{destino}#{fragmento}'
            return redirect(destino)

        acao = request.POST.get('acao')
        anotacao_id = request.POST.get('anotacao_id')
        titulo = (request.POST.get('titulo') or '').strip()
        conteudo = (request.POST.get('conteudo') or '').strip()

        if acao == 'criar':
            if not (titulo or conteudo):
                messages.error(request, 'Preencha o título ou o conteúdo da anotação.')
            else:
                Anotacao.objects.create(
                    titulo=titulo,
                    conteudo=conteudo,
                    user=request.user,
                    empresa=empresa,
                )
                messages.success(request, 'Anotação criada com sucesso.')
            return redirecionar_anotacoes('topo-anotacoes')

        anotacao = get_object_or_404(
            Anotacao,
            id=anotacao_id,
            user=request.user,
            empresa=empresa,
        )

        if acao == 'salvar':
            if not (titulo or conteudo):
                messages.error(request, 'A anotação precisa ter título ou conteúdo.')
            else:
                anotacao.titulo = titulo
                anotacao.conteudo = conteudo
                anotacao.save(update_fields=['titulo', 'conteudo', 'atualizado_em'])
                messages.success(request, 'Anotação atualizada com sucesso.')
            return redirecionar_anotacoes(f'anotacao-{anotacao.id}')

        if acao == 'excluir':
            anotacao.delete()
            messages.success(request, 'Anotação excluída com sucesso.')
            return redirecionar_anotacoes('topo-anotacoes')

    anotacoes_usuario = Anotacao.objects.filter(
        user=request.user,
        empresa=empresa,
    )
    return render(request, 'anotacoes.html', {
        'anotacoes': anotacoes_usuario,
    })


def cadastro_empresa(request):
    if request.user.is_authenticated:
        return redirect('index')

    if request.method == 'POST':
        form = CadastroEmpresaComAdminForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                empresa = ConfiguracaoEstabelecimento.objects.create(
                    nome=form.cleaned_data['nome'],
                    documento=form.cleaned_data.get('documento'),
                    telefone=form.cleaned_data.get('telefone', ''),
                    email=form.cleaned_data.get('email', ''),
                    endereco=form.cleaned_data.get('endereco', ''),
                    cidade_estado=form.cleaned_data.get('cidade_estado', ''),
                    observacoes=form.cleaned_data.get('observacoes', ''),
                    emblema=form.cleaned_data.get('emblema'),
                )

                User = get_user_model()
                senha = form.cleaned_data['admin_password']
                admin_user = User.objects.create(
                    username=form.cleaned_data['admin_username'],
                    cpf=form.cleaned_data['admin_cpf'],
                    password_hint=form.cleaned_data['admin_password_hint'],
                    authorization_password=senha,
                    is_superuser=True,
                    is_staff=True,
                    empresa=empresa,
                )
                admin_user.set_password(senha)
                admin_user.save()

            messages.success(request, 'Empresa criada com sucesso. Faça login com o CPF (ou usuário) e a senha do administrador.')
            return redirect('usuarios:login')
    else:
        form = CadastroEmpresaComAdminForm()

    return render(request, 'cadastro_empresa.html', {'form': form})


@login_required(login_url='usuarios:login')
@user_passes_test(lambda user: user.is_superuser, login_url='index')
def configuracao_estabelecimento(request):
    configuracao = obter_empresa_do_usuario(request.user)
    if configuracao is None:
        return redirect('cadastro_empresa')

    if request.method == 'POST':
        form = ConfiguracaoEstabelecimentoForm(request.POST, request.FILES, instance=configuracao)
        if form.is_valid():
            form.save()
            return redirect('index')
    else:
        form = ConfiguracaoEstabelecimentoForm(instance=configuracao)

    return render(request, 'configuracao_estabelecimento.html', {
        'form': form,
        'configuracao_existente': configuracao is not None,
    })


@login_required(login_url='usuarios:login')
def produto(request, pk):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    prod = get_object_or_404(Produto, id=pk, empresa=empresa)
    context = {'produto': prod}
    return render(request, 'produto.html', context)


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def cadastrar_produto(request):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    if request.method == 'POST':
        form = ProdutoForm(request.POST, request.FILES, empresa=empresa)
        if form.is_valid():
            produto = form.save(commit=False)
            produto.empresa = empresa
            produto.save()
            return redirect('listar_produto')
    else:
        form = ProdutoForm(empresa=empresa)
    return render(request, 'cadastrar_produto.html', {'form': form})


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def listar_produto(request):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    produtos = ordenar_produtos_alfabeticamente(Produto.objects.filter(empresa=empresa))
    mensagem = "Nenhum produto cadastrado." if not produtos else None
    return render(request, 'listar_produto.html', {'produtos': produtos, 'mensagem': mensagem})


@login_required(login_url='usuarios:login')
def catalogo(request):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    return render(request, 'catalogo.html', montar_contexto_catalogo(request, empresa, publico=False))


def catalogo_publico(request, token):
    empresa = obter_empresa_do_token_catalogo(token)
    return render(request, 'catalogo.html', montar_contexto_catalogo(request, empresa, publico=True))


@login_required(login_url='usuarios:login')
def vendas_concluidas(request):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    vendas = Venda.objects.filter(empresa=empresa).select_related('produto', 'user').order_by('-data_venda', '-id')
    usuario_limitado = request.user.groups.filter(name='Limitados').exists()
    if usuario_limitado:
        vendas = vendas.filter(user=request.user)

    vendas_por_periodo = []
    periodos = {}
    for venda in vendas:
        if venda.valor_total <= 0:
            continue

        chave = (venda.data_venda.year, venda.data_venda.month)
        if chave not in periodos:
            periodo = {
                'ano': venda.data_venda.year,
                'mes': venda.data_venda.month,
                'nome_mes': nome_mes_pt_br(venda.data_venda.month),
                'vendas': [],
            }
            periodos[chave] = periodo
            vendas_por_periodo.append(periodo)
        periodos[chave]['vendas'].append(venda)

    return render(request, 'vendas_concluidas.html', {
        'vendas_por_periodo': vendas_por_periodo,
        'usuario_limitado': usuario_limitado,
    })


@login_required(login_url='usuarios:login')
def buscar_produto(request):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    query_nome = request.GET.get('q_nome')
    query_id = request.GET.get('q_id')
    query_codigo_barras = request.GET.get('q_codigo_barras')
    produtos_por_nome = []
    produto_por_id = None
    produto_por_codigo_barras = None
    usuario_limitado = request.user.groups.filter(name='Limitados').exists()

    if query_id:
        try:
            produto_por_id = Produto.objects.get(id=query_id, empresa=empresa)
        except (Produto.DoesNotExist, ValueError):
            pass
    elif query_codigo_barras:
        produto_por_codigo_barras = buscar_produto_por_codigo(query_codigo_barras, empresa=empresa)
    elif query_nome:
        produtos_por_nome = ordenar_produtos_alfabeticamente(Produto.objects.filter(empresa=empresa, nome__icontains=query_nome))

    context = {
        'query_nome': query_nome,
        'query_id': query_id,
        'query_codigo_barras': query_codigo_barras,
        'produto_por_id': produto_por_id,
        'produto_por_codigo_barras': produto_por_codigo_barras,
        'produtos_por_nome': produtos_por_nome,
        'usuario_limitado': usuario_limitado
    }
    return render(request, 'buscar_produto.html', context)


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def modificar_produto(request, produto_id):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    produto = get_object_or_404(Produto, id=produto_id, empresa=empresa)

    if request.method == 'POST':
        novo_nome = request.POST.get('novo_nome')
        novo_valor = request.POST.get('novo_valor')
        novo_quantidade = request.POST.get('novo_quantidade')
        nova_descricao = request.POST.get('nova_descricao')
        novo_codigo_barras = request.POST.get('novo_codigo_barras')
        nova_imagem = request.FILES.get('nova_imagem')
        codigo_barras_normalizado = normalizar_codigo_barras(novo_codigo_barras)

        if codigo_barras_normalizado:
            produto_existente = Produto.objects.filter(
                empresa=empresa,
                codigo_barras=codigo_barras_normalizado,
            ).exclude(id=produto.id).first()
            if produto_existente:
                return render(request, 'modificar_produto.html', {
                    'produto': produto,
                    'error_message': f'Este código de barras já existe e está vinculado ao produto "{produto_existente.nome}".',
                })

        if novo_nome:
            produto.nome = novo_nome
        if novo_valor:
            produto.valor = novo_valor
        if novo_quantidade:
            produto.quantidade = novo_quantidade
        if nova_descricao is not None:
            produto.descricao = nova_descricao
        produto.codigo_barras = codigo_barras_normalizado
        if nova_imagem:
            if produto.foto:
                produto.foto.delete(save=False)
            produto.foto = nova_imagem

        produto.save()
        return redirect('buscar_produto')

    context = {'produto': produto}
    return render(request, 'modificar_produto.html', context)


@login_required(login_url='usuarios:login')
def realizar_venda(request):
    carrinho = obter_carrinho_venda(request)
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    if request.method == 'POST':
        acao = request.POST.get('acao', 'adicionar')
        produto_id = request.POST.get('produto_id')
        quantidade_str = request.POST.get('quantidade')
        codigo_barras = request.POST.get('codigo_barras')

        if acao == 'remover_item':
            indice_str = request.POST.get('item_indice')
            try:
                indice = int(indice_str)
                if 0 <= indice < len(carrinho):
                    carrinho.pop(indice)
                    salvar_carrinho_venda(request, carrinho)
            except (TypeError, ValueError):
                pass

            return render(request, 'realizar_venda.html', montar_contexto_venda(
                user=request.user,
                carrinho=carrinho,
                total_carrinho=calcular_total_carrinho(carrinho),
                success_message='Item removido da venda em andamento.',
            ))

        if acao == 'cancelar_venda':
            limpar_carrinho_venda(request)
            return render(request, 'realizar_venda.html', montar_contexto_venda(
                user=request.user,
                carrinho=[],
                total_carrinho=Decimal('0'),
                success_message='Venda em andamento cancelada.',
            ))

        if acao == 'finalizar_venda':
            if not carrinho:
                return render(request, 'realizar_venda.html', montar_contexto_venda(
                    user=request.user,
                    carrinho=[],
                    total_carrinho=Decimal('0'),
                    error_message='Adicione pelo menos um produto antes de finalizar a venda.',
                ))

            desconto_valor_raw = (request.POST.get('desconto_valor') or '').strip()
            desconto_percentual_raw = (request.POST.get('desconto_percentual') or '').strip()
            desconto_valor = None
            desconto_percentual = None

            def parse_decimal(valor):
                valor = (valor or '').strip()
                if not valor:
                    return None
                valor = valor.replace(',', '.')
                try:
                    return Decimal(valor)
                except (InvalidOperation, ValueError):
                    return None

            if desconto_valor_raw:
                desconto_valor = parse_decimal(desconto_valor_raw)
                if desconto_valor is None or desconto_valor < 0:
                    return render(request, 'realizar_venda.html', montar_contexto_venda(
                        user=request.user,
                        carrinho=carrinho,
                        total_carrinho=calcular_total_carrinho(carrinho),
                        error_message='Desconto em R$ inválido.',
                    ))

            if desconto_percentual_raw:
                desconto_percentual = parse_decimal(desconto_percentual_raw)
                if desconto_percentual is None or desconto_percentual < 0 or desconto_percentual > 100:
                    return render(request, 'realizar_venda.html', montar_contexto_venda(
                        user=request.user,
                        carrinho=carrinho,
                        total_carrinho=calcular_total_carrinho(carrinho),
                        error_message='Desconto em % inválido. Use um valor entre 0 e 100.',
                    ))

            if desconto_valor is not None and desconto_percentual is not None:
                return render(request, 'realizar_venda.html', montar_contexto_venda(
                    user=request.user,
                    carrinho=carrinho,
                    total_carrinho=calcular_total_carrinho(carrinho),
                    error_message='Informe apenas um tipo de desconto: R$ ou %.',
                ))

            cliente_nome = (request.POST.get('cliente_nome') or '').strip()
            cliente_documento = (request.POST.get('cliente_documento') or '').strip()
            cliente_contato = (request.POST.get('cliente_contato') or '').strip()
            grupo_venda = str(uuid.uuid4())
            data_venda = timezone.localdate()
            venda_ids = []

            subtotal = calcular_total_carrinho(carrinho)
            desconto_total = Decimal('0')
            if desconto_percentual is not None:
                desconto_total = (subtotal * desconto_percentual / Decimal('100')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            elif desconto_valor is not None:
                desconto_total = Decimal(desconto_valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

            if desconto_total < 0 or desconto_total > subtotal:
                return render(request, 'realizar_venda.html', montar_contexto_venda(
                    user=request.user,
                    carrinho=carrinho,
                    total_carrinho=subtotal,
                    error_message='Desconto maior que o total da venda.',
                ))

            itens_calculados = []
            if carrinho:
                totais_itens = [Decimal(item['valor_total']) for item in carrinho]
                soma_itens = sum(totais_itens, Decimal('0'))
                desconto_alocado = Decimal('0')
                for indice, (item, total_item) in enumerate(zip(carrinho, totais_itens)):
                    if desconto_total and soma_itens:
                        if indice == len(carrinho) - 1:
                            desconto_item = (desconto_total - desconto_alocado).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                        else:
                            desconto_item = (total_item / soma_itens * desconto_total).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                            desconto_alocado += desconto_item
                    else:
                        desconto_item = Decimal('0')

                    total_liquido = (total_item - desconto_item).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    if total_liquido < 0:
                        total_liquido = Decimal('0.00')

                    itens_calculados.append((item, total_liquido))

            with transaction.atomic():
                numero_venda = proximo_numero_venda_empresa(empresa)
                for item, total_liquido in itens_calculados:
                    produto = Produto.objects.select_for_update().get(id=item['produto_id'], empresa=empresa)
                    if item['quantidade'] > produto.quantidade:
                        return render(request, 'realizar_venda.html', montar_contexto_venda(
                            user=request.user,
                            carrinho=carrinho,
                            total_carrinho=calcular_total_carrinho(carrinho),
                            error_message=f'Estoque insuficiente para {produto.nome}.',
                        ))

                    venda = Venda.objects.create(
                        produto=produto,
                        numero_venda=numero_venda,
                        quantidade=item['quantidade'],
                        valor_total=total_liquido,
                        data_venda=data_venda,
                        desconto_valor=desconto_total if desconto_total else None,
                        desconto_percentual=desconto_percentual if desconto_percentual is not None else None,
                        grupo_venda=grupo_venda,
                        cliente_nome=cliente_nome,
                        cliente_documento=cliente_documento,
                        cliente_contato=cliente_contato,
                        user=request.user,
                        vendedor_nome=getattr(request.user, 'username', '') or '',
                        empresa=empresa,
                    )
                    venda_ids.append(venda.id)
                    produto.quantidade -= item['quantidade']
                    produto.save()

            limpar_carrinho_venda(request)
            return redirect('nota_venda', venda_id=venda_ids[0])

        produto = None
        if produto_id:
            produto = get_object_or_404(Produto, id=produto_id, empresa=empresa)
        elif codigo_barras:
            produto = buscar_produto_por_codigo(codigo_barras, empresa=empresa)

            if produto is None:
                return render(request, 'realizar_venda.html', montar_contexto_venda(
                    user=request.user,
                    carrinho=carrinho,
                    total_carrinho=calcular_total_carrinho(carrinho),
                    codigo_barras=codigo_barras,
                    error_message='Produto não encontrado para o código de barras informado.',
                ))

        try:
            quantidade = int(quantidade_str)
        except (TypeError, ValueError):
            return render(request, 'realizar_venda.html', montar_contexto_venda(
                user=request.user,
                carrinho=carrinho,
                total_carrinho=calcular_total_carrinho(carrinho),
                produto=produto,
                codigo_barras=codigo_barras,
                error_message='A quantidade precisa ser um número inteiro.',
            ))

        if quantidade <= 0:
            return render(request, 'realizar_venda.html', montar_contexto_venda(
                user=request.user,
                carrinho=carrinho,
                total_carrinho=calcular_total_carrinho(carrinho),
                produto=produto,
                codigo_barras=codigo_barras,
                error_message='A quantidade deve ser maior que zero.',
            ))

        quantidade_reservada = sum(
            item['quantidade'] for item in carrinho if item['produto_id'] == produto.id
        )
        quantidade_disponivel = produto.quantidade - quantidade_reservada

        if quantidade > quantidade_disponivel:
            return render(request, 'realizar_venda.html', montar_contexto_venda(
                user=request.user,
                carrinho=carrinho,
                total_carrinho=calcular_total_carrinho(carrinho),
                produto=produto,
                codigo_barras=codigo_barras,
                error_message='Quantidade insuficiente em estoque.',
            ))

        valor_unitario = Decimal(produto.valor)
        valor_total = valor_unitario * quantidade
        carrinho.append({
            'produto_id': produto.id,
            'nome': produto.nome,
            'codigo_barras': produto.codigo_barras,
            'quantidade': quantidade,
            'valor_unitario': str(valor_unitario),
            'valor_total': str(valor_total),
        })
        salvar_carrinho_venda(request, carrinho)

        return render(request, 'realizar_venda.html', montar_contexto_venda(
            user=request.user,
            carrinho=carrinho,
            total_carrinho=calcular_total_carrinho(carrinho),
            success_message=f'{produto.nome} adicionado a venda.',
        ))

    return render(request, 'realizar_venda.html', montar_contexto_venda(
        user=request.user,
        carrinho=carrinho,
        total_carrinho=calcular_total_carrinho(carrinho),
    ))


@login_required(login_url='usuarios:login')
def nota_venda(request, venda_id):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    venda = get_object_or_404(Venda.objects.select_related('produto', 'user'), id=venda_id, empresa=empresa)

    if request.user != venda.user and request.user.groups.filter(name='Limitados').exists():
        return HttpResponseForbidden("Você não tem permissão para visualizar esta nota.")

    vendas_relacionadas = [venda]
    if venda.grupo_venda:
        vendas_relacionadas = list(
            Venda.objects.select_related('produto', 'user')
            .filter(grupo_venda=venda.grupo_venda, empresa=empresa)
            .order_by('id')
        )

    total_venda = sum((item.valor_total for item in vendas_relacionadas), Decimal('0'))
    desconto_valor = (vendas_relacionadas[0].desconto_valor or Decimal('0')) if vendas_relacionadas else Decimal('0')
    desconto_percentual = (vendas_relacionadas[0].desconto_percentual) if vendas_relacionadas else None
    total_bruto = total_venda + (desconto_valor or Decimal('0'))

    return render(request, 'nota_venda.html', {
        'venda': venda,
        'vendas_relacionadas': vendas_relacionadas,
        'total_venda': total_venda,
        'total_bruto': total_bruto,
        'desconto_valor': desconto_valor,
        'desconto_percentual': desconto_percentual,
        'configuracao_estabelecimento': obter_empresa_do_usuario(request.user) or obter_configuracao_estabelecimento(),
    })


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def deletar_produto(request, produto_id):
    if request.method != 'POST':
        return HttpResponseForbidden("Método não permitido para deletar produto.")

    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    produto = get_object_or_404(Produto, id=produto_id, empresa=empresa)
    produto.delete()
    return redirect('listar_produto')


def calcular_valor_total_estoque(empresa=None):
    queryset = Produto.objects
    if empresa is not None:
        queryset = queryset.filter(empresa=empresa)

    return queryset.annotate(
        valor_total_estoque=F('quantidade') * F('valor')
    ).aggregate(total_estoque=Sum('valor_total_estoque'))['total_estoque']


def obter_anos_com_vendas(empresa):
    anos = [
        data.year
        for data in Venda.objects.filter(empresa=empresa).dates('data_venda', 'year', order='DESC')
    ]
    ano_atual = timezone.localdate().year
    if ano_atual not in anos:
        anos.insert(0, ano_atual)
    return anos


def obter_anos_com_operacoes(empresa):
    anos_vendas = set(obter_anos_com_vendas(empresa))
    anos_servicos = {
        data.year
        for data in Servico.objects.filter(empresa=empresa).dates('data', 'year', order='DESC')
    }
    ano_atual = timezone.localdate().year
    return sorted(anos_vendas | anos_servicos | {ano_atual}, reverse=True)


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def estatisticas_vendas(request):
    hoje = timezone.localdate()
    mes_atual = hoje.month
    ano_atual = hoje.year
    ano_anterior = ano_atual - 1
    ano_mes_anterior, mes_anterior = obter_referencia_mes_anterior(ano_atual, mes_atual)

    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    anos = obter_anos_com_vendas(empresa)
    ano_selecionado = request.GET.get('ano')
    try:
        ano_relatorio = int(ano_selecionado) if ano_selecionado else ano_atual
    except ValueError:
        ano_relatorio = ano_atual
    if ano_relatorio not in anos:
        anos = sorted(set(anos + [ano_relatorio]), reverse=True)

    vendas_qs = Venda.objects.filter(empresa=empresa).select_related('produto', 'user').order_by('-data_venda', '-id')
    produtos_vendidos = vendas_qs.filter(
        data_venda__month=mes_atual,
        data_venda__year=ano_atual
    ).select_related('produto').order_by('-data_venda')

    quantidade_total_estoque = Produto.objects.filter(empresa=empresa).aggregate(total_estoque=Sum('quantidade'))['total_estoque']
    valor_vendas_mes = produtos_vendidos.aggregate(valor_mes=Sum('valor_total'))['valor_mes']
    valor_vendas_mes_anterior = Venda.objects.filter(
        empresa=empresa,
        data_venda__year=ano_mes_anterior,
        data_venda__month=mes_anterior,
    ).aggregate(valor_mes=Sum('valor_total'))['valor_mes']
    valor_vendas_ano = Venda.objects.filter(empresa=empresa, data_venda__year=ano_atual).aggregate(valor_ano=Sum('valor_total'))['valor_ano']
    valor_vendas_ano_anterior = Venda.objects.filter(empresa=empresa, data_venda__year=ano_anterior).aggregate(valor_ano=Sum('valor_total'))['valor_ano']
    percentual_crescimento_mensal = calcular_percentual_crescimento(valor_vendas_mes, valor_vendas_mes_anterior)
    percentual_crescimento_anual = calcular_percentual_crescimento(valor_vendas_ano, valor_vendas_ano_anterior)

    top_produtos_mes = produtos_vendidos.values('produto__nome').annotate(
        quantidade_vendida=Sum('quantidade')
    ).order_by('-quantidade_vendida', 'produto__nome')[:10]

    valor_total_estoque = calcular_valor_total_estoque(empresa=empresa)
    totais_por_mes = {
        item['data_venda__month']: item['total'] or Decimal('0')
        for item in vendas_qs.filter(data_venda__year=ano_relatorio)
        .values('data_venda__month')
        .annotate(total=Sum('valor_total'))
    }
    vendas_mensais = []
    for indice in range(1, 13):
        vendas_mensais.append({
            'mes': indice,
            'nome_mes': nome_mes_pt_br(indice),
            'total': totais_por_mes.get(indice, Decimal('0')),
        })

    totais_por_ano = list(
        vendas_qs.values('data_venda__year')
        .annotate(total=Sum('valor_total'), quantidade=Count('id'))
        .order_by('data_venda__year')
    )
    vendas_ano = vendas_qs.filter(data_venda__year=ano_relatorio)
    total_relatorio_ano = vendas_ano.aggregate(total=Sum('valor_total'))['total'] or Decimal('0')
    total_relatorio_ano_anterior = (
        vendas_qs.filter(data_venda__year=ano_relatorio - 1)
        .aggregate(total=Sum('valor_total'))['total']
        or Decimal('0')
    )

    context = {
        'anos': anos,
        'ano_relatorio': ano_relatorio,
        'mes_atual': mes_atual,
        'ano_atual': ano_atual,
        'produtos_vendidos': produtos_vendidos,
        'vendas_mensais': vendas_mensais,
        'totais_por_ano': totais_por_ano,
        'quantidade_total_estoque': quantidade_total_estoque,
        'valor_vendas_mes': valor_vendas_mes,
        'valor_vendas_mes_anterior': valor_vendas_mes_anterior,
        'valor_vendas_ano': valor_vendas_ano,
        'valor_vendas_ano_anterior': valor_vendas_ano_anterior,
        'total_relatorio_ano': total_relatorio_ano,
        'total_relatorio_ano_anterior': total_relatorio_ano_anterior,
        'percentual_crescimento_relatorio_anual': calcular_percentual_crescimento(total_relatorio_ano, total_relatorio_ano_anterior),
        'percentual_crescimento_mensal': percentual_crescimento_mensal,
        'percentual_crescimento_anual': percentual_crescimento_anual,
        'top_produtos_mes': top_produtos_mes,
        'valor_total_estoque': valor_total_estoque,
        'rotulo_mes_atual': f'{nome_mes_pt_br(mes_atual)} de {ano_atual}',
        'rotulo_mes_anterior': f'{nome_mes_pt_br(mes_anterior)} de {ano_mes_anterior}',
        'grafico_mensal_labels': [item['nome_mes'] for item in vendas_mensais],
        'grafico_mensal_valores': [float(item['total']) for item in vendas_mensais],
        'grafico_anual_labels': [str(item['data_venda__year']) for item in totais_por_ano if item['data_venda__year'] is not None],
        'grafico_anual_valores': [float(item['total'] or 0) for item in totais_por_ano if item['data_venda__year'] is not None],
    }

    return render(request, 'estatisticas_vendas.html', context)


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def menu_estatisticas(request):
    return render(request, 'menu_estatisticas.html')


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def estatisticas_globais(request):
    hoje = timezone.localdate()
    ano_atual = hoje.year
    ano_anterior = ano_atual - 1
    mes_atual = hoje.month

    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    anos = obter_anos_com_operacoes(empresa)
    ano_selecionado = request.GET.get('ano')
    try:
        ano_relatorio = int(ano_selecionado) if ano_selecionado else ano_atual
    except ValueError:
        ano_relatorio = ano_atual
    if ano_relatorio not in anos:
        anos = sorted(set(anos + [ano_relatorio]), reverse=True)

    faturamento_vendas_ano = Venda.objects.filter(empresa=empresa, data_venda__year=ano_atual).aggregate(total=Sum('valor_total'))['total'] or Decimal('0')
    faturamento_vendas_ano_anterior = Venda.objects.filter(empresa=empresa, data_venda__year=ano_anterior).aggregate(total=Sum('valor_total'))['total'] or Decimal('0')
    faturamento_servicos_ano = Servico.objects.filter(empresa=empresa, data__year=ano_atual).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
    faturamento_servicos_ano_anterior = Servico.objects.filter(empresa=empresa, data__year=ano_anterior).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
    faturamento_vendas_mes = Venda.objects.filter(empresa=empresa, data_venda__year=ano_atual, data_venda__month=mes_atual).aggregate(total=Sum('valor_total'))['total'] or Decimal('0')
    faturamento_servicos_mes = Servico.objects.filter(empresa=empresa, data__year=ano_atual, data__month=mes_atual).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')

    faturamento_total_ano = faturamento_vendas_ano + faturamento_servicos_ano
    faturamento_total_ano_anterior = faturamento_vendas_ano_anterior + faturamento_servicos_ano_anterior
    faturamento_total_mes = faturamento_vendas_mes + faturamento_servicos_mes
    vendas_por_mes = {
        item['data_venda__month']: item['total'] or Decimal('0')
        for item in Venda.objects.filter(empresa=empresa, data_venda__year=ano_relatorio)
        .values('data_venda__month')
        .annotate(total=Sum('valor_total'))
    }
    servicos_por_mes = {
        item['data__month']: item['total'] or Decimal('0')
        for item in Servico.objects.filter(empresa=empresa, data__year=ano_relatorio)
        .values('data__month')
        .annotate(total=Sum('valor_cobrado'))
    }
    total_mensal = []
    for indice in range(1, 13):
        total_vendas_mes = vendas_por_mes.get(indice, Decimal('0'))
        total_servicos_mes = servicos_por_mes.get(indice, Decimal('0'))
        total_mensal.append({
            'mes': indice,
            'nome_mes': nome_mes_pt_br(indice),
            'vendas': total_vendas_mes,
            'servicos': total_servicos_mes,
            'total': total_vendas_mes + total_servicos_mes,
        })

    anos_ordenados = sorted(anos)
    total_anual = []
    for ano in anos_ordenados:
        total_vendas = Venda.objects.filter(empresa=empresa, data_venda__year=ano).aggregate(total=Sum('valor_total'))['total'] or Decimal('0')
        total_servicos = Servico.objects.filter(empresa=empresa, data__year=ano).aggregate(total=Sum('valor_cobrado'))['total'] or Decimal('0')
        total_anual.append({
            'ano': ano,
            'vendas': total_vendas,
            'servicos': total_servicos,
            'total': total_vendas + total_servicos,
        })
    total_relatorio_ano = next((item['total'] for item in total_anual if item['ano'] == ano_relatorio), Decimal('0'))
    total_relatorio_ano_anterior = next((item['total'] for item in total_anual if item['ano'] == ano_relatorio - 1), Decimal('0'))

    context = {
        'anos': anos,
        'ano_atual': ano_atual,
        'ano_relatorio': ano_relatorio,
        'mes_atual': mes_atual,
        'total_produtos': Produto.objects.filter(empresa=empresa).count(),
        'total_usuarios': get_user_model().objects.filter(empresa=empresa).count(),
        'total_vendas': Venda.objects.filter(empresa=empresa).count(),
        'total_servicos': Servico.objects.filter(empresa=empresa).count(),
        'itens_baixo_estoque': Produto.objects.filter(empresa=empresa, quantidade__lte=5).count(),
        'valor_total_estoque': calcular_valor_total_estoque(empresa=empresa) or Decimal('0'),
        'faturamento_vendas_mes': faturamento_vendas_mes,
        'faturamento_servicos_mes': faturamento_servicos_mes,
        'faturamento_total_mes': faturamento_total_mes,
        'faturamento_vendas_ano': faturamento_vendas_ano,
        'faturamento_servicos_ano': faturamento_servicos_ano,
        'faturamento_total_ano': faturamento_total_ano,
        'total_relatorio_ano': total_relatorio_ano,
        'total_relatorio_ano_anterior': total_relatorio_ano_anterior,
        'percentual_crescimento_anual': calcular_percentual_crescimento(faturamento_total_ano, faturamento_total_ano_anterior),
        'percentual_crescimento_relatorio_anual': calcular_percentual_crescimento(total_relatorio_ano, total_relatorio_ano_anterior),
        'percentual_crescimento_vendas': calcular_percentual_crescimento(faturamento_vendas_ano, faturamento_vendas_ano_anterior),
        'percentual_crescimento_servicos': calcular_percentual_crescimento(faturamento_servicos_ano, faturamento_servicos_ano_anterior),
        'top_produtos': Produto.objects.filter(empresa=empresa).annotate(total_vendido=Sum('venda__quantidade')).filter(total_vendido__gt=0).order_by('-total_vendido', 'nome')[:5],
        'top_servicos': Servico.objects.filter(empresa=empresa).values('servico_prestado').annotate(total=Count('id'), valor=Sum('valor_cobrado')).order_by('-valor', 'servico_prestado')[:5],
        'total_mensal': total_mensal,
        'total_anual': total_anual,
        'grafico_mensal_labels': [item['nome_mes'] for item in total_mensal],
        'grafico_mensal_valores': [float(item['total']) for item in total_mensal],
        'grafico_anual_labels': [str(item['ano']) for item in total_anual],
        'grafico_anual_valores': [float(item['total']) for item in total_anual],
    }
    return render(request, 'estatisticas_globais.html', context)


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def excluir_venda(request, venda_id):
    if request.method != 'POST':
        return HttpResponseForbidden("Método não permitido para excluir venda.")

    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    venda = get_object_or_404(Venda, id=venda_id, empresa=empresa)

    produto = venda.produto
    produto.quantidade += venda.quantidade
    produto.save()

    venda.delete()

    return redirect('estatisticas_vendas')


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def estatisticas_anuais(request):
    ano = request.GET.get('ano')
    if ano:
        return redirect(f'{reverse("estatisticas_vendas")}?ano={ano}')
    return redirect('estatisticas_vendas')


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def produtos_estoque(request):
    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    base_qs = Produto.objects.filter(empresa=empresa)
    produtos_0 = ordenar_produtos_alfabeticamente(base_qs.filter(quantidade=0))
    produtos_1 = ordenar_produtos_alfabeticamente(base_qs.filter(quantidade=1))
    produtos_2 = ordenar_produtos_alfabeticamente(base_qs.filter(quantidade=2))
    produtos_3 = ordenar_produtos_alfabeticamente(base_qs.filter(quantidade=3))
    produtos_4 = ordenar_produtos_alfabeticamente(base_qs.filter(quantidade=4))
    produtos_5 = ordenar_produtos_alfabeticamente(base_qs.filter(quantidade=5))
    produtos_baixo_estoque = ordenar_produtos_alfabeticamente(base_qs.filter(quantidade__lte=5))

    context = {
        'produtos_0': produtos_0,
        'produtos_1': produtos_1,
        'produtos_2': produtos_2,
        'produtos_3': produtos_3,
        'produtos_4': produtos_4,
        'produtos_5': produtos_5,
        'produtos_baixo_estoque': produtos_baixo_estoque,
    }
    return render(request, 'produtos_estoque.html', context)


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def estatisticas_mensais(request):
    ano = request.GET.get('ano')
    if ano:
        return redirect(f'{reverse("estatisticas_vendas")}?ano={ano}')
    return redirect('estatisticas_vendas')


@login_required(login_url='usuarios:login')
@user_passes_test(is_not_limited, login_url='index')
def cancelar_venda(request, venda_id):
    if request.method != 'POST':
        return HttpResponseForbidden("Método não permitido para cancelar venda.")

    empresa = obter_empresa_do_usuario(request.user)
    if empresa is None:
        return redirect('cadastro_empresa')

    venda = get_object_or_404(Venda, id=venda_id, empresa=empresa)
    produto = venda.produto
    produto.quantidade += venda.quantidade
    produto.save()
    venda.delete()

    return redirect('estatisticas_vendas')

