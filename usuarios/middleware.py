from django.shortcuts import redirect


class RequireEmergencyAuthenticatorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        path = request.path
        allowed_paths = (
            '/usuarios/login/',
            '/usuarios/logout/',
            '/usuarios/autenticador/',
            '/usuarios/password-reset/',
            '/static/',
            '/media/',
        )
        is_allowed_path = any(path.startswith(allowed) for allowed in allowed_paths)

        if (
            getattr(user, 'is_authenticated', False)
            and getattr(user, 'is_emergency_admin', False)
            and not getattr(user, 'emergency_totp_secret', None)
            and not is_allowed_path
        ):
            return redirect('usuarios:configurar_autenticador')

        return self.get_response(request)
