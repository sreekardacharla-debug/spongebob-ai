import os

import boto3
from botocore.config import Config

from app.llm.provider import LLMProvider


class ClaudeProvider(LLMProvider):
    """Claude model served by Amazon Bedrock Converse."""

    def __init__(
        self,
        region: str | None = None,
        model_id: str | None = None,
        client=None,
    ):
        self.region = region or os.getenv("SPONGEBOB_BEDROCK_REGION", "us-east-1")
        self.model_id = model_id or os.getenv(
            "SPONGEBOB_CLAUDE_MODEL_ID",
            "anthropic.claude-opus-5",
        )
        self.client = client or boto3.client(
            "bedrock-runtime",
            region_name=self.region,
            config=Config(
                connect_timeout=10,
                read_timeout=180,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )

    def generate(self, prompt: str) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Model prompt must be a non-empty string.")

        response = self.client.converse(
            modelId=self.model_id,
            messages=[
                {
                    "role": "user",
                    "content": [{"text": prompt}],
                }
            ],
        )
        blocks = response.get("output", {}).get("message", {}).get("content", [])
        text = "\n".join(
            block["text"] for block in blocks
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        ).strip()
        if not text:
            raise RuntimeError(
                f"Bedrock model {self.model_id} returned no text content."
            )
        return text
