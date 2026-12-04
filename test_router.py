import pytest

from app.llm.router import ModelRouter


class FakeProvider:
    def __init__(self, name):
        self.name = name

    def generate(self, prompt):
        return f"{self.name}:{prompt}"


def test_model_router_configuration():
    router = ModelRouter()
    assert router.qwen is not None
    assert router.provider_name == "qwen"
    assert router.active_provider is router.qwen


def test_model_router_selects_claude_explicitly():
    qwen = FakeProvider("qwen")
    claude = FakeProvider("claude")
    router = ModelRouter(provider_name="claude", qwen=qwen, claude=claude)

    assert router.provider_name == "claude"
    assert router.generate("review patch") == "claude:review patch"


def test_model_router_rejects_unknown_provider():
    with pytest.raises(ValueError, match="Unsupported model provider"):
        ModelRouter(provider_name="unknown")


def test_router_does_not_silently_fallback():
    class BrokenProvider:
        def generate(self, prompt):
            raise RuntimeError("provider unavailable")

    router = ModelRouter(provider_name="claude", qwen=FakeProvider("qwen"), claude=BrokenProvider())
    with pytest.raises(RuntimeError, match="provider unavailable"):
        router.generate("hello")
