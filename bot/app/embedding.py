"""임베딩과 유사도. 서버에서 로컬 다국어 모델을 돌린다 (명세 D-3)."""

import math
from typing import Protocol

# 한국어를 포함한 다국어 소형 모델 (384차원). 바꾸면 DB 의 vector 차원(마이그레이션)도 같이 바꾼다
MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIMENSION = 384


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedEmbedder:
    """처음 쓸 때 모델을 받는다 (수백 MB). 받는 위치는 FASTEMBED_CACHE_PATH."""

    def __init__(self, model_name: str = MODEL_NAME):
        self.model_name = model_name
        self._model = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            # 무거운 import 라 실제로 쓸 때 불러온다 (테스트에서는 쓰지 않는다)
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name)
        return [vector.tolist() for vector in self._model.embed(texts)]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
