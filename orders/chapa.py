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
        self.secret = settings.CHAPA_SECRET_KEY

        if not self.secret:
            raise ChapaError("CHAPA_SECRET_KEY is not configured")

    def request(self, method, path, payload=None):
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            response = requests.request(
                method,
                url,
                headers={
                    "Authorization": f"Bearer {self.secret}",
                    "Accept": "application/json",
                },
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

    def initialize(self, payload):
        return self.request("POST", "transaction/initialize", payload)

    def verify(self, tx_ref):
        encoded_tx_ref = quote(tx_ref, safe="")
        return self.request("GET", f"transaction/verify/{encoded_tx_ref}")
    