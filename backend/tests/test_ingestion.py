from unittest.mock import patch
from test_partners import TestPartners
from app.database import SessionLocal
from app.models import User, Conversation, ChatMessage, TravelMemory, IngestionRecord
from app.ingestion import reconcile
from app import ai_provider

class IngestionTest(TestPartners):
    def test_memory_reconcile_idempotency_retry_and_consent(self):
        with SessionLocal.begin() as db:
            u=User(clerk_id="user_ingestion")
            db.add(u);db.flush()
            db.add(TravelMemory(user_id=u.id,enabled=True,preferences=""))
            c=Conversation(user_id=u.id,title="Trip",workspace="{}")
            db.add(c);db.flush()
            m=ChatMessage(conversation_id=c.id,role="user",content="Quiet hotel")
            db.add(m);db.flush()
            mid,uid=m.id,u.id
        with patch.object(ai_provider,"ensure_collection",return_value=False),patch.object(ai_provider,"embeddings",return_value=[[0.1,0.2]]) as embed,patch.object(ai_provider,"vector_request") as vector:
            vector.side_effect=RuntimeError("unavailable")
            with self.assertRaises(RuntimeError): reconcile("memory")
            with SessionLocal() as db:
                self.assertIsNone(db.get(IngestionRecord,(ai_provider.collection(),mid)))
            vector.side_effect=None
            self.assertEqual(reconcile("memory")["upserted"],1)
            self.assertEqual(reconcile("memory")["upserted"],0)
            self.assertEqual(embed.call_count,2)
            with SessionLocal.begin() as db:
                db.get(TravelMemory,uid).enabled=False
            self.assertEqual(reconcile("memory")["deleted"],1)
            self.assertEqual(vector.call_args.args[1],{"points":[mid]})
            with SessionLocal() as db:
                self.assertIsNone(db.get(IngestionRecord,(ai_provider.collection(),mid)))
