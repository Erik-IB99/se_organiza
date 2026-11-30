from .models import ConfiguracaoEstabelecimento


EMERGENCY_EMPRESA_SESSION_KEY = 'emergency_empresa_id'


def is_emergency_admin(user):
    return bool(
        getattr(user, 'is_authenticated', False)
        and getattr(user, 'is_active', False)
        and getattr(user, 'is_staff', False)
        and getattr(user, 'is_superuser', False)
        and getattr(user, 'is_emergency_admin', False)
    )


class EmergencyEmpresaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.empresa_ativa = None
        if is_emergency_admin(getattr(request, 'user', None)):
            empresa_id = request.session.get(EMERGENCY_EMPRESA_SESSION_KEY)
            if empresa_id:
                try:
                    request.empresa_ativa = ConfiguracaoEstabelecimento.objects.get(id=empresa_id)
                    request.user.empresa = request.empresa_ativa
                except ConfiguracaoEstabelecimento.DoesNotExist:
                    request.session.pop(EMERGENCY_EMPRESA_SESSION_KEY, None)
        return self.get_response(request)
