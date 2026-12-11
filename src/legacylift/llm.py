"""Thin wrapper around the Anthropic SDK used by every agent."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

import anthropic
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]

DEFAULT_MODEL = "claude-opus-5-5"


class AgentError(RuntimeError):
    """An agent could not produce a usable answer."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


class LLM(Protocol):
    """Anything that can turn a prompt into a validated Pydantic object."""

    usage: Usage

    def structured(
        self, *, agent: str, system: str, prompt: str, schema: type[T], effort: Effort
    ) -> T: ...


class ClaudeLLM:
    """Calls Claude with structured outputs, streaming so long answers don't time out."""

    def __init__(
        self,
        model: str | None = None,
        client: anthropic.Anthropic | None = None,
        on_text: Callable[[str, int], None] | None = None,
    ) -> None:
        self.model = model or os.environ.get("LEGACYLIFT_MODEL", DEFAULT_MODEL)
        self.client = client or anthropic.Anthropic()
        self.on_text = on_text  # progress callback: (agent, characters received so far)
        self.usage = Usage()

    def structured(
        self, *, agent: str, system: str, prompt: str, schema: type[T], effort: Effort
    ) -> T:
        received = 0
        with self.client.beta.messages.stream(
            model=self.model,
            max_tokens=64000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
            output_format=schema,
            # If a safety classifier declines, retry server-side on the recommended model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            for text in stream.text_stream:
                received += len(text)
                if self.on_text:
                    self.on_text(agent, received)
            message = stream.get_final_message()

        self.usage.add(Usage(message.usage.input_tokens, message.usage.output_tokens))

        if message.stop_reason == "refusal":
            raise AgentError(f"{agent}: the model declined the request")
        if message.stop_reason == "max_tokens":
            raise AgentError(f"{agent}: answer was cut off at the token limit")
        parsed = message.parsed_output
        if parsed is None:
            raise AgentError(f"{agent}: no structured answer returned")
        return parsed
