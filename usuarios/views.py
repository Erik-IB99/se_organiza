from pathlib import Path

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import Group
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.generic import FormView, View
from django.views.decorators.http import require_POST

from core.tenant import EMERGENCY_EMPRESA_SESSION_KEY, is_emergency_admin
from core.models import ConfiguracaoEstabelecimento
from core.models import Venda

from .forms import CustomAuthenticationForm, CustomUserCreationForm, PasswordRecoveryForm
from .models import CustomUser
from .totp import generate_totp_secret, provisioning_uri, verify_totp


TOTP_SETUP_SESSION_KEY = 'totp_setup_secret'


def is_superuser(user):
    return user.is_superuser


def obter_empresa_do_usuario(user):
    return getattr(user, 'empresa', None) if getattr(user, 'is_authenticated', False) else None


def gerar_arquivo_credenciais(user, senha_plana):
    downloads_dir = Path.home() / 'Downloads'
    downloads_dir.mkdir(parents=True, exist_ok=True)
    file_path = downloads_dir / f'SE_ORGANIZA_{user.username}.txt'
    file_path.write_text(
        '\n'.join([
            'ATENÇÃO: GUARDE ESTE ARQUIVO COM MUITO CUIDADO.',
            'NÃO COMPARTILHE SUA SENHA COM TERCEIROS.',
            'MANTENHA ESTE ARQUIVO EM LOCAL SEGURO.',
            '',
            f'Usuário: {user.username}',
            f'CPF: {getattr(user, "cpf", "") or ""}',
            f'Senha: {senha_plana}',
            f'Dica da senha: {user.password_hint or ""}',
        ]),
        encoding='utf-8'
    )
    return file_path


@user_passes_test(is_superuser)
def cadastro_usuario(request):
    if obter_empresa_do_usuario(request.user) is None:
        if is_emergency_admin(request.user):
            messages.error(request, 'Selecione uma empresa antes de criar usuários.')
            return redirect('usuarios:selecionar_empresa_emergencia')
        messages.error(request, 'Cadastre a empresa antes de criar usuários.')
        return redirect('cadastro_empresa')

    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            senha_plana = form.cleaned_data['password']
            user = form.save(commit=False)
            user.set_password(senha_plana)
            user.authorization_password = senha_plana
            user.password_hint = form.cleaned_data['password_hint']
            user.empresa = obter_empresa_do_usuario(request.user)
            user.save()

            tipo_usuario = form.cleaned_data.get('tipo_usuario')
            if tipo_usuario == 'administrador':
                admin_group, _ = Group.objects.get_or_create(name='Administradores')
                user.groups.clear()
                user.groups.add(admin_group)
                user.is_superuser = True
                user.is_staff = True
            else:
                limitado_group, _ = Group.objects.get_or_create(name='Limitados')
                user.groups.clear()
                user.groups.add(limitado_group)
                user.is_superuser = False
                user.is_staff = False

            user.save()

            try:
                file_path = gerar_arquivo_credenciais(user, senha_plana)
                messages.success(request, f'Usuário cadastrado com sucesso. Arquivo salvo em {file_path}.')
            except OSError as error:
                messages.warning(request, f'Usuário cadastrado, mas não foi possível salvar o arquivo de credenciais. Detalhe: {error}')
            return redirect('usuarios:listar_usuarios')
    else:
        form = CustomUserCreationForm()
    return render(request, 'cadastro.html', {'form': form})


@user_passes_test(is_superuser)
def listar_usuarios(request):
    empresa = obter_empresa_do_usuario(request.user)
    usuarios = CustomUser.objects.none() if empresa is None else CustomUser.objects.filter(empresa=empresa)
    return render(request, 'listar_usuarios.html', {'usuarios': usuarios})


def login_usuario(request):
    if request.method == 'POST':
        form = CustomAuthenticationForm(request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(username=username, password=password)
            if user is not None:
                login(request, user)
                return redirect('usuarios:user_menu')
    else:
        form = CustomAuthenticationForm(request)
    return render(request, 'login_usuario.html', {'form': form})


def logout_usuario(request):
    logout(request)
    return redirect('usuarios:index')


class LoginView(FormView):
    template_name = 'login_usuario.html'
    form_class = CustomAuthenticationForm
    success_url = reverse_lazy('usuarios:user_menu')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['request'] = self.request
        return kwargs

    def form_valid(self, form):
        username = form.cleaned_data.get('username')
        password = form.cleaned_data.get('password')
        user = authenticate(username=username, password=password)
        if user is not None:
            login(self.request, user)
        return super().form_valid(form)


class LogoutView(View):
    def get(self, request):
        logout(request)
        return redirect('usuarios:index')


def password_recovery(request):
    if request.method == 'POST':
        form = PasswordRecoveryForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username'].strip()
            password_hint = form.cleaned_data['password_hint'].strip()
            try:
                user = CustomUser.objects.get(username=username)
            except CustomUser.DoesNotExist:
                messages.error(request, 'Usuário não encontrado.')
                return render(request, 'password_recovery.html', {'form': form})

            if (user.password_hint or '').strip().lower() != password_hint.lower():
                messages.error(request, 'A dica informada não confere com a cadastrada para este usuário.')
                return render(request, 'password_recovery.html', {'form': form})

            if not user.authorization_password:
                messages.error(request, 'Não foi encontrada uma senha armazenada para este usuário.')
                return render(request, 'password_recovery.html', {'form': form})

            try:
                file_path = gerar_arquivo_credenciais(user, user.authorization_password)
            except OSError as error:
                messages.error(request, f'Não foi possível gerar o arquivo de recuperação no Downloads. Detalhe: {error}')
                return render(request, 'password_recovery.html', {'form': form})

            return render(request, 'password_recovery_done.html', {
                'user_recovered': user,
                'file_path': file_path,
            })
    else:
        form = PasswordRecoveryForm()

    return render(request, 'password_recovery.html', {'form': form})


def user_menu(request):
    if request.user.is_authenticated and request.user.is_superuser:
        if is_emergency_admin(request.user):
            return render(request, 'user_menu.html', {
                'user': request.user,
                'empresa_ativa': obter_empresa_do_usuario(request.user),
            })
        if obter_empresa_do_usuario(request.user) is None:
            return redirect('cadastro_empresa')
    return render(request, 'user_menu.html', {'user': request.user})


@login_required(login_url='usuarios:login')
def configurar_autenticador(request):
    user = request.user

    if request.method == 'POST':
        acao = request.POST.get('acao')

        if acao == 'desativar':
            if user.is_emergency_admin:
                messages.error(request, 'Este usuário precisa manter o autenticador ativo.')
            else:
                user.emergency_totp_secret = None
                user.save(update_fields=['emergency_totp_secret'])
                request.session.pop(TOTP_SETUP_SESSION_KEY, None)
                messages.success(request, 'Autenticador desativado.')
            return redirect('usuarios:configurar_autenticador')

        if acao == 'nova_chave':
            request.session[TOTP_SETUP_SESSION_KEY] = generate_totp_secret()
            request.session.modified = True
            return redirect('usuarios:configurar_autenticador')

        if acao == 'ativar':
            secret = request.session.get(TOTP_SETUP_SESSION_KEY) or user.emergency_totp_secret
            if not secret:
                messages.error(request, 'Gere uma chave antes de confirmar o autenticador.')
                return redirect('usuarios:configurar_autenticador')

            if not verify_totp(secret, request.POST.get('totp_code')):
                messages.error(request, 'Código do autenticador inválido.')
                return redirect('usuarios:configurar_autenticador')

            user.emergency_totp_secret = secret
            user.save(update_fields=['emergency_totp_secret'])
            request.session.pop(TOTP_SETUP_SESSION_KEY, None)
            messages.success(request, 'Autenticador ativado.')
            return redirect('usuarios:user_menu')

    setup_secret = request.session.get(TOTP_SETUP_SESSION_KEY)
    if not user.emergency_totp_secret and not setup_secret:
        setup_secret = generate_totp_secret()
        request.session[TOTP_SETUP_SESSION_KEY] = setup_secret
        request.session.modified = True

    return render(request, 'configurar_autenticador.html', {
        'autenticador_ativo': bool(user.emergency_totp_secret),
        'setup_secret': setup_secret,
        'provisioning_uri': provisioning_uri(setup_secret, user.username) if setup_secret else '',
    })


def return_index(request):
    is_limited_user = request.user.is_authenticated and request.user.groups.filter(name='Limitados').exists()
    return render(request, 'index.html', {
        'is_limited_user': is_limited_user,
        'configuracao_estabelecimento': obter_empresa_do_usuario(request.user),
    })


@require_POST
@user_passes_test(lambda u: u.is_superuser)
def deletar_usuario(request, user_id):
    User = get_user_model()
    user = get_object_or_404(User, id=user_id)
    empresa = obter_empresa_do_usuario(request.user)

    if empresa is None or user.empresa_id != getattr(empresa, 'id', None):
        messages.error(request, 'Você não tem permissão para deletar usuários de outra empresa.')
        return redirect('usuarios:listar_usuarios')

    if user == request.user:
        messages.error(request, 'Você não pode deletar seu próprio usuário.')
        return redirect('usuarios:listar_usuarios')

    if user.is_emergency_admin:
        messages.error(request, 'Este usuário não pode ser deletado por esta tela.')
        return redirect('usuarios:listar_usuarios')

    # Mantém o nome do vendedor nas vendas já registradas, mesmo após a exclusão do usuário.
    Venda.objects.filter(user=user, vendedor_nome='').update(vendedor_nome=user.username)

    user.delete()
    messages.success(request, f'Usuário {user.username} deletado com sucesso.')
    return redirect('usuarios:listar_usuarios')


@user_passes_test(is_emergency_admin)
def selecionar_empresa_emergencia(request):
    if request.method == 'POST':
        empresa_id = request.POST.get('empresa_id')
        empresa = get_object_or_404(ConfiguracaoEstabelecimento, id=empresa_id)
        request.session[EMERGENCY_EMPRESA_SESSION_KEY] = empresa.id
        request.session.modified = True
        messages.success(request, f'Empresa ativa alterada para {empresa.nome}.')
        return redirect('usuarios:user_menu')

    empresas = ConfiguracaoEstabelecimento.objects.order_by('nome', 'id')
    return render(request, 'selecionar_empresa_emergencia.html', {
        'empresas': empresas,
        'empresa_ativa': obter_empresa_do_usuario(request.user),
    })


@require_POST
@user_passes_test(is_emergency_admin)
def limpar_empresa_emergencia(request):
    request.session.pop(EMERGENCY_EMPRESA_SESSION_KEY, None)
    request.session.modified = True
    messages.success(request, 'Empresa ativa removida.')
    return redirect('usuarios:selecionar_empresa_emergencia')
