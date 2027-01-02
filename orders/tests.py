import hashlib
import hmac
import json
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Account
from carts.models import CartItem
from category.models import category
from orders.models import Order, OrderItemSnapshot, OrderProduct, Payment
from orders.services import fulfill_paid_order
from orders.views import chapa_signature_is_valid
from store.models import Product, Variation


@override_settings(
    CHAPA_WEBHOOK_SECRET="test-webhook-secret",
    ALLOWED_HOSTS=["localhost"],
)
class ChapaWebhookTests(TestCase):
    def setUp(self):
        self.user = Account.objects.create_user(
            first_name="Test",
            last_name="User",
            username="test-user",
            email="test@example.com",
            password="password",
        )
        self.order = Order.objects.create(
            user=self.user,
            order_number="TEST-ORDER",
            chapa_tx_ref="test-merchant-reference",
            first_name="Test",
            last_name="User",
            phone="0912345678",
            email="test@example.com",
            address_line_1="Test",
            country="ET",
            state="Addis",
            city="Addis",
            order_total=Decimal("10.00"),
            tax=Decimal("0.00"),
            status="New",
            ip="127.0.0.1",
        )

    def test_signature_accepts_hex_and_sha256_prefix(self):
        body = b'{"event":"payment.success"}'
        signature = hmac.new(
            b"test-webhook-secret",
            body,
            hashlib.sha256,
        ).hexdigest()

        self.assertTrue(chapa_signature_is_valid(body, signature))
        self.assertTrue(chapa_signature_is_valid(body, f"sha256={signature}"))
        self.assertFalse(chapa_signature_is_valid(body, "0" * 64))

    @patch("orders.views.ChapaClient.verify_payment")
    def test_failed_webhook_sets_failed_status(self, verify_payment):
        verify_payment.return_value = {
            "data": {
                "status": "FAILED",
                "chapa_reference": "test-chapa-reference",
            }
        }
        payload = json.dumps({
            "webhook_type": "payment",
            "event": "payment.failed",
            "status": "failed",
            "merchant_reference": "test-merchant-reference",
            "chapa_reference": "test-chapa-reference",
        }).encode()
        signature = hmac.new(
            b"test-webhook-secret",
            payload,
            hashlib.sha256,
        ).hexdigest()

        response = self.client.post(
            "/orders/chapa/callback/",
            data=payload,
            content_type="application/json",
            HTTP_HOST="localhost",
            HTTP_X_CHAPA_SIGNATURE=signature,
        )

        self.order.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.order.chapa_status, "failed")
        self.assertEqual(
            self.order.chapa_reference,
            "test-chapa-reference",
        )


@override_settings(ALLOWED_HOSTS=["localhost"])
class FulfillmentTests(TestCase):
    def setUp(self):
        self.user = Account.objects.create_user(
            first_name="Test",
            last_name="User",
            username="fulfill-user",
            email="fulfill@example.com",
            password="password",
        )
        self.category = category.objects.create(
            category_name="Test Category",
            slug="test-category",
        )
        self.product = Product.objects.create(
            product_name="Test Product",
            slug="test-product",
            price=10,
            product_image="test.jpg",
            stock=5,
            is_available=True,
            category=self.category,
        )
        self.variation = Variation.objects.create(
            product=self.product,
            variation_category="color",
            variation_value="Red",
            is_active=True,
        )
        self.order = Order.objects.create(
            user=self.user,
            order_number="TEST-FULFILL",
            chapa_tx_ref="test-merchant-reference",
            chapa_reference="test-chapa-reference",
            chapa_status="paid",
            chapa_paid_at=timezone.now(),
            first_name="Test",
            last_name="User",
            phone="0912345678",
            email="fulfill@example.com",
            address_line_1="Test",
            country="ET",
            state="Addis",
            city="Addis",
            order_total=Decimal("10.00"),
            tax=Decimal("0.00"),
            status="New",
            ip="127.0.0.1",
        )
        self.cart_item = CartItem.objects.create(
            user=self.user,
            product=self.product,
            Quantity=1,
            is_active=True,
        )
        self.cart_item.variation.add(self.variation)
        OrderItemSnapshot.objects.create(
            order=self.order,
            cart_item_id=self.cart_item.pk,
            product=self.product,
            product_name=self.product.product_name,
            product_price=Decimal("10.00"),
            quantity=1,
            variation_data=[
                {
                    "id": self.variation.pk,
                    "category": "color",
                    "value": "Red",
                }
            ],
        )

    def test_fulfillment_is_idempotent_and_preserves_variation(self):
        fulfill_paid_order(self.order, "test-chapa-reference")
        fulfill_paid_order(self.order, "test-chapa-reference")

        self.order.refresh_from_db()
        self.product.refresh_from_db()
        order_product = OrderProduct.objects.get(order=self.order)

        self.assertTrue(self.order.is_ordered)
        self.assertEqual(self.order.status, "Accepted")
        self.assertEqual(self.product.stock, 4)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(OrderProduct.objects.count(), 1)
        self.assertFalse(CartItem.objects.filter(pk=self.cart_item.pk).exists())
        self.assertEqual(order_product.color, "Red")
        self.assertTrue(
            order_product.variations.filter(pk=self.variation.pk).exists()
        )

    @patch("orders.views.ChapaClient.verify_payment")
    def test_status_reconciliation_recovers_lost_webhook(self, verify_payment):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.order.chapa_paid_at = None
        self.order.chapa_reference = None
        self.order.chapa_status = "initialized"
        self.order.save(
            update_fields=[
                "chapa_paid_at",
                "chapa_reference",
                "chapa_status",
            ]
        )
        verify_payment.return_value = {
            "data": {
                "status": "SUCCESS",
                "amount": 1000,
                "service_fee": 0,
                "currency": "ETB",
                "merchant_reference": "test-merchant-reference",
                "chapa_reference": "test-chapa-reference",
            }
        }
        self.client.force_login(self.user)

        response = self.client.get(
            f"/orders/chapa/status/{self.order.pk}/",
            HTTP_HOST="localhost",
        )

        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["paid"])
        self.assertTrue(response.json()["fulfilled"])
        self.assertTrue(self.order.chapa_paid_at)
        self.assertTrue(self.order.is_ordered)
        self.assertEqual(self.product.stock, 4)
