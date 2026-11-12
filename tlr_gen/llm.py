"""Thin LLM wrapper around the Anthropic Messages API."""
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
        from anthropic import Anthropic

        self.client = Anthropic()  # reads ANTHROPIC_API_KEY
        self.model = model or os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")

    def complete(self, system: str, user: str) -> str:
        if self.dry_run:
            return "[DRY RUN: narrative would be generated here]"
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in resp.content if b.type == "text").strip()

    def complete_json(self, system: str, user: str) -> dict:
        raw = self.complete(system, user)
        match = re.search(r"\{.*\}", raw, re.S)
        try:
            return json.loads(match.group(0)) if match else {}
        except json.JSONDecodeError:
            return {}
