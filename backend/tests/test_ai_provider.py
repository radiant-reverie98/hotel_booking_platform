import unittest
from types import SimpleNamespace
from unittest.mock import patch
from test_partners import TestPartners
from app import ai_provider

class GroqAdapterTest(unittest.TestCase):
    def test_chat_without_tools(self):
        msg=SimpleNamespace(content="Hello",tool_calls=None)
        with patch("groq.Groq") as sdk:
            create=sdk.return_value.chat.completions.create
            create.return_value=SimpleNamespace(choices=[SimpleNamespace(message=msg)])
            self.assertEqual(ai_provider.chat([{"role":"user","content":"Hello"}],[])["content"],"Hello")
            self.assertNotIn("tools",create.call_args.kwargs)

    def test_tool_call_normalization(self):
        call=SimpleNamespace(id="call1",function=SimpleNamespace(name="search_hotels",arguments='{"city":"Jaipur"}'))
        msg=SimpleNamespace(content=None,tool_calls=[call])
        with patch("groq.Groq") as sdk:
            create=sdk.return_value.chat.completions.create
            create.return_value=SimpleNamespace(choices=[SimpleNamespace(message=msg)])
            tools=[{"type":"function","function":{"name":"search_hotels"}}]
            result=ai_provider.chat([{"role":"user","content":"Jaipur"}],tools)
            self.assertEqual(result["tool_calls"][0]["function"]["arguments"],'{"city":"Jaipur"}')
            self.assertFalse(create.call_args.kwargs["parallel_tool_calls"])
