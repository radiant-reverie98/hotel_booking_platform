import unittest
from unittest.mock import patch
from app.travel_agent import TravelTurn, Evidence, schedule_validate, LIVE_REQUEST, route_and_weather
from app.travel_providers import ProviderUnavailable, safe_public_url

class TravelEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.turn=TravelTurn({},None)
        self.turn.sources[1]={"title":"Visitor reviews for City Palace","url":"https://example.com/reviews",
            "content":"City Palace visitor reviews mentioned long queues.","topic":"reviews","place":"City Palace",
            "city":"Udaipur","checked_at":"2026-12-13T00:00:00+00:00"}

    def test_exact_excerpt(self):
        e=Evidence(source_id=1,excerpt="mentioned long queues")
        self.assertEqual(self.turn.evidence(e,{"reviews"},"City Palace","Udaipur")["excerpt"],e.excerpt)
        with self.assertRaises(ValueError):
            self.turn.evidence(Evidence(source_id=1,excerpt="Tickets cost INR 500"))
        with self.assertRaises(ValueError):self.turn.evidence(e,{"reviews"},"Lake Palace","Udaipur")
        with self.assertRaises(ValueError):self.turn.evidence(e,{"tickets"})

    def test_recommendation_needs_review_source(self):
        self.turn.sources[1]["topic"]="details"
        result=self.turn.tool("publish_recommendations",{"places":[{"place":"City Palace","city":"Udaipur",
                "review":{"source_id":1,"excerpt":"mentioned long queues"}}]})
        self.assertEqual(result["rejected"],1)
        self.assertEqual(result["places"],[])
        self.assertFalse(self.turn.cards)

    def test_context_does_not_override_booking(self):
        self.turn.tool("get_trip_context",{})
        self.assertFalse(self.turn.used)

    def test_missing_data(self):
        self.turn.used=True
        self.turn.sources.clear()
        text,card=self.turn.final()
        self.assertIn("couldn't verify",text)
        self.assertIsNone(card)

    def test_schedule_and_routes(self):
        a={"place":"A","city":"Udaipur","visit_date":"2027-01-01","start":"09:00:00","minutes":60}
        b={**a,"place":"B","start":"09:30:00"}
        with self.assertRaises(ValueError):schedule_validate([a,b])
        b["start"]="10:05:00"
        plan={"city":"Udaipur","mode":"drive","start_date":"2027-01-01","end_date":"2027-01-01","activities":[a,b]}
        with patch("app.travel_agent.providers.route",return_value={"duration_minutes":20}),patch("app.travel_agent.providers.weather",side_effect=ProviderUnavailable("Forecast unavailable")):
            result=route_and_weather(plan)
        self.assertFalse(result["activities"][1]["travel_from_previous"]["fits"])
        self.assertEqual(result["schedule_status"],"needs_review")
        self.assertIn("error",result["weather"])

    def test_public_links(self):
        for url in ("javascript:alert(1)","http://127.0.0.1","http://example.com@localhost","http://test.local"):
            self.assertFalse(safe_public_url(url))
        self.assertTrue(safe_public_url("https://example.com/attractions"))
        self.assertTrue(LIVE_REQUEST.search("What is the price of ticket?"))
