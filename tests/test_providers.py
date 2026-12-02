"""Request building and reply parsing, offline: nothing here calls an API."""

from extraction_evals.providers import MODELS, Request, parse_reply
from extraction_evals.providers.claude import build_params
from extraction_evals.providers.gemini import _retry_after, build_request
from extraction_evals.schema import EXTRACTION_SCHEMA


def request(**changes) -> Request:
    values = dict(document="0001", pdf=b"%PDF fake", mode="pdf", prompt="Extract.", structured=True)
    values.update(changes)
    return Request(**values)


def test_claude_gets_the_pdf_as_a_document_and_the_schema_as_structured_output():
    params = build_params(MODELS["haiku"], request())
    content = params["messages"][0]["content"]
    assert content[0]["type"] == "document" and content[0]["source"]["media_type"] == "application/pdf"
    assert params["output_config"]["format"] == {"type": "json_schema", "schema": EXTRACTION_SCHEMA}
    assert params["thinking"] == {"type": "disabled"}


def test_opus_keeps_its_effort_setting_alongside_the_schema():
    params = build_params(MODELS["opus"], request())
    assert params["output_config"]["effort"] == "low" and "format" in params["output_config"]
    assert "thinking" not in params


def test_unstructured_requests_carry_no_schema_and_text_mode_sends_text():
    assert "output_config" not in build_params(MODELS["haiku"], request(structured=False))
    params = build_params(MODELS["haiku"], request(mode="text", text="Invoice No. 123"))
    assert params["messages"][0]["content"][0] == {
        "type": "text",
        "text": "<document>\nInvoice No. 123\n</document>\n\nExtract.",
    }


def test_gemini_gets_the_pdf_inline_and_the_schema():
    contents, config = build_request(MODELS["gemini"], request())
    assert contents[0].inline_data.mime_type == "application/pdf" and contents[1] == "Extract."
    assert config.response_json_schema == EXTRACTION_SCHEMA and config.response_mime_type == "application/json"
    _, plain = build_request(MODELS["gemini"], request(structured=False))
    assert plain.response_json_schema is None


def test_gemini_retry_hint_is_read_from_the_error_details():
    class Error:
        details = {"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"}]}}

    assert _retry_after(Error()) == 17.0


def test_replies_are_parsed_or_explained():
    assert parse_reply('{"total": 1}') == ({"total": 1}, "")
    assert parse_reply('```json\n{"total": 1}\n```') == ({"total": 1}, "")
    assert parse_reply("Here is the JSON: {")[1].startswith("invalid JSON")
    assert parse_reply("[1, 2]") == (None, "not a JSON object")
    assert parse_reply('{"total": 1}', "refusal") == (None, "refusal")
    assert parse_reply('{"tot', "max_tokens") == (None, "cut off at max_tokens")
