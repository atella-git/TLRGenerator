"""Thin LLM wrapper around the OpenAI-compatible GenAI gateway."""
from __future__ import annotations

import json
import os
import re


class LLM:
    def __init__(self, model: str | None = None, dry_run: bool = False):
        self.dry_run = dry_run
        self.client = None
        if dry_run:
            return
        from openai import OpenAI

        api_key = os.getenv("GENAI_API_KEY", "").strip()
        base_url = os.getenv("GENAI_BASE_URL", "").strip()
        self.model = (model or "").strip() or os.getenv("GENAI_MODEL", "").strip()
        missing = [
            name for name, value in (
                ("GENAI_API_KEY", api_key),
                ("GENAI_BASE_URL", base_url),
                ("GENAI_MODEL", self.model),
            ) if not value
        ]
        if missing:
            raise ValueError(
                f"Missing GenAI gateway settings: {', '.join(missing)}. "
                "Set them in the project .env using your gateway documentation."
            )
        self.client = OpenAI(api_key=api_key, base_url=base_url)

    def complete(self, system: str, user: str) -> str:
        if self.dry_run:
            return "[DRY RUN: narrative would be generated here]"
        assert self.client is not None
        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=4096,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        content = response.choices[0].message.content if response.choices else None
        if not content or not content.strip():
            raise RuntimeError("The GenAI gateway returned no text.")
        return content.strip()

    def complete_json(self, system: str, user: str) -> dict:
        raw = self.complete(system, user)
        match = re.search(r"\{.*\}", raw, re.S)
        try:
            return json.loads(match.group(0)) if match else {}
        except json.JSONDecodeError:
            return {}
