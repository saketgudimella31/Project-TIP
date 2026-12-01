import math
import re
import unicodedata
from dataclasses import dataclass


def normalized(text: str) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def token_overlap(left: str, right: str) -> float:
    left_tokens, right_tokens = set(normalized(left).split()), set(normalized(right).split())
    union = left_tokens | right_tokens
    return len(left_tokens & right_tokens) / len(union) if union else 0.0


def cosine(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    denominator = math.sqrt(
        sum(value * value for value in left) * sum(value * value for value in right)
    )
    if denominator == 0:
        return 0.0
    return max(
        0.0,
        min(
            1.0,
            sum(first * second for first, second in zip(left, right, strict=True)) / denominator,
        ),
    )


def classify(score: float, high: float = 0.90, review: float = 0.75) -> str:
    if score >= high:
        return "HIGH_CONFIDENCE_DUPLICATE_CANDIDATE"
    if score >= review:
        return "POSSIBLE_MATCH"
    return "NO_SUGGESTION"


@dataclass(frozen=True)
class SimilarityResult:
    score: float
    method: str
    token_score: float
    semantic_score: float


def compare_text(
    left: str, right: str, left_vector: list[float], right_vector: list[float]
) -> SimilarityResult:
    token = token_overlap(left, right)
    semantic = cosine(left_vector, right_vector)
    if normalized(left) and normalized(left) == normalized(right):
        return SimilarityResult(1.0, "NORMALIZED_EXACT", token, semantic)
    return SimilarityResult(
        max(token, semantic),
        "TOKEN_OVERLAP" if token >= semantic else "SEMANTIC_SIMILARITY",
        token,
        semantic,
    )
