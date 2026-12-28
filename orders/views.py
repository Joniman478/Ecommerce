from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, HttpResponseBadRequest
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from carts.models import CartItem
from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings
from .chapa import generate_tx_ref, ChapaClient, ChapaError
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
    tax = (sub_total * Decimal("0.02")).quantize(Decimal("0.01"))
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
            return redirect("payment", order_id=order.id)
        else:
            messages.error(request, form.errors)
            return redirect("checkout")
    return render(request, "store/checkout.html")

@login_required(login_url="login")
def payment(request, order_id):
    order = get_object_or_404(Order, pk=order_id, user=request.user)
    cart_items = CartItem.objects.filter(user=request.user, is_active=True).select_related("product")
    context = {"order":order, "cart_items":cart_items, "total":order.order_total - order.tax,"tax":order.tax ,"grand_total":order.order_total}
    return render(request, "orders/payments.html", context)

@login_required(login_url="login")
@require_POST
def start_chapa_payment(request, order_id):
    order = get_object_or_404(Order, pk=order_id, user=request.user)

    if order.chapa_paid_at:
        messages.info(request, "this order has already been paid.")
        return redirect("payment", order_id=order.id)

    if not order.chapa_tx_ref:
        messages.error(request, "this order has no payment reference")
        return redirect("payment", order_id=order.id)
    cents = int((order.order_total*Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    TUNNEL_URL = "https://tunnl.gg"
    payload = {
        "amount": cents,
        "currency": settings.CHAPA_CURRENCY,
        "merchant_reference": order.chapa_tx_ref,
        "customer": {
            "first_name": order.first_name,
            "last_name": order.last_name,
            "email": order.email,
            "phone_number": order.phone,
        },
        "callback_url": f"{TUNNEL_URL}/payments/webhook/",
        "return_url": f"{TUNNEL_URL}/payments/success/",
        "meta": {
            "order_id": str(order.id)
        }
    }
    try:
        result = ChapaClient().initialize(payload, idempotency_key=order.chapa_tx_ref)
        print("it has initialized")
    except ChapaError as exc:
        messages.error(request, str(exc))
        print(f"a problem: {exc}")
        return redirect("payment", order_id=order.id)
    print("after initilailzing")
    checkout_url = (
        result.get("data", {}).get("checkout_url")
        or result.get("checkout_url")
    )
    print("got the checkout url")

    if not checkout_url:
        messages.error(request, "Chapa did not return a checkout URL.")
        print("chapa did not return a checkout url")
        return redirect("payment", order_id=order.id)
    print(result.keys())
    order.chapa_status = "initialized"
    order.save(update_fields=["chapa_status", "updated_at"])
    print("it succedded")
    return redirect(checkout_url)