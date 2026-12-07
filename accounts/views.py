from django.shortcuts import render, redirect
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
from .forms import RegistrationForm
from .models import Account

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
            messages.success(request, "Your account has been created successfully.")
            return redirect("register")
        else:
            messages.error(request, form.errors)
        print("Is bound:", form.is_bound)
        print("Errors:", form.errors.as_json())
    else:
        form = RegistrationForm()
    
    return render(request, "accounts/register.html", context)

def activationPage(request, udib64, token):
     
    return

def loginPage(request):

    if request.method == "POST":
        email = request.POST.get("email")
        password = request.POST.get("password")
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, "You have been logged in successfully.")
            return redirect("home")
        else:
            messages.error(request, "Invalid email or password.")
    return render(request, "accounts/login.html")

@login_required(login_url="login")
def logoutPage(request):
    logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect("login")