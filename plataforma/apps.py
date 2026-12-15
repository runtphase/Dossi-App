from django.apps import AppConfig
from django.db.models.signals import post_migrate

ROLES = {
    "Soporte": ["view_tenant", "view_auditentry"],
    "Operaciones": ["view_tenant", "add_tenant", "change_tenant", "view_auditentry"],
    "Administración": ["view_tenant", "add_tenant", "change_tenant", "view_auditentry",
                       "manage_team"],
}


def ensure_roles(**kwargs):
    from django.contrib.auth.models import Group, Permission

    for name, codenames in ROLES.items():
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.set(
            Permission.objects.filter(content_type__app_label="plataforma", codename__in=codenames)
        )


class PlataformaConfig(AppConfig):
    name = "plataforma"
    verbose_name = "Panel central"

    def ready(self):
        post_migrate.connect(ensure_roles, sender=self)
