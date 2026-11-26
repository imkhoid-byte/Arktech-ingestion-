"""Run ClaudeExtractor through the real Anthropic SDK with a mocked HTTP transport.

The stub-client tests check our logic; this one checks that the SDK accepts our
arguments and that the JSON on the wire is what the Messages API expects, and
that a structured-output response parses back into an `Extraction`.
"""

import json

import anthropic
import httpx2

from arktech_ingest.extract import ClaudeExtractor
from arktech_ingest.models import RawDocument

FIELDS = {
    "doc_type": "invoice",
    "title": "Invoice INV-30254",
    "summary": "September linehaul invoice.",
    "parties": ["Polar Route Carriers Inc."],
    "dates": [{"label": "issue date", "date": "2026-09-01"}],
    "amounts": [{"label": "total", "amount": 53980.15, "currency": "USD"}],
    "action_items": [],
}


def test_wire_format_and_parsing():
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200,
            json={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": json.dumps(FIELDS)}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 900, "output_tokens": 120},
            },
        )

    client = anthropic.Anthropic(
        api_key="test-key",
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    doc = RawDocument("inv.csv", "invoice_id: INV-30254", "text/csv")
    result = ClaudeExtractor(client=client).extract(doc)

    assert result.amounts[0].amount == 53980.15
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/v1/messages"
    assert "server-side-fallback-2026-07-01" in seen[0].headers["anthropic-beta"]
    assert body["model"] == "claude-opus-5-5"
    assert body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"
    schema = body["output_config"]["format"]["schema"]
    assert set(schema["required"]) == set(FIELDS)
