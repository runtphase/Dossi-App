"""Marca del estudio en correos y páginas: siempre desde el registro Studio."""

from django import forms
from studio.images import LOGO_MAX_BYTES, logo_type
from .models import Studio


def subject(text):
    return f"{Studio.current().name} · {text}"


def body(text):
    return f"{text}\n\n--\n{Studio.current().signature()}"


def email_context():
    studio = Studio.current()
    return {"studio_name": studio.name, "studio_signature": studio.signature()}


class StudioForm(forms.ModelForm):
    logo_file = forms.FileField(
        label="Logotipo", required=False,
        help_text="PNG, JPG o WebP de hasta 300 KB. Se muestra en la cabecera en lugar del nombre.",
    )
    remove_logo = forms.BooleanField(label="Quitar el logotipo", required=False)

    class Meta:
        model = Studio
        fields = ["name", "accent", "address", "maps_url", "whatsapp", "instagram", "email", "phone"]
        widgets = {"accent": forms.TextInput(attrs={"type": "color"})}
        help_texts = {"accent": "Botones, día elegido y selección en todo el portal."}

    def clean_instagram(self):
        handle = self.cleaned_data["instagram"].strip()
        handle = handle.rstrip("/").rsplit("/", 1)[-1] if "instagram.com" in handle else handle
        return handle.lstrip("@")

    def clean_accent(self):
        return self.cleaned_data["accent"].lower()

    def clean_logo_file(self):
        upload = self.cleaned_data.get("logo_file")
        if not upload:
            return None
        if upload.size > LOGO_MAX_BYTES:
            raise forms.ValidationError("El logotipo pesa más de 300 KB.")
        data = upload.read()
        kind = logo_type(data)
        if kind is None:
            raise forms.ValidationError("Sube una imagen PNG, JPG o WebP.")
        return data, kind

    def save(self, commit=True):
        studio = super().save(commit=False)
        logo = self.cleaned_data.get("logo_file")
        if logo:
            studio.logo, studio.logo_type = logo
            studio.logo_version += 1
        elif self.cleaned_data.get("remove_logo") and studio.logo_type:
            studio.logo, studio.logo_type = None, ""
            studio.logo_version += 1
        if commit:
            studio.save()
        return studio
