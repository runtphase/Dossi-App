from django.shortcuts import render
from django.urls import path

STUDIOS = [
    {
        "id": "centro",
        "name": "Estudio Centro",
        "stage": "En preparación",
        "domain": "centro.example",
        "provider": "Mercado Pago",
        "payments": "Pendiente de vincular",
        "brand": "Nombre y fotografías definidos",
    },
    {
        "id": "norte",
        "name": "Estudio Norte",
        "stage": "Alta inicial",
        "domain": "Por asignar",
        "provider": "Por elegir",
        "payments": "Pendiente de configurar",
        "brand": "Identidad pendiente",
    },
]


def dashboard(request):
    selected = next(
        (s for s in STUDIOS if s["id"] == request.GET.get("estudio")), STUDIOS[0]
    )
    return render(request, "platform.html", {"studios": STUDIOS, "selected": selected})


urlpatterns = [path("", dashboard)]
