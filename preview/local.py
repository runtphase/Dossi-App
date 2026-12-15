from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponseForbidden

ACCOUNTS = {"alumno": "paula", "coach": "ana", "recepcion": "recepcion", "plataforma": "ada"}


def label(request):
    return {"preview_role": settings.ROLE.capitalize()}


class DemoIdentity:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.get_host()
        if request.META.get("REMOTE_ADDR") != "127.0.0.1":
            return HttpResponseForbidden()
        if settings.ROLE in ACCOUNTS:
            request.user = get_user_model().objects.get(
                username=ACCOUNTS[settings.ROLE]
            )
        return self.get_response(request)
