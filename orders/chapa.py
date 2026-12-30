from urllib.parse import quote

import uuid
import requests
from django.conf import settings

def generate_tx_ref(order_number):
    return f"chapa-{order_number}-{uuid.uuid4().hex}"

class ChapaError(Exception):
    pass

class ChapaClient:
    def __init__(self):
        self.base_url = settings.CHAPA_BASE_URL.rstrip("/")
        self.secret = settings.CHAPA_PRIVATE_KEY

        if not self.secret:
            raise ChapaError("CHAPA_PRIVATE_KEY is not configured")

    def request(self, method, path, payload=None, idempotency_key=None):
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            headers={
                                "Authorization": f"Bearer {self.secret}",
                                "Accept": "application/json",
                                "Content-Type": "application/json",
                                }
            if idempotency_key:
                headers["Idempotency-key"] = idempotency_key
            response = requests.request(
                method,
                url,
                headers=headers,
                json=payload,
                timeout=15
            )
        except requests.RequestException as exc:
            raise ChapaError("Unable to reach Chapa") from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise ChapaError(f"Chapa returned an invalid response{response.status_code}") from exc

        if not response.ok:
            message = data.get("message", "Chapa request failed")
            raise ChapaError(f"Chapa request failed({response.status_code}): {message}")

        return data

    def initialize(self, payload, idempotency_key=None):
        return self.request("POST", "payments/hosted", payload, idempotency_key=idempotency_key)

    def verify(self, tx_ref):
        encoded_tx_ref = quote(tx_ref, safe="")
        return self.request("GET", f"transaction/verify/{encoded_tx_ref}")

    def verify_payment(self, payment_reference):
        encoded_reference = quote(payment_reference, safe="")
        return self.request(
            "GET", f"payments/{encoded_reference}/verify",
        )
        