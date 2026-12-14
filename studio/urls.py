from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from classes import crm, team, views

urlpatterns = [
    path("coach/", team.coach_dashboard, name="coach"),
    path("coach/asistencia/<int:pk>/", team.coach_attendance, name="coach_attendance"),
    path(
        "coach/citas/<int:pk>/asistencia/",
        team.coach_appointment_attendance,
        name="coach_appointment_attendance",
    ),
    path("equipo/", team.dashboard, name="team"),
    path("equipo/alumnos/", crm.students, name="students"),
    path("equipo/alumnos/<int:pk>/", crm.student, name="student"),
    path("equipo/alumnos/<int:pk>/ficha/", crm.update_profile, name="student_profile"),
    path("equipo/alumnos/<int:pk>/notas/", crm.add_note, name="student_note"),
    path("equipo/alumnos/<int:pk>/inscribir/", crm.enroll, name="student_enroll"),
    path("equipo/alumnos/<int:pk>/citas/", crm.schedule_appointment, name="student_appointment"),
    path("equipo/alumnos/<int:pk>/creditos/", crm.adjust_credits, name="student_credits"),
    path(
        "equipo/alumnos/<int:pk>/reservas/<int:booking>/cancelar/",
        crm.cancel_student_booking,
        name="student_cancel_booking",
    ),
    path(
        "equipo/alumnos/<int:pk>/citas/<int:appointment>/cancelar/",
        crm.cancel_student_appointment,
        name="student_cancel_appointment",
    ),
    path("equipo/asistencia/<int:pk>/", team.attendance, name="attendance"),
    path(
        "equipo/citas/<int:pk>/asistencia/",
        team.appointment_attendance,
        name="appointment_attendance",
    ),
    path("", views.agenda, name="agenda"),
    path("clases/<int:pk>/", views.detail, name="detail"),
    path("clases/<int:pk>/reservar/", views.reserve, name="reserve"),
    path("reservas/", views.mine, name="mine"),
    path("reservas/creditos/", views.movements, name="movements"),
    path("clases/<int:pk>/espera/", views.join_waitlist, name="join_waitlist"),
    path("clases/<int:pk>/espera/salir/", views.leave_waitlist, name="leave_waitlist"),
    path("reservas/<int:pk>/cancelar/", views.cancel, name="cancel"),
    path("citas/", views.services, name="services"),
    path("citas/<int:pk>/", views.book_service, name="book_service"),
    path(
        "citas/<int:pk>/reservar/", views.reserve_appointment, name="reserve_appointment"
    ),
    path(
        "citas/reservas/<int:pk>/cancelar/",
        views.cancel_appointment,
        name="cancel_appointment",
    ),
    path("widget/", views.widget, name="widget"),
    path("entrar/", LoginView.as_view(template_name="account.html"), name="login"),
    path("registro/", views.signup, name="signup"),
    path("salir/", LogoutView.as_view(), name="logout"),
    path("recepcion/", admin.site.urls),
    path("health/", views.health),
]
