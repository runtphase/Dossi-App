"""Mapa de equipos de una sala con la ocupación de una clase."""

from .models import Spot, Studio


def room_spots(room):
    """Equipos de la sala. Sin el módulo contratado ninguna sala tiene mapa."""
    if not Studio.current().has("mapa_equipos"):
        return []
    return list(Spot.objects.filter(room=room, active=True))


def seat_map(lesson, bookings=None, viewer=None, names=False):
    """Filas del mapa con cada equipo y, si está ocupado, la reserva. Sin `names` el
    alumno ve «Ocupado» en los equipos de otros, nunca quién está."""
    spots = room_spots(lesson.room)
    if not spots:
        return None
    if bookings is None:
        bookings = lesson.bookings.filter(active=True).select_related("user")
    by_spot = {b.spot_id: b for b in bookings if b.spot_id}
    columns = max(spot.column for spot in spots)
    cells = []
    for spot in spots:
        booking = by_spot.get(spot.pk)
        cells.append({
            "spot": spot,
            "booking": booking if names or (booking and booking.user_id == getattr(viewer, "pk", None)) else None,
            "taken": booking is not None,
            "mine": bool(booking and viewer and booking.user_id == viewer.pk),
        })
    return {
        "cells": cells,
        "columns": columns,
        "free": sum(1 for cell in cells if not cell["taken"]),
        "unassigned": [b for b in bookings if not b.spot_id] if names else [],
    }


def rooms():
    """Salas de las clases y de los mapas, sin repetir."""
    from .models import Lesson

    names = set(Lesson.objects.values_list("room", flat=True))
    names |= set(Spot.objects.values_list("room", flat=True))
    return sorted(name for name in names if name)


def build_grid(room, kind, prefix, rows, columns):
    """Crea los equipos de una cuadrícula, numerados de adelante hacia atrás. Omite
    las posiciones y los nombres que ya existen. Devuelve cuántos creó."""
    taken = set(Spot.objects.filter(room=room).values_list("row", "column"))
    names = set(Spot.objects.filter(room=room).values_list("label", flat=True))
    created, number = 0, 0
    for row in range(1, rows + 1):
        for column in range(1, columns + 1):
            number += 1
            label = f"{prefix}{number}"
            if (row, column) in taken or label in names:
                continue
            Spot.objects.create(room=room, kind=kind, label=label, row=row, column=column)
            created += 1
    return created
