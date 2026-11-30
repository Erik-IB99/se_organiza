import os
import time
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from core.models import ConfiguracaoEstabelecimento

from .models import CustomUser
from .totp import _totp_code


class EmergencyAdminTests(TestCase):
    def setUp(self):
        self.empresa_a = ConfiguracaoEstabelecimento.objects.create(nome='Empresa A')
        self.empresa_b = ConfiguracaoEstabelecimento.objects.create(nome='Empresa B')
        self.user_a = CustomUser.objects.create_user(
            username='usuario_a',
            password='senha123',
            empresa=self.empresa_a,
        )
        self.user_b = CustomUser.objects.create_user(
            username='usuario_b',
            password='senha123',
            empresa=self.empresa_b,
        )

    def test_create_emergency_admin_requires_env_password(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(Exception):
                call_command('create_emergency_admin')

    def test_create_emergency_admin_does_not_store_recoverable_password(self):
        with patch.dict(os.environ, {'SEORGANIZA_EMERGENCY_PASSWORD': 'SenhaMuitoForte123!'}):
            call_command('create_emergency_admin', username='emergencia')

        user = CustomUser.objects.get(username='emergencia')

        self.assertTrue(user.is_emergency_admin)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertIsNone(user.empresa)
        self.assertIsNone(user.authorization_password)
        self.assertIsNone(user.password_hint)
        self.assertTrue(user.emergency_totp_secret)
        self.assertTrue(user.check_password('SenhaMuitoForte123!'))

    def test_emergency_admin_requires_authenticator_code_on_login(self):
        emergency = CustomUser.objects.create_user(
            username='emergencia',
            password='SenhaMuitoForte123!',
            is_superuser=True,
            is_staff=True,
            is_emergency_admin=True,
            emergency_totp_secret='JBSWY3DPEHPK3PXP',
        )
        token = _totp_code(emergency.emergency_totp_secret, int(time.time()) // 30)

        missing_code = self.client.post(reverse('usuarios:login'), {
            'username': 'emergencia',
            'password': 'SenhaMuitoForte123!',
        })
        invalid_code = self.client.post(reverse('usuarios:login'), {
            'username': 'emergencia',
            'password': 'SenhaMuitoForte123!',
            'totp_code': '000000',
        })
        valid_code = self.client.post(reverse('usuarios:login'), {
            'username': 'emergencia',
            'password': 'SenhaMuitoForte123!',
            'totp_code': token,
        })

        self.assertEqual(missing_code.status_code, 200)
        self.assertContains(missing_code, 'Código do autenticador inválido.')
        self.assertEqual(invalid_code.status_code, 200)
        self.assertContains(invalid_code, 'Código do autenticador inválido.')
        self.assertEqual(valid_code.status_code, 302)

    def test_emergency_admin_selects_company_context(self):
        emergency = CustomUser.objects.create_user(
            username='emergencia',
            password='SenhaMuitoForte123!',
            is_superuser=True,
            is_staff=True,
            is_emergency_admin=True,
            emergency_totp_secret='JBSWY3DPEHPK3PXP',
        )
        self.client.force_login(emergency)

        response = self.client.post(reverse('usuarios:selecionar_empresa_emergencia'), {
            'empresa_id': str(self.empresa_b.id),
        })
        self.assertEqual(response.status_code, 302)

        response = self.client.get(reverse('usuarios:listar_usuarios'))

        self.assertContains(response, 'usuario_b')
        self.assertNotContains(response, 'usuario_a')

    def test_regular_user_login_without_authenticator_still_works(self):
        response = self.client.post(reverse('usuarios:login'), {
            'username': 'usuario_a',
            'password': 'senha123',
        })

        self.assertEqual(response.status_code, 302)

    def test_regular_user_with_authenticator_requires_code(self):
        self.user_a.emergency_totp_secret = 'JBSWY3DPEHPK3PXP'
        self.user_a.save()
        token = _totp_code(self.user_a.emergency_totp_secret, int(time.time()) // 30)

        missing_code = self.client.post(reverse('usuarios:login'), {
            'username': 'usuario_a',
            'password': 'senha123',
        })
        valid_code = self.client.post(reverse('usuarios:login'), {
            'username': 'usuario_a',
            'password': 'senha123',
            'totp_code': token,
        })

        self.assertEqual(missing_code.status_code, 200)
        self.assertContains(missing_code, 'Código do autenticador inválido.')
        self.assertEqual(valid_code.status_code, 302)

    def test_admin_without_authenticator_is_not_forced_to_setup(self):
        admin = CustomUser.objects.create_user(
            username='admin_sem_2fa',
            password='senha123',
            is_superuser=True,
            is_staff=True,
            empresa=self.empresa_a,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('usuarios:user_menu'))

        self.assertEqual(response.status_code, 200)

    def test_emergency_admin_without_authenticator_is_redirected_to_setup(self):
        emergency = CustomUser.objects.create_user(
            username='ERIK_IB9',
            password='senha123',
            is_superuser=True,
            is_staff=True,
            is_emergency_admin=True,
        )
        self.client.force_login(emergency)

        response = self.client.get(reverse('usuarios:user_menu'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('usuarios:configurar_autenticador'))
