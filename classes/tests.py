from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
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
        self.assertContains(self.client.get("/equipo/"), "Marcar asistencia")
        self.client.post(f"/equipo/asistencia/{booking.pk}/", {"present": "yes"})
        booking.refresh_from_db()
        self.assertTrue(booking.attended)
