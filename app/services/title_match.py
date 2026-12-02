"""Mengenali judul dokumen yang disebut dalam pertanyaan.

Potongan isi dokumen tidak memuat judulnya, sedangkan catatan pemeriksa
memuatnya. Tanpa bantuan ini, pertanyaan seperti "isi to do nya apa aja"
hanya menemukan catatan pemeriksa dokumen "TO DO - 1 Des", bukan isinya.
"""

import math
import re
from collections import Counter

_TOKEN = re.compile(r"[0-9a-zA-ZÀ-ÿ]+")
_CODE = re.compile(r"[a-z]{1,2}\d{1,3}")
# Kata yang ada di sebanyak ini judul atau lebih dianggap umum (mis. FKD, 2027).
COMMON_TITLE_COUNT = 3


def tokens(text: str) -> list[str]:
    return _TOKEN.findall((text or "").casefold())


def _is_distinctive(token: str, frequency: Counter) -> bool:
    return len(token) > 1 and not token.isdigit() and frequency[token] < COMMON_TITLE_COUNT


def _longest_run(title: list[str], question: list[str], frequency: Counter) -> int:
    """Panjang potongan judul berurutan terpanjang yang muncul di pertanyaan
    dan memuat setidaknya satu kata khas."""
    best = 0
    compact_question = "".join(question)
    for start in range(len(title)):
        for end in range(start + 1, len(title) + 1):
            run = title[start:end]
            if not any(_is_distinctive(t, frequency) for t in run):
                continue
            length = end - start
            if length <= best:
                continue
            joined = " " + " ".join(run) + " "
            in_tokens = joined in " " + " ".join(question) + " "
            # "todo" tetap cocok dengan judul "TO DO".
            in_compact = length >= 2 and len("".join(run)) >= 4 and "".join(run) in compact_question
            if in_tokens or in_compact:
                best = length
    return best


def named_documents(question: str, titles: dict[int, str], limit: int = 2) -> list[int]:
    """ID dokumen yang judulnya disebut dalam pertanyaan, paling cocok dulu."""
    question_tokens = tokens(question)
    if not question_tokens:
        return []
    title_tokens = {doc_id: tokens(title) for doc_id, title in titles.items()}
    frequency = Counter(t for toks in title_tokens.values() for t in set(toks))

    scored = []
    for doc_id, toks in title_tokens.items():
        if not toks:
            continue
        run = _longest_run(toks, question_tokens, frequency)
        # Kode dokumen unik (mis. "D04") cukup disebut sendiri.
        has_code = any(
            _CODE.fullmatch(t) and frequency[t] == 1 and t in question_tokens for t in toks
        )
        if has_code:
            run = max(run, 1)
            matched = True
        elif len(toks) == 1:
            matched = run == 1 and len(toks[0]) >= 4
        else:
            matched = run >= 2 and run >= min(3, math.ceil(len(toks) / 2))
        if matched:
            scored.append((run / len(toks), run, doc_id))
    scored.sort(reverse=True)
    return [doc_id for *_, doc_id in scored[:limit]]
