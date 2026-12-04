import os

from app.llm.claude import ClaudeProvider
from app.llm.provider import LLMProvider
from app.llm.qwen import QwenProvider


class ModelRouter:
    """
    Select a Bedrock model provider from configuration.

    Qwen remains the default coding provider. Claude is an opt-in alternate;
    the router never silently switches providers after a model failure.
    """

    SUPPORTED_PROVIDERS = {"qwen", "claude"}

    def __init__(
        self,
        provider_name: str | None = None,
        qwen: LLMProvider | None = None,
        claude: LLMProvider | None = None,
    ):
        selected = (
            provider_name or os.getenv("SPONGEBOB_MODEL_PROVIDER", "qwen")
        ).strip().lower()
        if selected not in self.SUPPORTED_PROVIDERS:
            raise ValueError(
                f"Unsupported model provider {selected!r}. "
                f"Choose one of: {', '.join(sorted(self.SUPPORTED_PROVIDERS))}."
            )

        self.provider_name = selected
        self.qwen = qwen or (QwenProvider() if selected == "qwen" else None)
        self.claude = claude or (ClaudeProvider() if selected == "claude" else None)
        self.active_provider = self.qwen if selected == "qwen" else self.claude

    def generate(self, prompt: str) -> str:
        if self.active_provider is None:
            raise RuntimeError(f"Configured provider {self.provider_name!r} is unavailable.")
        return self.active_provider.generate(prompt)
