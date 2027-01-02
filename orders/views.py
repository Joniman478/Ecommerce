import hashlib
import hmac
import json
import base64
import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from carts.models import CartItem
from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings
from django.db import transaction, DatabaseError
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
import datetime
from .chapa import generate_tx_ref, ChapaClient, ChapaError
from .forms import OrderForm
from .models import Order, OrderItemSnapshot
from .services import FulfillmentError, fulfill_paid_order

logger = logging.getLogger(__name__)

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
            
            with transaction.atomic():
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

                for item in cart_items:
                    variation_data = [
                        {
                            "id": variation.pk,
                            "category": variation.variation_category,
                            "value": variation.variation_value,
                        }
                        for variation in item.variation.all().order_by(
                            "variation_category",
                            "variation_value",
                        )
                    ]
                    OrderItemSnapshot.objects.create(
                        order=data,
                        cart_item_id=item.pk,
                        product=item.product,
                        product_name=item.product.product_name,
                        product_price=Decimal(str(item.product.price)),
                        quantity=item.Quantity,
                        variation_data=variation_data,
                    )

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
    if order.chapa_paid_at or order.is_ordered:
        snapshots = order.item_snapshots.select_related("product").order_by("pk")
        review_items = [
            {
                "product": snapshot.product,
                "product_name": snapshot.product_name,
                "quantity": snapshot.quantity,
                "sub_total": snapshot.product_price * snapshot.quantity,
                "product_price": snapshot.product_price,
                "variation_data": snapshot.variation_data or [],
            }
            for snapshot in snapshots
        ]
    else:
        cart_items = (
            CartItem.objects
            .filter(user=request.user, is_active=True)
            .select_related("product")
            .prefetch_related("variation")
        )
        review_items = [
            {
                "product": item.product,
                "product_name": item.product.product_name,
                "quantity": item.Quantity,
                "sub_total": item.sub_total(),
                "product_price": item.product.price,
                "variation_data": [
                    {
                        "category": variation.variation_category,
                        "value": variation.variation_value,
                    }
                    for variation in item.variation.all()
                ],
            }
            for item in cart_items
        ]

    context = {
        "order": order,
        "review_items": review_items,
        "total": order.order_total - order.tax,
        "tax": order.tax,
        "grand_total": order.order_total,
        "payment_status": (
            "paid" if order.chapa_paid_at else
            "processing" if order.chapa_status == "initialized" else
            "failed" if order.chapa_status == "failed" else
            "cancelled" if order.chapa_status in {"cancelled", "canceled"} else
            "pending"
        ),
    }
    return render(request, "orders/payments.html", context)

@login_required(login_url="login")
def chapa_status(request, order_id):
    order = get_object_or_404(Order, pk=order_id, user=request.user)

    if not order.chapa_paid_at and order.chapa_status == "initialized":
        try:
            result = ChapaClient().verify_payment(order.chapa_tx_ref)
        except ChapaError:
            result = None

        if result:
            data = result.get("data", {})
            if isinstance(data, dict):
                verified_status = str(data.get("status", "")).upper()

                if verified_status in {"FAILED", "CANCELLED", "CANCELED"}:
                    normalized_status = {
                        "FAILED": "failed",
                        "CANCELLED": "cancelled",
                        "CANCELED": "canceled",
                    }[verified_status]
                    with transaction.atomic():
                        locked_order = (
                            Order.objects
                            .select_for_update()
                            .get(pk=order.pk)
                        )
                        if not locked_order.chapa_paid_at:
                            locked_order.chapa_status = normalized_status
                            locked_order.chapa_reference = (
                                data.get("chapa_reference")
                                or locked_order.chapa_reference
                            )
                            locked_order.save(
                                update_fields=[
                                    "chapa_status",
                                    "chapa_reference",
                                    "updated_at",
                                ]
                            )
                    order.refresh_from_db()

                elif verified_status == "SUCCESS":
                    try:
                        verified_amount = int(data.get("amount"))
                        verified_service_fee = int(data.get("service_fee"))
                    except (TypeError, ValueError):
                        verified_amount = None
                        verified_service_fee = None

                    expected_cents = int(
                        (order.order_total * Decimal("100")).quantize(
                            Decimal("1"),
                            rounding=ROUND_HALF_UP,
                        )
                    )
                    references_match = (
                        data.get("merchant_reference") == order.chapa_tx_ref
                        and data.get("chapa_reference")
                    )
                    amount_matches = (
                        verified_amount is not None
                        and verified_service_fee is not None
                        and verified_service_fee >= 0
                        and verified_amount
                        == expected_cents + verified_service_fee
                    )

                    if (
                        references_match
                        and amount_matches
                        and data.get("currency") == settings.CHAPA_CURRENCY
                    ):
                        with transaction.atomic():
                            locked_order = (
                                Order.objects
                                .select_for_update()
                                .get(pk=order.pk)
                            )
                            if not locked_order.chapa_paid_at:
                                locked_order.chapa_reference = data[
                                    "chapa_reference"
                                ]
                                locked_order.chapa_status = "paid"
                                locked_order.chapa_paid_at = timezone.now()
                                locked_order.save(
                                    update_fields=[
                                        "chapa_reference",
                                        "chapa_status",
                                        "chapa_paid_at",
                                        "updated_at",
                                    ]
                                )
                        order.refresh_from_db()

    if order.chapa_paid_at and not order.is_ordered:
        try:
            fulfill_paid_order(order, order.chapa_reference)
        except FulfillmentError as exc:
            logger.error(
                "Chapa status reconciliation fulfillment failed: "
                "order_id=%s error=%s",
                order.pk,
                exc,
            )
        order.refresh_from_db()

    return JsonResponse({
        "status": order.chapa_status,
        "paid": bool(order.chapa_paid_at),
        "fulfilled": order.is_ordered,
    })

@login_required(login_url="login")
@require_POST
def start_chapa_payment(request, order_id):
    order = get_object_or_404(Order, pk=order_id, user=request.user)

    if order.chapa_paid_at:
        messages.info(request, "this order has already been paid.")
        return redirect("payment", order_id=order.id)

    if order.chapa_status in {"failed", "cancelled", "canceled"}:
        order.chapa_tx_ref = generate_tx_ref(order.order_number)
        order.chapa_reference = None
        order.chapa_status = "pending"
        order.save(
            update_fields=[
                "chapa_tx_ref",
                "chapa_reference",
                "chapa_status",
                "updated_at",
            ]
        )

    if not order.chapa_tx_ref:
        messages.error(request, "this order has no payment reference")
        return redirect("payment", order_id=order.id)
    cents = int((order.order_total*Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    
    return_url = (
        f"{settings.CHAPA_PUBLIC_BASE_URL}"
        f"{reverse("payment", args=[order.id])}"
    )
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
        "callback_url": settings.CHAPA_CALLBACK_URL,
        "return_url": return_url,
        "meta": {
            "order_id": str(order.id)
        }
    }
    try:
        result = ChapaClient().initialize(payload, idempotency_key=order.chapa_tx_ref)
        
    except ChapaError as exc:
        messages.error(request, str(exc))
        return redirect("payment", order_id=order.id)
    
    checkout_url = (
        result.get("data", {}).get("checkout_url")
        or result.get("checkout_url")
    )

    if not checkout_url:
        messages.error(request, "Chapa did not return a checkout URL.")
        return redirect("payment", order_id=order.id)
    order.chapa_status = "initialized"
    order.save(update_fields=["chapa_status", "updated_at"])
    return redirect(checkout_url)

def chapa_signature_is_valid(raw_body, signature):
    if not signature:
        return False

    provided = signature.strip()
    if provided.lower().startswith("sha256="):
        provided = provided[7:]

    secret = settings.CHAPA_WEBHOOK_SECRET.encode("utf-8")
    candidates = [raw_body]

    try:
        parsed_body = json.loads(raw_body)
        candidates.append(
            json.dumps(
                parsed_body,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass

    expected_digests = [
        hmac.new(secret, candidate, hashlib.sha256).digest()
        for candidate in candidates
    ]

    if len(provided) == 64:
        try:
            supplied = bytes.fromhex(provided)
        except ValueError:
            return False
        return any(
            hmac.compare_digest(expected, supplied)
            for expected in expected_digests
        )

    try:
        supplied = base64.b64decode(provided, validate=True)
    except (ValueError, base64.binascii.Error):
        return False
    return any(
        hmac.compare_digest(expected, supplied)
        for expected in expected_digests
    )

@csrf_exempt
@require_POST
def chapa_callback(request):
    signature = request.headers.get("x-chapa-signature")
    raw_body = request.body

    logger.info(
        "Chapa webhook received: path=%s signature_present=%s signature_length=%s "
        "signature_prefix=%s body_length=%s",
        request.path,
        bool(signature),
        len(signature) if signature else 0,
        signature[:7] if signature else "",
        len(raw_body),
    )

    if not chapa_signature_is_valid(raw_body, signature):
        logger.warning("Chapa webhook signature rejected: path=%s", request.path)
        return HttpResponse(status=401)

    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return HttpResponse(status=400)
    webhook_type = payload.get("webhook_type")
    event = payload.get("event")
    is_v2_payment_success = (
        webhook_type == "payment" and event == "payment.success"
    )
    is_standard_charge_success = (
        webhook_type is None and event == "charge.success"
    )
    payload_status = str(payload.get("status", "")).lower()
    is_failed_or_canceled = (
        event in {
            "payment.failed",
            "payment.cancelled",
            "payment.canceled",
            "charge.failed",
            "charge.cancelled",
            "charge.canceled",
        }
        or payload_status in {"failed", "cancelled", "canceled"}
    )

    if not (
        is_v2_payment_success
        or is_standard_charge_success
        or is_failed_or_canceled
    ):
        logger.info(
            "Chapa webhook ignored: webhook_type=%s event=%s",
            webhook_type,
            event,
        )
        return HttpResponse(status=200)

    merchant_reference = (
        payload.get("merchant_reference")
        or payload.get("tx_ref")
    )
    chapa_reference = (
        payload.get("chapa_reference")
        or payload.get("reference")
    )

    if not merchant_reference:
        logger.warning(
            "Chapa webhook missing merchant reference: merchant_reference_present=%s "
            "tx_ref_present=%s",
            bool(merchant_reference),
            bool(payload.get("tx_ref")),
        )
        return HttpResponse(status=400)
    
    order = Order.objects.filter(chapa_tx_ref=merchant_reference).first()
    if not order:
        logger.warning(
            "Chapa webhook order not found: merchant_reference=%s",
            merchant_reference,
        )
        return HttpResponse(status=404)

    try:
        result = ChapaClient().verify_payment(merchant_reference)
    except ChapaError as exc:
        logger.error("Chapa verification request failed: %s", exc)
        return HttpResponse(status=500)

    data = result.get("data", {})
    if not isinstance(data, dict):
        return HttpResponse(status=500)

    status = str(data.get("status", "")).upper()
    if is_failed_or_canceled:
        normalized_status = {
            "FAILED": "failed",
            "CANCELLED": "cancelled",
            "CANCELED": "canceled",
        }.get(status)
        if normalized_status:
            with transaction.atomic():
                locked_order = Order.objects.select_for_update().get(pk=order.pk)
                if not locked_order.chapa_paid_at:
                    locked_order.chapa_status = normalized_status
                    locked_order.chapa_reference = (
                        data.get("chapa_reference")
                        or chapa_reference
                    )
                    locked_order.save(
                        update_fields=[
                            "chapa_status",
                            "chapa_reference",
                            "updated_at",
                        ]
                    )
            return HttpResponse(status=200)
        logger.warning(
            "Chapa verification status did not confirm failure/cancel: "
            "order_id=%s status=%s",
            order.pk,
            data.get("status"),
        )
        return HttpResponse(status=200)

    if status != "SUCCESS":
        logger.warning(
            "Chapa verification status not successful: order_id=%s status=%s",
            order.pk,
            data.get("status"),
        )
        return HttpResponse(status=200)

    expected_cents = int(
        (order.order_total * Decimal("100")).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )

    try:
        verified_amount = int(data.get("amount"))
    except (TypeError, ValueError):
        return HttpResponse(status=200)

    try:
        verified_service_fee = int(data.get("service_fee"))
    except (TypeError, ValueError):
        logger.warning(
            "Chapa verification service fee missing: order_id=%s",
            order.pk,
        )
        return HttpResponse(status=200)

    expected_gross_cents = expected_cents + verified_service_fee
    if verified_service_fee < 0 or verified_amount != expected_gross_cents:
        logger.warning(
            "Chapa verification amount mismatch: order_id=%s gross=%s "
            "merchant=%s fee=%s",
            order.pk,
            verified_amount,
            expected_cents,
            verified_service_fee,
        )
        return HttpResponse(status=200)

    if data.get("currency") != settings.CHAPA_CURRENCY:
        logger.warning(
            "Chapa verification currency mismatch: order_id=%s verified=%s expected=%s",
            order.pk,
            data.get("currency"),
            settings.CHAPA_CURRENCY,
        )
        return HttpResponse(status=200)

    if data.get("merchant_reference") != order.chapa_tx_ref:
        logger.warning(
            "Chapa verification merchant reference mismatch: order_id=%s",
            order.pk,
        )
        return HttpResponse(status=200)

    if (
        is_v2_payment_success
        and data.get("chapa_reference") != chapa_reference
    ):
        logger.warning(
            "Chapa verification Chapa reference mismatch: order_id=%s",
            order.pk,
        )
        return HttpResponse(status=200)

    try:
        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(pk=order.pk)
            if not locked_order.chapa_paid_at:
                locked_order.chapa_reference = data["chapa_reference"]
                locked_order.chapa_status = "paid"
                locked_order.chapa_paid_at = timezone.now()
                locked_order.save(
                    update_fields=[
                        "chapa_reference",
                        "chapa_status",
                        "chapa_paid_at",
                        "updated_at",
                    ]
                )
    except DatabaseError as exc:
        logger.error(
            "Chapa payment confirmation failed: order_id=%s error=%s",
            order.pk,
            exc,
        )
        return HttpResponse(status=500)

    try:
        fulfill_paid_order(locked_order, data["chapa_reference"])
    except FulfillmentError as exc:
        logger.error(
            "Chapa fulfillment failed: order_id=%s error=%s",
            order.pk,
            exc,
        )
        return HttpResponse(status=500)

    logger.info(
        "Chapa payment marked paid: order_id=%s merchant_reference=%s",
        locked_order.pk,
        merchant_reference,
    )
    return HttpResponse(status=200)