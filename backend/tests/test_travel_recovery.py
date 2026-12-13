import json
import unittest
from unittest.mock import patch,MagicMock
from app.travel_agent import TravelTurn, Evidence, PlaceQuery, MAX_SEARCHES
from app import travel_providers as p
from datetime import date

def row(url,content,title="City Palace Udaipur"):
    return {"url":url,"title":title,"content":content}

class RecoveryTests(unittest.TestCase):
    def test_retries_and_recovery_without_publish(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",side_effect=[[],[row("https://tourism.gov.in/palace","City Palace Udaipur admission ticket price ₹300 per person.")]]) as search,patch.object(p,"tinyfish_extract",side_effect=p.ProviderUnavailable("Page blocked")):
            result=turn.tool("get_ticket_prices",{"place":"City Palace","city":"Udaipur"})
        self.assertEqual(search.call_count,2)
        self.assertTrue(result["sources"])
        text,card=turn.final()
        self.assertIn("₹300",text)
        self.assertIn("City Palace",text)
        self.assertEqual(card["cards"][0]["kind"],"travel_facts")

    def test_rank_government_before_lower_ranked_source(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",return_value=[row("https://blog.example/palace","City Palace Udaipur ticket price ₹400"),row("https://tourism.gov.in/palace","City Palace Udaipur ticket price ₹300")]):
            ids=turn.collect("palace tickets","tickets","City Palace","Udaipur")
        self.assertEqual(turn.sources[ids[0]]["url"],"https://tourism.gov.in/palace")

    def test_fetch_retains_snippet_and_rejects_invented_excerpt(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",return_value=[row("https://example.com/p","City Palace Udaipur visitor reviews mentioned long queues.")]),patch.object(p,"tinyfish_extract",return_value=[{"url":"https://example.com/p","raw_content":"City Palace Udaipur visitor reviews mention beautiful architecture."}]):
            ids=turn.collect("reviews","reviews","City Palace","Udaipur")
            turn.extract(ids,"reviews")
        self.assertEqual(turn.evidence(Evidence(source_id=ids[0],excerpt="mentioned long queues"))["excerpt"],"mentioned long queues")
        with self.assertRaises(ValueError):turn.evidence(Evidence(source_id=ids[0],excerpt="costs ₹700"))

    def test_partial_publishing_and_merge(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",return_value=[row("https://example.com/p","City Palace Udaipur ticket price ₹300 per person.")]):
            ids=turn.collect("price","tickets","City Palace","Udaipur")
        result=turn.tool("publish_facts",{"facts":[{"source_id":ids[0],"excerpt":"ticket price ₹300 per person"},{"source_id":ids[0],"excerpt":"ticket price ₹700"}]})
        self.assertEqual(len(result["facts"]),1)
        self.assertEqual(result["rejected"],1)
        text,card=turn.final()
        self.assertIn("₹300",text)
        self.assertNotIn("₹700",text)

    def test_quota_stops_retries(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",side_effect=p.ProviderUnavailable("TinyFish research limit reached; try again later.")) as search:
            turn.researched(PlaceQuery(place="City Palace",city="Udaipur"),"tickets")
            turn.researched(PlaceQuery(place="Jag Mandir",city="Udaipur"),"reviews")
        self.assertEqual(search.call_count,1)

    def test_no_wrong_place_or_discovery_verification(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",return_value=[row("https://example.com/p","City Palace Jaipur ticket price ₹300",title="City Palace Jaipur")]):
            self.assertEqual(turn.collect("price","tickets","City Palace","Udaipur"),[])
        with patch.object(p,"tinyfish_search",return_value=[row("https://example.com/p","City Palace Udaipur ticket price ₹300")]):
            turn.collect("discover","discovery",city="Udaipur")
        text,card=turn.final()
        self.assertEqual(card["cards"][0]["kind"],"travel_sources")
        self.assertNotIn("₹300",text)

    def test_search_budget(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",return_value=[]) as search:
            for i in range(MAX_SEARCHES+5):turn.collect(str(i),"discovery",city="Udaipur")
        self.assertEqual(search.call_count,MAX_SEARCHES)

    def test_cache_timestamp_and_no_error_caching(self):
        p.clear_research_cache()
        self.addCleanup(p.clear_research_cache)
        response=MagicMock()
        response.read.return_value=json.dumps({"results":[{"url":"https://example.com"}]}).encode()
        with patch.object(p,"build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value=response
            u="https://api.search.tinyfish.ai?query=public"
            first=p.json_http(u,headers={"X-API-Key":"dummy"})
            second=p.json_http(u,headers={"X-API-Key":"dummy"})
            self.assertEqual(first["_retrieved_at"],second["_retrieved_at"])
            self.assertEqual(opener.call_count,1)
            second["results"].clear()
            self.assertTrue(p.json_http(u,headers={"X-API-Key":"dummy"})["results"])
            self.assertEqual(opener.call_count,1)
            p.json_http(u,headers={"X-API-Key":"different"})
            self.assertEqual(opener.call_count,2)
            response.read.return_value=b'{"results":[],"errors":["blocked"]}'
            p.json_http(u+"2");p.json_http(u+"2")
            self.assertEqual(opener.call_count,4)

    def test_conflicting_source_preserved_after_publish(self):
        turn=TravelTurn({},None)
        with patch.object(p,"tinyfish_search",return_value=[
            row("https://example.com/a","City Palace Udaipur ticket price ₹300 per person."),
            row("https://example.com/b","City Palace Udaipur ticket price ₹500 per person.")]):
            ids=turn.collect("price","tickets","City Palace","Udaipur")
        turn.tool("publish_facts",{"facts":[{"source_id":ids[0],"excerpt":"ticket price ₹300 per person"}]})
        text,card=turn.final()
        self.assertIn("₹300",text)
        self.assertIn("₹500",text)
        self.assertIn("Another source reports",text)
        self.assertEqual(len(card["cards"][0]["facts"]),2)
