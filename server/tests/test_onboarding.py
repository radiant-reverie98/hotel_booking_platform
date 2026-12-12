import os
import tempfile
import time
import unittest
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from server import main


class PartnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.issuer = "https://test.clerk.accounts.dev"
        self.origin = "http://localhost:5173"
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.config = patch.multiple(main, DB_PATH=os.path.join(self.temp.name, "test.db"), ISSUER=self.issuer, ORIGINS=[self.origin])
        self.config.start()
        self.key_source = patch.object(main, "jwks_client")
        self.key_source.start().return_value.get_signing_key_from_jwt.return_value.key = self.key.public_key()
        self.client = TestClient(main.app)
        self.url = "/api/partners/onboarding/me"

    def tearDown(self):
        self.client.close()
        self.key_source.stop()
        self.config.stop()
        self.temp.cleanup()

    def headers(self, user="user_1", **claims):
        now = int(time.time())
        payload = dict(sub=user, sid="sess_test", iss=self.issuer, azp=self.origin, exp=now+60, iat=now, nbf=now-1)
        payload.update(claims)
        return {"Authorization": "Bearer " + jwt.encode(payload, self.key, algorithm="RS256")}

    def test_authentication_and_isolation(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        for invalid in [dict(azp="http://evil.test"), dict(exp=1), dict(iss="https://other.test"), dict(sts="pending")]:
            self.assertEqual(self.client.get(self.url, headers=self.headers(**invalid)).status_code, 401)
        self.assertEqual(self.client.put(self.url, headers=self.headers(), json={"property_name":"Hotel A"}).status_code, 200)
        self.assertEqual(self.client.get(self.url, headers=self.headers("user_2")).json(), None)
        self.assertEqual(self.client.put(self.url, headers=self.headers(), json={"status":"approved"}).status_code, 422)

    def test_draft_and_submission(self):
        headers = self.headers()
        self.assertEqual(self.client.post(self.url+"/submit", headers=headers).status_code, 404)
        self.assertEqual(self.client.put(self.url, headers=headers, json={"property_name":"Hotel A"}).json()["status"], "draft")
        self.assertEqual(self.client.post(self.url+"/submit", headers=headers).status_code, 422)
        payload = dict(contact_name="Test Owner", contact_email="owner@example.com", contact_phone="+919876543210", business_name="Sample Ltd", property_name="Sample Hotel", property_type="hotel", address="1 Main Street", city="Jaipur", state="Rajasthan", country="India", room_count=10, confirmed=True)
        saved = self.client.put(self.url, headers=headers, json=payload).json()
        submitted = self.client.post(self.url+"/submit", headers=headers).json()
        self.assertEqual(submitted["status"], "submitted")
        self.assertEqual(saved["id"], submitted["id"])
        self.assertEqual(self.client.post(self.url+"/submit", headers=headers).json(), submitted)
        self.assertEqual(self.client.get(self.url, headers=headers).json(), submitted)
        self.assertEqual(self.client.put(self.url, headers=headers, json=payload).status_code, 409)


if __name__ == "__main__":
    unittest.main()
