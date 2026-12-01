import pytest

from app.integrations.llm.embeddings import MockEmbeddingProvider
from app.services.similarity import classify, compare_text, cosine, normalized, token_overlap


@pytest.mark.parametrize(
    "score,decision",
    [
        (0.90, "HIGH_CONFIDENCE_DUPLICATE_CANDIDATE"),
        (0.89, "POSSIBLE_MATCH"),
        (0.75, "POSSIBLE_MATCH"),
        (0.749, "NO_SUGGESTION"),
    ],
)
def test_initial_threshold_classification(score: float, decision: str) -> None:
    assert classify(score) == decision


async def test_exact_matching_and_mock_embeddings_are_deterministic() -> None:
    provider = MockEmbeddingProvider()
    texts = ["Retrieve account details.", "retrieve ACCOUNT details!"]
    vectors = await provider.embed(texts)
    result = compare_text(*texts, *vectors)
    assert result.score == 1 and result.method == "NORMALIZED_EXACT"
    assert vectors == await provider.embed(texts)
    assert provider.metadata.mode == "mock"
    assert normalized(texts[0]) == normalized(texts[1])
    assert token_overlap("", "") == 0
    assert cosine([0.0], [1.0]) == 0
