import re
from pathlib import Path

from django import forms

from .models import (
    RETENCION_BOLETA, Actividad, Comentario, DatosBancarios, Evidencia, Proyecto,
)

EXTENSIONES_PERMITIDAS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".odt", ".ods", ".txt", ".csv", ".zip",
}
TAMANO_MAXIMO_MB = 25


class SinAutocompletar:
    """Campos que no son de inicio de sesión: evita sugerencias del navegador."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("autocomplete", "off")


def normalizar_codigo(texto):
    """'abcd efgh-jkmn' -> 'ABCD-EFGH-JKMN'"""
    limpio = re.sub(r"[^A-Z0-9]", "", (texto or "").upper())
    return "-".join(limpio[i:i + 4] for i in range(0, len(limpio), 4))


class ProyectoForm(SinAutocompletar, forms.ModelForm):
    class Meta:
        model = Proyecto
        fields = [
            "nombre", "cliente", "descripcion",
            "moneda", "valor_hora", "retencion_boleta",
            "acceso_cliente", "mostrar_montos",
        ]
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["retencion_boleta"].required = False

    def clean_retencion_boleta(self):
        valor = self.cleaned_data.get("retencion_boleta")
        return RETENCION_BOLETA if valor is None else valor

    def clean(self):
        datos = super().clean()
        valor = datos.get("valor_hora")
        if (
            datos.get("moneda") == Proyecto.Moneda.CLP
            and valor is not None
            and valor != int(valor)
        ):
            self.add_error("valor_hora", "En pesos chilenos no se usan decimales.")
        return datos


class ValorUFForm(SinAutocompletar, forms.Form):
    fecha = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    valor = forms.DecimalField(
        label="Valor en pesos", max_digits=10, decimal_places=2, min_value=1,
        widget=forms.NumberInput(attrs={"step": "0.01"}),
    )


class ActividadForm(SinAutocompletar, forms.ModelForm):
    class Meta:
        model = Actividad
        fields = ["titulo", "descripcion"]
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 3})}


class EvidenciaForm(forms.ModelForm):
    class Meta:
        model = Evidencia
        fields = ["archivo"]

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        extension = Path(archivo.name).suffix.lower()
        if extension not in EXTENSIONES_PERMITIDAS:
            raise forms.ValidationError(
                f"Tipo de archivo no permitido ({extension or 'sin extensión'})."
            )
        if archivo.size > TAMANO_MAXIMO_MB * 1024 * 1024:
            raise forms.ValidationError(f"El archivo supera los {TAMANO_MAXIMO_MB} MB.")
        return archivo


class ComentarioForm(SinAutocompletar, forms.ModelForm):
    class Meta:
        model = Comentario
        fields = ["actividad", "nombre", "texto"]
        widgets = {
            "nombre": forms.TextInput(attrs={"autocomplete": "name"}),
            "texto": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, proyecto, cliente=True, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["actividad"]
        campo.queryset = proyecto.actividades.all()
        campo.required = False
        campo.empty_label = "General (todo el proyecto)"
        if not cliente:
            del self.fields["nombre"]


def normalizar_rut(texto):
    """'12345678k' o '12.345.678-K' -> '12.345.678-K'. None si no es válido."""
    limpio = re.sub(r"[^0-9K]", "", (texto or "").upper())
    if not 2 <= len(limpio) <= 9 or not limpio[:-1].isdigit():
        return None
    cuerpo, dv = limpio[:-1].lstrip("0"), limpio[-1]
    if not cuerpo:
        return None
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    esperado = {11: "0", 10: "K"}.get(11 - suma % 11, str(11 - suma % 11))
    if dv != esperado:
        return None
    return f"{int(cuerpo):,}".replace(",", ".") + f"-{dv}"


class DatosBancariosForm(SinAutocompletar, forms.ModelForm):
    class Meta:
        model = DatosBancarios
        fields = ["nombre", "rut", "banco", "numero_cuenta", "tipo_cuenta", "email"]

    def clean_rut(self):
        texto = self.cleaned_data["rut"].strip()
        if not texto:
            return ""
        rut = normalizar_rut(texto)
        if rut is None:
            raise forms.ValidationError("El RUT no es válido. Revisa el dígito verificador.")
        return rut


class FirmaForm(forms.Form):
    rut = forms.CharField(
        label="Tu RUT", max_length=14,
        widget=forms.TextInput(attrs={
            "autocomplete": "off", "inputmode": "text",
            "spellcheck": "false", "placeholder": "12.345.678-9",
        }),
    )
    # Llega desde el botón que se presione ("Acepto" o "No acepto").
    decision = forms.ChoiceField(choices=[("acepto", "Acepto"), ("no_acepto", "No acepto")])

    def clean_rut(self):
        rut = normalizar_rut(self.cleaned_data["rut"])
        if rut is None:
            raise forms.ValidationError("El RUT no es válido. Revisa el dígito verificador.")
        return rut


class CodigoForm(forms.Form):
    codigo = forms.CharField(
        label="Código de acceso", max_length=30,
        widget=forms.TextInput(attrs={
            "autocomplete": "off", "autocapitalize": "characters",
            "spellcheck": "false", "placeholder": "XXXX-XXXX-XXXX",
        }),
    )

    def clean_codigo(self):
        return normalizar_codigo(self.cleaned_data["codigo"])
