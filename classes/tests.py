import base64
import json
import time as clock
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from studio.signing import HEADER, sign
from .models import Booking, Lesson, Wallet


class ReservationFlow(TestCase):
    def setUp(self):
        self.lesson = Lesson.objects.create(
            title="Reformer",
            coach="Ana",
            room="Sala 1",
            capacity=1,
            mode="reformer",
            starts=timezone.now() + timedelta(days=1),
        )
        self.student = get_user_model().objects.create_user("alumna")
        self.wallet = Wallet.objects.create(user=self.student, credits=2)
        self.client.force_login(self.student)
        self.reserve = f"/clases/{self.lesson.pk}/reservar/"

    def test_reserve_full_class_and_cancel(self):
        self.client.post(self.reserve)
        self.client.post(self.reserve)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.credits, 1)
        self.assertContains(self.client.get("/reservas/"), self.lesson.title)
        booking = Booking.objects.get()
        other = get_user_model().objects.create_user("otra")
        balance = Wallet.objects.create(user=other, credits=1)
        self.client.force_login(other)
        self.client.post(self.reserve)
        balance.refresh_from_db()
        self.assertEqual(balance.credits, 1)
        self.assertEqual(
            self.client.post(f"/reservas/{booking.pk}/cancelar/").status_code, 404
        )
        self.client.force_login(self.student)
        for _ in range(2):
            self.client.post(f"/reservas/{booking.pk}/cancelar/")
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.credits, 2)
        self.client.force_login(other)
        self.client.post(self.reserve)
        self.assertTrue(Booking.objects.filter(user=other, active=True).exists())

    def test_low_balance(self):
        self.wallet.credits = 0
        self.wallet.save()
        self.client.post(self.reserve)
        self.assertFalse(Booking.objects.exists())

    def test_coach_only_manages_assigned_classes(self):
        self.assertEqual(self.client.get("/coach/").status_code, 403)
        teacher = get_user_model().objects.create_user("coach")
        self.lesson.coach_account = teacher
        self.lesson.starts = timezone.now()
        self.lesson.save()
        booking = Booking.objects.create(lesson=self.lesson, user=self.student)
        self.client.force_login(teacher)
        self.assertContains(self.client.get("/coach/"), self.lesson.title)
        self.client.post(f"/coach/asistencia/{booking.pk}/", {"present": "yes"})
        booking.refresh_from_db()
        self.assertTrue(booking.attended)
        other = Lesson.objects.create(
            title="Otra sesión",
            coach=self.lesson.coach,
            room="B",
            capacity=1,
            mode="mat",
            starts=timezone.now(),
        )
        private = Booking.objects.create(lesson=other, user=self.student)
        self.assertEqual(self.client.get(f"/coach/?clase={other.pk}").status_code, 404)
        self.assertEqual(
            self.client.post(
                f"/coach/asistencia/{private.pk}/", {"present": "yes"}
            ).status_code,
            404,
        )

    def test_late_cancellation(self):
        self.lesson.starts = timezone.now() + timedelta(hours=1)
        self.lesson.save()
        self.client.post(self.reserve)
        self.client.post(f"/reservas/{Booking.objects.get().pk}/cancelar/")
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.credits, 1)

    def test_staff_attendance(self):
        self.lesson.starts = timezone.now()
        self.lesson.save()
        booking = Booking.objects.create(lesson=self.lesson, user=self.student)
        self.assertEqual(self.client.get("/equipo/").status_code, 302)
        self.student.is_staff = self.student.is_superuser = True
        self.student.save()
        self.assertContains(self.client.get("/equipo/"), "No se presentó")
        self.client.post(f"/equipo/asistencia/{booking.pk}/", {"present": "yes"})
        booking.refresh_from_db()
        self.assertTrue(booking.attended)


from datetime import datetime, time
from django.contrib.auth.models import Permission
from django.core import mail
from .models import Appointment, Availability, Policy, Series, Service, WaitlistEntry
from .scheduling import cancel_lesson, free_slots, sync_series


def at(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


class SchedulingRules(TestCase):
    def setUp(self):
        self.users = get_user_model().objects
        self.tomorrow = timezone.localdate() + timedelta(days=1)
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", room="Sala 1", capacity=1,
            mode="reformer", starts=at(self.tomorrow, 9),
        )
        self.first = self.users.create_user("primera", email="primera@example.com")
        self.second = self.users.create_user("segunda", email="segunda@example.com")
        Wallet.objects.create(user=self.first, credits=2)
        Wallet.objects.create(user=self.second, credits=2)

    def credits(self, user):
        return Wallet.objects.get(user=user).credits

    def test_waitlist_promotes_when_a_place_frees(self):
        self.client.force_login(self.first)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        self.assertEqual(len(mail.outbox), 1)
        self.client.force_login(self.second)
        self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        self.assertEqual(self.credits(self.second), 2)
        self.assertContains(
            self.client.get(f"/clases/{self.lesson.pk}/"), "Unirme a la lista de espera"
        )
        self.client.post(f"/clases/{self.lesson.pk}/espera/")
        self.assertContains(self.client.get(f"/clases/{self.lesson.pk}/"), "posición 1")
        self.client.force_login(self.first)
        booking = Booking.objects.get(user=self.first)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/reservas/{booking.pk}/cancelar/")
        self.assertTrue(
            Booking.objects.filter(user=self.second, active=True).exists()
        )
        self.assertEqual(self.credits(self.second), 1)
        self.assertEqual(self.credits(self.first), 2)
        self.assertFalse(WaitlistEntry.objects.exists())
        self.assertIn("Tienes lugar", mail.outbox[-1].subject)

    def test_waitlist_size_is_limited(self):
        Policy.objects.update_or_create(pk=1, defaults={"waitlist_size": 0})
        Booking.objects.create(lesson=self.lesson, user=self.first)
        self.client.force_login(self.second)
        self.client.post(f"/clases/{self.lesson.pk}/espera/")
        self.assertFalse(WaitlistEntry.objects.exists())

    def test_booking_window(self):
        Policy.objects.update_or_create(
            pk=1, defaults={"booking_opens_days": 2, "booking_closes_minutes": 60}
        )
        later = Lesson.objects.create(
            title="Mat", coach="Luis", room="Sala 2", capacity=5, mode="mat",
            starts=timezone.now() + timedelta(days=5),
        )
        soon = Lesson.objects.create(
            title="Mat", coach="Luis", room="Sala 2", capacity=5, mode="mat",
            starts=timezone.now() + timedelta(minutes=30),
        )
        self.client.force_login(self.first)
        self.assertContains(self.client.get(f"/clases/{later.pk}/"), "Las reservas abren")
        self.assertContains(self.client.get(f"/clases/{soon.pk}/"), "ya cerró")
        for lesson in (later, soon):
            self.client.post(f"/clases/{lesson.pk}/reservar/")
        self.assertFalse(Booking.objects.exists())
        self.assertEqual(self.credits(self.first), 2)

    def test_studio_cancels_class_and_refunds(self):
        Wallet.objects.filter(user=self.first).update(credits=1)
        Booking.objects.create(lesson=self.lesson, user=self.first)
        WaitlistEntry.objects.create(lesson=self.lesson, user=self.second)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(cancel_lesson(self.lesson), 1)
        self.assertEqual(self.credits(self.first), 2)
        self.assertFalse(Booking.objects.filter(active=True).exists())
        self.assertFalse(WaitlistEntry.objects.exists())
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(self.client.get(f"/clases/{self.lesson.pk}/").status_code, 404)

    def test_series_generates_and_updates_future_dates(self):
        today = timezone.localdate()
        series = Series.objects.create(
            title="Flow", mode="mat", coach="Luis", room="Sala 2", capacity=8,
            weekdays="0,2", time=time(19), first_day=today,
            last_day=today + timedelta(days=27),
        )
        result = sync_series(series)
        expected = sum(
            1 for i in range(28)
            if (today + timedelta(days=i)).weekday() in (0, 2)
            and at(today + timedelta(days=i), 19) > timezone.now()
        )
        self.assertEqual(result["created"], expected)
        # La fecha modificada cae en miércoles (día que la serie conserva) y la
        # reserva en lunes (día que se retira), sea cual sea el día en que corre.
        ordered = list(series.lessons.order_by("starts"))
        lessons = [
            next(l for l in ordered if timezone.localdate(l.starts).weekday() == 2),
            next(l for l in ordered if timezone.localdate(l.starts).weekday() == 0),
        ]
        lessons[0].coach = "Suplente"
        lessons[0].custom = True
        lessons[0].save()
        Booking.objects.create(lesson=lessons[1], user=self.first)
        series.coach = "Marta"
        series.weekdays = "2"
        series.save()
        result = sync_series(series)
        lessons[0].refresh_from_db()
        self.assertEqual(lessons[0].coach, "Suplente")
        self.assertTrue(
            all(l.coach == "Marta" for l in series.lessons.filter(custom=False)
                if l.starts.weekday() == 2)
        )
        monday_left = [
            l for l in series.lessons.all()
            if timezone.localdate(l.starts).weekday() == 0 and not l.custom
        ]
        self.assertTrue(all(l.bookings.exists() for l in monday_left))

    def test_room_conflict_is_rejected(self):
        admin = self.users.create_superuser("admin", password="x")
        self.client.force_login(admin)
        response = self.client.post(
            "/recepcion/classes/lesson/add/",
            {
                "title": "Choque", "mode": "mat", "coach": "Luis", "room": "sala 1",
                "starts_0": self.tomorrow.isoformat(), "starts_1": "09:30",
                "minutes": 50, "capacity": 4,
            },
        )
        self.assertContains(response, "ya tiene")
        self.assertEqual(Lesson.objects.count(), 1)

    def test_widget_can_be_embedded(self):
        response = self.client.get("/widget/")
        self.assertNotIn("X-Frame-Options", response.headers)
        self.assertContains(response, "Reformer")
        self.assertIn("X-Frame-Options", self.client.get("/").headers)

    def test_filters(self):
        Lesson.objects.create(
            title="Mat suave", coach="Luis", room="Sala 2", capacity=5, mode="mat",
            starts=at(self.tomorrow, 11),
        )
        response = self.client.get(f"/?dia={self.tomorrow}&modo=mat")
        self.assertContains(response, "Mat suave")
        self.assertNotContains(response, "Reformer</strong>")


class Appointments(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.coach = users.create_user("ana", first_name="Ana", email="ana@example.com")
        self.student = users.create_user("paula", email="paula@example.com")
        Wallet.objects.create(user=self.student, credits=3)
        self.day = timezone.localdate() + timedelta(days=2)
        Availability.objects.create(
            staff=self.coach, weekday=self.day.weekday(), start=time(9), end=time(12)
        )
        self.service = Service.objects.create(name="Privada", minutes=60, credits=2)
        self.service.staff.add(self.coach)
        self.client.force_login(self.student)

    def book(self, hour):
        return self.client.post(
            f"/citas/{self.service.pk}/reservar/",
            {"coach": self.coach.pk, "inicio": at(self.day, hour).isoformat()},
        )

    def test_slots_respect_availability_classes_and_appointments(self):
        self.assertEqual(
            [timezone.localtime(s).hour for s in free_slots(self.service, self.coach, self.day)],
            [9, 9, 10, 10, 11],
        )
        Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=4, mode="reformer", starts=at(self.day, 9),
        )
        slots = free_slots(self.service, self.coach, self.day)
        self.assertEqual([timezone.localtime(s).strftime("%H:%M") for s in slots],
                         ["10:00", "10:30", "11:00"])

    def test_book_and_cancel_appointment(self):
        self.assertContains(
            self.client.get(f"/citas/{self.service.pk}/?dia={self.day}"), "10:00"
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.book(10)
        appointment = Appointment.objects.get()
        self.assertEqual(Wallet.objects.get(user=self.student).credits, 1)
        self.assertEqual(len(mail.outbox), 2)
        self.book(10)
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertNotIn(at(self.day, 10), free_slots(self.service, self.coach, self.day))
        self.assertContains(self.client.get("/reservas/"), "Privada")
        self.client.post(f"/citas/reservas/{appointment.pk}/cancelar/")
        self.assertEqual(Wallet.objects.get(user=self.student).credits, 3)
        self.client.force_login(self.coach)
        self.assertEqual(self.client.get("/coach/").status_code, 200)

    def test_insufficient_credits_and_unavailable_time(self):
        Wallet.objects.filter(user=self.student).update(credits=1)
        self.book(10)
        Wallet.objects.filter(user=self.student).update(credits=5)
        self.book(15)
        self.assertFalse(Appointment.objects.exists())

    def test_reception_sees_and_marks_todays_appointments(self):
        today = timezone.localdate()
        appointment = Appointment.objects.create(
            service=self.service, staff=self.coach, user=self.student,
            starts=timezone.now() + timedelta(minutes=5), minutes=60, credits=2,
        )
        if timezone.localdate(appointment.starts) != today:
            return
        desk = get_user_model().objects.create_user("desk", is_staff=True)
        desk.user_permissions.set(Permission.objects.filter(
            codename__in=["view_booking", "change_appointment"]
        ))
        self.client.force_login(desk)
        self.assertContains(self.client.get("/equipo/"), "Privada")
        self.client.post(f"/equipo/citas/{appointment.pk}/asistencia/", {"present": "yes"})
        appointment.refresh_from_db()
        self.assertTrue(appointment.attended)


class ReceptionSeries(TestCase):
    def test_create_series_from_admin(self):
        admin = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_login(admin)
        today = timezone.localdate()
        response = self.client.post(
            "/recepcion/classes/series/add/",
            {
                "title": "Reformer am", "mode": "reformer", "coach": "Ana",
                "room": "Sala 1", "capacity": 6, "minutes": 50,
                "days": ["1", "3"], "time": "07:00",
                "first_day": today.isoformat(),
                "last_day": (today + timedelta(days=13)).isoformat(),
            },
            follow=True,
        )
        self.assertContains(response, "Clases creadas")
        series = Series.objects.get()
        self.assertEqual(series.weekdays, "1,3")
        self.assertTrue(
            all(timezone.localdate(l.starts).weekday() in (1, 3)
                for l in series.lessons.all())
        )
        self.assertGreaterEqual(series.lessons.count(), 3)


from .models import Penalty
from .scheduling import blocked_until, notify_change, send_reminders


class Reminders(TestCase):
    def setUp(self):
        self.student = get_user_model().objects.create_user("paula", email="p@example.com")
        Wallet.objects.create(user=self.student, credits=5)
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", room="Sala 1", capacity=4, mode="reformer",
            starts=timezone.now() + timedelta(hours=30),
        )
        self.client.force_login(self.student)

    def test_reminder_sent_once_inside_window(self):
        self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        self.assertEqual(send_reminders(), 0)
        later = timezone.now() + timedelta(hours=7)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(send_reminders(now=later), 1)
        self.assertIn("Recordatorio", mail.outbox[-1].subject)
        self.assertEqual(send_reminders(now=later), 0)

    def test_booking_inside_window_needs_no_reminder(self):
        self.lesson.starts = timezone.now() + timedelta(hours=3)
        self.lesson.save()
        self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        self.assertEqual(send_reminders(), 0)

    def test_time_change_resends_with_new_time(self):
        self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        later = timezone.now() + timedelta(hours=7)
        send_reminders(now=later)
        before = Lesson.objects.get(pk=self.lesson.pk)
        self.lesson.starts += timedelta(hours=1)
        self.lesson.save()
        notify_change(self.lesson, before)
        self.assertEqual(send_reminders(now=later), 1)

    def test_disabled_and_cancelled(self):
        self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        Policy.objects.update_or_create(pk=1, defaults={"reminder_hours": 0})
        self.assertEqual(send_reminders(now=timezone.now() + timedelta(hours=7)), 0)
        Policy.objects.filter(pk=1).update(reminder_hours=24)
        Lesson.objects.filter(pk=self.lesson.pk).update(cancelled=True)
        self.assertEqual(send_reminders(now=timezone.now() + timedelta(hours=7)), 0)


class NoShows(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.coach = users.create_user("ana")
        self.student = users.create_user("paula", email="p@example.com")
        self.wallet = Wallet.objects.create(user=self.student, credits=5)
        Policy.objects.update_or_create(
            pk=1, defaults={"no_show_credits": 1, "no_show_limit": 2}
        )

    def lesson(self, **extra):
        return Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=1, mode="reformer", **{"starts": timezone.now(), **extra},
        )

    def mark(self, booking, state):
        self.client.force_login(self.coach)
        self.client.post(f"/coach/asistencia/{booking.pk}/", {"estado": state})
        booking.refresh_from_db()
        self.wallet.refresh_from_db()

    def test_coach_marks_no_show_and_undoes_it(self):
        booking = Booking.objects.create(lesson=self.lesson(), user=self.student)
        with self.captureOnCommitCallbacks(execute=True):
            self.mark(booking, "falta")
        self.assertTrue(booking.no_show)
        self.assertEqual(self.wallet.credits, 4)
        self.assertIn("Inasistencia", mail.outbox[-1].subject)
        self.assertEqual(Penalty.objects.get().created_by, self.coach)
        self.mark(booking, "asistio")
        self.assertTrue(booking.attended)
        self.assertFalse(booking.no_show)
        self.assertEqual(self.wallet.credits, 5)
        self.assertTrue(Penalty.objects.get().waived)

    def test_repeated_no_shows_block_bookings(self):
        for _ in range(2):
            booking = Booking.objects.create(lesson=self.lesson(), user=self.student)
            self.mark(booking, "falta")
        self.assertIsNotNone(blocked_until(self.student))
        upcoming = self.lesson(starts=timezone.now() + timedelta(days=1))
        self.client.force_login(self.student)
        self.assertContains(self.client.get(f"/clases/{upcoming.pk}/"), "no puedes reservar")
        self.client.post(f"/clases/{upcoming.pk}/reservar/")
        self.assertFalse(Booking.objects.filter(lesson=upcoming).exists())
        self.assertContains(self.client.get("/reservas/"), "Inasistencias recientes")
        admin = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_login(admin)
        self.client.post(
            "/recepcion/classes/penalty/",
            {"action": "waive_selected",
             "_selected_action": list(Penalty.objects.values_list("pk", flat=True))},
        )
        self.assertIsNone(blocked_until(self.student))
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.credits, 5)
        self.client.force_login(self.student)
        self.client.post(f"/clases/{upcoming.pk}/reservar/")
        self.assertTrue(Booking.objects.filter(lesson=upcoming, active=True).exists())

    def test_blocked_student_is_skipped_on_waitlist(self):
        other = get_user_model().objects.create_user("leo")
        Wallet.objects.create(user=other, credits=1)
        for _ in range(2):
            Penalty.objects.create(user=self.student)
        upcoming = self.lesson(starts=timezone.now() + timedelta(days=1))
        taken = Booking.objects.create(lesson=upcoming, user=self.coach)
        WaitlistEntry.objects.create(lesson=upcoming, user=self.student)
        WaitlistEntry.objects.create(lesson=upcoming, user=other)
        taken.active = False
        taken.save()
        from .scheduling import promote_waitlist
        self.assertEqual(promote_waitlist(upcoming), [other])

    def test_reception_marks_previous_day(self):
        yesterday = self.lesson(starts=timezone.now() - timedelta(days=1))
        booking = Booking.objects.create(lesson=yesterday, user=self.student)
        desk = get_user_model().objects.create_user("desk", is_staff=True)
        desk.user_permissions.set(Permission.objects.filter(
            codename__in=["view_booking", "change_booking"]
        ))
        self.client.force_login(desk)
        day = timezone.localdate(yesterday.starts).isoformat()
        self.assertContains(self.client.get(f"/equipo/?dia={day}"), "Reformer")
        self.client.post(f"/equipo/asistencia/{booking.pk}/", {"estado": "falta"})
        booking.refresh_from_db()
        self.assertTrue(booking.no_show)


from django.db.models import Sum
from .models import CreditMovement
from . import credits as ledger


class CreditLedger(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.student = users.create_user("paula")
        self.admin = users.create_superuser("admin", password="x")
        ledger.move(self.student, 3, "ajuste", "Alta", actor=self.admin)
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", room="Sala 1", capacity=2, mode="reformer",
            starts=timezone.now() + timedelta(days=1),
        )

    def assert_ledger_matches(self):
        total = CreditMovement.objects.filter(user=self.student).aggregate(t=Sum("delta"))["t"]
        self.assertEqual(total, Wallet.objects.get(user=self.student).credits)

    def test_every_change_is_recorded(self):
        self.client.force_login(self.student)
        self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        booking = Booking.objects.get()
        self.client.post(f"/reservas/{booking.pk}/cancelar/")
        kinds = list(
            CreditMovement.objects.filter(user=self.student)
            .order_by("pk").values_list("kind", "delta", "balance")
        )
        self.assertEqual(
            kinds, [("ajuste", 3, 3), ("reserva", -1, 2), ("devolucion", 1, 3)]
        )
        self.assert_ledger_matches()
        page = self.client.get("/reservas/creditos/")
        self.assertContains(page, "Reserva de clase")
        self.assertContains(page, "Reformer")

    def test_reception_adjustment_requires_reason(self):
        self.client.force_login(self.admin)
        wallet = Wallet.objects.get(user=self.student)
        url = f"/recepcion/classes/wallet/{wallet.pk}/change/"
        response = self.client.post(url, {"adjustment": 5, "reason": ""})
        self.assertContains(response, "Indica el motivo")
        response = self.client.post(url, {"adjustment": -10, "reason": "error"})
        self.assertContains(response, "El saldo actual es 3")
        self.client.post(url, {"adjustment": 5, "reason": "Paquete de 5 en efectivo"})
        wallet.refresh_from_db()
        self.assertEqual(wallet.credits, 8)
        movement = CreditMovement.objects.filter(kind="ajuste").latest("pk")
        self.assertEqual(movement.actor, self.admin)
        self.assertEqual(movement.reason, "Paquete de 5 en efectivo")
        self.assertContains(self.client.get(url), "Paquete de 5 en efectivo")
        self.assert_ledger_matches()

    def test_new_wallet_from_reception(self):
        other = get_user_model().objects.create_user("leo")
        self.client.force_login(self.admin)
        self.client.post(
            "/recepcion/classes/wallet/add/",
            {"user": other.pk, "adjustment": 4, "reason": "Alta en mostrador"},
        )
        self.assertEqual(Wallet.objects.get(user=other).credits, 4)
        self.assertEqual(CreditMovement.objects.get(user=other).delta, 4)

    def test_ledger_never_goes_negative(self):
        with self.assertRaises(ledger.InsufficientCredits):
            ledger.move(self.student, -4, "ajuste", "x")
        self.assertEqual(Wallet.objects.get(user=self.student).credits, 3)


from .models import StaffNote, StudentProfile, Tag


class StudioCRM(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(codename__in=[
            "view_studentprofile", "change_studentprofile", "add_staffnote",
            "change_booking", "change_appointment", "change_wallet", "view_booking",
        ]))
        self.student = users.create_user(
            "paula", first_name="Paula", last_name="Ríos", email="paula@example.com"
        )
        ledger.move(self.student, 2, "ajuste", "Alta")
        self.coach = users.create_user("ana", first_name="Ana")
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=1, mode="reformer", starts=timezone.now() + timedelta(days=1),
        )
        self.base = f"/equipo/alumnos/{self.student.pk}/"
        self.client.force_login(self.desk)

    def test_permissions(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get("/equipo/alumnos/").status_code, 302)
        plain_staff = get_user_model().objects.create_user("x", is_staff=True)
        self.client.force_login(plain_staff)
        self.assertEqual(self.client.get("/equipo/alumnos/").status_code, 403)
        self.assertEqual(self.client.post(self.base + "creditos/", {"delta": 5, "reason": "x"}).status_code, 403)

    def test_search_and_profile(self):
        self.assertContains(self.client.get("/equipo/alumnos/?q=ríos"), "Paula Ríos")
        self.assertNotContains(self.client.get("/equipo/alumnos/?q=zzz"), "Paula Ríos")
        vip = Tag.objects.create(name="Mañanas")
        self.client.post(self.base + "ficha/", {
            "first_name": "Paula", "last_name": "Ríos", "email": "nuevo@example.com",
            "phone": "+52 55 1234", "emergency_contact": "", "tags": [vip.pk],
            "observations": "Lesión lumbar", "new_tags": "Prenatal, VIP",
        })
        profile = StudentProfile.objects.get(user=self.student)
        self.assertEqual(profile.phone, "+52 55 1234")
        self.assertEqual(sorted(profile.tags.values_list("name", flat=True)),
                         ["Mañanas", "Prenatal", "VIP"])
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, "nuevo@example.com")
        self.assertContains(self.client.get(f"/equipo/alumnos/?etiqueta={vip.pk}"), "Paula")
        self.assertContains(self.client.get("/equipo/alumnos/?q=1234"), "Paula")

    def test_notes_reach_the_coach_only_when_marked(self):
        StudentProfile.objects.create(user=self.student, observations="Lesión lumbar")
        self.client.post(self.base + "notas/", {"text": "Prefiere máquina 3", "for_coach": "on"})
        self.client.post(self.base + "notas/", {"text": "Debe el pago de enero"})
        self.assertEqual(StaffNote.objects.filter(author=self.desk).count(), 2)
        self.assertContains(self.client.get(self.base), "Debe el pago de enero")
        Booking.objects.create(lesson=self.lesson, user=self.student)
        self.client.force_login(self.coach)
        page = self.client.get(f"/coach/?clase={self.lesson.pk}")
        self.assertContains(page, "Prefiere máquina 3")
        self.assertContains(page, "Lesión lumbar")
        self.assertNotContains(page, "Debe el pago de enero")

    def test_enroll_uses_same_inventory(self):
        Policy.objects.update_or_create(pk=1, defaults={"booking_opens_days": 1})
        far = Lesson.objects.create(
            title="Mat", coach="Luis", room="Sala 2", capacity=1, mode="mat",
            starts=timezone.now() + timedelta(days=5),
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.base + "inscribir/", {"clase": far.pk})
        self.assertTrue(Booking.objects.filter(user=self.student, lesson=far, active=True).exists())
        self.assertIn("Recepción te inscribió", mail.outbox[-1].body)
        movement = CreditMovement.objects.filter(user=self.student).latest("pk")
        self.assertEqual((movement.delta, movement.actor), (-1, self.desk))
        other = get_user_model().objects.create_user("leo")
        ledger.move(other, 1, "ajuste", "Alta")
        self.client.force_login(other)
        self.client.post(f"/clases/{far.pk}/reservar/")
        self.assertFalse(Booking.objects.filter(user=other).exists())

    def test_reception_cancels_with_or_without_refund(self):
        self.client.post(self.base + "inscribir/", {"clase": self.lesson.pk})
        booking = Booking.objects.get()
        self.client.post(self.base + f"reservas/{booking.pk}/cancelar/", {})
        self.assertEqual(ledger.balance(self.student), 1)
        self.client.post(self.base + "inscribir/", {"clase": self.lesson.pk})
        self.client.post(self.base + f"reservas/{booking.pk}/cancelar/", {"devolver": "on"})
        self.assertEqual(ledger.balance(self.student), 1)
        self.assertFalse(Booking.objects.get().active)

    def test_schedule_appointment_and_adjust_credits(self):
        day = timezone.localdate() + timedelta(days=2)
        Availability.objects.create(staff=self.coach, weekday=day.weekday(), start=time(9), end=time(10))
        service = Service.objects.create(name="Privada", minutes=60, credits=2)
        service.staff.add(self.coach)
        page = self.client.get(self.base)
        self.assertContains(page, "Privada con Ana")
        value = f"{service.pk}|{self.coach.pk}|{at(day, 9).isoformat()}"
        self.client.post(self.base + "citas/", {"horario": value})
        self.assertEqual(Appointment.objects.get().user, self.student)
        self.assertEqual(ledger.balance(self.student), 0)
        self.client.post(self.base + "creditos/", {"delta": 3, "reason": ""})
        self.assertEqual(ledger.balance(self.student), 0)
        self.client.post(self.base + "creditos/", {"delta": 3, "reason": "Paquete"})
        self.assertEqual(ledger.balance(self.student), 3)
        self.client.post(self.base + "creditos/", {"delta": -9, "reason": "Error"})
        self.assertEqual(ledger.balance(self.student), 3)


import re


class StudentAccount(TestCase):
    def setUp(self):
        self.student = get_user_model().objects.create_user(
            "paula", email="paula@example.com", password="clave-segura-123"
        )
        ledger.move(self.student, 3, "ajuste", "Alta")
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", room="Sala 1", capacity=4, mode="reformer",
            starts=timezone.now() + timedelta(days=1),
        )

    def test_edit_profile_and_history(self):
        self.client.force_login(self.student)
        self.client.post("/cuenta/", {
            "first_name": "Paula", "last_name": "Ríos", "email": "p2@example.com",
            "phone": "555", "emergency_contact": "Mamá 556", "observations": "Rodilla",
        })
        self.student.refresh_from_db()
        self.assertEqual((self.student.first_name, self.student.email), ("Paula", "p2@example.com"))
        self.assertEqual(StudentProfile.objects.get(user=self.student).observations, "Rodilla")
        past = Lesson.objects.create(
            title="Mat pasado", coach="Luis", room="Sala 2", capacity=4, mode="mat",
            starts=timezone.now() - timedelta(days=3),
        )
        Booking.objects.create(lesson=past, user=self.student, attended=True)
        page = self.client.get("/cuenta/")
        self.assertContains(page, "Mat pasado")
        self.assertContains(page, "1 asistencia")

    def test_password_reset_by_email(self):
        self.client.post("/cuenta/recuperar/", {"email": "paula@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Recupera tu contraseña", mail.outbox[0].subject)
        link = re.search(r"https?://[^/]+(/cuenta/recuperar/\S+)", mail.outbox[0].body).group(1)
        form = self.client.get(link, follow=True)
        self.assertContains(form, "new_password1")
        self.client.post(form.redirect_chain[-1][0], {
            "new_password1": "otra-clave-larga-456", "new_password2": "otra-clave-larga-456",
        })
        self.assertTrue(self.client.login(username="paula", password="otra-clave-larga-456"))

    def test_waiver_before_first_booking(self):
        policy = Policy.current()
        policy.waiver_text = "Declaro estar en condiciones de hacer ejercicio."
        policy.save()
        self.client.force_login(self.student)
        response = self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        self.assertTrue(response["Location"].startswith("/cuenta/consentimiento/"))
        self.assertFalse(Booking.objects.exists())
        self.assertContains(self.client.get(response["Location"]), "condiciones de hacer ejercicio")
        self.client.post("/cuenta/consentimiento/", {"acepto": "on", "next": f"/clases/{self.lesson.pk}/"})
        profile = StudentProfile.objects.get(user=self.student)
        self.assertIsNotNone(profile.waiver_accepted_at)
        self.assertEqual(profile.waiver_text, policy.waiver_text)
        self.client.post(f"/clases/{self.lesson.pk}/reservar/")
        self.assertTrue(Booking.objects.filter(active=True).exists())
        policy.waiver_text = "Versión 2 del consentimiento."
        policy.save()
        from .waiver import needs_waiver
        self.assertTrue(needs_waiver(self.student))

    def test_signup_requires_waiver_and_reception_bypasses_it(self):
        Policy.objects.update_or_create(pk=1, defaults={"waiver_text": "Texto"})
        Policy.current().save()
        data = {"username": "nuevo", "first_name": "Leo", "email": "leo@example.com",
                "password1": "clave-segura-789", "password2": "clave-segura-789"}
        self.assertContains(self.client.post("/registro/", data), "Leí y acepto")
        self.client.post("/registro/", {**data, "waiver": "on"})
        leo = get_user_model().objects.get(username="nuevo")
        self.assertIsNotNone(StudentProfile.objects.get(user=leo).waiver_accepted_at)
        from .booking import book_lesson
        desk = get_user_model().objects.create_user("desk", is_staff=True)
        book_lesson(self.student, self.lesson, desk, by_staff=True)
        self.assertTrue(Booking.objects.filter(user=self.student).exists())


import json
from decimal import Decimal
from unittest import mock
from django.test import override_settings
from .booking import BookingError, book_lesson, cancel_booking
from .models import Package, Purchase
from .packages import housekeeping, send_expiry_notices, sell


class PackagesAndPasses(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(codename__in=[
            "view_studentprofile", "add_purchase", "change_purchase",
        ]))
        self.student = users.create_user("paula", email="paula@example.com")
        self.ten = Package.objects.create(name="10 clases", credits=10, price=Decimal("1500"),
                                          validity_days=30)
        self.five = Package.objects.create(name="5 clases", credits=5, price=Decimal("800"),
                                           validity_days=10)
        self.unlimited = Package.objects.create(name="Mensual ilimitado", unlimited=True,
                                                price=Decimal("2200"), validity_days=30)
        self.base = f"/equipo/alumnos/{self.student.pk}/"

    def lesson(self, days=1, **extra):
        fields = {"title": "Reformer", "coach": "Ana", "room": "Sala 1", "capacity": 5,
                  "mode": "reformer", "starts": timezone.now() + timedelta(days=days)}
        return Lesson.objects.create(**{**fields, **extra})

    def test_reception_sells_and_credits_expire_earliest_first(self):
        self.client.force_login(self.desk)
        self.assertContains(self.client.get(self.base), "Registrar venta")
        response = self.client.post(self.base + "paquetes/", {
            "paquete": self.ten.pk, "metodo": "tarjeta", "referencia": "",
        })
        self.assertEqual(Purchase.objects.count(), 0)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.base + "paquetes/", {
                "paquete": self.ten.pk, "metodo": "tarjeta", "referencia": "TPV 4411",
            })
            self.client.post(self.base + "paquetes/", {"paquete": self.five.pk,
                                                       "metodo": "efectivo"})
        self.assertIn("Compra confirmada", mail.outbox[-1].subject)
        ten, five = Purchase.objects.get(name="10 clases"), Purchase.objects.get(name="5 clases")
        self.assertEqual((ten.status, ten.actor, ten.reference), ("pagada", self.desk, "TPV 4411"))
        self.assertEqual(ledger.balance(self.student), 15)
        booking = book_lesson(self.student, self.lesson(), self.student)
        ten.refresh_from_db(), five.refresh_from_db()
        self.assertEqual((ten.remaining, five.remaining), (10, 4))
        cancel_booking(booking, self.student)
        five.refresh_from_db()
        self.assertEqual(five.remaining, 5)
        later = timezone.now() + timedelta(days=11)
        self.assertEqual(ledger.expire(self.student, later), 10)
        five.refresh_from_db()
        self.assertEqual(five.remaining, 0)
        self.assertTrue(CreditMovement.objects.filter(kind="vencimiento", delta=-5).exists())
        response = self.client.get(self.base)
        self.assertContains(response, "TPV 4411")

    def test_void_only_unused_sales(self):
        purchase = sell(self.student, self.five, "efectivo", actor=self.desk)
        used = sell(self.student, self.ten, "efectivo", actor=self.desk)
        book_lesson(self.student, self.lesson(), self.student)  # sale del de 5
        self.client.force_login(self.desk)
        self.client.post(self.base + f"paquetes/{used.pk}/anular/")
        used.refresh_from_db()
        self.assertEqual(used.status, "anulada")
        self.assertEqual(ledger.balance(self.student), 4)
        self.client.post(self.base + f"paquetes/{purchase.pk}/anular/")
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, "pagada")
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(self.base + f"paquetes/{purchase.pk}/anular/").status_code, 302)
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, "pagada")

    def test_unlimited_pass_books_without_credits(self):
        sell(self.student, self.unlimited, "transferencia", "SPEI 1", self.desk)
        Purchase.objects.update(expires=timezone.now() + timedelta(days=5))
        inside, outside = self.lesson(days=2), self.lesson(days=8)
        booking = book_lesson(self.student, inside, self.student)
        self.assertEqual((booking.credits, booking.purchase.name), (0, "Mensual ilimitado"))
        self.assertEqual(ledger.balance(self.student), 0)
        with self.assertRaises(BookingError):
            book_lesson(self.student, outside, self.student, by_staff=True)
        self.assertFalse(cancel_booking(booking, self.student))
        self.assertEqual(ledger.balance(self.student), 0)
        self.client.force_login(self.student)
        self.assertContains(self.client.get(f"/clases/{inside.pk}/"), "Incluida en tu pase")
        self.assertContains(self.client.get(f"/clases/{outside.pk}/"), "Ver paquetes")
        coach = get_user_model().objects.create_user("ana")
        inside.coach_account = coach
        inside.starts = timezone.now()
        inside.save()
        Booking.objects.filter(pk=booking.pk).update(active=True)
        self.client.force_login(coach)
        page = self.client.get("/coach/").content.decode()
        self.assertIn("Mensual ilimitado", page)
    
    def test_waitlist_promotion_uses_pass(self):
        lesson = self.lesson(capacity=1)
        other = get_user_model().objects.create_user("leo")
        ledger.move(other, 1, "ajuste", "Alta")
        taken = book_lesson(other, lesson, other)
        sell(self.student, self.unlimited, "efectivo", actor=self.desk)
        WaitlistEntry.objects.create(lesson=lesson, user=self.student)
        cancel_booking(taken, other)
        booking = Booking.objects.get(user=self.student, lesson=lesson)
        self.assertTrue(booking.active)
        self.assertEqual(booking.credits, 0)

    def test_student_catalog_movements_and_notices(self):
        purchase = sell(self.student, self.five, "efectivo", actor=self.desk)
        self.client.force_login(self.student)
        catalog = self.client.get("/paquetes/")
        self.assertContains(catalog, "Mensual ilimitado")
        self.assertContains(catalog, "Pídelo en recepción")
        self.assertNotContains(catalog, "Comprar en línea")
        self.assertContains(self.client.get("/reservas/creditos/"), "5 clases")
        mine = self.client.get("/reservas/")
        self.assertContains(mine, "vence")
        soon = timezone.now() + timedelta(days=4)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(send_expiry_notices(soon), 1)
            self.assertEqual(send_expiry_notices(soon), 0)
        self.assertIn("por vencer", mail.outbox[-1].subject)
        self.assertIn("5 crédito(s)", mail.outbox[-1].body)
        purchase.refresh_from_db()
        self.assertIsNotNone(purchase.notified_at)
        self.assertEqual(housekeeping(timezone.now() + timedelta(days=11)), (1, 0, (0, 0)))
        self.assertEqual(ledger.balance(self.student), 0)

    def test_refund_after_expiry_goes_to_pool(self):
        sell(self.student, self.five, "efectivo", actor=self.desk)
        booking = book_lesson(self.student, self.lesson(days=1), self.student)
        Purchase.objects.update(expires=timezone.now() - timedelta(minutes=1))
        cancel_booking(booking, self.desk, refund=True)
        self.assertEqual(ledger.balance(self.student), 1)
        self.assertEqual(Purchase.objects.get().remaining, 0)

    def test_coach_sees_who_must_renew(self):
        coach = get_user_model().objects.create_user("ana")
        lesson = self.lesson(coach_account=coach)
        ledger.move(self.student, 1, "ajuste", "Alta")
        book_lesson(self.student, lesson, self.student)
        Lesson.objects.filter(pk=lesson.pk).update(starts=timezone.now())
        self.client.force_login(coach)
        self.assertContains(self.client.get("/coach/"), "Sin créditos ni pase")


@override_settings(MERCADOPAGO_ACCESS_TOKEN="TEST-token")
class OnlinePayments(TestCase):
    def setUp(self):
        self.student = get_user_model().objects.create_user("paula", email="p@example.com")
        self.package = Package.objects.create(name="10 clases", credits=10,
                                              price=Decimal("1500"), validity_days=30)
        self.client.force_login(self.student)

    def fake(self, payload):
        response = mock.MagicMock()
        response.read.return_value = json.dumps(payload).encode()
        response.__enter__.return_value = response
        return response

    def test_checkout_and_confirmation_by_api(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=self.fake({"init_point": "https://mp.test/pay"})) as call:
            response = self.client.post(f"/paquetes/{self.package.pk}/comprar/")
        self.assertRedirects(response, "https://mp.test/pay", fetch_redirect_response=False)
        sent = json.loads(call.call_args.args[0].data)
        purchase = Purchase.objects.get()
        self.assertEqual(sent["external_reference"], str(purchase.pk))
        self.assertEqual(purchase.status, "pendiente")
        self.assertEqual(ledger.balance(self.student), 0)
        cheap = {"status": "approved", "external_reference": str(purchase.pk),
                 "transaction_amount": 1, "currency_id": "MXN"}
        with mock.patch("urllib.request.urlopen", return_value=self.fake(cheap)), \
                self.assertLogs("classes.payments", "WARNING"):
            self.client.post("/pagos/mercadopago/?type=payment&data.id=77")
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, "pendiente")
        paid = {**cheap, "transaction_amount": 1500}
        with mock.patch("urllib.request.urlopen", return_value=self.fake(paid)):
            self.client.post("/pagos/mercadopago/", data=json.dumps(
                {"type": "payment", "data": {"id": "78"}}), content_type="application/json")
            self.client.post("/pagos/mercadopago/?type=payment&data.id=78")
            page = self.client.get(f"/paquetes/compra/{purchase.pk}/?payment_id=78")
        purchase.refresh_from_db()
        self.assertEqual((purchase.status, purchase.payment_id), ("pagada", "78"))
        self.assertEqual(ledger.balance(self.student), 10)
        self.assertContains(page, "Pago acreditado")

    def test_catalog_offers_online_purchase(self):
        self.assertContains(self.client.get("/paquetes/"), "Comprar en línea")



from .booking import reschedule


class Rescheduling(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.student = users.create_user("paula", email="paula@example.com")
        ledger.move(self.student, 1, "ajuste", "Alta")
        self.coach = users.create_user("ana")
        self.origin = self.lesson(days=1, coach_account=self.coach)
        self.target = self.lesson(days=2, title="Reformer flow")
        self.booking = book_lesson(self.student, self.origin, self.student)

    def lesson(self, days, **extra):
        fields = {"title": "Reformer", "coach": "Ana", "room": "Sala 1", "capacity": 2,
                  "mode": "reformer", "starts": timezone.now() + timedelta(days=days)}
        return Lesson.objects.create(**{**fields, **extra})

    def test_student_changes_without_losing_the_credit(self):
        self.client.force_login(self.student)
        page = self.client.get(f"/reservas/{self.booking.pk}/cambiar/")
        self.assertContains(page, "Reformer flow")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                f"/reservas/{self.booking.pk}/cambiar/", {"clase": self.target.pk}
            )
        self.assertRedirects(response, "/reservas/")
        self.booking.refresh_from_db()
        new = Booking.objects.get(lesson=self.target)
        self.assertEqual((self.booking.active, self.booking.moved_to), (False, self.target))
        self.assertEqual((new.active, new.moved_from, new.credits), (True, self.origin, 1))
        self.assertEqual(ledger.balance(self.student), 0)
        self.assertIn("Cambio de horario", mail.outbox[-1].subject)
        self.assertContains(self.client.get("/reservas/"), "cambiada desde")
        cancel_booking(new, self.student)
        self.assertEqual(ledger.balance(self.student), 1)

    def test_failed_change_keeps_original(self):
        other = get_user_model().objects.create_user("leo")
        third = get_user_model().objects.create_user("eva")
        for person in (other, third):
            ledger.move(person, 1, "ajuste", "Alta")
            book_lesson(person, self.target, person)
        self.client.force_login(self.student)
        self.client.post(f"/reservas/{self.booking.pk}/cambiar/", {"clase": self.target.pk})
        self.booking.refresh_from_db()
        self.assertTrue(self.booking.active)
        self.assertIsNone(self.booking.moved_to)
        self.assertEqual(ledger.balance(self.student), 0)
        self.assertEqual(CreditMovement.objects.filter(user=self.student).count(), 2)

    def test_pass_holder_moving_outside_the_pass_needs_a_credit(self):
        package = Package.objects.create(name="Semana libre", unlimited=True, validity_days=7)
        holder = get_user_model().objects.create_user("leo")
        sell(holder, package, "cortesia")
        Purchase.objects.update(expires=timezone.now() + timedelta(days=3))
        booking = book_lesson(holder, self.origin, holder)
        later = self.lesson(days=5)
        with self.assertRaises(BookingError):
            reschedule(booking, later, holder)
        booking.refresh_from_db()
        self.assertTrue(booking.active)
        ledger.move(holder, 1, "ajuste", "Alta")
        new = reschedule(booking, later, holder)
        self.assertEqual((new.credits, ledger.balance(holder)), (1, 0))

    def test_late_change_only_by_reception_and_waitlist_is_promoted(self):
        Lesson.objects.filter(pk=self.origin.pk).update(starts=timezone.now() + timedelta(hours=2))
        self.booking.refresh_from_db()
        with self.assertRaises(BookingError):
            reschedule(self.booking, self.target, self.student)
        waiting = get_user_model().objects.create_user("leo")
        ledger.move(waiting, 1, "ajuste", "Alta")
        Lesson.objects.filter(pk=self.origin.pk).update(capacity=1)
        WaitlistEntry.objects.create(lesson=self.origin, user=waiting)
        desk = get_user_model().objects.create_user("desk", is_staff=True)
        desk.user_permissions.set(Permission.objects.filter(
            codename__in=["view_studentprofile", "change_booking"]))
        self.client.force_login(desk)
        page = self.client.get(f"/equipo/alumnos/{self.student.pk}/")
        self.assertContains(page, "Cambiar reserva")
        self.client.post(
            f"/equipo/alumnos/{self.student.pk}/reservas/{self.booking.pk}/cambiar/",
            {"clase": self.target.pk},
        )
        self.assertTrue(Booking.objects.get(lesson=self.target, user=self.student).active)
        self.assertTrue(Booking.objects.get(lesson=self.origin, user=waiting).active)
        self.client.force_login(self.coach)
        Lesson.objects.filter(pk=self.target.pk).update(
            coach_account=self.coach, starts=timezone.now() + timedelta(minutes=30))
        self.assertContains(self.client.get(f"/coach/?clase={self.target.pk}"), "Cambió de horario")


from .models import CoachProfile, SubRequest
from . import staffing


class SubstitutesAndPayroll(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.ana = users.create_user("ana", first_name="Ana", email="ana@example.com")
        self.luis = users.create_user("luis", first_name="Luis", email="luis@example.com")
        self.eva = users.create_user("eva", first_name="Eva", email="eva@example.com")
        for coach in (self.ana, self.luis, self.eva):
            CoachProfile.objects.create(user=coach, rate_class=Decimal("200"),
                                        rate_student=Decimal("25"))
        self.student = users.create_user("paula", email="paula@example.com")
        ledger.move(self.student, 2, "ajuste", "Alta")
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.ana, room="Sala 1",
            capacity=4, mode="reformer", starts=timezone.now() + timedelta(days=1),
        )
        book_lesson(self.student, self.lesson, self.student)

    def test_first_to_accept_keeps_the_class_and_students_are_told(self):
        busy = Lesson.objects.create(
            title="Mat", coach="Eva", coach_account=self.eva, room="Sala 2", capacity=4,
            mode="mat", starts=self.lesson.starts,
        )
        self.client.force_login(self.ana)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/coach/clases/{self.lesson.pk}/suplente/", {"motivo": "Médico"})
        sub = SubRequest.objects.get()
        recipients = {m.to[0] for m in mail.outbox}
        self.assertIn("luis@example.com", recipients)
        self.assertNotIn("eva@example.com", recipients)
        self.assertContains(self.client.get(f"/coach/?clase={self.lesson.pk}"), "Buscando suplente")
        self.client.force_login(self.eva)
        self.assertNotContains(self.client.get("/coach/"), "Tomar la clase")
        self.client.force_login(self.luis)
        self.assertContains(self.client.get("/coach/"), "Tomar la clase")
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/coach/suplencias/{sub.pk}/tomar/")
        self.lesson.refresh_from_db()
        self.assertEqual((self.lesson.coach_account, self.lesson.coach), (self.luis, "Luis"))
        subjects = {(m.to[0], m.subject.split(" · ")[-1]) for m in mail.outbox}
        self.assertIn(("paula@example.com", "Cambio en tu clase"), subjects)
        self.assertIn(("ana@example.com", "Suplencia cubierta"), subjects)
        with self.assertRaises(staffing.StaffingError):
            staffing.take(sub, self.eva)
        busy.delete()
        self.client.force_login(self.student)
        self.assertContains(self.client.get(f"/clases/{self.lesson.pk}/"), "suplente de Ana")

    def test_withdraw_and_reception_reassignment(self):
        sub = staffing.request_sub(self.lesson, self.ana)
        with self.assertRaises(staffing.StaffingError):
            staffing.request_sub(self.lesson, self.ana)
        with self.assertRaises(staffing.StaffingError):
            staffing.request_sub(self.lesson, self.luis)
        staffing.withdraw(sub, self.ana)
        with self.assertRaises(staffing.StaffingError):
            staffing.take(sub, self.luis)
        staffing.request_sub(self.lesson, self.ana)
        self.lesson.coach_account = self.eva
        self.lesson.save()
        staffing.close_if_reassigned(self.lesson, None)
        self.assertEqual(SubRequest.objects.filter(status="cubierta").count(), 1)

    def test_payroll_counts_who_taught(self):
        other = get_user_model().objects.create_user("leo")
        ledger.move(other, 1, "ajuste", "Alta")
        book_lesson(other, self.lesson, other)
        staffing.take(staffing.request_sub(self.lesson, self.ana), self.luis)
        Booking.objects.filter(user=other).update(no_show=True)
        Lesson.objects.filter(pk=self.lesson.pk).update(starts=timezone.now() - timedelta(hours=1))
        Lesson.objects.create(
            title="Mat", coach="Ana", coach_account=self.ana, room="Sala 2", capacity=4,
            mode="mat", starts=timezone.now() - timedelta(hours=3),
        )
        today = timezone.localdate()
        sheets = {s["name"]: s for s in staffing.payroll(today - timedelta(days=1), today)}
        self.assertEqual((sheets["Luis"]["classes"], sheets["Luis"]["students"]), (1, 1))
        self.assertEqual(sheets["Luis"]["total"], Decimal("225"))
        self.assertTrue(sheets["Luis"]["lines"][0]["substitute"])
        self.assertEqual(sheets["Ana"]["total"], Decimal("200"))
        self.client.force_login(self.luis)
        self.assertContains(self.client.get("/coach/liquidacion/"), "225.00")
        desk = get_user_model().objects.create_user("desk", is_staff=True)
        self.client.force_login(desk)
        self.assertEqual(self.client.get("/equipo/nomina/").status_code, 403)
        desk.user_permissions.set(Permission.objects.filter(codename="view_coachprofile"))
        page = self.client.get("/equipo/nomina/")
        self.assertContains(page, "425.00")
        csv_file = self.client.get("/equipo/nomina/?formato=csv").content.decode("utf-8-sig")
        self.assertIn("Luis", csv_file)
        self.assertIn("225.00", csv_file)


from . import reports


class StudioReports(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(codename="view_booking"))
        self.ana = users.create_user("ana", first_name="Ana")
        self.paula = users.create_user("paula", first_name="Paula")
        self.leo = users.create_user("leo")
        self.idle = users.create_user("idle", date_joined=timezone.now() - timedelta(days=90))
        Wallet.objects.create(user=self.idle, credits=3)
        now = timezone.now()
        self.past = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.ana, room="Sala 1",
            capacity=4, mode="reformer", starts=now - timedelta(hours=2),
        )
        self.future = Lesson.objects.create(
            title="Mat", coach="Ana", coach_account=self.ana, room="Sala 2",
            capacity=2, mode="mat", starts=now + timedelta(hours=3),
        )
        Booking.objects.create(lesson=self.past, user=self.paula, attended=True)
        Booking.objects.create(lesson=self.past, user=self.leo, no_show=True)
        Booking.objects.create(lesson=self.future, user=self.paula)
        package = Package.objects.create(name="5 clases", credits=5, price=Decimal("800"),
                                          validity_days=5)
        sell(self.leo, package, "efectivo")

    def test_numbers(self):
        today = timezone.localdate()
        lessons = list(reports.lessons_in(today - timedelta(days=1), today + timedelta(days=1)))
        overall = reports.occupancy(lessons, lambda lesson: "Total")[0]
        self.assertEqual((overall["booked"], overall["capacity"], overall["rate"]), (3, 6, 50))
        mat = [r for r in reports.occupancy(lessons, reports.by_class) if r["label"] == "Mat"][0]
        self.assertEqual(mat["rate"], 50)
        summary = reports.attendance(lessons)
        self.assertEqual((summary["came"], summary["missed"], summary["rate"]), (1, 1, 50))
        self.assertEqual(reports.sales(today, today)["count"], 1)
        self.assertEqual([u.username for u in reports.inactive()], ["idle"])
        self.assertEqual([p.user for p in reports.expiring()], [self.leo])
        self.assertEqual(reports.student_activity(self.paula)["total"], 1)

    def test_pages_and_csv(self):
        self.client.force_login(self.paula)
        self.assertEqual(self.client.get("/equipo/reportes/").status_code, 302)
        self.assertContains(self.client.get("/cuenta/"), "clases en total")
        self.client.force_login(self.desk)
        page = self.client.get("/equipo/reportes/")
        self.assertContains(page, "Ocupación por clase")
        self.assertContains(page, "$800.00")
        for section in ["ocupacion", "asistencia", "altas", "ventas", "inactivos", "vencimientos"]:
            response = self.client.get(f"/equipo/reportes/?csv={section}")
            self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("idle", self.client.get("/equipo/reportes/?csv=inactivos").content.decode())
        self.client.force_login(self.ana)
        self.assertContains(self.client.get("/coach/numeros/"), "Reformer")


from .models import Lead
from . import leads as funnel


class LeadsAndTrials(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(codename__in=[
            "view_lead", "add_lead", "change_lead", "change_booking", "view_studentprofile",
        ]))
        self.coach = users.create_user("ana", first_name="Ana")
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=3, mode="reformer", starts=timezone.now() + timedelta(days=1),
        )

    def test_public_form_dedupes_and_signup_converts(self):
        self.assertContains(self.client.get("/"), "Clase de prueba")
        self.assertContains(self.client.get("/clase-de-prueba/"), "Pedir mi clase de prueba")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/clase-de-prueba/", {
                "name": "Marta Gil", "email": "Marta@Example.com", "phone": "555",
                "lesson": self.lesson.pk, "message": "Primera vez",
            })
        self.assertContains(response, "Gracias, Marta Gil")
        self.assertIn("clase de prueba", mail.outbox[-1].subject)
        self.client.post("/clase-de-prueba/", {"name": "Marta", "email": "marta@example.com"})
        self.client.post("/clase-de-prueba/", {"name": "Bot", "email": "b@x.com", "website": "spam"})
        lead = Lead.objects.get()
        self.assertEqual((lead.email, lead.preferred, lead.status), ("marta@example.com", self.lesson, "nuevo"))
        self.assertEqual(lead.notes.count(), 1)
        self.client.post("/registro/", {
            "username": "marta", "first_name": "Marta", "email": "marta@example.com",
            "password1": "una-clave-larga-123", "password2": "una-clave-larga-123",
        })
        lead.refresh_from_db()
        self.assertEqual((lead.status, lead.user.username), ("convertido", "marta"))

    def test_reception_schedules_trial_and_purchase_converts(self):
        lead = funnel.capture("Leo Paz", "leo@example.com", "555", source="telefono",
                              actor=self.desk)
        self.client.force_login(self.desk)
        self.assertContains(self.client.get("/equipo/interesados/"), "Leo Paz")
        self.client.post(f"/equipo/interesados/{lead.pk}/notas/", {"text": "Le llamé"})
        lead.refresh_from_db()
        self.assertEqual(lead.status, "contactado")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/equipo/interesados/{lead.pk}/prueba/",
                             {"clase": self.lesson.pk, "cortesia": "on"})
        lead.refresh_from_db()
        self.assertEqual(lead.status, "agendado")
        self.assertTrue(lead.trial.active)
        self.assertEqual(lead.user.email, "leo@example.com")
        self.assertEqual(ledger.balance(lead.user), 0)
        subjects = [m.subject for m in mail.outbox]
        self.assertTrue(any("Tu clase de prueba y tu cuenta" in s for s in subjects))
        self.assertTrue(any("Reserva confirmada" in s for s in subjects))
        Lesson.objects.filter(pk=self.lesson.pk).update(starts=timezone.now())
        self.client.force_login(self.coach)
        self.assertContains(self.client.get("/coach/"), "Clase de prueba")
        Booking.objects.filter(pk=lead.trial_id).update(attended=True)
        self.client.force_login(self.desk)
        self.client.get("/equipo/interesados/")
        lead.refresh_from_db()
        self.assertEqual(lead.status, "asistio")
        package = Package.objects.create(name="8 clases", credits=8, price=Decimal("1600"))
        sell(lead.user, package, "efectivo")
        lead.refresh_from_db()
        self.assertEqual(lead.status, "convertido")

    def test_full_trial_class_keeps_lead_unscheduled(self):
        lead = funnel.capture("Eva", "eva@example.com")
        Lesson.objects.filter(pk=self.lesson.pk).update(capacity=1)
        other = get_user_model().objects.create_user("otro")
        ledger.move(other, 1, "ajuste", "Alta")
        book_lesson(other, self.lesson, other)
        self.client.force_login(self.desk)
        self.client.post(f"/equipo/interesados/{lead.pk}/prueba/",
                         {"clase": self.lesson.pk, "cortesia": "on"})
        lead.refresh_from_db()
        self.assertEqual(lead.status, "nuevo")
        self.assertIsNone(lead.trial)
        self.assertFalse(get_user_model().objects.filter(email="eva@example.com").exists())


from django.core.files.uploadedfile import SimpleUploadedFile
from .models import Studio
from .scheduling import notify

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class StudioBrand(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(
            codename__in=["view_studio", "change_studio", "view_booking"]
        ))
        self.coach = users.create_user("ana", first_name="Ana")
        self.student = users.create_user("lu", email="lu@example.com", password="una-clave-larga-123")
        Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=3, mode="reformer", starts=timezone.now() + timedelta(days=1),
        )

    def save_brand(self, **extra):
        data = {
            "name": "Dossi Pilates", "accent": "#7A3E9D", "address": "Av. Reforma 10",
            "maps_url": "https://maps.example.com/dossi", "whatsapp": "+52 55 1234 5678",
            "instagram": "@dossi.pilates", "email": "hola@example.com", "phone": "55 1234 5678",
        }
        data.update(extra)
        self.client.force_login(self.desk)
        return self.client.post("/equipo/marca/", data)

    def test_reception_edits_brand_and_every_view_shows_it(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get("/equipo/marca/").status_code, 302)
        self.assertRedirects(self.save_brand(), "/equipo/marca/")
        studio = Studio.current()
        self.assertEqual((studio.name, studio.accent, studio.instagram),
                         ("Dossi Pilates", "#7a3e9d", "dossi.pilates"))
        self.assertContains(self.client.get("/equipo/"), "Marca y contacto")
        for user, page in [(self.student, "/"), (self.coach, "/coach/"), (self.desk, "/equipo/")]:
            self.client.force_login(user)
            response = self.client.get(page)
            self.assertContains(response, "Dossi Pilates")
            self.assertContains(response, "--accent:#7a3e9d;--accent-text:#ffffff")
            self.assertContains(response, 'href="https://wa.me/525512345678"')
            self.assertContains(response, 'href="https://www.instagram.com/dossi.pilates/"')
            self.assertContains(response, 'href="https://maps.example.com/dossi"')
        self.client.logout()
        self.assertContains(self.client.get("/widget/"), "--accent:#7a3e9d")
        with self.captureOnCommitCallbacks(execute=True):
            notify(self.student, "Prueba", "Hola")
        message = mail.outbox[-1]
        self.assertEqual(message.subject, "Dossi Pilates · Prueba")
        self.assertIn("Av. Reforma 10\nWhatsApp +52 55 1234 5678 · Instagram @dossi.pilates", message.body)

    def test_editor_previews_three_screens_with_the_saved_brand(self):
        self.save_brand()
        page = self.client.get("/equipo/marca/")
        for text in ("Agenda", "Inicio del alumno", "Pie de los correos", 'id="marca"',
                     "data-signature", "--accent:#7a3e9d"):
            self.assertContains(page, text)
        self.assertContains(page, "Av. Reforma 10")

    def test_invalid_values_are_rejected(self):
        response = self.save_brand(accent="rojo", whatsapp="abc", instagram="no válido")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Usa un color como #212320.")
        self.assertEqual(Studio.current().accent, "#212320")

    def test_logo_upload_is_checked_and_served(self):
        svg = SimpleUploadedFile("logo.svg", b"<svg onload='x'></svg>", "image/svg+xml")
        self.assertContains(self.save_brand(logo_file=svg), "Sube una imagen PNG, JPG o WebP.")
        big = SimpleUploadedFile("logo.png", PNG + b"\x00" * 300 * 1024, "image/png")
        self.assertContains(self.save_brand(logo_file=big), "pesa más de 300 KB")
        self.assertEqual(self.client.get("/marca/logo/").status_code, 404)
        self.save_brand(logo_file=SimpleUploadedFile("logo.png", PNG, "image/png"))
        studio = Studio.current()
        self.assertEqual((studio.logo_type, studio.logo_version), ("image/png", 1))
        self.assertContains(self.client.get("/"), f'src="/marca/logo/?v=1"')
        self.client.logout()
        logo = self.client.get("/marca/logo/?v=1")
        self.assertEqual((logo["Content-Type"], logo["X-Content-Type-Options"]), ("image/png", "nosniff"))
        self.assertIn("immutable", logo["Cache-Control"])
        self.assertEqual(logo.content, PNG)
        self.save_brand(remove_logo="on")
        self.assertEqual(Studio.current().logo_version, 2)
        self.assertEqual(self.client.get("/marca/logo/").status_code, 404)
        self.assertNotContains(self.client.get("/"), "/marca/logo/")

    def test_read_only_reception_and_password_email(self):
        self.save_brand(name="Dossi & Co")
        viewer = get_user_model().objects.create_user("viewer", is_staff=True)
        viewer.user_permissions.set(Permission.objects.filter(codename="view_studio"))
        self.client.force_login(viewer)
        page = self.client.get("/equipo/marca/")
        self.assertContains(page, "no cambiarlos")
        self.assertEqual(self.client.post("/equipo/marca/", {"name": "X"}).status_code, 403)
        self.client.logout()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post("/cuenta/recuperar/", {"email": "lu@example.com"})
        message = mail.outbox[-1]
        self.assertEqual(message.subject, "Dossi & Co · Recupera tu contraseña")
        self.assertIn("--\nDossi & Co\nAv. Reforma 10", message.body)

    def test_light_accent_uses_dark_text(self):
        self.assertEqual(Studio(accent="#f5e6c8").accent_text, "#1b1c1a")
        self.assertEqual(Studio(accent="#212320").accent_text, "#ffffff")


from .models import CalendarFeed
from . import ical


def unfold(body):
    return body.replace("\r\n ", "")


class CalendarFeeds(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.student = users.create_user("lu", first_name="Lucía", last_name="Paz")
        self.other = users.create_user("max", first_name="Max")
        self.coach = users.create_user("ana", first_name="Ana")
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(
            codename__in=["view_lesson", "view_booking", "view_studentprofile", "change_studentprofile"]
        ))
        Studio.objects.update_or_create(pk=1, defaults={"name": "Dossi", "address": "Av. Reforma 10, CDMX"})
        self.lesson = Lesson.objects.create(
            title="Reformer, flow", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=3, mode="reformer", starts=timezone.now() + timedelta(days=2), minutes=50,
        )
        self.booking = Booking.objects.create(lesson=self.lesson, user=self.student)
        Booking.objects.create(lesson=self.lesson, user=self.other)
        gone = Lesson.objects.create(
            title="Mat cancelada", coach="Ana", room="Sala 2", capacity=3, mode="mat",
            starts=timezone.now() + timedelta(days=3),
        )
        Booking.objects.create(lesson=gone, user=self.student, active=False)

    def feed(self, user, scope="mi"):
        return self.client.get(f"/calendario/{ical.feed_for(user).token}/{scope}.ics")

    def test_student_subscribes_and_feed_lists_active_bookings(self):
        self.client.force_login(self.student)
        page = self.client.get("/cuenta/calendario/")
        token = CalendarFeed.objects.get(user=self.student).token
        self.assertContains(page, f"webcal://testserver/calendario/{token}/mi.ics")
        self.assertNotContains(page, "Agenda del estudio")
        self.assertContains(self.client.get("/reservas/"), "Añadir a mi calendario")
        self.client.logout()
        response = self.feed(self.student)
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        body = unfold(response.content.decode())
        self.assertTrue(body.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0"))
        self.assertIn("X-WR-CALNAME:Dossi · Lucía Paz", body)
        self.assertIn("SUMMARY:Reformer\\, flow", body)
        self.assertIn("LOCATION:Sala 1 · Av. Reforma 10\\, CDMX", body)
        start = ical.stamp(self.lesson.starts)
        self.assertIn(f"DTSTART:{start}", body)
        self.assertIn(f"UID:reserva-{self.booking.pk}@testserver", body)
        self.assertNotIn("Mat cancelada", body)
        self.assertNotIn("Impartes", body)
        self.assertEqual(body.count("BEGIN:VEVENT"), 1)

    def test_lines_are_folded_without_breaking_characters(self):
        text = ical.render([ical.event(
            "x", timezone.now(), 50, "Señora " * 30, "Calle; ñandú, 5", "línea\nsegunda",
        )], "Prueba", "testserver")
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode()), 75)
        self.assertIn("SUMMARY:" + "Señora " * 30, unfold(text))
        self.assertIn("LOCATION:Calle\; ñandú\\, 5", unfold(text))
        self.assertIn("DESCRIPTION:línea\\nsegunda", unfold(text))

    def test_coach_feed_has_taught_classes_without_student_names(self):
        self.client.force_login(self.coach)
        self.assertContains(self.client.get("/coach/"), "Mi agenda en el calendario")
        body = unfold(self.feed(self.coach).content.decode())
        self.assertIn("SUMMARY:Impartes Reformer\\, flow", body)
        self.assertIn("DESCRIPTION:2 de 3 lugares reservados", body)
        self.assertIn(f"/coach/?clase={self.lesson.pk}", body)
        self.assertNotIn("Lucía", body)

    def test_reception_studio_feed_requires_permission(self):
        self.assertEqual(self.feed(self.student, "estudio").status_code, 404)
        self.assertEqual(self.feed(self.student, "otro").status_code, 404)
        self.client.force_login(self.desk)
        self.assertContains(self.client.get("/equipo/"), "Agenda en tu calendario")
        self.assertContains(self.client.get("/cuenta/calendario/"), "Agenda del estudio")
        body = unfold(self.feed(self.desk, "estudio").content.decode())
        self.assertIn("SUMMARY:Reformer\\, flow · Ana", body)
        self.assertIn("2 de 3 lugares reservados", body)
        self.assertNotIn("Lucía", body)

    def test_single_download_only_for_own_booking(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f"/reservas/{self.booking.pk}/calendario.ics").status_code, 404)
        self.client.force_login(self.student)
        response = self.client.get(f"/reservas/{self.booking.pk}/calendario.ics")
        self.assertEqual(response["Content-Disposition"], f'attachment; filename="clase-{self.booking.pk}.ics"')
        self.assertNotIn("X-WR-CALNAME", response.content.decode())
        self.assertIn("SUMMARY:Reformer", response.content.decode())

    def test_reset_by_student_and_by_reception_revokes_old_link(self):
        old = ical.feed_for(self.student).token
        self.client.force_login(self.student)
        self.client.post("/cuenta/calendario/")
        self.assertEqual(self.client.get(f"/calendario/{old}/mi.ics").status_code, 404)
        newer = CalendarFeed.objects.get(user=self.student).token
        self.client.force_login(self.desk)
        self.assertContains(self.client.get(f"/equipo/alumnos/{self.student.pk}/"), "Anular enlace de calendario")
        self.client.post(f"/equipo/alumnos/{self.student.pk}/calendario/")
        feed = CalendarFeed.objects.get(user=self.student)
        self.assertNotEqual(feed.token, newer)
        self.assertEqual(feed.reset_count, 2)
        self.assertEqual(self.client.get(f"/calendario/{newer}/mi.ics").status_code, 404)
        self.student.is_active = False
        self.student.save()
        self.assertEqual(self.client.get(f"/calendario/{feed.token}/mi.ics").status_code, 404)


from .models import Message, MessageRecipient, Tag as StudentTag


class StudioMessages(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(
            codename__in=["view_message", "add_message", "view_booking", "view_studentprofile"]
        ))
        self.coach = users.create_user("ana", first_name="Ana", last_name="Ruiz")
        self.lu = users.create_user("lu", first_name="Lucía", email="lu@example.com")
        self.max = users.create_user("max", first_name="Max")
        self.eva = users.create_user("eva", first_name="Eva", email="eva@example.com")
        Studio.objects.update_or_create(pk=1, defaults={"name": "Dossi", "email": "hola@example.com"})
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=5, mode="reformer", starts=timezone.now() + timedelta(days=1),
        )
        for user in (self.lu, self.max):
            Booking.objects.create(lesson=self.lesson, user=user)
        self.tag = StudentTag.objects.create(name="Mañanas")
        for user in (self.lu, self.eva):
            StudentProfile.objects.get_or_create(user=user)[0].tags.add(self.tag)

    def post(self, destino, subject="Cambio de sala", body="Hoy en la Sala 2."):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/equipo/mensajes/", {"destino": destino, "subject": subject, "body": body})

    def test_reception_writes_to_a_class_and_logs_each_recipient(self):
        self.client.force_login(self.desk)
        self.assertContains(self.client.get("/equipo/"), "Mensajes")
        page = self.client.get(f"/equipo/mensajes/?clase={self.lesson.pk}")
        self.assertContains(page, f'value="clase:{self.lesson.pk}" selected')
        self.assertContains(page, "2 destinatarios.")
        response = self.post(f"clase:{self.lesson.pk}")
        message = Message.objects.get()
        self.assertRedirects(response, f"/equipo/mensajes/{message.pk}/")
        self.assertEqual(
            dict(message.recipients.values_list("user__username", "status")),
            {"lu": "enviado", "max": "sin_correo"},
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Dossi · Cambio de sala")
        self.assertEqual(mail.outbox[0].reply_to, ["hola@example.com"])
        self.assertNotIn("novedades", mail.outbox[0].body)
        detail = self.client.get(f"/equipo/mensajes/{message.pk}/")
        self.assertContains(detail, "Sin correo: solo en el portal")
        self.assertContains(self.client.get(f"/equipo/alumnos/{self.lu.pk}/"), "Mensajes recibidos")

    def test_tag_messages_respect_news_opt_out(self):
        self.client.force_login(self.lu)
        self.client.post("/cuenta/", {"first_name": "Lucía", "last_name": "", "email": "lu@example.com"})
        self.assertFalse(StudentProfile.objects.get(user=self.lu).accepts_news)
        self.client.force_login(self.desk)
        self.assertContains(self.client.get(f"/equipo/alumnos/?etiqueta={self.tag.pk}"), "Escribir a los alumnos con esta etiqueta")
        response = self.post(f"etiqueta:{self.tag.pk}", "Taller de sábado", "Nuevo taller.")
        self.assertContains(self.client.get(response.url), "Enviamos «Taller de sábado» a 1 alumno(s); 1 no acepta novedades.")
        statuses = dict(MessageRecipient.objects.values_list("user__username", "status"))
        self.assertEqual(statuses, {"lu": "no_acepta", "eva": "enviado"})
        self.assertEqual([m.to for m in mail.outbox], [["eva@example.com"]])
        self.assertIn("desmarca la opción en Mi cuenta: http://testserver/cuenta/", mail.outbox[0].body)
        self.client.force_login(self.lu)
        self.assertContains(self.client.get("/cuenta/mensajes/"), "Aún no tienes mensajes del estudio.")

    def test_student_inbox_marks_messages_read(self):
        self.client.force_login(self.desk)
        self.post(f"clase:{self.lesson.pk}")
        self.client.force_login(self.max)
        self.assertContains(self.client.get("/"), '<span class="badge">1</span>')
        inbox = self.client.get("/cuenta/mensajes/")
        self.assertContains(inbox, "Hoy en la Sala 2.")
        self.assertContains(inbox, "Nuevo")
        self.assertIsNotNone(MessageRecipient.objects.get(user=self.max).read_at)
        self.assertNotContains(self.client.get("/"), 'class="badge"')

    def test_coach_writes_to_own_class_only(self):
        other = get_user_model().objects.create_user("luis")
        self.client.force_login(other)
        self.assertEqual(self.client.post(f"/coach/clases/{self.lesson.pk}/mensaje/", {"subject": "x", "body": "y"}).status_code, 404)
        self.client.force_login(self.coach)
        self.assertContains(self.client.get(f"/coach/?clase={self.lesson.pk}"), "Escribir a los inscritos")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/coach/clases/{self.lesson.pk}/mensaje/", {"subject": "Calcetines", "body": "Traigan calcetines."})
        message = Message.objects.get()
        self.assertEqual((message.role, message.sender, message.recipients.count()), ("coach", self.coach, 2))
        self.assertContains(self.client.get(f"/coach/?clase={self.lesson.pk}"), "Calcetines")
        old = Lesson.objects.create(
            title="Mat", coach="Ana", coach_account=self.coach, room="Sala 1", capacity=5,
            mode="mat", starts=timezone.now() - timedelta(days=3),
        )
        self.assertEqual(self.client.post(f"/coach/clases/{old.pk}/mensaje/", {"subject": "x", "body": "y"}).status_code, 403)
        self.client.force_login(self.desk)
        self.assertContains(self.client.get("/equipo/mensajes/"), "Ana Ruiz (coach)")
        self.client.force_login(self.lu)
        self.assertContains(self.client.get("/cuenta/mensajes/"), "Ana Ruiz")

    def test_permissions_and_empty_audience(self):
        viewer = get_user_model().objects.create_user("viewer", is_staff=True)
        viewer.user_permissions.set(Permission.objects.filter(codename="view_message"))
        self.client.force_login(viewer)
        self.assertNotContains(self.client.get("/equipo/mensajes/"), "<h2>Escribir</h2>")
        self.assertEqual(self.post(f"clase:{self.lesson.pk}").status_code, 403)
        empty = StudentTag.objects.create(name="Vacía")
        self.client.force_login(self.desk)
        response = self.post(f"etiqueta:{empty.pk}")
        self.assertContains(response, "No hay alumnos a quienes escribir.")
        self.assertContains(self.post("clase:999"), "Elige una clase o una etiqueta.")
        self.assertFalse(Message.objects.exists())


from .models import Spot
from .booking import choose_spot
from . import spots as seat_maps


class ReformerChoice(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.desk.user_permissions.set(Permission.objects.filter(
            codename__in=["view_booking", "change_booking", "view_spot", "add_spot"]
        ))
        self.coach = users.create_user("ana", first_name="Ana")
        self.lu = users.create_user("lu", first_name="Lucía", email="lu@example.com")
        self.max = users.create_user("max", first_name="Max")
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=6, mode="reformer", starts=timezone.now() + timedelta(days=1),
        )
        self.assertEqual(seat_maps.build_grid("Sala 1", "Reformer", "R", 2, 3), 6)
        self.assertEqual(seat_maps.build_grid("Sala 1", "Reformer", "R", 2, 3), 0)
        self.r2, self.r3 = Spot.objects.get(label="R2"), Spot.objects.get(label="R3")
        Spot.objects.create(room="Sala 2", label="M1", kind="Mat")
        self.lu_booking = Booking.objects.create(lesson=self.lesson, user=self.lu)
        self.max_booking = Booking.objects.create(lesson=self.lesson, user=self.max)

    def choose(self, booking, spot):
        return self.client.post(f"/reservas/{booking.pk}/equipo/", {"equipo": spot.pk if spot else ""}, follow=True)

    def test_student_picks_a_free_reformer_and_others_see_it_taken(self):
        self.client.force_login(self.lu)
        page = self.client.get(f"/clases/{self.lesson.pk}/")
        self.assertContains(page, "Elige tu reformer")
        self.assertContains(page, 'title="Elegir Reformer R2"')
        self.assertContains(self.client.get("/reservas/"), "Elige tu reformer")
        response = self.choose(self.lu_booking, self.r2)
        self.assertContains(response, "Listo: te esperamos en reformer R2.")
        self.assertContains(response, "Tu lugar: reformer R2")
        self.lu_booking.refresh_from_db()
        self.assertEqual(self.lu_booking.spot, self.r2)
        self.assertContains(self.client.get("/reservas/"), "Reformer R2")
        self.client.force_login(self.max)
        response = self.choose(self.max_booking, self.r2)
        self.assertContains(response, "R2 ya está ocupado. Elige otro.")
        self.assertNotContains(response, "Lucía")
        self.assertContains(response, "Ocupado")
        self.assertIsNone(Booking.objects.get(pk=self.max_booking.pk).spot)
        self.assertContains(self.choose(self.max_booking, Spot.objects.get(label="M1")), "no está disponible en la sala")
        self.client.force_login(self.lu)
        self.choose(self.lu_booking, self.r3)
        self.lu_booking.refresh_from_db()
        self.assertEqual(self.lu_booking.spot, self.r3)
        self.assertContains(self.choose(self.lu_booking, None), "Quitaste tu elección")
        self.client.force_login(self.max)
        self.assertEqual(self.client.post(f"/reservas/{self.lu_booking.pk}/equipo/", {"equipo": self.r2.pk}).status_code, 404)

    def test_choice_closes_when_class_starts_and_cancel_frees_spot(self):
        choose_spot(self.lu_booking, self.r2, self.lu)
        anonymous = self.client.get(f"/clases/{self.lesson.pk}/")
        self.assertContains(anonymous, "5 lugares libres en el mapa")
        Lesson.objects.filter(pk=self.lesson.pk).update(starts=timezone.now() - timedelta(minutes=5))
        self.lu_booking.refresh_from_db()
        with self.assertRaisesMessage(BookingError, "La clase ya comenzó."):
            choose_spot(self.lu_booking, self.r3, self.lu)
        choose_spot(self.lu_booking, self.r3, self.desk, by_staff=True)
        Lesson.objects.filter(pk=self.lesson.pk).update(starts=timezone.now() + timedelta(days=1))
        self.lu_booking.refresh_from_db()
        cancel_booking(self.lu_booking, self.lu)
        self.lu_booking.refresh_from_db()
        self.assertIsNone(self.lu_booking.spot)
        choose_spot(self.max_booking, self.r3, self.max)
        ledger.move(self.lu, 2, "ajuste", "Alta")
        again = book_lesson(self.lu, self.lesson, self.lu)
        self.assertIsNone(again.spot)

    def test_coach_sees_who_is_on_each_reformer(self):
        choose_spot(self.lu_booking, self.r2, self.lu)
        self.client.force_login(self.coach)
        page = self.client.get(f"/coach/?clase={self.lesson.pk}")
        self.assertContains(page, "Frente · coach")
        self.assertContains(page, 'class="seat named"')
        self.assertContains(page, "<b>R2</b><small>Lucía</small>", html=False)
        self.assertContains(page, "Sin equipo: Max.")

    def test_reception_assigns_and_builds_maps(self):
        self.client.force_login(self.desk)
        day = timezone.localtime(self.lesson.starts).date().isoformat()
        page = self.client.get(f"/equipo/?dia={day}&clase={self.lesson.pk}")
        self.assertContains(page, "Mapa de equipos")
        self.assertContains(page, 'aria-label="Equipo de Max"')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/equipo/reservas/{self.max_booking.pk}/equipo/", {"equipo": self.r3.pk})
        self.assertRedirects(response, f"/equipo/?dia={day}&clase={self.lesson.pk}")
        self.assertEqual(Booking.objects.get(pk=self.max_booking.pk).spot, self.r3)
        choose_spot(self.lu_booking, self.r2, self.lu)
        self.client.post(f"/equipo/reservas/{self.max_booking.pk}/equipo/", {"equipo": self.r2.pk})
        self.assertEqual(Booking.objects.get(pk=self.max_booking.pk).spot, self.r3)
        self.client.force_login(self.lu)
        self.assertEqual(self.client.post(f"/equipo/reservas/{self.max_booking.pk}/equipo/", {"equipo": ""}).status_code, 302)
        self.assertEqual(Booking.objects.get(pk=self.max_booking.pk).spot, self.r3)
        self.client.force_login(self.desk)
        listing = self.client.get("/equipo/equipos/")
        self.assertContains(listing, "Sala 1")
        self.client.post("/equipo/equipos/", {"room": "Sala 3", "kind": "Cama", "prefix": "C", "rows": 1, "columns": 4})
        self.assertEqual(list(Spot.objects.filter(room="Sala 3").values_list("label", flat=True)), ["C1", "C2", "C3", "C4"])


class AdminPages(TestCase):
    def test_every_registered_model_opens_in_reception_admin(self):
        from django.contrib import admin as django_admin

        boss = get_user_model().objects.create_superuser("boss", "boss@example.com", "una-clave-larga-123")
        self.client.force_login(boss)
        Studio.current()
        for model in django_admin.site._registry:
            if model._meta.app_label != "classes":
                continue
            url = f"/recepcion/classes/{model._meta.model_name}/"
            response = self.client.get(url, follow=True)
            self.assertEqual(response.status_code, 200, url)


from io import StringIO
from unittest import mock as env_mock
from django.core.management import call_command
from django.core.management.base import CommandError


class InitialAdmin(TestCase):
    def run_command(self, **env):
        out = StringIO()
        with env_mock.patch.dict("os.environ", env, clear=False):
            call_command("crear_admin", stdout=out)
        return out.getvalue()

    def test_creates_once_and_never_changes_password(self):
        users = get_user_model().objects
        self.assertEqual(self.run_command(ADMIN_USERNAME="", ADMIN_PASSWORD=""), "")
        self.assertFalse(users.exists())
        self.run_command(ADMIN_USERNAME="duena", ADMIN_PASSWORD="una-clave-larga-123")
        admin = users.get(username="duena")
        self.assertTrue(admin.is_superuser and admin.is_staff)
        out = self.run_command(ADMIN_USERNAME="duena", ADMIN_PASSWORD="otra-clave-distinta-456")
        self.assertIn("ya existe", out)
        admin.refresh_from_db()
        self.assertTrue(admin.check_password("una-clave-larga-123"))
        with self.assertRaises(CommandError):
            self.run_command(ADMIN_USERNAME="otra", ADMIN_PASSWORD="123")
        self.assertFalse(users.filter(username="otra").exists())


@override_settings(PLATFORM_KEY="clave-de-enlace-de-prueba")
class PlatformLink(TestCase):
    """El panel central lee y publica la marca con una firma por petición."""

    path = "/plataforma/marca/"
    brand = {"name": "Estudio Centro", "accent": "#2F5D50", "address": "Calle 1",
             "maps_url": "", "whatsapp": "+52 55 1234 5678", "instagram": "@centro",
             "email": "hola@example.com", "phone": ""}

    def send(self, data, key="clave-de-enlace-de-prueba", now=None):
        body = json.dumps(data).encode()
        return self.client.post(
            self.path, body, content_type="application/json",
            headers={HEADER: sign(key, "POST", self.path, body, now)},
        )

    def test_signed_publication_updates_the_brand(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
        response = self.send({**self.brand, "logo": base64.b64encode(png).decode()})
        self.assertEqual(response.status_code, 200)
        studio = Studio.objects.get(pk=1)
        self.assertEqual((studio.name, studio.accent, studio.instagram),
                         ("Estudio Centro", "#2f5d50", "centro"))
        self.assertEqual((bytes(studio.logo), studio.logo_type, studio.logo_version),
                         (png, "image/png", 1))
        self.send({**self.brand, "logo": base64.b64encode(png).decode()})
        self.assertEqual(Studio.objects.get(pk=1).logo_version, 1)
        self.send({**self.brand, "remove_logo": True})
        self.assertEqual(Studio.objects.get(pk=1).logo_type, "")
        self.assertContains(self.client.get("/"), "Estudio Centro")

    def test_rejects_bad_signature_old_message_and_bad_data(self):
        Studio.current()
        self.assertEqual(self.send(self.brand, key="otra-clave").status_code, 403)
        self.assertEqual(self.send(self.brand, now=clock.time() - 3600).status_code, 403)
        self.assertEqual(self.client.post(self.path, b"{}", content_type="application/json").status_code, 403)
        self.assertEqual(self.send({**self.brand, "accent": "rojo"}).status_code, 400)
        self.assertEqual(
            self.send({**self.brand, "logo": base64.b64encode(b"<svg></svg>").decode()}).status_code, 400
        )
        self.assertNotEqual(Studio.objects.get(pk=1).name, "Estudio Centro")

    def test_signed_read_returns_the_live_brand(self):
        self.send(self.brand)
        response = self.client.get(
            self.path, headers={HEADER: sign("clave-de-enlace-de-prueba", "GET", self.path)}
        )
        self.assertEqual(response.json()["brand"]["name"], "Estudio Centro")
        self.assertEqual(self.client.get(self.path).status_code, 403)

    @override_settings(PLATFORM_KEY="")
    def test_unlinked_studio_has_no_endpoint(self):
        self.assertEqual(self.send(self.brand).status_code, 404)


class StudioAdministration(TestCase):
    """La administración propia del estudio sustituye a la de Django en recepción."""

    def setUp(self):
        users = get_user_model().objects
        self.boss = users.create_superuser("jefa", "jefa@example.com", "una-clave-larga-123")
        self.desk = users.create_user("mostrador", is_staff=True)
        self.coach = users.create_user("ana", first_name="Ana")
        self.student = users.create_user("alumna", email="alumna@example.com")
        self.client.force_login(self.boss)
        self.start = (timezone.localtime() + timedelta(days=2)).replace(
            hour=9, minute=0, second=0, microsecond=0)
        self.lesson_data = {
            "title": "Reformer", "mode": "reformer", "coach": "Ana", "coach_account": self.coach.pk,
            "room": "Sala 1", "starts": self.start.strftime("%Y-%m-%dT%H:%M"), "minutes": 50,
            "capacity": 4, "online_url": "",
        }

    def grant(self, *codenames):
        self.desk.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="classes", codename__in=codenames))

    def test_every_page_opens_and_links_no_longer_point_to_django_admin(self):
        from .manage import SECTIONS

        Studio.current()
        for path in ["", "reglas/", "cuentas/"] + [f"{s.key}/" for s in SECTIONS]:
            self.assertEqual(self.client.get(f"/equipo/administracion/{path}").status_code, 200, path)
        for section in SECTIONS:
            if section.form:
                url = f"/equipo/administracion/{section.key}/nuevo/"
                self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertNotContains(self.client.get("/equipo/"), "/recepcion/")

    def test_access_follows_each_account_permissions(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get("/equipo/administracion/").status_code, 302)
        self.client.force_login(self.desk)
        self.assertEqual(self.client.get("/equipo/administracion/clases/").status_code, 403)
        self.assertEqual(self.client.get("/equipo/administracion/cuentas/").status_code, 403)
        self.grant("view_lesson")
        self.assertContains(self.client.get("/equipo/administracion/"), "Clases")
        self.assertNotContains(self.client.get("/equipo/administracion/"), "Ventas")
        self.assertEqual(self.client.get("/equipo/administracion/clases/nuevo/").status_code, 403)
        self.assertEqual(
            self.client.post("/equipo/administracion/clases/nuevo/", self.lesson_data).status_code, 403)
        self.assertFalse(Lesson.objects.exists())

    def test_lessons_are_created_checked_for_clashes_and_cancelled_with_refund(self):
        new = "/equipo/administracion/clases/nuevo/"
        self.assertRedirects(self.client.post(new, self.lesson_data), "/equipo/administracion/clases/")
        lesson = Lesson.objects.get()
        self.assertEqual((lesson.coach_account, timezone.localtime(lesson.starts)),
                         (self.coach, self.start))
        self.assertEqual(self.client.post(new, self.lesson_data).status_code, 200)
        self.assertEqual(Lesson.objects.count(), 1)
        Wallet.objects.create(user=self.student, credits=1)
        self.client.force_login(self.student)
        self.client.post(f"/clases/{lesson.pk}/reservar/")
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(f"/equipo/administracion/clases/{lesson.pk}/"), "1 de 4")
        self.client.post(f"/equipo/administracion/clases/{lesson.pk}/cancelar/")
        lesson.refresh_from_db()
        self.assertTrue(lesson.cancelled)
        self.assertEqual(Wallet.objects.get(user=self.student).credits, 1)
        self.assertContains(self.client.get("/equipo/administracion/clases/?ver=canceladas"), "Reformer")

    def test_series_generate_their_lessons(self):
        day = timezone.localdate() + timedelta(days=1)
        response = self.client.post("/equipo/administracion/series/nuevo/", {
            "title": "Mat", "mode": "mat", "coach": "Ana", "coach_account": "", "room": "Sala 2",
            "capacity": 8, "minutes": 50, "online_url": "", "days": [day.weekday()],
            "time": "10:00", "first_day": day.isoformat(),
            "last_day": (day + timedelta(days=21)).isoformat(),
        }, follow=True)
        self.assertContains(response, "Clases creadas: 4")
        self.assertEqual(Lesson.objects.filter(series__title="Mat").count(), 4)

    def test_rules_catalog_and_waiving_work_from_the_new_pages(self):
        policy = {f.name: f.value_from_object(Policy.current()) for f in Policy._meta.fields
                  if f.name not in ("id", "waiver_updated")}
        policy.update(class_cancel_hours=12, trial_enabled="on")
        self.assertRedirects(self.client.post("/equipo/administracion/reglas/", policy),
                             "/equipo/administracion/reglas/")
        self.assertEqual(Policy.current().class_cancel_hours, 12)
        package = {"name": "10 clases", "description": "", "credits": 0, "validity_days": 30,
                   "price": "1900", "active": "on", "position": 1}
        self.assertContains(self.client.post("/equipo/administracion/paquetes/nuevo/", package),
                            "Indica cuántos créditos incluye")
        self.client.post("/equipo/administracion/paquetes/nuevo/", {**package, "credits": 10})
        self.assertEqual(Package.objects.get().credits, 10)
        penalty = Penalty.objects.create(user=self.student, credits=0, created_by=self.boss,
                                         booking=Booking.objects.create(
                                             user=self.student, no_show=True,
                                             lesson=Lesson.objects.create(
                                                 title="Mat", coach="Ana", room="Sala 1", capacity=2,
                                                 mode="mat", starts=timezone.now() - timedelta(days=1))))
        self.client.post(f"/equipo/administracion/inasistencias/{penalty.pk}/condonar/")
        penalty.refresh_from_db()
        self.assertTrue(penalty.waived)
        tag = Tag.objects.create(name="Mañanas")
        self.client.post(f"/equipo/administracion/etiquetas/{tag.pk}/eliminar/")
        self.assertFalse(Tag.objects.exists())
        self.assertEqual(self.client.post(
            f"/equipo/administracion/paquetes/{Package.objects.get().pk}/eliminar/").status_code, 403)

    def test_owner_sets_area_levels_and_issues_access_links(self):
        self.client.post("/equipo/administracion/cuentas/", {
            "accion": "nueva", "username": "nora", "first_name": "Nora", "last_name": "Paz",
            "email": "nora@example.com"})
        nora = get_user_model().objects.get(username="nora")
        self.assertTrue(nora.is_staff)
        self.assertFalse(nora.has_usable_password())
        url = f"/equipo/administracion/cuentas/{nora.pk}/"
        levels = {"accion": "guardar", "staff": "on", "activa": "on", "area_agenda": "gestion",
                  "area_alumnos": "consulta", "area_ventas": "nada"}
        self.client.post(url, levels)
        nora = get_user_model().objects.get(pk=nora.pk)
        self.assertTrue(nora.has_perm("classes.change_lesson"))
        self.assertTrue(nora.has_perm("classes.view_booking"))
        self.assertFalse(nora.has_perm("classes.change_booking"))
        self.assertFalse(nora.has_perm("classes.view_package"))
        self.client.post(url, {**levels, "area_agenda": "consulta"})
        self.assertFalse(get_user_model().objects.get(pk=nora.pk).has_perm("classes.change_lesson"))
        link = self.client.post(url, {"accion": "enlace"}).context["link"]
        self.assertIn("/cuenta/recuperar/", link)
        self.assertEqual(self.client.post(
            f"/equipo/administracion/cuentas/{self.boss.pk}/", levels).status_code, 403)


@override_settings(PLATFORM_KEY="clave-de-enlace-de-prueba")
class StudioPlan(TestCase):
    """El plan que fija el panel decide módulos, zona, moneda y límites en las tres vistas."""

    path = "/plataforma/configuracion/"

    def setUp(self):
        users = get_user_model().objects
        self.boss = users.create_superuser("jefa", "jefa@example.com", "una-clave-larga-123")
        self.coach = users.create_user("ana", first_name="Ana")
        self.student = users.create_user("alumna", email="alumna@example.com")
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            starts=timezone.now() + timedelta(days=1), capacity=4,
        )

    def apply(self, **plan):
        body = json.dumps(plan).encode()
        return self.client.post(self.path, body, content_type="application/json",
                                headers={HEADER: sign("clave-de-enlace-de-prueba", "POST",
                                                      self.path, body)})

    def test_without_plan_everything_is_offered(self):
        studio = Studio.current()
        self.assertIsNone(studio.modules)
        self.assertTrue(all(studio.features().values()))
        self.client.force_login(self.student)
        self.assertEqual(self.client.get("/paquetes/").status_code, 200)

    def test_modules_hide_pages_and_links_in_the_three_views(self):
        response = self.apply(modules=["citas"], timezone="", currency="", max_members=None,
                              max_staff=None)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["config"]["modules"], ["citas"])
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get("/"), 'href="/paquetes/"')
        for url in ("/paquetes/", "/cuenta/mensajes/", "/clase-de-prueba/", "/widget/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.client.force_login(self.coach)
        page = self.client.get("/coach/")
        self.assertNotContains(page, "Mi liquidación")
        self.assertNotContains(page, "Mis números")
        self.assertEqual(self.client.get("/coach/liquidacion/").status_code, 404)
        self.client.force_login(self.boss)
        team = self.client.get("/equipo/")
        for text in ("Nómina", "Reportes", "Interesados", "Mapa de equipos"):
            self.assertNotContains(team, f">{text}")
        hub = self.client.get("/equipo/administracion/")
        self.assertContains(hub, "Citas")
        self.assertNotContains(hub, "Ventas")
        self.assertEqual(self.client.get("/equipo/administracion/paquetes/").status_code, 404)
        self.assertEqual(self.client.get("/equipo/nomina/").status_code, 404)
        self.assertEqual(self.client.get("/equipo/administracion/citas/").status_code, 200)

    def test_timezone_and_currency_follow_the_plan(self):
        from decimal import Decimal
        from .models import Package, money

        self.apply(modules=None, timezone="Asia/Tokyo", currency="usd")
        studio = Studio.current()
        self.assertEqual((studio.timezone_name, studio.currency), ("Asia/Tokyo", "USD"))
        self.assertEqual(money(Decimal("10")), "$10.00 USD")
        Package.objects.create(name="Diez", credits=10, price=Decimal("990"), validity_days=30)
        self.client.force_login(self.student)
        self.assertContains(self.client.get("/paquetes/"), "USD")
        local = timezone.localtime(self.lesson.starts, timezone=__import__("zoneinfo").ZoneInfo("Asia/Tokyo"))
        self.assertContains(self.client.get(f"/clases/{self.lesson.pk}/"), local.strftime("%H:%M"))

    def test_staff_limit_blocks_new_team_accounts(self):
        self.apply(modules=None, max_staff=1, max_members=1)
        self.client.force_login(self.boss)
        page = self.client.get("/equipo/administracion/cuentas/")
        self.assertContains(page, "1 de 1")
        self.client.post("/equipo/administracion/cuentas/", {
            "accion": "nueva", "username": "nora", "first_name": "Nora", "last_name": "",
            "email": "nora@example.com"})
        self.assertFalse(get_user_model().objects.filter(username="nora").exists())
        self.client.post("/equipo/administracion/cuentas/", {"accion": "existente",
                                                              "existente": "alumna"})
        self.assertFalse(get_user_model().objects.get(pk=self.student.pk).is_staff)
        Booking.objects.create(lesson=self.lesson, user=self.student)
        Booking.objects.create(lesson=self.lesson, user=self.coach)
        self.assertContains(self.client.get("/equipo/administracion/"), "más alumnos activos")

    def test_rejects_unknown_modules_and_bad_values(self):
        self.assertEqual(self.apply(modules=["teletransporte"]).status_code, 400)
        self.assertEqual(self.apply(timezone="Luna/Base").status_code, 400)
        self.assertEqual(self.apply(max_staff=-1).status_code, 400)
        self.assertEqual(self.apply(max_staff=True).status_code, 400)
        self.assertIsNone(Studio.current().modules)
        self.assertEqual(self.client.get(self.path).status_code, 403)


from .models import AccessCode, CheckIn
from . import checkin as arrivals


class CheckInWithCode(TestCase):
    """El alumno muestra su código; recepción o el coach lo capturan y queda la asistencia."""

    def setUp(self):
        users = get_user_model().objects
        self.coach = users.create_user("ana", first_name="Ana")
        self.other_coach = users.create_user("eva", first_name="Eva")
        self.student = users.create_user("paula", first_name="Paula")
        self.desk = users.create_user("recepcion", is_staff=True)
        self.desk.user_permissions.add(
            Permission.objects.get(codename="change_booking"),
            Permission.objects.get(codename="view_booking"),
        )
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            starts=timezone.now() + timedelta(minutes=20), capacity=4,
        )
        self.booking = Booking.objects.create(lesson=self.lesson, user=self.student)

    def code(self):
        self.client.force_login(self.student)
        page = self.client.get("/cuenta/pase/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Reformer")
        return AccessCode.objects.get(user=self.student).code

    def test_student_sees_a_code_that_lasts_minutes_and_is_reused(self):
        code = self.code()
        self.assertEqual(len(code), 6)
        self.client.get("/cuenta/pase/")
        self.assertEqual(AccessCode.objects.get(user=self.student).code, code)
        self.assertContains(self.client.get("/"), 'href="/cuenta/pase/"')

    def test_reception_checks_in_with_the_code(self):
        code = self.code()
        self.client.force_login(self.desk)
        page = self.client.get("/equipo/llegadas/")
        self.assertContains(page, "Paula")
        response = self.client.post("/equipo/llegadas/", {"codigo": f"{code[:3]} {code[3:]}"}, follow=True)
        self.assertContains(response, "Paula llegó a Reformer")
        self.booking.refresh_from_db()
        self.assertTrue(self.booking.attended)
        record = CheckIn.objects.get()
        self.assertEqual((record.method, record.actor), ("recepcion", self.desk))
        self.assertFalse(AccessCode.objects.filter(user=self.student).exists())
        self.assertContains(self.client.get("/equipo/"), 'href="/equipo/llegadas/"')

    def test_same_arrival_twice_is_reported_not_duplicated(self):
        arrivals.check_in(self.student, self.desk, "recepcion")
        record, new = arrivals.check_in(self.student, self.desk, "recepcion")
        self.assertFalse(new)
        self.assertEqual(CheckIn.objects.count(), 1)

    def test_expired_or_unknown_code_and_no_booking_are_refused(self):
        code = self.code()
        AccessCode.objects.update(expires=timezone.now() - timedelta(seconds=1))
        self.client.force_login(self.desk)
        response = self.client.post("/equipo/llegadas/", {"codigo": code}, follow=True)
        self.assertContains(response, "Código inválido o vencido")
        self.booking.active = False
        self.booking.save()
        with self.assertRaisesMessage(arrivals.CheckInError, "no tiene reserva"):
            arrivals.check_in(self.student, self.desk)
        self.assertFalse(CheckIn.objects.exists())

    def test_classes_far_away_are_not_marked(self):
        Lesson.objects.filter(pk=self.lesson.pk).update(starts=timezone.now() + timedelta(hours=3))
        with self.assertRaises(arrivals.CheckInError):
            arrivals.check_in(self.student, self.desk)

    def test_coach_registers_arrival_only_in_own_class(self):
        code = self.code()
        self.client.force_login(self.other_coach)
        self.assertEqual(
            self.client.post(f"/coach/clases/{self.lesson.pk}/llegada/", {"codigo": code}).status_code,
            404,
        )
        self.client.force_login(self.coach)
        self.assertContains(self.client.get(f"/coach/?clase={self.lesson.pk}"), "Código de llegada")
        self.client.post(f"/coach/clases/{self.lesson.pk}/llegada/", {"codigo": code})
        self.assertEqual(CheckIn.objects.get().method, "coach")
        self.booking.refresh_from_db()
        self.assertTrue(self.booking.attended)

    def test_undoing_attendance_removes_the_arrival(self):
        arrivals.check_in(self.student, self.desk, "recepcion")
        self.client.force_login(self.desk)
        self.client.post(f"/equipo/asistencia/{self.booking.pk}/", {"estado": "pendiente"})
        self.assertFalse(CheckIn.objects.exists())

    def test_without_the_module_the_three_views_hide_it(self):
        studio = Studio.current()
        studio.modules = ["citas"]
        studio.save()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get("/cuenta/pase/").status_code, 404)
        self.assertNotContains(self.client.get("/"), "Mi pase")
        self.client.force_login(self.desk)
        self.assertEqual(self.client.get("/equipo/llegadas/").status_code, 404)
        self.client.force_login(self.coach)
        self.assertNotContains(self.client.get(f"/coach/?clase={self.lesson.pk}"), "Código de llegada")


from .models import Membership, Package as CatalogPackage, Purchase as Sale
from . import memberships as cycles
from .packages import housekeeping as daily_tasks, sell as sell_at_desk


class RecurringMemberships(TestCase):
    """Membresía con ciclo, renovación cobrada en recepción, pausa y baja."""

    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("recepcion", is_staff=True)
        self.desk.user_permissions.add(*Permission.objects.filter(
            codename__in=["change_purchase", "view_purchase", "view_booking",
                          "view_studentprofile"]))
        self.student = users.create_user("paula", first_name="Paula", email="paula@example.com")
        self.coach = users.create_user("ana", first_name="Ana")
        self.plan = CatalogPackage.objects.create(
            name="Mensual", unlimited=True, validity_days=30, price=Decimal("900"),
            recurring=True,
        )
        self.first = sell_at_desk(self.student, self.plan, "efectivo", actor=self.desk)
        self.membership = Membership.objects.get()

    def test_selling_a_recurring_package_opens_the_membership(self):
        self.assertEqual(self.membership.current, self.first)
        self.assertEqual(self.membership.state(), "Activa")
        self.client.force_login(self.student)
        page = self.client.get("/cuenta/membresia/")
        self.assertContains(page, "Mensual")
        self.assertContains(page, "membresía que se renueva cada 30 días")

    def test_renewal_is_issued_before_the_end_and_paid_at_the_desk(self):
        self.assertEqual(daily_tasks(timezone.now() + timedelta(days=10))[2], (0, 0))
        with self.captureOnCommitCallbacks(execute=True):
            issued, _ = cycles.run(timezone.now() + timedelta(days=26))
        self.assertEqual(issued, 1)
        self.assertEqual(cycles.run(timezone.now() + timedelta(days=27)), (0, 0))
        self.membership.refresh_from_db()
        renewal = self.membership.renewal
        self.assertEqual(renewal.status, "pendiente")
        self.assertTrue(any("Renovación de tu membresía" in m.subject for m in mail.outbox))
        self.client.force_login(self.desk)
        self.assertContains(self.client.get("/equipo/membresias/"), "Paula")
        response = self.client.post(f"/equipo/membresias/{self.membership.pk}/",
                                    {"accion": "cobrar", "metodo": "tarjeta", "referencia": ""})
        self.membership.refresh_from_db()
        self.assertIsNotNone(self.membership.renewal)
        self.client.post(f"/equipo/membresias/{self.membership.pk}/",
                         {"accion": "cobrar", "metodo": "tarjeta", "referencia": "TPV 7"})
        self.membership.refresh_from_db()
        renewal.refresh_from_db()
        self.assertEqual(renewal.status, "pagada")
        self.assertEqual(renewal.starts, self.first.expires)
        self.assertEqual(self.membership.current, renewal)
        self.assertIsNone(self.membership.renewal)
        self.assertEqual(Membership.objects.count(), 1)

    def test_pause_blocks_booking_and_extends_the_cycle(self):
        end = self.first.expires
        start = timezone.localdate() + timedelta(days=2)
        self.client.force_login(self.student)
        self.client.post(f"/cuenta/membresia/{self.membership.pk}/",
                         {"accion": "pausar", "desde": start.isoformat(), "dias": "7"})
        self.first.refresh_from_db()
        self.assertEqual(self.first.expires, end + timedelta(days=7))
        self.membership.refresh_from_db()
        self.assertTrue(self.membership.state().startswith("Pausa programada"))
        during = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=4, starts=timezone.now() + timedelta(days=4),
        )
        self.assertContains(self.client.post(f"/clases/{during.pk}/reservar/", follow=True),
                            "en pausa")
        self.assertFalse(Booking.objects.filter(lesson=during).exists())
        self.client.post(f"/cuenta/membresia/{self.membership.pk}/", {"accion": "reanudar"})
        self.first.refresh_from_db()
        self.assertEqual(self.first.expires, end)
        self.client.post(f"/clases/{during.pk}/reservar/")
        self.assertTrue(Booking.objects.filter(lesson=during, active=True).exists())

    def test_student_pause_respects_the_studio_limit(self):
        policy = Policy.current()
        policy.pause_max_days = 0
        policy.save()
        with self.assertRaisesMessage(cycles.MembershipError, "recepción"):
            cycles.pause(self.membership, timezone.localdate(), 3, self.student)
        cycles.pause(self.membership, timezone.localdate(), 40, self.desk, by_staff=True)
        with self.assertRaises(cycles.MembershipError):
            cycles.pause(self.membership, timezone.localdate(), 3, self.desk, by_staff=True)

    def test_pause_refuses_dates_with_bookings(self):
        lesson = Lesson.objects.create(
            title="Mat", coach="Ana", coach_account=self.coach, room="Sala 1", capacity=4,
            starts=timezone.now() + timedelta(days=3),
        )
        Booking.objects.create(lesson=lesson, user=self.student)
        with self.assertRaisesMessage(cycles.MembershipError, "Cancélalas"):
            cycles.pause(self.membership, timezone.localdate() + timedelta(days=1), 5,
                         self.student)

    def test_cancel_stops_renewal_and_closes_at_cycle_end(self):
        cycles.run(timezone.now() + timedelta(days=26))
        self.membership.refresh_from_db()
        renewal = self.membership.renewal
        self.client.force_login(self.student)
        self.client.post(f"/cuenta/membresia/{self.membership.pk}/", {"accion": "baja"})
        self.membership.refresh_from_db()
        renewal.refresh_from_db()
        self.assertTrue(self.membership.cancel_at_end)
        self.assertEqual(renewal.status, "anulada")
        self.assertEqual(cycles.run(timezone.now() + timedelta(days=27)), (0, 0))
        self.assertEqual(cycles.run(timezone.now() + timedelta(days=31)), (0, 1))
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.status, "baja")
        sell_at_desk(self.student, self.plan, "efectivo", actor=self.desk)
        self.assertEqual(Membership.objects.filter(status="activa").count(), 1)

    def test_reception_sees_and_manages_it_in_the_student_file(self):
        self.client.force_login(self.desk)
        page = self.client.get(f"/equipo/alumnos/{self.student.pk}/")
        self.assertContains(page, 'id="membresias"')
        self.client.post(f"/equipo/membresias/{self.membership.pk}/", {"accion": "baja"})
        self.membership.refresh_from_db()
        self.assertTrue(self.membership.cancel_at_end)
        self.client.post(f"/equipo/membresias/{self.membership.pk}/", {"accion": "mantener"})
        self.membership.refresh_from_db()
        self.assertFalse(self.membership.cancel_at_end)

    def test_student_cannot_touch_someone_elses_membership_or_collect(self):
        other = get_user_model().objects.create_user("leo")
        self.client.force_login(other)
        self.assertEqual(self.client.post(f"/cuenta/membresia/{self.membership.pk}/",
                                          {"accion": "baja"}).status_code, 404)
        self.client.force_login(self.student)
        cycles.run(timezone.now() + timedelta(days=26))
        self.client.post(f"/cuenta/membresia/{self.membership.pk}/",
                         {"accion": "cobrar", "metodo": "efectivo"})
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.renewal.status, "pendiente")
        self.assertEqual(self.client.get("/equipo/membresias/").status_code, 302)

    def test_regular_packages_do_not_create_memberships(self):
        pack = CatalogPackage.objects.create(name="8 clases", credits=8, validity_days=30,
                                             price=Decimal("700"))
        sell_at_desk(self.student, pack, "efectivo", actor=self.desk)
        self.assertEqual(Membership.objects.count(), 1)


from .setup import progress as setup_progress, steps as setup_steps


class StudioSetup(TestCase):
    """La titular ve qué falta para abrir el portal y el panel lo recibe en el uso."""

    def setUp(self):
        self.boss = get_user_model().objects.create_superuser(
            "jefa", "jefa@example.com", "una-clave-larga-123")

    def test_new_studio_starts_with_everything_pending(self):
        result = setup_progress()
        self.assertEqual(result["done"], 0)
        self.assertIn("Primera clase", result["pending"])
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/equipo/administracion/"), "Pon en marcha tu estudio")

    def test_steps_turn_done_with_real_data_and_the_card_disappears(self):
        studio = Studio.current()
        studio.accent, studio.address, studio.email = "#2f5d50", "Calle 1", "hola@example.com"
        studio.save()
        users = get_user_model().objects
        coach = users.create_user("ana")
        Lesson.objects.create(title="Mat", coach="Ana", coach_account=coach, room="Sala 1",
                              capacity=4, starts=timezone.now() + timedelta(days=1))
        CatalogPackage.objects.create(name="8 clases", credits=8, price=Decimal("700"))
        users.create_user("paula")
        self.assertTrue(all(step["done"] for step in setup_steps()))
        self.client.force_login(self.boss)
        self.assertNotContains(self.client.get("/equipo/administracion/"), "Pon en marcha")

    def test_without_packages_module_the_catalog_step_is_skipped(self):
        studio = Studio.current()
        studio.modules = ["citas"]
        studio.save()
        self.assertNotIn("catalogo", [step["key"] for step in setup_steps()])

    @override_settings(PLATFORM_KEY="clave-de-enlace-de-prueba")
    def test_panel_receives_the_progress(self):
        path = "/plataforma/configuracion/"
        response = self.client.get(path, headers={
            HEADER: sign("clave-de-enlace-de-prueba", "GET", path, b"")})
        self.assertEqual(response.json()["config"]["usage"]["setup"]["total"], 6)


class MemberHome(TestCase):
    """Arriba de la agenda el alumno ve su próxima clase, con qué reserva y avisos."""

    def setUp(self):
        users = get_user_model().objects
        self.student = users.create_user("paula", first_name="Paula")
        self.coach = users.create_user("ana")
        self.lesson = Lesson.objects.create(
            title="Reformer", coach="Ana", coach_account=self.coach, room="Sala 1",
            capacity=4, starts=timezone.now() + timedelta(minutes=30),
        )

    def test_empty_home_invites_to_book(self):
        self.client.force_login(self.student)
        page = self.client.get("/")
        self.assertContains(page, "Hola, Paula")
        self.assertContains(page, "Sin reservas")
        self.assertContains(page, "0 créditos")

    def test_next_class_balance_and_pass_button(self):
        ledger.move(self.student, 3, "ajuste", "Alta")
        Booking.objects.create(lesson=self.lesson, user=self.student)
        self.client.force_login(self.student)
        page = self.client.get("/")
        self.assertContains(page, "Reformer")
        self.assertContains(page, "3 créditos")
        self.assertContains(page, "Mostrar mi pase")

    def test_pending_renewal_and_waiver_are_flagged(self):
        policy = Policy.current()
        policy.waiver_text = "Acepto los riesgos."
        policy.save()
        plan = CatalogPackage.objects.create(name="Mensual", unlimited=True, validity_days=30,
                                             price=Decimal("900"), recurring=True)
        sell_at_desk(self.student, plan, "efectivo")
        cycles.run(timezone.now() + timedelta(days=28))
        self.client.force_login(self.student)
        page = self.client.get("/")
        self.assertContains(page, "Ilimitado hasta")
        self.assertContains(page, "renovación de Mensual está por pagar")
        self.assertContains(page, "Firma el consentimiento")

    def test_visitors_and_staff_do_not_get_the_home(self):
        self.assertNotContains(self.client.get("/"), "Hola,")
        staff = get_user_model().objects.create_user("rocio", is_staff=True)
        self.client.force_login(staff)
        self.assertNotContains(self.client.get("/"), "Tu próxima clase")


from .models import Notice, StudentProfile as Profile
from .scheduling import notify as tell, send_reminders as remind


class NoticeCenter(TestCase):
    """Todo aviso queda en el portal; el correo opcional se puede apagar por tipo."""

    def setUp(self):
        users = get_user_model().objects
        self.student = users.create_user("paula", email="paula@example.com")
        self.coach = users.create_user("ana", email="ana@example.com")

    def test_every_notice_is_kept_and_the_badge_clears_when_read(self):
        with self.captureOnCommitCallbacks(execute=True):
            tell(self.student, "Reserva confirmada", "Reservaste Reformer.")
        self.assertEqual(len(mail.outbox), 1)
        self.client.force_login(self.student)
        self.assertContains(self.client.get("/"), 'Avisos<span class="badge">1</span>')
        page = self.client.get("/cuenta/avisos/")
        self.assertContains(page, "Reservaste Reformer.")
        self.assertContains(page, "Nuevo")
        self.assertNotContains(self.client.get("/"), 'Avisos<span class="badge">')

    def test_reminders_can_skip_email_but_stay_in_the_portal(self):
        self.client.force_login(self.student)
        self.client.post("/cuenta/avisos/", {"email_notices": "on", "accepts_news": "on"})
        self.assertFalse(Profile.objects.get(user=self.student).email_reminders)
        lesson = Lesson.objects.create(title="Mat", coach="Ana", coach_account=self.coach,
                                       room="Sala 1", capacity=4,
                                       starts=timezone.now() + timedelta(hours=2))
        Booking.objects.create(lesson=lesson, user=self.student)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(remind(), 1)
        self.assertEqual(mail.outbox, [])
        notice = Notice.objects.get(user=self.student)
        self.assertEqual((notice.kind, notice.emailed), ("recordatorio", False))
        self.assertContains(self.client.get("/cuenta/avisos/"), "Solo en el portal")

    def test_people_without_email_still_get_portal_notices(self):
        nobody = get_user_model().objects.create_user("sin-correo")
        tell(nobody, "Hola", "Texto")
        self.assertEqual(Notice.objects.get(user=nobody).emailed, False)

    def test_coach_and_reception_see_notices_too(self):
        tell(self.coach, "Suplencia", "Luis pidió suplente.")
        self.client.force_login(self.coach)
        self.assertContains(self.client.get("/cuenta/avisos/"), "Luis pidió suplente.")
        desk = get_user_model().objects.create_user("recepcion", is_staff=True)
        desk.user_permissions.add(*Permission.objects.filter(
            codename__in=["view_studentprofile", "view_booking"]))
        self.client.force_login(desk)
        tell(self.student, "Recordatorio de tu clase", "Te esperamos.", kind="recordatorio")
        page = self.client.get(f"/equipo/alumnos/{self.student.pk}/")
        self.assertContains(page, "Avisos enviados")
        self.assertContains(page, "Recordatorio de tu clase")
