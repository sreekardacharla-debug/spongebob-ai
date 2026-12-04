import pytest

from app.llm.claude import ClaudeProvider
from app.llm.qwen import QwenProvider


class FakeBedrockClient:
    def __init__(self, blocks=None):
        self.blocks = blocks if blocks is not None else [{"text": "provider output"}]
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        return {"output": {"message": {"content": self.blocks}}}


@pytest.mark.parametrize("provider_cls", [QwenProvider, ClaudeProvider])
def test_bedrock_provider_uses_converse_and_extracts_text(provider_cls):
    client = FakeBedrockClient([
        {"text": "line one"},
        {"image": {"format": "png", "source": {}}},
        {"text": "line two"},
    ])
    provider = provider_cls(region="ap-south-1", model_id="test-model", client=client)

    assert provider.generate("hello") == "line one\nline two"
    assert client.calls[0]["modelId"] == "test-model"
    assert client.calls[0]["messages"][0]["content"][0]["text"] == "hello"


@pytest.mark.parametrize("provider_cls", [QwenProvider, ClaudeProvider])
def test_bedrock_provider_rejects_empty_prompt(provider_cls):
    provider = provider_cls(client=FakeBedrockClient())
    with pytest.raises(ValueError, match="non-empty string"):
        provider.generate("  ")


@pytest.mark.parametrize("provider_cls", [QwenProvider, ClaudeProvider])
def test_bedrock_provider_rejects_empty_response(provider_cls):
    provider = provider_cls(client=FakeBedrockClient([{"image": {}}]))
    with pytest.raises(RuntimeError, match="returned no text"):
        provider.generate("hello")


def test_qwen_model_is_environment_configurable(monkeypatch):
    monkeypatch.setenv("SPONGEBOB_BEDROCK_REGION", "ap-south-1")
    monkeypatch.setenv("SPONGEBOB_QWEN_MODEL_ID", "qwen.test-model")
    provider = QwenProvider(client=FakeBedrockClient())

    assert provider.region == "ap-south-1"
    assert provider.model_id == "qwen.test-model"
