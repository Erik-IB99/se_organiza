from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import ConfiguracaoEstabelecimento, Produto, Venda, normalizar_codigo_barras
from .views import gerar_token_catalogo_publico


class CodigoBarrasTests(TestCase):
    def setUp(self):
        self.empresa = ConfiguracaoEstabelecimento.objects.create(nome='Loja Teste')
        self.user = get_user_model().objects.create_user(
            username='tester',
            password='senha123',
            empresa=self.empresa,
        )
        self.client.force_login(self.user)

    def test_normalizar_codigo_barras_remove_espacos(self):
        self.assertEqual(normalizar_codigo_barras('  7891234567890  '), '7891234567890')
        self.assertIsNone(normalizar_codigo_barras('   '))

    def test_produto_salva_codigo_barras_normalizado(self):
        produto = Produto.objects.create(
            nome='Produto Teste',
            quantidade=5,
            valor=Decimal('12.50'),
            codigo_barras='  7891234567890  ',
            empresa=self.empresa,
        )

        self.assertEqual(produto.codigo_barras, '7891234567890')

    def test_busca_por_codigo_barras_encontra_produto_salvo_com_espacos(self):
        Produto.objects.create(
            nome='Produto Busca',
            quantidade=3,
            valor=Decimal('10.00'),
            codigo_barras='  1234567890123  ',
            empresa=self.empresa,
        )

        response = self.client.get(reverse('buscar_produto'), {
            'q_codigo_barras': '1234567890123'
        })

        self.assertContains(response, 'Produto Busca')

    def test_realizar_venda_por_codigo_barras_com_espacos(self):
        produto = Produto.objects.create(
            nome='Produto Venda',
            quantidade=4,
            valor=Decimal('7.50'),
            codigo_barras='  9998887776665  ',
            empresa=self.empresa,
        )

        response = self.client.post(reverse('realizar_venda'), {
            'acao': 'adicionar',
            'codigo_barras': '9998887776665',
            'quantidade': '2',
        })

        produto.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(produto.quantidade, 4)
        self.assertContains(response, 'Produto Venda')

    def test_adiciona_itens_ao_carrinho_sem_baixar_estoque_antes_de_finalizar(self):
        produto = Produto.objects.create(
            nome='Produto Carrinho',
            quantidade=10,
            valor=Decimal('5.00'),
            codigo_barras='1112223334445',
            empresa=self.empresa,
        )

        response = self.client.post(reverse('realizar_venda'), {
            'acao': 'adicionar',
            'codigo_barras': '1112223334445',
            'quantidade': '2',
        })

        produto.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(produto.quantidade, 10)
        self.assertContains(response, 'Produto Carrinho')
        self.assertContains(response, 'R$ 10,00')

    def test_cadastrar_produto_salva_valor_e_quantidade_digitados(self):
        response = self.client.post(reverse('cadastrar_produto'), {
            'nome': 'Produto Novo',
            'valor': '10.00',
            'quantidade': '10',
            'descricao': '',
            'codigo_barras': '',
        })

        produto = Produto.objects.get(nome='Produto Novo')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(produto.valor, Decimal('10.00'))
        self.assertEqual(produto.quantidade, 10)
        self.assertEqual(produto.empresa, self.empresa)

    def test_finalizar_venda_grava_itens_do_carrinho_e_atualiza_estoque(self):
        produto_1 = Produto.objects.create(
            nome='Arroz',
            quantidade=10,
            valor=Decimal('10.00'),
            codigo_barras='100',
            empresa=self.empresa,
        )
        produto_2 = Produto.objects.create(
            nome='Feijao',
            quantidade=8,
            valor=Decimal('8.50'),
            codigo_barras='200',
            empresa=self.empresa,
        )

        self.client.post(reverse('realizar_venda'), {
            'acao': 'adicionar',
            'produto_id': str(produto_1.id),
            'quantidade': '2',
        })
        self.client.post(reverse('realizar_venda'), {
            'acao': 'adicionar',
            'codigo_barras': '200',
            'quantidade': '3',
        })

        response = self.client.post(reverse('realizar_venda'), {
            'acao': 'finalizar_venda',
        })

        produto_1.refresh_from_db()
        produto_2.refresh_from_db()
        vendas = Venda.objects.order_by('id')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(vendas.count(), 2)
        self.assertEqual(produto_1.quantidade, 8)
        self.assertEqual(produto_2.quantidade, 5)
        self.assertEqual(vendas[0].grupo_venda, vendas[1].grupo_venda)
        self.assertEqual(vendas[0].numero_venda, 1)
        self.assertEqual(vendas[1].numero_venda, 1)

        nota_response = self.client.get(response.url)
        self.assertContains(nota_response, 'Arroz')
        self.assertContains(nota_response, 'Feijao')
        self.assertContains(nota_response, 'R$ 45,50')
        self.assertContains(nota_response, 'Nota da Venda #1')

    def test_finalizar_venda_salva_dados_do_cliente_na_nota(self):
        produto = Produto.objects.create(
            nome='Cafe',
            quantidade=5,
            valor=Decimal('9.00'),
            codigo_barras='321',
            empresa=self.empresa,
        )

        self.client.post(reverse('realizar_venda'), {
            'acao': 'adicionar',
            'produto_id': str(produto.id),
            'quantidade': '2',
        })

        response = self.client.post(reverse('realizar_venda'), {
            'acao': 'finalizar_venda',
            'cliente_nome': 'Maria Silva',
            'cliente_documento': '123.456.789-00',
            'cliente_contato': '(11) 99999-0000',
        })

        venda = Venda.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(venda.cliente_nome, 'Maria Silva')
        self.assertEqual(venda.cliente_documento, '123.456.789-00')
        self.assertEqual(venda.cliente_contato, '(11) 99999-0000')

        nota_response = self.client.get(response.url)
        self.assertContains(nota_response, 'Maria Silva')
        self.assertContains(nota_response, '123.456.789-00')

    def test_numero_venda_reinicia_por_empresa(self):
        produto_empresa_atual = Produto.objects.create(
            nome='Produto Empresa Atual',
            quantidade=5,
            valor=Decimal('10.00'),
            codigo_barras='555',
            empresa=self.empresa,
        )
        outra_empresa = ConfiguracaoEstabelecimento.objects.create(nome='Loja Nova')
        outro_usuario = get_user_model().objects.create_user(
            username='outraempresa',
            password='senha123',
            empresa=outra_empresa,
        )
        produto_outra_empresa = Produto.objects.create(
            nome='Produto Outra Empresa',
            quantidade=5,
            valor=Decimal('12.00'),
            codigo_barras='777',
            empresa=outra_empresa,
        )

        self.client.post(reverse('realizar_venda'), {
            'acao': 'adicionar',
            'produto_id': str(produto_empresa_atual.id),
            'quantidade': '1',
        })
        self.client.post(reverse('realizar_venda'), {
            'acao': 'finalizar_venda',
        })

        self.client.force_login(outro_usuario)
        self.client.post(reverse('realizar_venda'), {
            'acao': 'adicionar',
            'produto_id': str(produto_outra_empresa.id),
            'quantidade': '1',
        })
        response = self.client.post(reverse('realizar_venda'), {
            'acao': 'finalizar_venda',
        })

        venda_empresa_atual = Venda.objects.filter(empresa=self.empresa).order_by('id').first()
        venda_outra_empresa = Venda.objects.filter(empresa=outra_empresa).order_by('id').first()

        self.assertEqual(venda_empresa_atual.numero_venda, 1)
        self.assertEqual(venda_outra_empresa.numero_venda, 1)
        self.assertEqual(response.status_code, 302)

        nota_response = self.client.get(response.url)
        self.assertContains(nota_response, 'Nota da Venda #1')

    def test_nota_venda_mostra_emblema_da_empresa(self):
        self.empresa.emblema = 'emblemas_empresas/logo.png'
        self.empresa.save()
        produto = Produto.objects.create(
            nome='Produto com Emblema',
            quantidade=5,
            valor=Decimal('10.00'),
            empresa=self.empresa,
        )
        venda = Venda.objects.create(
            produto=produto,
            numero_venda=1,
            quantidade=1,
            valor_total=Decimal('10.00'),
            empresa=self.empresa,
            user=self.user,
        )

        response = self.client.get(reverse('nota_venda', args=[venda.id]))

        self.assertContains(response, 'Emblema de Loja Teste')
        self.assertContains(response, '/media/emblemas_empresas/logo.png')

    def test_catalogo_publico_mostra_apenas_produtos_com_estoque_disponivel(self):
        Produto.objects.create(
            nome='Produto Sem Estoque',
            quantidade=0,
            valor=Decimal('10.00'),
            empresa=self.empresa,
        )
        Produto.objects.create(
            nome='Produto Disponivel',
            quantidade=3,
            valor=Decimal('15.00'),
            empresa=self.empresa,
        )

        self.client.logout()
        token = gerar_token_catalogo_publico(self.empresa)
        response = self.client.get(reverse('catalogo_publico', args=[token]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Produto Disponivel')
        self.assertNotContains(response, 'Produto Sem Estoque')
        self.assertNotContains(response, 'COPIAR LINK')
        self.assertNotContains(response, 'IMPRIMIR CATÁLOGO')
        self.assertNotContains(response, 'Visualize os produtos disponíveis')

    def test_catalogo_interno_exibe_link_publico_e_impressao(self):
        Produto.objects.create(
            nome='Produto Catalogo',
            quantidade=2,
            valor=Decimal('18.00'),
            empresa=self.empresa,
        )

        response = self.client.get(reverse('catalogo'))
        token = gerar_token_catalogo_publico(self.empresa)
        link_publico = response.wsgi_request.build_absolute_uri(reverse('catalogo_publico', args=[token]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'COPIAR LINK')
        self.assertContains(response, 'IMPRIMIR CATÁLOGO')
        self.assertContains(response, 'Produto Catalogo')
        self.assertContains(response, link_publico)

    def test_estatisticas_mensais_abre_ano_atual_sem_filtro_manual(self):
        Produto.objects.create(
            nome='Produto Estatistica',
            quantidade=5,
            valor=Decimal('10.00'),
            empresa=self.empresa,
        )

        response = self.client.get(reverse('estatisticas_mensais'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Total de vendas do ano')
        self.assertContains(response, 'Crescimento anual')
        self.assertContains(response, 'Evolução Mensal')

    def test_menu_estatisticas_nao_exibe_grafico_redundante(self):
        response = self.client.get(reverse('menu_estatisticas'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'GRÁFICO')
        self.assertContains(response, 'MENSAL')
        self.assertContains(response, 'ANUAL')

    def test_estatisticas_vendas_mostra_tabela_do_mes(self):
        produto = Produto.objects.create(
            nome='Produto Vendido',
            quantidade=5,
            valor=Decimal('10.00'),
            empresa=self.empresa,
        )
        Venda.objects.create(
            produto=produto,
            quantidade=2,
            valor_total=Decimal('20.00'),
            empresa=self.empresa,
            user=self.user,
        )

        response = self.client.get(reverse('estatisticas_vendas'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Vendas de')
        self.assertContains(response, 'Produto Vendido')
        self.assertNotContains(response, 'Gráfico de Crescimento')
