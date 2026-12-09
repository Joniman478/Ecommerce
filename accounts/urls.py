from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard),
    path("register/", views.register, name="register"),
    path("login/", views.loginPage, name="login"),
    path("logout/", views.logoutPage, name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("forgotpassword/", views.forgotpassword, name="forgotpassword"),
    path("resetpassword_validate/<udib64>/<token>/", views.resetpassword_validate, name="resetpassword_validate"),
    path("activate/<udib64>/<token>/", views.activationPage, name="activate"),
]