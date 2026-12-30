from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse


class RequirePasswordChangeMiddleware:
    """Limit temporary-password accounts to the password-change and logout flows."""

    EXEMPT_URL_NAMES = {
        "accounts:login",
        "accounts:signup",
        "accounts:logout",
        "accounts:change_temporary_password",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated and user.must_change_password:
            exempt_paths = {reverse(name) for name in self.EXEMPT_URL_NAMES}
            static_url = settings.STATIC_URL
            if (
                request.path not in exempt_paths
                and not (static_url and request.path.startswith(static_url))
            ):
                change_url = reverse("accounts:change_temporary_password")
                if request.path.startswith("/api/"):
                    return JsonResponse(
                        {
                            "code": "PASSWORD_CHANGE_REQUIRED",
                            "detail": "Change your temporary password before continuing.",
                            "password_change_url": change_url,
                        },
                        status=403,
                    )
                return redirect(change_url)

        return self.get_response(request)
