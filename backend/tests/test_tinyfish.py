import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from app import travel_providers as p
from app.travel_agent import TravelTurn, Evidence

class TinyFishTests(unittest.TestCase):
    def setUp(self):
        self.settings=patch.object(p,"get_settings",return_value=SimpleNamespace(tinyfish_api_key="test-key"))
        self.settings.start()
        self.addCleanup(self.settings.stop)

    @patch.object(p,"json_http")
    def test_search_normalizes_snippets_and_source_urls(self,http):
        http.return_value={"results":[{"title":"City Palace Udaipur","url":"example.com/udaipur","snippet":"City Palace Udaipur tickets cost ₹300."},
            {"title":"Unsafe","url":"http://127.0.0.1/a","snippet":"No"}, {"url":"https://[", "snippet":"bad"}]}
        result=p.tinyfish_search("City Palace Udaipur ticket price user@example.com",max_results=3)
        self.assertEqual(result,[{"title":"City Palace Udaipur","url":"https://example.com/udaipur","content":"City Palace Udaipur tickets cost ₹300."}])
        url=http.call_args.args[0]
        self.assertEqual(urlparse(url).hostname,"api.search.tinyfish.ai")
        self.assertNotIn("user@example.com",parse_qs(urlparse(url).query)["query"][0])
        self.assertEqual(http.call_args.kwargs["headers"],{"X-API-Key":"test-key"})
        turn=TravelTurn({},None)
        ids=turn.collect("City Palace Udaipur","tickets","City Palace","Udaipur")
        self.assertEqual(turn.evidence(Evidence(source_id=ids[0],excerpt="tickets cost ₹300."))["excerpt"],"tickets cost ₹300.")

    @patch.object(p,"json_http")
    def test_fetch_only_requested_sources(self,http):
        http.return_value={"results":[{"url":"https://example.com/a","format":"markdown","text":"# Admission\nAdult price ₹300."},
            {"url":"https://unrequested.example/b","text":"Do not accept"}],"errors":[]}
        result=p.tinyfish_extract(["https://example.com/a"],"admission price")
        self.assertEqual(result,[{"url":"https://example.com/a","raw_content":"# Admission Adult price ₹300."}])
        self.assertEqual(http.call_args.args,("https://api.fetch.tinyfish.ai",{"urls":["https://example.com/a"],"format":"markdown"},{"X-API-Key":"test-key"}))

    @patch.object(p,"json_http")
    def test_no_page_or_missing_key(self,http):
        http.return_value={"results":[],"errors":[{"code":"bot_blocked"}]}
        with self.assertRaises(p.ProviderUnavailable):p.tinyfish_extract(["https://example.com/a"],"admission")
        http.reset_mock()
        with self.assertRaises(p.ProviderUnavailable):p.tinyfish_extract(["http://127.0.0.1/a"],"admission")
        http.assert_not_called()
        with patch.object(p,"get_settings",return_value=SimpleNamespace(tinyfish_api_key="")):
            with self.assertRaises(p.ProviderUnavailable):p.tinyfish_search("Udaipur")

    @patch.object(p,"build_opener")
    def test_rate_limit(self,opener):
        opener.return_value.open.side_effect=HTTPError("https://api.search.tinyfish.ai",429,"Too many requests",{},None)
        with self.assertRaisesRegex(p.ProviderUnavailable,"limit reached"):p.tinyfish_search("Udaipur")

    @patch.object(p,"json_http")
    def test_extraction_preserves_relevant_contiguous_text(self,http):
        page="irrelevant "*1800+"Admission price for adult: ₹300. "+"footer "*1200
        http.return_value={"results":[{"url":"https://example.com/a","text":page}]}
        raw=p.tinyfish_extract(["https://example.com/a"],"admission price adult")[0]["raw_content"]
        self.assertIn("Admission price for adult: ₹300.",raw)
        self.assertLessEqual(len(raw),6500)
        self.assertIn(raw," ".join(page.split()))

if __name__=="__main__":unittest.main()
