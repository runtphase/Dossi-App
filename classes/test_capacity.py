from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from .booking import BookingError, book_lesson, reschedule
from .models import Booking, CreditMovement, Lesson, WaitlistEntry, Wallet
from .scheduling import promote_waitlist


class CapacityTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.desk = users.create_user("desk", is_staff=True)
        self.student = users.create_user("student")
        self.wallet = Wallet.objects.create(user=self.student, credits=2)
        self.lesson = Lesson.objects.create(
            title="Mat", mode="mat", coach="Coach", room="A", capacity=2,
            starts=timezone.now() + timedelta(days=1),
        )
        Booking.objects.create(lesson=self.lesson, user=users.create_user("first"))
        # La vista ya cargó la clase cuando otra operación redujo el cupo.
        Lesson.objects.filter(pk=self.lesson.pk).update(capacity=1)

    def test_desk_checks_current_capacity(self):
        with self.assertRaisesMessage(BookingError, "completa"):
            book_lesson(self.student, self.lesson, self.desk, by_staff=True)
        self.assertEqual(self.lesson.bookings.filter(active=True).count(), 1)
        self.assertFalse(CreditMovement.objects.exists())

    def test_full_destination_preserves_original(self):
        origin = Lesson.objects.create(
            title="Mat", mode="mat", coach="Coach", room="B", capacity=1,
            starts=self.lesson.starts + timedelta(days=1),
        )
        original = book_lesson(self.student, origin, self.desk, by_staff=True)
        with self.assertRaisesMessage(BookingError, "completa"):
            reschedule(original, self.lesson, self.desk, by_staff=True)
        original.refresh_from_db()
        self.assertTrue(original.active)
        self.assertEqual(CreditMovement.objects.count(), 1)

    def test_waitlist_respects_current_capacity(self):
        WaitlistEntry.objects.create(lesson=self.lesson, user=self.student)
        self.assertEqual(promote_waitlist(self.lesson), [])
        self.assertTrue(self.lesson.waitlist.exists())

    def test_desk_rolls_back_booking_and_debit_together(self):
        Lesson.objects.filter(pk=self.lesson.pk).update(capacity=2)
        with patch("classes.booking.notify", side_effect=RuntimeError("fallo")):
            with self.assertRaisesMessage(RuntimeError, "fallo"):
                book_lesson(self.student, self.lesson, self.desk, by_staff=True)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.credits, 2)
        self.assertFalse(Booking.objects.filter(user=self.student).exists())
        self.assertFalse(CreditMovement.objects.exists())
