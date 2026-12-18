import zoneinfo
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from studio.images import LOGO_MAX_BYTES, logo_type
from .apps import ROLES
from .models import MODULES, Tenant


class NewTenantForm(forms.ModelForm):
    class Meta:
        model = Tenant
        fields = ["name", "slug", "owner_name", "owner_email", "owner_phone", "manager", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["manager"].queryset = get_user_model().objects.filter(is_active=True)

    def save(self, commit=True):
        tenant = super().save(commit=False)
        tenant.public_name = tenant.name
        if commit:
            tenant.save()
        return tenant


class ConfigForm(forms.ModelForm):
    modules = forms.MultipleChoiceField(
        label="Módulos contratados", choices=MODULES, required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="El portal muestra solo estos módulos, en las tres vistas, al aplicar el plan.",
    )

    class Meta:
        model = Tenant
        fields = ["name", "stage", "owner_name", "owner_email", "owner_phone", "manager",
                  "timezone", "currency", "language", "modules", "max_members", "max_staff",
                  "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}
        help_texts = {
            "timezone": "Zona IANA, por ejemplo America/Mexico_City. Se aplica al portal con el plan.",
            "currency": "Código de tres letras. Se aplica a los precios nuevos del portal con el plan.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["manager"].queryset = get_user_model().objects.filter(is_active=True)

    def clean_timezone(self):
        value = self.cleaned_data["timezone"].strip()
        if value not in zoneinfo.available_timezones():
            raise forms.ValidationError("No es una zona horaria IANA, por ejemplo America/Mexico_City.")
        return value

    def clean_currency(self):
        value = self.cleaned_data["currency"].strip().upper()
        if len(value) != 3 or not value.isalpha():
            raise forms.ValidationError("Usa el código de tres letras, por ejemplo MXN.")
        return value


class TechForm(forms.ModelForm):
    class Meta:
        model = Tenant
        fields = ["environment", "service_url", "custom_domain", "service_ref", "volume_ref",
                  "version"]

    def clean_service_url(self):
        return self.cleaned_data["service_url"].rstrip("/")


class PaymentsForm(forms.ModelForm):
    class Meta:
        model = Tenant
        fields = ["payment_provider", "payment_status", "seller_ref", "payment_note"]

    def clean(self):
        data = super().clean()
        if data.get("payment_provider") == "ninguno" and data.get("payment_status") != "sin_configurar":
            self.add_error("payment_status", "Sin proveedor, el estado es «Sin configurar».")
        return data


class BrandForm(forms.ModelForm):
    logo_file = forms.FileField(
        label="Logotipo", required=False,
        help_text="PNG, JPG o WebP de hasta 300 KB. Sustituye al nombre en la cabecera del portal.",
    )
    remove_logo = forms.BooleanField(label="Quitar el logotipo", required=False)

    class Meta:
        model = Tenant
        fields = ["public_name", "accent", "address", "maps_url", "whatsapp", "instagram",
                  "email", "phone"]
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

    def logo_changed(self):
        return bool(self.cleaned_data.get("logo_file")) or bool(
            self.cleaned_data.get("remove_logo") and self.instance.logo_type
        )

    def save(self, commit=True):
        tenant = super().save(commit=False)
        logo = self.cleaned_data.get("logo_file")
        if logo:
            tenant.logo, tenant.logo_type = logo
            tenant.logo_version += 1
        elif self.cleaned_data.get("remove_logo") and tenant.logo_type:
            tenant.logo, tenant.logo_type = None, ""
            tenant.logo_version += 1
        if commit:
            tenant.save()
        return tenant


class MemberForm(forms.ModelForm):
    role = forms.ChoiceField(label="Rol", choices=[(name, name) for name in ROLES])

    class Meta:
        model = get_user_model()
        fields = ["username", "first_name", "last_name", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_unusable_password()
        user.save()
        user.groups.set([Group.objects.get(name=self.cleaned_data["role"])])
        return user
