import re

from clients.llm.tokens import count_tokens, truncate_to_token_limit


def parse_and_chunk_diff(
    raw_diff: str,
    max_tokens_per_chunk: int,
    model: str,
) -> list[str]:
    if not (raw_diff or "").strip():
        return []

    file_diffs = re.split(r"(^diff --git .*)", raw_diff, flags=re.MULTILINE)

    assembled_files = []
    if file_diffs and file_diffs[0].strip() == "":
        file_diffs = file_diffs[1:]

    for i in range(0, len(file_diffs), 2):
        if i + 1 < len(file_diffs):
            assembled_files.append(file_diffs[i] + file_diffs[i + 1])
        elif file_diffs[i].strip():
            assembled_files.append(file_diffs[i])

    # adicionar mais arquivos depois... (ou criar white list?)
    ignore_patterns = (".lock", "package-lock.json", ".min.js", ".svg", ".csv", ".gitignore", "pom.xml", ".png",
                       ".mp3", ".wav")
    valid_files = [
        f
        for f in assembled_files
        if not any(ignore_term in f.split("\n")[0] for ignore_term in ignore_patterns)
    ]

    chunks, current_chunk, current_tokens = [], "", 0

    for file_diff in valid_files:
        file_tokens = count_tokens(file_diff, model)

        if file_tokens > max_tokens_per_chunk:
            file_diff = truncate_to_token_limit(file_diff, model, max_tokens_per_chunk)
            file_tokens = count_tokens(file_diff, model)

        if current_tokens + file_tokens > max_tokens_per_chunk:
            chunks.append(current_chunk)
            current_chunk = file_diff
            current_tokens = file_tokens
        else:
            current_chunk += "\n" + file_diff
            current_tokens += file_tokens

    if current_chunk:
        chunks.append(current_chunk)

    if not chunks and raw_diff.strip():
        tokens = encode_chunks(raw_diff, model, max_tokens_per_chunk)
        chunks.extend(tokens)

    return chunks


def encode_chunks(raw_diff: str, model: str, max_tokens_per_chunk: int) -> list[str]:
    from litellm import decode, encode

    encoded = encode(model=model, text=raw_diff)
    chunks: list[str] = []
    for start in range(0, len(encoded), max_tokens_per_chunk):
        chunks.append(decode(model=model, tokens=encoded[start : start + max_tokens_per_chunk]))
    return chunks
