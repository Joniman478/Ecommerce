from decimal import Decimal

from django.db import transaction

from carts.models import CartItem
from store.models import Product, Variation
from .models import Order, OrderProduct, Payment


class FulfillmentError(Exception):
    pass


def _variation_signature(variation_data):
    return sorted(
        (
            str(item.get("category", "")),
            str(item.get("value", "")),
        )
        for item in variation_data
    )


def _cart_variation_signature(cart_item):
    return sorted(
        (
            variation.variation_category,
            variation.variation_value,
        )
        for variation in cart_item.variation.all()
    )


@transaction.atomic
def fulfill_paid_order(order, chapa_reference):
    locked_order = (
        Order.objects
        .select_for_update()
        .select_related("user", "payment")
        .get(pk=order.pk)
    )

    if locked_order.is_ordered:
        return

    if not locked_order.chapa_paid_at:
        raise FulfillmentError("Paid timestamp is missing")

    if locked_order.user_id is None:
        raise FulfillmentError("Order user is missing")

    payment, _ = Payment.objects.get_or_create(
        payment_id=chapa_reference,
        defaults={
            "user": locked_order.user,
            "payment_method": "Chapa",
            "amount_payed": locked_order.order_total,
            "status": "paid",
        },
    )
    if (
        payment.user_id != locked_order.user_id
        or payment.amount_payed != locked_order.order_total
        or payment.payment_method != "Chapa"
        or payment.status != "paid"
    ):
        raise FulfillmentError("Existing payment does not match order")

    snapshots = list(
        locked_order.item_snapshots
        .select_related("product")
        .order_by("pk")
    )
    if not snapshots:
        raise FulfillmentError("Order has no cart snapshot")

    for snapshot in snapshots:
        if snapshot.product_id is None:
            raise FulfillmentError("Snapshot product no longer exists")
        product = (
            Product.objects
            .select_for_update()
            .get(pk=snapshot.product_id)
        )
        if not product.is_available:
            raise FulfillmentError(f"{product.product_name} is unavailable")
        if snapshot.quantity > product.stock:
            raise FulfillmentError(f"Not enough stock for {product.product_name}")

    for snapshot in snapshots:
        product = (
            Product.objects
            .select_for_update()
            .get(pk=snapshot.product_id)
        )
        product.stock -= snapshot.quantity
        product.save(update_fields=["stock", "modified_date"])

        variation_data = snapshot.variation_data or []
        color = next(
            (
                item.get("value", "")
                for item in variation_data
                if item.get("category") == "color"
            ),
            "",
        )
        size = next(
            (
                item.get("value", "")
                for item in variation_data
                if item.get("category") == "size"
            ),
            "",
        )

        order_product = OrderProduct.objects.create(
            order=locked_order,
            payment=payment,
            user=locked_order.user,
            product=product,
            variation=None,
            color=color,
            size=size,
            quantity=snapshot.quantity,
            product_price=Decimal(str(snapshot.product_price)),
            ordered=True,
        )
        variation_ids = [
            item.get("id")
            for item in variation_data
            if item.get("id")
        ]
        selected_variations = Variation.objects.filter(
            pk__in=variation_ids,
            product=product,
        )
        order_product.variations.set(selected_variations)

    for snapshot in snapshots:
        cart_item = CartItem.objects.filter(
            pk=snapshot.cart_item_id,
            user=locked_order.user,
        ).select_related("product").first()
        if (
            cart_item
            and cart_item.product_id == snapshot.product_id
            and cart_item.Quantity == snapshot.quantity
            and _cart_variation_signature(cart_item)
            == _variation_signature(snapshot.variation_data or [])
        ):
            cart_item.delete()

    locked_order.payment = payment
    locked_order.is_ordered = True
    locked_order.status = "Accepted"
    locked_order.save(
        update_fields=[
            "payment",
            "is_ordered",
            "status",
            "updated_at",
        ]
    )
