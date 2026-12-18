from django.contrib.auth import views as auth
from django.urls import path
from . import views

urlpatterns = [
    path("", views.directory, name="directory"),
    path("estudios/nuevo/", views.tenant_new, name="tenant_new"),
    path("estudios/<slug:slug>/", views.overview, name="tenant"),
    path("estudios/<slug:slug>/marca/", views.brand, name="tenant_brand"),
    path("estudios/<slug:slug>/logo/", views.logo, name="tenant_logo"),
    path("estudios/<slug:slug>/configuracion/", views.section, {"key": "configuracion"},
         name="tenant_config"),
    path("estudios/<slug:slug>/tecnica/", views.tech, name="tenant_tech"),
    path("estudios/<slug:slug>/cobros/", views.section, {"key": "cobros"}, name="tenant_payments"),
    path("estudios/<slug:slug>/historial/", views.history, name="tenant_history"),
    path("actividad/", views.activity, name="activity"),
    path("equipo/", views.team, name="team"),
    path("entrar/", auth.LoginView.as_view(template_name="panel/login.html"), name="login"),
    path("salir/", auth.LogoutView.as_view(), name="logout"),
    path(
        "acceso/<uidb64>/<token>/",
        auth.PasswordResetConfirmView.as_view(
            template_name="panel/password.html", success_url="/entrar/"
        ),
        name="access",
    ),
    path("health/", views.health),
]
