"""Embedding provider abstraction supporting Gemini API and deterministic local fallback."""

import hashlib
import math
import re
from abc import ABC, abstractmethod

from google import genai

from app.core.config import get_settings

TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingProvider(ABC):
    """Abstract interface for generating 768-dimensional semantic embeddings."""

    @abstractmethod
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return one normalized embedding vector per input string."""


class DeterministicEmbeddingProvider(EmbeddingProvider):
    """Deterministic local 768-dim feature-hashing + n-gram embedding for offline/test mode."""

    def __init__(self, dimension: int = 768) -> None:
        self.dimension = dimension

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        lowered = text.lower()
        tokens = TOKEN_RE.findall(lowered)
        if not tokens:
            vec[0] = 1.0
            return vec

        # Unigrams + bigrams + character trigrams hashed stably into 768 dims
        features: list[tuple[str, float]] = []
        for tok in tokens:
            features.append((f"u:{tok}", 1.0))
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    features.append((f"c:{tok[i : i + 3]}", 0.35))
        for i in range(len(tokens) - 1):
            features.append((f"b:{tokens[i]}_{tokens[i + 1]}", 1.25))

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            raw = int.from_bytes(digest, "big")
            idx = raw % self.dimension
            sign = 1.0 if ((raw >> 8) & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [round(v / norm, 6) for v in vec]

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Google Gemini text-embedding-004 provider using the official google-genai SDK."""

    def __init__(self, api_key: str, model_name: str, dimension: int = 768) -> None:
        self.client = genai.Client(api_key=api_key)
        self.model_name = model_name
        self.dimension = dimension
        self.fallback = DeterministicEmbeddingProvider(dimension=dimension)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            response = self.client.models.embed_content(
                model=self.model_name,
                contents=texts,
            )
            vectors: list[list[float]] = []
            for emb in response.embeddings:
                vals = [float(x) for x in emb.values[: self.dimension]]
                norm = math.sqrt(sum(v * v for v in vals)) or 1.0
                vectors.append([v / norm for v in vals])
            return vectors
        except Exception:
            # Graceful fallback keeps ingestion resilient if rate-limited/offline
            return await self.fallback.embed_texts(texts)


def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    if settings.AI_PROVIDER_MODE == "gemini" and settings.GEMINI_API_KEY:
        return GeminiEmbeddingProvider(
            api_key=settings.GEMINI_API_KEY,
            model_name=settings.GEMINI_EMBEDDING_MODEL,
            dimension=settings.EMBEDDING_DIMENSION,
        )
    return DeterministicEmbeddingProvider(dimension=settings.EMBEDDING_DIMENSION)
