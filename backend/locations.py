"""Find query-specific source spans without inventing quotations or page numbers."""

import re

_IGNORE = frozenset(
    """
a an the and or of in at to from for by with on it as that this these those are is
was were be been can could should would will what why how when where who which
do did does show find give me about papers paper research study studies explain
please tell relevant results according used using which
""".split()
)
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n\s*\n")


def terms(text):
    text = re.sub(r"(?<=[^\W\d_])-\r?\n(?=[^\W\d_])", "", text)
    text = text.translate(str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}))
    return [m[0].casefold() for m in _WORD.finditer(text) if m[0].casefold() not in _IGNORE and len(m[0]) > 1]


def locate(text, query):
    """Prefer complete, ordered matches. Return a verbatim slice of the stored text."""
    wanted = terms(query)
    vocabulary = set(wanted)
    if not vocabulary:
        return None
    pairs = set(zip(wanted, wanted[1:]))
    best = None
    start = 0
    for end in [m.start() for m in _BOUNDARY.finditer(text)] + [len(text)]:
        sentence = text[start:end]
        words = list(_WORD.finditer(sentence))
        hits = [i for i, w in enumerate(words) if w[0].casefold() in vocabulary]
        if not hits and vocabulary.intersection(terms(sentence)):
            hits = [
                i for i, w in enumerate(words) if vocabulary.intersection(terms(sentence[w.start() : w.end() + 40]))
            ]
        # Long PDF tables and OCR blocks may have no punctuation.
        for i in hits:
            left = max(0, i - 12) if len(sentence) > 440 else 0
            right = min(len(words), i + 32) if len(sentence) > 440 else len(words)
            a = start + words[left].start()
            b = start + (words[right].start() if right < len(words) else len(sentence.rstrip()))
            b = min(a + 600, b)
            if not a <= start + words[i].start() < b:
                a = start + words[i].start()
                b = min(end, a + 600)
            quote = text[a:b].rstrip()
            found = terms(quote)
            overlap = set(found) & vocabulary
            score = (len(overlap), len(pairs.intersection(zip(found, found[1:]))), -len(quote))
            if overlap and (best is None or score > best[0]):
                best = (
                    score,
                    {
                        "start": a,
                        "end": a + len(quote),
                        "quote": quote,
                        "matched": sorted(overlap),
                        "total": len(vocabulary),
                    },
                )
            if len(sentence) <= 440:
                break
        start = end
    return best[1] if best else None


def search_items(chunks, query, strategy):
    rows = []
    seen = set()
    for c in chunks:
        match = locate(c.text, query)
        if not match and strategy == "lexical":
            continue
        key = (c.document_id, c.page, c.start + match["start"] if match else c.start)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "id": c.id,
                "document": c.document_id,
                "page": c.page,
                "text": match["quote"] if match else c.text[:300],
                "location": match,
            }
        )
    if strategy == "lexical":
        rows.sort(key=lambda r: -len(r["location"]["matched"]))
    return rows[:10]
