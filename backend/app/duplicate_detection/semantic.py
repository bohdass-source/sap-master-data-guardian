"""Optional semantic comparison of organisation names.

Only used when SEMANTIC_MATCHING_ENABLED is set, and only for pairs that agree in address or
contact data but not in the spelling of the name. The model runs locally; the application works
without the package and without a model.
"""

import logging
from collections.abc import Sequence
from typing import Any, Protocol

from app.core.config import Settings

log = logging.getLogger(__name__)


class SemanticMatcher(Protocol):
    def similarities(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        """Similarity 0-100 for each pair, in the same order."""


class SentenceTransformerMatcher:
    def __init__(self, model_name: str) -> None:
        # Large optional dependency: import only when somebody asks for it.
        from sentence_transformers import SentenceTransformer

        self._model: Any = SentenceTransformer(model_name)

    def similarities(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        if not pairs:
            return []
        left = self._model.encode([a for a, _ in pairs], normalize_embeddings=True)
        right = self._model.encode([b for _, b in pairs], normalize_embeddings=True)
        return [max(0.0, min(100.0, 100.0 * float((a * b).sum()))) for a, b in zip(left, right, strict=True)]


def load_semantic_matcher(settings: Settings) -> tuple[SemanticMatcher | None, str | None]:
    """The matcher, or None and a German note for the run explaining why it was not used."""
    if not settings.semantic_matching_enabled:
        return None, None
    try:
        return SentenceTransformerMatcher(settings.semantic_model), None
    except ImportError:
        return None, (
            "Semantischer Namensvergleich ist aktiviert, aber das optionale Paket „sentence-transformers“ "
            "ist nicht installiert. Die Dublettensuche lief ohne semantischen Vergleich."
        )
    except Exception as exc:
        # Missing model files, no network, not enough memory: never fail the assessment for this.
        log.warning("semantic model not available: %s", type(exc).__name__)
        return None, (
            "Das Modell für den semantischen Namensvergleich konnte nicht geladen werden. "
            "Die Dublettensuche lief ohne semantischen Vergleich."
        )
