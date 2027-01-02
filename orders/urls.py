from django.urls import path
from . import views
urlpatterns = [
    path("place_order/", views.place_order, name="place_order"),
    path("payment/<int:order_id>/", views.payment, name="payment"),
    path("chapa/status/<int:order_id>/", views.chapa_status, name="chapa_status"),
    path("chapa/start/<int:order_id>/", views.start_chapa_payment, name="chapa_start"),
    path("chapa/callback/", views.chapa_callback, name="chapa_callback"),
    path("chapa", views.chapa_callback, name="chapa_callback_alias"),
]