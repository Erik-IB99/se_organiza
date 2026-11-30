from django import forms
from django.core.exceptions import ValidationError
import re
from django.contrib.auth import get_user_model

from .models import ConfiguracaoEstabelecimento, Produto, normalizar_codigo_barras

class ProdutoForm(forms.ModelForm):
    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.empresa = empresa

    def clean_codigo_barras(self):
        codigo_barras = normalizar_codigo_barras(self.cleaned_data.get('codigo_barras'))
        if not codigo_barras or self.empresa is None:
            return codigo_barras

        produto_existente = Produto.objects.filter(
            empresa=self.empresa,
            codigo_barras=codigo_barras,
        ).exclude(pk=self.instance.pk).first()

        if produto_existente:
            raise ValidationError(
                f'Este código de barras já existe e está vinculado ao produto "{produto_existente.nome}".'
            )

        return codigo_barras

    class Meta:
        model = Produto
        fields = ['nome', 'valor', 'quantidade', 'descricao', 'codigo_barras', 'foto']


class ConfiguracaoEstabelecimentoForm(forms.ModelForm):
    class Meta:
        model = ConfiguracaoEstabelecimento
        fields = ['nome', 'documento', 'telefone', 'email', 'endereco', 'cidade_estado', 'observacoes', 'emblema']
        labels = {
            'nome': 'Nome do estabelecimento',
            'documento': 'CNPJ/CPF',
            'telefone': 'Telefone',
            'email': 'E-mail',
            'endereco': 'Endereço',
            'cidade_estado': 'Cidade / Estado',
            'observacoes': 'Observações para o cabeçalho da nota',
            'emblema': 'Emblema da empresa',
        }


class CadastroEmpresaComAdminForm(forms.Form):
    nome = forms.CharField(label='Nome do estabelecimento', max_length=150, required=True)
    documento = forms.CharField(label='CNPJ/CPF', max_length=30, required=False)
    telefone = forms.CharField(label='Telefone', max_length=30, required=False)
    email = forms.EmailField(label='E-mail', required=False)
    endereco = forms.CharField(label='Endereço', max_length=255, required=False)
    cidade_estado = forms.CharField(label='Cidade / Estado', max_length=120, required=False)
    observacoes = forms.CharField(label='Observações para o cabeçalho da nota', required=False, widget=forms.Textarea)
    emblema = forms.ImageField(label='Emblema da empresa', required=False)

    admin_username = forms.CharField(label='Usuário (admin)', max_length=150, required=True)
    admin_cpf = forms.CharField(label='CPF (admin)', max_length=11, required=True)
    admin_password = forms.CharField(label='Senha (admin)', required=True, widget=forms.PasswordInput)
    admin_password_hint = forms.CharField(
        label='Dica da senha (admin)',
        required=True,
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: nome do cachorro, frase curta, etc.'}),
    )

    def clean_documento(self):
        documento = (self.cleaned_data.get('documento') or '').strip()
        return documento or None

    def clean_admin_cpf(self):
        cpf = (self.cleaned_data.get('admin_cpf') or '').strip()
        cpf = re.sub(r'\D', '', cpf)
        if len(cpf) != 11:
            raise ValidationError('CPF inválido. Informe 11 dígitos.')
        User = get_user_model()
        if User.objects.filter(cpf=cpf).exists():
            raise ValidationError('Já existe um usuário cadastrado com este CPF.')
        return cpf

    def clean_admin_username(self):
        username = (self.cleaned_data.get('admin_username') or '').strip()
        User = get_user_model()
        if User.objects.filter(username=username).exists():
            raise ValidationError('Já existe um usuário cadastrado com este username.')
        return username

    def clean(self):
        cleaned = super().clean()
        documento = cleaned.get('documento')
        if documento and ConfiguracaoEstabelecimento.objects.filter(documento=documento).exists():
            self.add_error('documento', 'Já existe um estabelecimento cadastrado com este CNPJ/CPF.')
        return cleaned


