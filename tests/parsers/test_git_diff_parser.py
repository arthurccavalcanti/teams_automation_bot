from unittest.mock import patch

from parsers.git_diff_parser import parse_and_chunk_diff


def test_parse_and_chunk_diff_splits_large_diff():
    part_a = "diff --git a/a.py b/a.py\n" + ("+a\n" * 8000)
    part_b = "diff --git a/b.py b/b.py\n" + ("+b\n" * 8000)
    huge = part_a + part_b
    def fake_truncate(text: str, model: str, max_tokens: int) -> str:
        return text[: max_tokens * 4]

    with (
        patch("parsers.git_diff_parser.count_tokens", side_effect=lambda text, model: len(text) // 4),
        patch("parsers.git_diff_parser.truncate_to_token_limit", side_effect=fake_truncate),
    ):
        chunks = parse_and_chunk_diff(huge, max_tokens_per_chunk=1000, model="test-model")
    assert len(chunks) > 1
