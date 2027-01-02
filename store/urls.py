from django.urls import path
from . import views
urlpatterns = [
    path('', views.store, name='store'),
    path('category/<slug:category_slug>/', views.store, name='products_by_category' ),
    path('category/<slug:category_slug>/<slug:product_slug>/', views.product_detail, name='productdetail' ),
    path('search/', views.search, name="search"),
    path('review/<int:product_id>/', views.add_review, name="add_review"),
]