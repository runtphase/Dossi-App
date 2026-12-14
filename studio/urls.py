from django.contrib import admin
from django.contrib.auth import views as auth
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from classes import account, crm, team, views

urlpatterns = [
    path("coach/", team.coach_dashboard, name="coach"),
    path("coach/liquidacion/", team.coach_pay, name="coach_pay"),
    path("coach/numeros/", team.coach_reports, name="coach_reports"),
    path("coach/clases/<int:pk>/mensaje/", team.coach_message, name="coach_message"),
    path("coach/clases/<int:pk>/suplente/", team.coach_request_sub, name="coach_request_sub"),
    path("coach/suplencias/<int:pk>/retirar/", team.coach_withdraw_sub, name="coach_withdraw_sub"),
    path("coach/suplencias/<int:pk>/tomar/", team.coach_take_sub, name="coach_take_sub"),
    path("coach/asistencia/<int:pk>/", team.coach_attendance, name="coach_attendance"),
    path(
        "coach/citas/<int:pk>/asistencia/",
        team.coach_appointment_attendance,
        name="coach_appointment_attendance",
    ),
    path("equipo/", team.dashboard, name="team"),
    path("equipo/nomina/", team.payroll, name="payroll"),
    path("equipo/reportes/", team.studio_reports, name="reports"),
    path("equipo/marca/", team.studio_brand, name="studio_brand"),
    path("equipo/mensajes/", crm.message_list, name="messages"),
    path("equipo/mensajes/<int:pk>/", crm.message, name="message"),
    path("marca/logo/", views.studio_logo, name="studio_logo"),
    path("equipo/alumnos/", crm.students, name="students"),
    path("equipo/interesados/", crm.lead_list, name="leads"),
    path("equipo/interesados/<int:pk>/", crm.lead, name="lead"),
    path("equipo/interesados/<int:pk>/seguimiento/", crm.lead_follow, name="lead_follow"),
    path("equipo/interesados/<int:pk>/notas/", crm.lead_note, name="lead_note"),
    path("equipo/interesados/<int:pk>/prueba/", crm.lead_trial, name="lead_trial"),
    path("equipo/alumnos/<int:pk>/", crm.student, name="student"),
    path("equipo/alumnos/<int:pk>/ficha/", crm.update_profile, name="student_profile"),
    path("equipo/alumnos/<int:pk>/notas/", crm.add_note, name="student_note"),
    path("equipo/alumnos/<int:pk>/calendario/", crm.reset_calendar, name="student_calendar"),
    path("equipo/alumnos/<int:pk>/inscribir/", crm.enroll, name="student_enroll"),
    path(
        "equipo/alumnos/<int:pk>/reservas/<int:booking>/cambiar/",
        crm.change_student_booking,
        name="student_change_booking",
    ),
    path("equipo/alumnos/<int:pk>/citas/", crm.schedule_appointment, name="student_appointment"),
    path("equipo/alumnos/<int:pk>/creditos/", crm.adjust_credits, name="student_credits"),
    path("equipo/alumnos/<int:pk>/paquetes/", crm.sell_package, name="student_sell"),
    path(
        "equipo/alumnos/<int:pk>/paquetes/<int:purchase>/anular/",
        crm.void_purchase,
        name="student_void",
    ),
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
    path("paquetes/", views.catalog, name="catalog"),
    path("paquetes/<int:pk>/comprar/", views.buy, name="buy"),
    path("paquetes/compra/<int:pk>/", views.purchase, name="purchase"),
    path("pagos/mercadopago/", views.mercadopago, name="mercadopago"),
    path("clases/<int:pk>/espera/", views.join_waitlist, name="join_waitlist"),
    path("clases/<int:pk>/espera/salir/", views.leave_waitlist, name="leave_waitlist"),
    path("reservas/<int:pk>/cancelar/", views.cancel, name="cancel"),
    path("reservas/<int:pk>/cambiar/", views.change, name="change"),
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
    path("clase-de-prueba/", views.trial, name="trial"),
    path("cuenta/", account.account, name="account"),
    path("cuenta/consentimiento/", account.waiver, name="waiver"),
    path("cuenta/calendario/", account.calendar, name="calendar"),
    path("cuenta/mensajes/", account.inbox, name="inbox"),
    path("calendario/<str:token>/<str:scope>.ics", account.calendar_feed, name="calendar_feed"),
    path("reservas/<int:pk>/calendario.ics", account.booking_calendar, name="booking_calendar"),
    path("citas/reservas/<int:pk>/calendario.ics", account.appointment_calendar, name="appointment_calendar"),
    path(
        "cuenta/contrasena/",
        auth.PasswordChangeView.as_view(
            template_name="password_form.html", success_url="/cuenta/contrasena/lista/"
        ),
        name="password_change",
    ),
    path(
        "cuenta/contrasena/lista/",
        auth.PasswordChangeDoneView.as_view(template_name="password_done.html"),
        name="password_change_done",
    ),
    path(
        "cuenta/recuperar/",
        account.StudioPasswordResetView.as_view(
            template_name="password_form.html",
            email_template_name="password_reset_email.txt",
            subject_template_name="password_reset_subject.txt",
            success_url="/cuenta/recuperar/enviado/",
        ),
        name="password_reset",
    ),
    path(
        "cuenta/recuperar/enviado/",
        auth.PasswordResetDoneView.as_view(template_name="password_done.html"),
        name="password_reset_done",
    ),
    path(
        "cuenta/recuperar/<uidb64>/<token>/",
        auth.PasswordResetConfirmView.as_view(
            template_name="password_form.html", success_url="/cuenta/recuperar/listo/"
        ),
        name="password_reset_confirm",
    ),
    path(
        "cuenta/recuperar/listo/",
        auth.PasswordResetCompleteView.as_view(template_name="password_done.html"),
        name="password_reset_complete",
    ),
    path("salir/", LogoutView.as_view(), name="logout"),
    path("recepcion/", admin.site.urls),
    path("health/", views.health),
]
