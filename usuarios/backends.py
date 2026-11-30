from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model
import re

class CustomBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **extra_fields):
        UserModel = get_user_model()
        try:
            if username is None:
                return None

            login_value = str(username).strip()
            cpf_digits = re.sub(r'\D', '', login_value)

            if len(cpf_digits) == 11:
                user = UserModel.objects.get(cpf=cpf_digits)
            else:
                user = UserModel.objects.get(username=login_value)

            if user.check_password(password) and self.user_can_authenticate(user):

                user.custom_param = extra_fields.get('custom_param', None)
                return user
        except UserModel.DoesNotExist:
            return None
