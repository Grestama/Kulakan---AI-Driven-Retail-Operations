"""Abstract NLUProvider interface decoupling intent/entity extraction from vendors."""

from abc import ABC, abstractmethod

from app.ai.nlu.schemas import NLUResult


class NLUProvider(ABC):
    """Vendor-agnostic Natural Language Understanding provider interface."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical provider identifier (e.g., 'rule_based', 'llm')."""

    @abstractmethod
    def parse_transcript(self, transcript: str, *, language: str = "id") -> NLUResult:
        """Extract cashier intent, product mentions, and quantities from transcribed text."""
