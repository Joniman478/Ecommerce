from django.shortcuts import render, redirect
from django.http import HttpResponse
from carts.models import CartItem

def place_order(request):
    current_user = request.user
    cart_items =  CartItem.objects.filter(user=current_user)
    if not cart_items:
        return redirect("store")
    cart_items = CartItem.objects.filter(user=current_user)
    return HttpResponse("Nice")
