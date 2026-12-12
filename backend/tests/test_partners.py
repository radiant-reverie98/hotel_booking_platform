import os
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

# Isolated test database; never load or mutate the developer's MySQL DB.
_TEMP = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TEMP.name, "test.db")
os.environ["CLERK_ISSUER"] = "https://example.clerk.accounts.dev"
os.environ["CLERK_AUTHORIZED_PARTIES"] = '["http://localhost:5173"]'

from fastapi.testclient import TestClient
from app import auth
from app.database import Base, engine, SessionLocal
from app.main import app
from app.models import User


class TestPartners(unittest.TestCase):
    def setUp(self):
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.jwks = patch.object(auth, "jwks_client")
        self.jwks.start().return_value.get_signing_key_from_jwt.return_value.key = self.key.public_key()
        self.client = TestClient(app)
        self.url = "/api/partners/onboarding/me"
        with SessionLocal() as db:
            db.add(User(clerk_id="user_admin", is_admin=True))
            db.commit()

    def tearDown(self):
        self.client.close()
        self.jwks.stop()

    def headers(self, user, **overrides):
        now = int(time.time())
        claims = dict(sub=user, sid="sess_test", iss="https://example.clerk.accounts.dev",
                      azp="http://localhost:5173", iat=now, nbf=now-1, exp=now+120)
        claims.update(overrides)
        return {"Authorization": "Bearer " + jwt.encode(claims, self.key, algorithm="RS256")}

    def submit(self, user):
        h = self.headers(user)
        payload = dict(name="Test Partner", email="owner@example.test", phone="+919876543210",
                       business="Test Hotels", country="India", address="Test road", city="Jaipur",
                       state="Rajasthan", postal="302001", identity="Passport",
                       businessProof="Authorization letter", authority=True, consent=True)
        self.assertEqual(self.client.put(self.url, headers=h, json=payload).status_code, 200)
        response = self.client.post(self.url+"/submit", headers=h)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_approval_and_access(self):
        h = self.headers("user_owner")
        admin = self.headers("user_admin")
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.get(self.url, headers=self.headers("user_owner", azp="http://evil.test")).status_code, 401)
        self.assertEqual(self.client.put(self.url, headers=h, json={"name":"Draft"}).json()["status"], "draft")
        self.assertIsNone(self.client.get(self.url, headers=self.headers("user_other")).json())
        self.assertEqual(self.client.post(self.url+"/submit", headers=h).status_code, 422)
        self.assertEqual(self.client.put(self.url, headers=h, json={"status":"approved"}).status_code, 422)
        pending = self.submit("user_owner")
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(self.client.post(self.url+"/submit", headers=h).json()["id"], pending["id"])
        self.assertEqual(self.client.put(self.url, headers=h, json={}).status_code, 409)
        self.assertEqual(self.client.get("/api/partner/access", headers=h).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/partners", headers=h).status_code, 403)
        path = f"/api/admin/partners/{pending['id']}/decision"
        decision = {"status":"approved", "reason":"Verified externally"}
        self.assertEqual(self.client.post(path, headers=h, json=decision).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/partners", headers=admin).json()[0]["id"], pending["id"])
        self.assertEqual(self.client.post(path, headers=admin, json=decision).json()["status"], "approved")
        self.assertEqual(self.client.get("/api/partner/access", headers=h).status_code, 200)
        self.assertEqual(self.client.post(path, headers=admin, json=decision).status_code, 409)
        self.assertEqual(self.client.get("/api/admin/partner-audit", headers=admin).json()[0]["reason"], decision["reason"])

    def test_rejection_and_self_review(self):
        rejected = self.submit("user_rejected")
        admin = self.headers("user_admin")
        response = self.client.post(f"/api/admin/partners/{rejected['id']}/decision", headers=admin,
                                    json={"status":"rejected","reason":"Proof missing"})
        self.assertEqual(response.json()["review_reason"], "Proof missing")
        self.assertEqual(self.client.get("/api/partner/access", headers=self.headers("user_rejected")).status_code, 403)
        own = self.submit("user_admin")
        self.assertEqual(self.client.post(f"/api/admin/partners/{own['id']}/decision", headers=admin,
                                        json={"status":"approved","reason":"Self"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
