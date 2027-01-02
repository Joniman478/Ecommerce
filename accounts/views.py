from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.contrib.sites.shortcuts import get_current_site
from django.template.loader import render_to_string
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes
from django.core.mail import EmailMessage
from django.contrib.auth.tokens import default_token_generator
from carts.models import Cart, CartItem
from carts.views import _cart_id
from urllib.parse import parse_qsl
from .forms import RegistrationForm
from .models import Account
from orders.models import Order
import requests

def register(request):
    context = {}
    form = RegistrationForm()
    context.update({"form": form})
    if request.method == "POST":
        form = RegistrationForm(request.POST)
        context["form"] = form
        if form.is_valid():
            first_name = form.cleaned_data["first_name"]
            last_name = form.cleaned_data["last_name"]
            phone_number = form.cleaned_data["phone_number"]
            email = form.cleaned_data["email"]
            password = form.cleaned_data["password"]
            username = email.split("@")[0]
            user = Account.objects.create_user(first_name=first_name, last_name=last_name, email=email, username=username, password=password)
            user.phone_number = phone_number
            user.save()

            #USER ACTIVATION EMAIL
            current_site = get_current_site(request)
            mail_subject = "please activate your account"
            message = render_to_string("accounts/account_verification_email.html", {
                'user':user,
                'domain':current_site,
                'uid': urlsafe_base64_encode(force_bytes(user.pk)),
                'token': default_token_generator.make_token(user)
            })
            to_email = email
            send_email = EmailMessage(mail_subject, message, to=[to_email])
            send_email.send()
            return redirect("/accounts/login/?command=verification&email="+email)
        else:
            messages.error(request, form.errors)
        print("Is bound:", form.is_bound)
        print("Errors:", form.errors.as_json())
    else:
        form = RegistrationForm()
    
    return render(request, "accounts/register.html", context)

def activationPage(request, udib64, token):
    try:
        uid = urlsafe_base64_decode(udib64).decode()
        user = Account._default_manager.get(pk=uid)
    except(ValueError, TypeError, OverflowError, Account.DoesNotExist) as e:
        return HttpResponse(f"error: {e}")
    if user is not None and default_token_generator.check_token(user, token):
        user.is_active = True
        user.save()
        messages.success(request, "Congratulation, your Account has been activated!")
        return redirect("login")
    else:
        messages.error(request, "Invalid activation link!")
        return redirect("register")

def loginPage(request):
    existing_cart_item_variation = []
    if request.method == "POST":
        email = request.POST.get("email")
        password = request.POST.get("password")
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            try:
                cart = Cart.objects.get(cart_id=_cart_id(request))
                is_cart_item_exists = CartItem.objects.filter(cart=cart).exists()
                if is_cart_item_exists:
                    cart_item = CartItem.objects.filter(cart=cart)

                    user_cart_item = CartItem.objects.filter(user=user)
                    id = []
                    for item in user_cart_item:
                        existing_cart_item_variation.append(list(item.variation.all()))
                        id.append(item.id)
                    product_variation = []

                    for item in cart_item:
                        variations = item.variation.all()
                        product_variation.append(list(variations))
                        
                    for variation in product_variation:
                        if variation in existing_cart_item_variation:
                            index = existing_cart_item_variation.index(variation)
                            item_id = id[index]
                            item = CartItem.objects.get(id=item_id)
                            # cart_item_user = CartItem.objects.get(user=user, variation__variation=variation)
                            # cart_item_cart = CartItem.objects.get(cart=cart, variation=variation)
                            # cart_item_user.Quantity += cart_item_cart.Quantity
                            item.Quantity += 1
                            item.save()
                        else:
                            cart_item = CartItem.objects.filter(cart=cart)
                            for item in cart_item:
                                item.user = user
                                item.save()
            except:
                pass
            login(request, user)
            messages.success(request, "You have been logged in successfully.")
            url = request.META.get("HTTP_REFERER")
            try:
                query = requests.utils.urlparse(url).query
                params = dict(parse_qsl(query))
                if "next" in params:
                    nextPage = params["next"]
                    return redirect(nextPage)
            except:
                return redirect("dashboard")
        else:
            messages.error(request, "Invalid email or password.")
    return render(request, "accounts/login.html")

@login_required(login_url="login")
def logoutPage(request):
    logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect("login")

@login_required(login_url="login")
def dashboard(request):
    orders = (
        Order.objects
        .filter(user=request.user)
        .select_related("payment")
        .prefetch_related("orderproduct_set__product", "orderproduct_set__variations")
        .order_by("-created_at")
    )
    context = {
        "orders": orders,
        "order_count": orders.count(),
        "paid_order_count": orders.filter(chapa_paid_at__isnull=False).count(),
        "fulfilled_order_count": orders.filter(is_ordered=True).count(),
    }
    return render(request, "accounts/dashboard.html", context)

def forgotpassword(request):
    if request.method == "POST":
        email = request.POST.get("email")
        if Account.objects.filter(email=email).exists():
            user = Account.objects.get(email=email)

            #Password reset through email
            current_site = get_current_site(request)
            mail_subject = "use this link to reset your password"
            message = render_to_string("accounts/reset_password_email.html", {
                "user": user,
                "domain": current_site,
                "uid": urlsafe_base64_encode(force_bytes(user.pk)),
                "token": default_token_generator.make_token(user),
            })
            to_email = email
            send_email = EmailMessage(mail_subject, message, to=[to_email])
            send_email.send()
            messages.success(request, "Reset link sent")
            return redirect("login")
        else:
            messages.error(request, "Account does not exist")
    return render(request, "accounts/forgotPassword.html")

def resetpassword_validate(request, udib64, token):
    try:
        uid = urlsafe_base64_decode(udib64).decode()
        user = Account._default_manager.get(pk=uid)
    except(TypeError, ValueError, OverflowError, Account.DoesNotExist):
        user = None

    if user is not None and default_token_generator.check_token(user, token):
        if request.method == "POST":
            password = request.POST.get("password")
            confirm_password = request.POST.get("confirm_password")
            if password == confirm_password:
                user.set_password(password)
                user.save()
                messages.success(request, "Password reset successful")
                return redirect("login")
            else:
                messages.error(request, "passwords dont match!")
                return redirect("resetpassword_validate", udib64=udib64, token=token)
    else:
        messages.error(request, "this link has expired" )
        return redirect("/accounts/login/?command=invalidpasswordreset")
    return render(request, "accounts/resetpassword.html")
