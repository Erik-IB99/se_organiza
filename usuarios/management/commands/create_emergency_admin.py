import os

from django.core.management.base import BaseCommand, CommandError

from usuarios.models import CustomUser
from usuarios.totp import generate_totp_secret, provisioning_uri


class Command(BaseCommand):
    help = 'Cria ou atualiza uma conta auditavel de administrador de emergencia.'

    def add_arguments(self, parser):
        parser.add_argument('--username', default='emergency_admin')
        parser.add_argument('--email', default='')
        parser.add_argument(
            '--rotate',
            action='store_true',
            help='Atualiza a senha caso a conta ja exista.',
        )
        parser.add_argument(
            '--rotate-authenticator',
            action='store_true',
            help='Gera uma nova chave para o aplicativo autenticador.',
        )

    def handle(self, *args, **options):
        password = os.getenv('SEORGANIZA_EMERGENCY_PASSWORD')
        if not password:
            raise CommandError('Defina SEORGANIZA_EMERGENCY_PASSWORD antes de executar este comando.')

        if len(password) < 16:
            raise CommandError('A senha de emergencia precisa ter pelo menos 16 caracteres.')

        username = options['username']
        user, created = CustomUser.objects.get_or_create(
            username=username,
            defaults={
                'email': options['email'],
                'is_staff': True,
                'is_superuser': True,
                'is_active': True,
                'is_emergency_admin': True,
                'empresa': None,
                'authorization_password': None,
                'password_hint': None,
            },
        )

        if created or options['rotate']:
            user.set_password(password)

        if created or options['rotate_authenticator'] or not user.emergency_totp_secret:
            user.emergency_totp_secret = generate_totp_secret()

        user.email = options['email'] or user.email
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.is_emergency_admin = True
        user.empresa = None
        user.authorization_password = None
        user.password_hint = None
        user.save()

        action = 'criada' if created else 'atualizada'
        self.stdout.write(self.style.SUCCESS(f'Conta de emergencia {action}: {user.username}'))
        self.stdout.write('Cadastre esta conta no aplicativo autenticador:')
        self.stdout.write(f'Chave manual: {user.emergency_totp_secret}')
        self.stdout.write(f'URI otpauth: {provisioning_uri(user.emergency_totp_secret, user.username)}')
