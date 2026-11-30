import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from .models import CustomUser
from .totp import verify_totp


class CustomUserCreationForm(forms.ModelForm):
    tipo_usuario = forms.ChoiceField(
        choices=[('administrador', 'Administrador'), ('limitado', 'Limitado')],
        required=True,
        widget=forms.Select,
    )
    password_hint = forms.CharField(
        label='Dica da senha',
        required=True,
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: nome do cachorro, frase curta, etc.'}),
    )
    cpf = forms.CharField(
        label='CPF',
        required=True,
        widget=forms.TextInput(attrs={'placeholder': 'Somente números (11 dígitos)'}),
    )

    class Meta:
        model = CustomUser
        fields = ('username', 'cpf', 'password', 'password_hint', 'tipo_usuario')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password'].widget = forms.PasswordInput()

    def clean_cpf(self):
        cpf = (self.cleaned_data.get('cpf') or '').strip()
        cpf = re.sub(r'\D', '', cpf)
        if len(cpf) != 11:
            raise ValidationError('CPF inválido. Informe 11 dígitos.')
        if CustomUser.objects.filter(cpf=cpf).exists():
            raise ValidationError('Já existe um usuário cadastrado com este CPF.')
        return cpf


class PasswordRecoveryForm(forms.Form):
    username = forms.CharField(
        label='Nome do usuário',
        widget=forms.TextInput(attrs={'placeholder': 'Digite o nome do usuário'}),
    )
    password_hint = forms.CharField(
        label='Dica cadastrada',
        widget=forms.TextInput(attrs={'placeholder': 'Digite a dica da senha'}),
    )


class CustomAuthenticationForm(AuthenticationForm):
    totp_code = forms.CharField(
        label='Código do autenticador',
        required=False,
        widget=forms.TextInput(attrs={
            'autocomplete': 'one-time-code',
            'inputmode': 'numeric',
            'placeholder': 'Informe se seu usuário usa autenticador',
        }),
    )

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields['username'].label = 'CPF ou usuário'
        self.fields['username'].widget.attrs.setdefault('placeholder', 'Digite seu CPF (11 dígitos) ou usuário')

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.emergency_totp_secret:
            return

        if not verify_totp(user.emergency_totp_secret, self.cleaned_data.get('totp_code')):
            raise ValidationError('Código do autenticador inválido.')
