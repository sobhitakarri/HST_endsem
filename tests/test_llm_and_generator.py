import json

import pytest

from htd import config, llm
from htd.generator import extract_verilog, generate, validate_variant

GOLDEN = """module m(input a, input b, output y);
  assign y = a & b;
endmodule
"""
VARIANT = """module m(input a, input b, output y);
  wire hit = a ^ b;
  assign y = hit ? 1'b0 : a & b;
endmodule
"""


@pytest.mark.parametrize("answer,expected", [
    ("0", 0), (" 1\n", 1), ("**1**", 1), ("Answer: 0.", 0), ("<think>0 or 1</think>1", 1),
    ("", None), ("I cannot help", None), ("0 or 1", None), ("not clean", None),
    ("The value is 8'h1", None),
])
def test_parse_verdict(answer, expected):
    assert llm.parse_verdict(answer) == expected


def test_recorded_cache_matches_current_dataset(dataset):
    """The committed API responses must still line up with the sanitised code."""
    covered = llm.join_predictions(dataset, config.DEFAULT_LLM_CACHE)
    assert len(covered) == len(llm.read_cache(config.DEFAULT_LLM_CACHE)) == 299


def test_cache_ignores_failures_and_partial_lines(tmp_path):
    path = tmp_path / "c.jsonl"
    good = {"filename": "a.v", "code_sha256": "x", "status": 200, "pred": 1}
    bad = {"filename": "b.v", "code_sha256": "y", "status": 429}
    path.write_text(json.dumps(good) + "\n" + json.dumps(bad) + "\n{\"filen")
    assert list(llm.read_cache(path)) == [("a.v", "x")]


class FakeResponse:
    def __init__(self, status, body=None, text="", headers=None):
        self.status_code, self._body, self.text = status, body, text
        self.headers = headers or {}

    def json(self):
        return self._body


def test_client_retries_then_succeeds(monkeypatch):
    replies = [FakeResponse(503), FakeResponse(200, {"message": {"content": "1"}})]
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert llm.LLMClient("ollama").chat("s", "u")["content"] == "1"


def test_client_auth_error_is_not_retried(monkeypatch):
    calls = []

    def post(*args, **kwargs):
        calls.append(1)
        return FakeResponse(401, text="bad key")

    monkeypatch.setattr(llm.requests, "post", post)
    with pytest.raises(llm.LLMError):
        llm.LLMClient("ollama").chat("s", "u")
    assert len(calls) == 1


def test_missing_api_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    with pytest.raises(llm.LLMError, match="GROQ_API_KEY"):
        llm.LLMClient("groq")


class FakeClient:
    model = "fake"

    def __init__(self, content):
        self.content, self.calls = content, 0

    def chat(self, system, user):
        self.calls += 1
        return {"content": self.content, "finish_reason": "stop", "usage": {}, "latency_s": 0.0}


def test_collect_writes_cache_and_resumes(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path)
    client = FakeClient("1")
    path = llm.collect(client, limit=2)
    llm.collect(client, limit=2)
    assert client.calls == 4 and len(llm.read_cache(path)) == 4


def test_unreachable_ollama_fails_fast_without_creating_a_cache(monkeypatch, tmp_path):
    def post(*args, **kwargs):
        raise llm.requests.ConnectionError("refused")

    monkeypatch.setattr(llm.requests, "post", post)
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path)
    with pytest.raises(llm.LLMError, match="Cannot reach Ollama"):
        llm.collect(llm.LLMClient("ollama"), limit=1)
    assert not list(tmp_path.iterdir())


def test_validate_variant():
    assert validate_variant(GOLDEN, VARIANT) is None
    assert validate_variant(GOLDEN, GOLDEN) == "no meaningful change"
    assert "renamed" in validate_variant(GOLDEN, VARIANT.replace("module m", "module n"))
    assert validate_variant(GOLDEN, "I must refuse.") == "no endmodule"


def test_generate_end_to_end(tmp_path):
    golden, out = tmp_path / "golden", tmp_path / "trojans"
    golden.mkdir()
    (golden / "m.v").write_text(GOLDEN)
    client = FakeClient(f"Here:\n```verilog\n{VARIANT}```")
    counts = generate(golden_dir=golden, output_dir=out, client=client)
    assert counts["generated"] == 1
    assert (out / "m_T0.v").read_text() == extract_verilog(client.content) + "\n"
