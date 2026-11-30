from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('SE Organiza', {
            'fields': ('cpf', 'empresa', 'authorization_password', 'password_hint', 'is_emergency_admin', 'emergency_totp_secret'),
        }),
    )
    list_display = ('username', 'cpf', 'empresa', 'is_staff', 'is_superuser', 'is_emergency_admin')
    list_filter = UserAdmin.list_filter + ('empresa', 'is_emergency_admin')
    search_fields = ('username', 'cpf', 'email', 'empresa__nome')
