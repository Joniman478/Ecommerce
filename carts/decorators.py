from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required

def login_required_message(function=None, message = "Please Login to view this page"):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.warning(request, message)
            return login_required(view_func, login_url="login")(request, *args, **kwargs)
        return _wrapped_view
    if function:
        return decorator(function)
    return decorator