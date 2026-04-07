from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    # Convenience: redirect site root -> chat page
    path("", RedirectView.as_view(pattern_name="chat", permanent=False), name="home"),
    path("chat/", views.chat_home, name="chat"),
    path("chat/new/", views.new_chat, name="new_chat"),
    path("chat/<int:session_id>/", views.chat_session, name="chat_session"),
    path("signup/", views.signup, name="signup"),
    path("login/", LoginView.as_view(template_name="login.html"), name="login"),
    path("logout/", LogoutView.as_view(next_page="login"), name="logout"),
]

