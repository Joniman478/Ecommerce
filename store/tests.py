from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Account
from category.models import category
from orders.models import Order
from store.models import Product, Review


@override_settings(ALLOWED_HOSTS=["localhost"])
class ReviewAndDashboardTests(TestCase):
    def setUp(self):
        self.user = Account.objects.create_user(
            first_name="Test",
            last_name="User",
            username="review-user",
            email="review@example.com",
            password="password",
        )
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.category = category.objects.create(
            category_name="Test Category",
            slug="test-category",
        )
        self.product = Product.objects.create(
            product_name="Review Product",
            slug="review-product",
            price=10,
            product_image="test.jpg",
            stock=5,
            is_available=True,
            category=self.category,
        )
        self.order = Order.objects.create(
            user=self.user,
            order_number="TEST-DASHBOARD",
            chapa_tx_ref="test-merchant-reference",
            chapa_reference="test-chapa-reference",
            chapa_status="paid",
            chapa_paid_at=timezone.now(),
            first_name="Test",
            last_name="User",
            phone="0912345678",
            email="review@example.com",
            address_line_1="Test",
            country="ET",
            state="Addis",
            city="Addis",
            order_total=Decimal("10.00"),
            tax=Decimal("0.00"),
            status="Accepted",
            ip="127.0.0.1",
            is_ordered=True,
        )

    def test_authenticated_user_can_create_and_update_review(self):
        self.client.force_login(self.user)
        url = f"/store/review/{self.product.pk}/"

        response = self.client.post(
            url,
            {"rating": "5", "comment": "Excellent product"},
            HTTP_HOST="localhost",
        )
        review = Review.objects.get(product=self.product, user=self.user)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.comment, "Excellent product")

        response = self.client.post(
            url,
            {"rating": "3", "comment": "Updated review"},
            HTTP_HOST="localhost",
        )
        review.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(review.rating, 3)
        self.assertEqual(review.comment, "Updated review")
        self.assertEqual(Review.objects.count(), 1)

    def test_dashboard_shows_real_order(self):
        self.client.force_login(self.user)
        response = self.client.get(
            "/accounts/dashboard/",
            HTTP_HOST="localhost",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TEST-DASHBOARD")
        self.assertContains(response, "Paid orders:")
        self.assertContains(response, "Fulfilled orders:")

# Create your tests here.
