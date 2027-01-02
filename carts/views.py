from django.shortcuts import render, redirect, get_object_or_404
from decimal import Decimal
from django.http import HttpResponse
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth.decorators import login_required
from .decorators import login_required_message
from store.models import Product, Variation
from .models import Cart, CartItem


def _cart_id(request):
    cart = request.session.session_key
    if not cart:
        cart = request.session.create()
    return cart

def add_cart(request, product_id):
    product = Product.objects.get(id=product_id)
    current_user = request.user
    product_variation = []
    val = {}
    if current_user.is_authenticated:
        if request.method == "POST":
            for item in request.POST:
                key = item
                value = request.POST[key]
                lop = {key:value}
                val.update(lop)
                try:
                    variation = Variation.objects.get(product=product ,variation_category__iexact =key, variation_value__iexact=value)
                    product_variation.append(variation)
                    print(variation)
                except:
                    pass
        
        
        is_cart_item_exist = CartItem.objects.filter(product=product, user=current_user).exists()
        if is_cart_item_exist:
            cart_item = CartItem.objects.filter(product=product, user=current_user)
            ex_var_list = []
            id = []
            for item in cart_item:
                existing_variation = item.variation.all()
                ex_var_list.append(list(existing_variation))
                id.append(item.id)
            if product_variation in ex_var_list:
                index = ex_var_list.index(product_variation)
                item_id = id[index]
                item = CartItem.objects.get(product=product, id=item_id)
                item.Quantity += 1
                item.save()
            else:
                cart_item = CartItem.objects.create(product=product, Quantity=1, user=current_user)
                if len(product_variation) > 0:
                    cart_item.variation.clear()
                    cart_item.variation.add(*product_variation)   
                cart_item.save()      
        else:
            cart_item = CartItem.objects.create(
                product = product,
                Quantity = 1,
                user = current_user,
            )
            if len(product_variation) > 0:
                cart_item.variation.clear()
                cart_item.variation.add(*product_variation)
            cart_item.save()
        return redirect("cart")
    #if the user is not authenticated
    else:
        if request.method == "POST":
            for item in request.POST:
                key = item
                value = request.POST[key]
                lop = {key:value}
                val.update(lop)
                try:
                    variation = Variation.objects.get(product=product ,variation_category__iexact =key, variation_value__iexact=value)
                    product_variation.append(variation)
                except:
                    pass
        
        try:
            cart = Cart.objects.get(cart_id=_cart_id(request))
        except Cart.DoesNotExist:
            cart = Cart.objects.create(cart_id = _cart_id(request))
        cart.save()
        is_cart_item_exist = CartItem.objects.filter(product=product, cart=cart).exists()
        if is_cart_item_exist:
            cart_item = CartItem.objects.filter(product=product, cart=cart)
            ex_var_list = []
            id = []
            for item in cart_item:
                existing_variation = item.variation.all()
                ex_var_list.append(list(existing_variation))
                id.append(item.id)
            if product_variation in ex_var_list:
                index = ex_var_list.index(product_variation)
                item_id = id[index]
                item = CartItem.objects.get(product=product, id=item_id)
                item.Quantity += 1
                item.save()
            else:
                cart_item = CartItem.objects.create(product=product, Quantity=1, cart=cart)
                if len(product_variation) > 0:
                    cart_item.variation.clear()
                    cart_item.variation.add(*product_variation)   
                cart_item.save()      
        else:
            cart_item = CartItem.objects.create(
                product = product,
                Quantity = 1,
                cart = cart,
            )
            if len(product_variation) > 0:
                cart_item.variation.clear()
                cart_item.variation.add(*product_variation)
            cart_item.save()
        return redirect("cart")

def remove_cart(request, product_id, cart_item_id):
    product_variation = []
    
    product = get_object_or_404(Product, id=product_id)
    if request.user.is_authenticated:
        cart_item = CartItem.objects.get(product=product, user=request.user, id=cart_item_id )
    else:
        cart = Cart.objects.get(cart_id=_cart_id(request))
        cart_item = CartItem.objects.get(product=product, cart=cart, id=cart_item_id)
    #for item in cart_item:
    #    variation = item.variation.all()
    #    product_variation.append(list(variation))
    if cart_item.Quantity > 1:
        cart_item.Quantity -= 1
        cart_item.save()
    else:
        cart_item.delete()
    
    return redirect("cart")

def remove_cart_item(request, product_id, cart_item_id):
    product = get_object_or_404(Product, id=product_id)
    if request.user.is_authenticated:
        cart_item = CartItem.objects.get(product=product, user=request.user, id=cart_item_id)
    else:
        cart = Cart.objects.get(cart_id=_cart_id(request))
        cart_item = CartItem.objects.get(product=product, cart=cart, id=cart_item_id)
    cart_item.delete()
    return redirect("cart")

def cart(request, total=Decimal("0"), quantity=0, tax=Decimal("0"), grand_total=Decimal("0"), cart_items=None):
    try: 
        if request.user.is_authenticated:
            cart_items = CartItem.objects.filter(user=request.user, is_active=True)
        else:
            cart = Cart.objects.get(cart_id=_cart_id(request))
            cart_items = CartItem.objects.filter(cart=cart, is_active=True)
        for cart_item in cart_items:
            total += Decimal(str(cart_item.product.price)) * cart_item.Quantity
            quantity += cart_item.Quantity 
            tax = (total * Decimal("0.02")).quantize(Decimal("0.01"))
            grand_total = (total + tax).quantize(Decimal("0.01"))
    except ObjectDoesNotExist:
        pass
    context = {"total":total, "quantity":quantity, "cart_items":cart_items, "tax":tax, "grand_total":grand_total}
    return render(request, 'store/cart.html', context)

@login_required_message(message="you have to login to checkout")
def checkout(request, total=Decimal("0"), quantity=0, tax=Decimal("0"), grand_total=Decimal("0"), cart_items=None):
    try:
        if request.user.is_authenticated:
            cart_items = CartItem.objects.filter(user=request.user, is_active=True)
        else:
            cart = Cart.objects.get(cart_id=_cart_id(request))
            cart_items = CartItem.objects.filter(cart=cart, is_active=True)
        for cart_item in cart_items:
            total += Decimal(str(cart_item.product.price)) * cart_item.Quantity
            quantity += cart_item.Quantity 
            tax = (total * Decimal("0.02")).quantize(Decimal("0.01"))
            grand_total = (total + tax).quantize(Decimal("0.01"))
    except ObjectDoesNotExist:
        pass
    context = {"total":total, "quantity":quantity, "cart_items":cart_items, "tax":tax, "grand_total":grand_total}
    return render(request, "store/checkout.html", context)