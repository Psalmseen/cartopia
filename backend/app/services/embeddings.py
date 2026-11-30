"""Product vectors built from the listing itself (plan §5.2, tier T2).

Feature hashing: each word or attribute is hashed to a position in a fixed-size vector, so
products that share a category, brand or words point the same way. It runs locally, needs no
model download or outside service, and sends no product data anywhere. To use a language model
instead, replace `embed` (and bump `VERSION` so every vector is rebuilt).
"""

import hashlib
import math
import re

from app.models.recommendation import EMBEDDING_DIM

VERSION = "hash-1"

_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "can",
        "for",
        "from",
        "has",
        "have",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "our",
        "so",
        "that",
        "the",
        "their",
        "them",
        "then",
        "these",
        "this",
        "to",
        "up",
        "us",
        "was",
        "we",
        "when",
        "which",
        "while",
        "will",
        "with",
        "you",
        "your",
        "also",
        "all",
        "any",
        "buy",
        "item",
        "new",
        "not",
        "only",
        "per",
        "set",
        "very",
    ]
)
# How much each part of a listing says about what the product is.
CATEGORY, DEPARTMENT, BRAND, TAG, TITLE, DESCRIPTION, ATTRIBUTE = 4.0, 2.5, 2.0, 1.5, 1.5, 0.4, 0.3
MAX_DESCRIPTION_WORDS = 60


def words(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(text.lower()):
        if len(w) < 2 or w in _STOPWORDS:
            continue
        # Fold simple plurals so "phone" and "phones" match.
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def features(
    *,
    title: str,
    description: str,
    brand: str | None,
    tags: list[str],
    category: str,
    department: str | None,
    condition: str,
    price: int | None,
) -> dict[str, float]:
    found: dict[str, float] = {}

    def add(name: str, weight: float) -> None:
        # A repeated word counts once, at its strongest: sellers can't win by repeating it.
        found[name] = max(found.get(name, 0.0), weight)

    add(f"category:{category}", CATEGORY)
    add(f"department:{department or category}", DEPARTMENT)
    if brand and brand.strip():
        add(f"brand:{brand.strip().lower()}", BRAND)
    for tag in tags:
        add(f"tag:{tag.strip().lower()}", TAG)
    # The category's own words too, so a search for "laptop" or "fragrance" finds them.
    for word in words(title) + words(category.replace("-", " ")):
        add(f"word:{word}", TITLE)
    for word in list(dict.fromkeys(words(description)))[:MAX_DESCRIPTION_WORDS]:
        add(f"word:{word}", DESCRIPTION)
    add(f"condition:{condition}", ATTRIBUTE)
    if price:
        add(f"price:{round(math.log10(price) * 2)}", ATTRIBUTE)  # half orders of magnitude
    return found


def content_hash(found: dict[str, float]) -> str:
    """Starts with the version, so vectors made by an older method can be found and rebuilt."""
    text = "|".join(f"{k}={v}" for k, v in sorted(found.items()))
    return f"{VERSION}:{hashlib.sha256(text.encode()).hexdigest()}"


def embed(found: dict[str, float]) -> list[float]:
    """A unit vector; the same listing always gives the same one."""
    vector = [0.0] * EMBEDDING_DIM
    for name, weight in found.items():
        digest = hashlib.blake2b(name.encode(), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIM
        vector[index] += weight if digest[4] & 1 else -weight
    return normalize(vector)


def normalize(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(v * v for v in vector))
    return [v / length for v in vector] if length else vector
