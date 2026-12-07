"""Project-level custom HTTP error handlers for WanderInsight."""
from django.shortcuts import render


def custom_403(request, exception=None):
    return render(request, "403.html", status=403)


def custom_csrf_failure(request, reason=""):
    return render(
        request,
        "403.html",
        {
            "error_badge": "HTTP 403 · SECURITY VERIFICATION FAILED",
            "error_heading": "Form Session Expired",
            "error_message": (
                "Your security (CSRF) token was missing or expired. Please reload the page and submit the form again."
            ),
        },
        status=403,
    )


def custom_404(request, exception=None):
    return render(request, "404.html", status=404)


def custom_500(request):
    return render(request, "500.html", status=500)
