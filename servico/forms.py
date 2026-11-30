from django import forms

from django.utils import timezone

from .models import Servico

class ServicoForm(forms.ModelForm):
    class Meta:
        model = Servico
        fields = ['servico_prestado', 'valor_cobrado', 'data']
        widgets = {
            'data': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }
        input_formats = {
            'data': ['%Y-%m-%d'],
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not kwargs.get('instance'):
            self.initial.setdefault('data', timezone.localdate())
