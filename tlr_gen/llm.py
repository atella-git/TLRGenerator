"""Thin LLM wrapper: Azure OpenAI if AZURE_OPENAI_ENDPOINT is set, otherwise OpenAI."""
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
        if os.getenv("AZURE_OPENAI_ENDPOINT"):
            from openai import AzureOpenAI

            self.client = AzureOpenAI(
                api_key=os.environ["AZURE_OPENAI_API_KEY"],
                api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-06-01"),
                azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            )
            self.model = model or os.environ["AZURE_OPENAI_DEPLOYMENT"]
        else:
            from openai import OpenAI

            self.client = OpenAI()
            self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o")

    def complete(self, system: str, user: str) -> str:
        if self.dry_run:
            return "[DRY RUN: narrative would be generated here]"
        resp = self.client.chat.completions.create(
            model=self.model,
            temperature=0.1,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return (resp.choices[0].message.content or "").strip()

    def complete_json(self, system: str, user: str) -> dict:
        raw = self.complete(system, user)
        match = re.search(r"\{.*\}", raw, re.S)
        try:
            return json.loads(match.group(0)) if match else {}
        except json.JSONDecodeError:
            return {}
