from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import SignupForm


@login_required
def chat_home(request):
    """Protected chat page."""
    return render(request, "chat.html")


def signup(request):
    if request.method == "POST":
        form = SignupForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("login")
    else:
        form = SignupForm()

    return render(request, "signup.html", {"form": form})
