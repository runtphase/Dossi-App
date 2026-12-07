from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from classes import team, views

urlpatterns = [
    path("coach/", team.coach_dashboard, name="coach"),
    path("coach/asistencia/<int:pk>/", team.coach_attendance, name="coach_attendance"),
    path("equipo/", team.dashboard),
    path("equipo/asistencia/<int:pk>/", team.attendance, name="attendance"),
    path("", views.agenda, name="agenda"),
    path("clases/<int:pk>/", views.detail, name="detail"),
    path("clases/<int:pk>/reservar/", views.reserve, name="reserve"),
    path("reservas/", views.mine, name="mine"),
    path("reservas/<int:pk>/cancelar/", views.cancel, name="cancel"),
    path("entrar/", LoginView.as_view(template_name="account.html"), name="login"),
    path("registro/", views.signup, name="signup"),
    path("salir/", LogoutView.as_view(), name="logout"),
    path("recepcion/", admin.site.urls),
    path("health/", views.health),
]
