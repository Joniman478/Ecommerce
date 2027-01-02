from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from carts.models import CartItem
from carts.views import _cart_id
from django.http import HttpResponse
from django.db.models import Q
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from .models import *
from .forms import ReviewForm

def store(request, category_slug=None):
    categories = None
    products = None 
    if category_slug is not None:
        categories = get_object_or_404(category, slug=category_slug)
        products = Product.objects.filter(category=categories, is_available=True)
        paginator = Paginator(products, 6)
        page = request.GET.get("page")
        paged_products = paginator.get_page(page)
        print(1)
    else:
        products = Product.objects.all().filter(is_available=True).order_by("id")
        paginator = Paginator(products, 6)
        page = request.GET.get("page")
        paged_products = paginator.get_page(page)
        print(2)
    product_count = products.count()   
    context = {"products":paged_products, "product_count":product_count}
    print(category_slug)
    return render(request, 'store/store.html', context)


def product_detail(request, category_slug=None, product_slug=None):
    try:
        single_product = Product.objects.get(category__slug=category_slug, slug=product_slug)
        in_cart = CartItem.objects.filter(cart__cart_id=_cart_id(request), product=single_product).exists()
    except Exception as e:
        raise e
    reviews = single_product.reviews.select_related("user")
    existing_review = None
    if request.user.is_authenticated:
        existing_review = reviews.filter(user=request.user).first()
    context = {
        "single_product": single_product,
        "in_cart": in_cart,
        "reviews": reviews,
        "review_form": ReviewForm(instance=existing_review),
        "existing_review": existing_review,
    }
    return render(request, 'store/product_detail.html', context)

@login_required(login_url="login")
@require_POST
def add_review(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    existing_review = Review.objects.filter(
        product=product,
        user=request.user,
    ).first()
    form = ReviewForm(request.POST, instance=existing_review)
    if form.is_valid():
        review = form.save(commit=False)
        review.product = product
        review.user = request.user
        review.save()
        messages.success(request, "Your review has been saved.")
    else:
        messages.error(request, form.errors)
    return redirect(product.get_url())

def search(request):
    keyword = request.GET.get("keyword")
    if keyword:
        products = Product.objects.order_by("-created_date").filter(Q(description__icontains=keyword) | Q(product_name__icontains=keyword) | Q(slug__icontains=keyword))
    else:
        products = Product.objects.all()
    product_count = products.count()  
    context = {"products": products, "product_count":product_count}
    return render(request, 'store/store.html', context)