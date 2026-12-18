import io
import json
import unittest
import urllib.error
from unittest import mock
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from studio.signing import HEADER, verify

if not apps.is_installed("plataforma"):
    raise unittest.SkipTest("El panel se prueba con DJANGO_SETTINGS_MODULE=plataforma.settings.")

from .models import AuditEntry, BrandVersion, Tenant


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def member(username, role):
    user = get_user_model().objects.create_user(username, f"{username}@example.com", "clave-larga-1")
    user.groups.add(Group.objects.get(name=role))
    return user


@override_settings(PLATFORM_MASTER_KEY="clave-maestra-de-prueba", DEBUG=False)
class Panel(TestCase):
    def test_overview_shows_the_studio_setup_reported_by_the_portal(self):
        self.tenant.usage = {"setup": {"done": 4, "total": 6,
                                       "pending": ["Equipo", "Primer alumno"]}}
        self.tenant.save()
        page = self.client.get("/estudios/centro/")
        self.assertContains(page, "4 de 6")
        self.assertContains(page, "Falta: Equipo, Primer alumno")
        self.assertIn(("Estudio puesto en marcha", False), self.tenant.checklist())
        self.tenant.usage["setup"]["done"] = 6
        self.assertIn(("Estudio puesto en marcha", True), self.tenant.checklist())

    def setUp(self):
        self.ops = member("olga", "Operaciones")
        self.support = member("saul", "Soporte")
        self.admin = member("ada", "Administración")
        self.tenant = Tenant.objects.create(
            name="Estudio Centro", slug="centro", public_name="Estudio Centro",
            service_url="https://centro.example",
        )
        self.other = Tenant.objects.create(name="Estudio Norte", slug="norte",
                                           public_name="Estudio Norte")
        self.client.force_login(self.ops)
        self.brand = {"accion": "guardar", "public_name": "Centro Pilates", "accent": "#2F5D50",
                      "address": "", "maps_url": "", "whatsapp": "", "instagram": "@centro",
                      "email": "", "phone": ""}

    def test_requires_login_and_role(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/"), "/entrar/?next=/")
        outsider = get_user_model().objects.create_user("ajeno")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get("/").status_code, 403)
        self.assertEqual(self.client.get("/estudios/centro/marca/").status_code, 403)

    def test_directory_lists_filters_and_flags_attention(self):
        self.tenant.stage = "activo"
        self.tenant.healthy = False
        self.tenant.save()
        self.other.stage = "archivado"
        self.other.save()
        page = self.client.get("/")
        self.assertContains(page, "Estudio Centro")
        self.assertContains(page, "El portal no responde")
        self.assertNotContains(page, "Estudio Norte")
        self.assertContains(self.client.get("/?etapa=archivado"), "Estudio Norte")
        self.assertNotContains(self.client.get("/?q=norte"), "centro.example")

    def test_new_studio_starts_as_draft_and_is_audited(self):
        response = self.client.post("/estudios/nuevo/", {
            "name": "Estudio Sur", "slug": "sur", "owner_name": "", "owner_email": "",
            "owner_phone": "", "manager": "", "notes": "",
        })
        self.assertRedirects(response, "/estudios/sur/")
        created = Tenant.objects.get(slug="sur")
        self.assertEqual((created.stage, created.public_name), ("borrador", "Estudio Sur"))
        entry = AuditEntry.objects.get(tenant=created)
        self.assertEqual((entry.action, entry.actor), ("Estudio creado", self.ops))

    def test_support_reads_but_cannot_change_or_create(self):
        self.client.force_login(self.support)
        for path in ["", "marca/", "configuracion/", "tecnica/", "cobros/", "historial/"]:
            self.assertEqual(self.client.get(f"/estudios/centro/{path}").status_code, 200, path)
        self.assertEqual(self.client.post("/estudios/centro/marca/", self.brand).status_code, 403)
        self.assertEqual(
            self.client.post("/estudios/centro/tecnica/", {"accion": "revelar"}).status_code, 403
        )
        self.assertEqual(self.client.get("/estudios/nuevo/").status_code, 403)
        self.assertEqual(self.client.get("/equipo/").status_code, 403)
        self.assertNotContains(self.client.get("/estudios/centro/tecnica/"), self.tenant.link_key)
        self.assertEqual(Tenant.objects.get(slug="centro").public_name, "Estudio Centro")

    def test_brand_draft_affects_only_its_studio_and_records_the_change(self):
        self.assertRedirects(self.client.post("/estudios/centro/marca/", self.brand),
                             "/estudios/centro/marca/")
        self.tenant.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual((self.tenant.public_name, self.tenant.accent, self.tenant.instagram),
                         ("Centro Pilates", "#2f5d50", "centro"))
        self.assertTrue(self.tenant.unpublished)
        self.assertEqual((self.other.public_name, self.other.accent), ("Estudio Norte", "#212320"))
        entry = AuditEntry.objects.get(action="Marca editada")
        self.assertIn("Nombre público: Estudio Centro → Centro Pilates", entry.detail)
        self.client.post("/estudios/centro/marca/", self.brand)
        self.assertEqual(AuditEntry.objects.filter(action="Marca editada").count(), 1)

    def test_publish_signs_the_message_and_keeps_a_version(self):
        self.client.post("/estudios/centro/marca/", self.brand)
        sent = []

        def portal(request, timeout):
            sent.append(request)
            return Reply(b'{"brand": {}}')

        with mock.patch("plataforma.sync.urllib.request.urlopen", portal):
            self.client.post("/estudios/centro/marca/", {"accion": "publicar"})
        request = sent[0]
        self.assertEqual(request.full_url, "https://centro.example/plataforma/marca/")
        self.assertTrue(verify(self.tenant.link_key, request.get_header(HEADER.capitalize()),
                               "POST", "/plataforma/marca/", request.data))
        self.assertEqual(json.loads(request.data)["name"], "Centro Pilates")
        self.tenant.refresh_from_db()
        self.assertFalse(self.tenant.unpublished)
        self.assertEqual(BrandVersion.objects.get().data["public_name"], "Centro Pilates")
        self.assertTrue(AuditEntry.objects.filter(action="Marca publicada").exists())

    def test_failed_publish_keeps_the_draft_pending(self):
        self.client.post("/estudios/centro/marca/", self.brand)
        error = urllib.error.HTTPError("u", 403, "Forbidden", {}, io.BytesIO(b"{}"))
        with mock.patch("plataforma.sync.urllib.request.urlopen", side_effect=error):
            page = self.client.post("/estudios/centro/marca/", {"accion": "publicar"}, follow=True)
        self.assertContains(page, "rechazó la firma")
        self.tenant.refresh_from_db()
        self.assertTrue(self.tenant.unpublished)
        self.assertFalse(BrandVersion.objects.exists())
        self.assertTrue(AuditEntry.objects.filter(action="Publicación fallida").exists())

    def test_restore_loads_an_earlier_version_as_draft(self):
        with mock.patch("plataforma.sync.urllib.request.urlopen",
                        lambda request, timeout: Reply(b"{}")):
            self.client.post("/estudios/centro/marca/", self.brand)
            self.client.post("/estudios/centro/marca/", {"accion": "publicar"})
            self.client.post("/estudios/centro/marca/", {**self.brand, "public_name": "Otro nombre"})
            self.client.post("/estudios/centro/marca/", {"accion": "publicar"})
        first = BrandVersion.objects.order_by("pk").first()
        self.client.post("/estudios/centro/marca/", {"accion": "restaurar", "version": first.pk})
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.public_name, "Centro Pilates")
        self.assertTrue(self.tenant.unpublished)
        stranger = BrandVersion.objects.create(tenant=self.other, data={})
        self.assertEqual(self.client.post(
            "/estudios/centro/marca/", {"accion": "restaurar", "version": stranger.pk}
        ).status_code, 404)

    def test_portal_url_must_be_https_and_health_is_recorded(self):
        self.tenant.service_url = "http://centro.example"
        self.tenant.save()
        with mock.patch("plataforma.sync.urllib.request.urlopen") as portal:
            self.client.post("/estudios/centro/tecnica/", {"accion": "comprobar"})
            portal.assert_not_called()
        self.tenant.refresh_from_db()
        self.assertIs(self.tenant.healthy, False)
        self.tenant.service_url = "https://centro.example"
        self.tenant.save()
        with mock.patch("plataforma.sync.urllib.request.urlopen",
                        lambda request, timeout: Reply(b"ok")):
            self.client.post("/estudios/centro/tecnica/", {"accion": "comprobar"})
        self.tenant.refresh_from_db()
        self.assertIs(self.tenant.healthy, True)

    def test_link_key_is_per_studio_shown_on_request_and_rotates(self):
        self.assertNotEqual(self.tenant.link_key, self.other.link_key)
        before = self.tenant.link_key
        self.assertNotContains(self.client.get("/estudios/centro/tecnica/"), before)
        self.assertContains(
            self.client.post("/estudios/centro/tecnica/", {"accion": "revelar"}), before
        )
        self.assertTrue(AuditEntry.objects.filter(action="Clave de enlace consultada").exists())
        self.client.post("/estudios/centro/tecnica/", {"accion": "rotar"})
        self.tenant.refresh_from_db()
        self.assertNotEqual(self.tenant.link_key, before)

    def test_config_and_payments_validate_and_audit(self):
        data = {"name": "Estudio Centro", "stage": "activo", "owner_name": "Marta",
                "owner_email": "marta@example.com", "owner_phone": "", "manager": self.ops.pk,
                "timezone": "Marte/Olimpo", "currency": "mxn", "language": "es",
                "modules": ["citas", "reportes"], "notes": ""}
        self.assertContains(self.client.post("/estudios/centro/configuracion/", data), "zona horaria IANA")
        data["timezone"] = "America/Mexico_City"
        self.assertRedirects(self.client.post("/estudios/centro/configuracion/", data),
                             "/estudios/centro/configuracion/")
        self.tenant.refresh_from_db()
        self.assertEqual((self.tenant.stage, self.tenant.currency, self.tenant.modules),
                         ("activo", "MXN", ["citas", "reportes"]))
        self.assertIn("Etapa: Borrador → Activo",
                      AuditEntry.objects.get(action="Configuración actualizada").detail)
        bad = {"payment_provider": "ninguno", "payment_status": "conectado", "seller_ref": "",
               "payment_note": ""}
        self.assertContains(self.client.post("/estudios/centro/cobros/", bad), "Sin proveedor")

    def test_plan_is_marked_pending_applied_signed_and_usage_kept(self):
        data = {"name": "Estudio Centro", "stage": "activo", "owner_name": "Marta",
                "owner_email": "marta@example.com", "owner_phone": "", "manager": self.ops.pk,
                "timezone": "America/Bogota", "currency": "COP", "language": "es",
                "modules": ["citas", "reportes"], "max_members": "50", "max_staff": "",
                "notes": ""}
        self.client.post("/estudios/centro/configuracion/", data)
        self.tenant.refresh_from_db()
        self.assertTrue(self.tenant.plan_pending)
        self.assertIn("Plan sin aplicar en el portal", self.tenant.attention())
        sent = []
        usage = {"active_members": 61, "max_members": 50, "staff": 2, "max_staff": None}

        def portal(request, timeout):
            sent.append(request)
            return Reply(json.dumps({"config": {"usage": usage}}).encode())

        with mock.patch("plataforma.sync.urllib.request.urlopen", portal):
            page = self.client.post("/estudios/centro/configuracion/", {"accion": "aplicar"},
                                    follow=True)
        self.assertContains(page, "El portal ya usa este plan.")
        request = sent[0]
        self.assertEqual(request.full_url, "https://centro.example/plataforma/configuracion/")
        self.assertTrue(verify(self.tenant.link_key, request.get_header(HEADER.capitalize()),
                               "POST", "/plataforma/configuracion/", request.data))
        self.assertEqual(json.loads(request.data), {
            "modules": ["citas", "reportes"], "timezone": "America/Bogota", "currency": "COP",
            "max_members": 50, "max_staff": None})
        self.tenant.refresh_from_db()
        self.assertFalse(self.tenant.plan_pending)
        self.assertTrue(self.tenant.over_plan)
        self.assertIn("Más alumnos activos que los del plan", self.tenant.attention())
        self.assertContains(page, "61")
        self.assertTrue(AuditEntry.objects.filter(action="Plan aplicado al portal").exists())

    def test_support_cannot_apply_the_plan(self):
        self.client.force_login(self.support)
        response = self.client.post("/estudios/centro/configuracion/", {"accion": "aplicar"})
        self.assertEqual(response.status_code, 403)

    def test_team_is_managed_by_administration_only(self):
        self.assertEqual(self.client.get("/equipo/").status_code, 403)
        self.client.force_login(self.admin)
        self.client.post("/equipo/", {"accion": "invitar", "username": "nora", "first_name": "Nora",
                                      "last_name": "Paz", "email": "nora@example.com",
                                      "role": "Soporte"})
        nora = get_user_model().objects.get(username="nora")
        self.assertFalse(nora.has_usable_password())
        self.assertTrue(nora.has_perm("plataforma.view_tenant"))
        self.assertFalse(nora.has_perm("plataforma.change_tenant"))
        page = self.client.post("/equipo/", {"accion": "enlace", "miembro": nora.pk})
        link = page.context["link"][1].replace("http://testserver", "")
        self.client.logout()
        form = self.client.get(link, follow=True)
        self.client.post(form.redirect_chain[-1][0], {"new_password1": "una-clave-larga-9",
                                                      "new_password2": "una-clave-larga-9"})
        self.assertTrue(self.client.login(username="nora", password="una-clave-larga-9"))
        self.client.force_login(self.admin)
        self.client.post("/equipo/", {"accion": "estado", "miembro": self.admin.pk})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.client.post("/equipo/", {"accion": "rol", "miembro": nora.pk, "rol": "Operaciones"})
        self.assertTrue(get_user_model().objects.get(pk=nora.pk).has_perm("plataforma.change_tenant"))
