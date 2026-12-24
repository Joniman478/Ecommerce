from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from carts.models import CartItem
from decimal import Decimal
from .chapa import generate_tx_ref
import datetime
from .forms import OrderForm
from .models import Order

@login_required(login_url="login")
def place_order(request, tax=0,quantity = 0 ,sub_total=Decimal("0"), grand_total=Decimal("0")):
    current_user = request.user
    cart_items =  CartItem.objects.filter(user=current_user, is_active=True).select_related("product")
    if not cart_items:
        return redirect("store")
    for item in cart_items:
        if not item.product.is_available:
            messages.error(request, f"{item.product.product_name} is unavailable")
            return redirect("checkout")
        if item.Quantity > item.product.stock:
            messages.error(request, f"Not enough stock for {item.product.product_name}")
            return redirect("checkout")
        sub_total += Decimal(str(item.product.price)) * item.Quantity
        quantity += item.Quantity
    tax = (sub_total * Decimal("0.15")).quantize(Decimal("0.01"))
    grand_total = (tax + sub_total).quantize(Decimal("0.01"))
    if request.method == "POST":
        form = OrderForm(request.POST)
        
        if form.is_valid():
            
            data = Order()
            data.user = current_user
            data.first_name = form.cleaned_data["first_name"]
            data.last_name = form.cleaned_data["last_name"]
            data.phone = form.cleaned_data["phone"]
            data.email = form.cleaned_data["email"]
            data.address_line_1 = form.cleaned_data["address_line_1"]
            data.address_line_2 = form.cleaned_data["address_line_2"]
            data.country = form.cleaned_data["country"]
            data.state = form.cleaned_data["state"]
            data.order_note = form.cleaned_data["order_note"]
            data.city = form.cleaned_data["city"]
            data.order_total = Decimal(str(grand_total)).quantize(Decimal("0.01"))
            data.tax = Decimal(str(tax)).quantize(Decimal("0.01"))
            
            data.ip = request.META.get("REMOTE_ADDR")
            
            data.save()
            
            # generating order number
            yr = int(datetime.date.today().strftime('%Y'))
            mt = int(datetime.date.today().strftime('%m'))
            dt = int(datetime.date.today().strftime('%d'))
            d = datetime.date(yr,mt,dt)
            current_date = d.strftime("%Y%m%d")
            
            order_number = current_date + str(data.id)
            data.order_number = order_number
            data.chapa_tx_ref = generate_tx_ref(order_number)
            data.save()

            order =  data
            context = {
                "order":order,
                "cart_items":cart_items,
                "total":sub_total,
                "tax":tax,
                "grand_total":grand_total,
            }
            
            messages.success(request, "order successfully sent")
            return render(request, "orders/payments.html"  ,context)
        else:
            messages.error(request, form.errors)
            return redirect("checkout")
    return render(request, "store/checkout.html")

@login_required(login_url="login")
def payment(request):
    return render(request, "orders/payments.html")
