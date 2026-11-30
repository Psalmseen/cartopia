"""The maths behind recommendations: product vectors and matrix factorisation."""

import math

from app.services import als, embeddings


def listing(title: str, category: str, department: str, **extra) -> list[float]:
    values = {
        "title": title,
        "description": "",
        "brand": None,
        "tags": [],
        "category": category,
        "department": department,
        "condition": "new",
        "price": 1_500_000,
        **extra,
    }
    return embeddings.embed(embeddings.features(**values))


def alike(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_related_listings_point_the_same_way() -> None:
    phone = listing("Samsung Galaxy phone", "smartphones", "phones-tablets", brand="Samsung")
    other_phone = listing("Apple iPhone 13", "smartphones", "phones-tablets", brand="Apple")
    charger = listing("Fast charger", "phone-accessories", "phones-tablets")
    dress = listing("Ankara wrap dress", "womens-clothing", "fashion")
    assert math.isclose(alike(phone, phone), 1.0)
    assert alike(phone, other_phone) > alike(phone, charger) > alike(phone, dress)
    assert alike(phone, dress) < 0.12 < alike(phone, charger)


def test_vectors_are_repeatable_and_changes_are_noticed() -> None:
    values = dict(
        title="Standing fans",
        description="Quiet fan. Fan fan fan.",
        brand="Binatone",
        tags=[],
        category="home-appliances",
        department="home-kitchen",
        condition="new",
        price=4_200_000,
    )
    first = embeddings.features(**values)
    assert embeddings.content_hash(first) == embeddings.content_hash(embeddings.features(**values))
    assert first["word:fan"] == embeddings.TITLE  # repeating a word adds nothing
    changed = embeddings.features(**{**values, "title": "Ceiling fan"})
    assert embeddings.content_hash(changed) != embeddings.content_hash(first)
    assert embeddings.content_hash(first).startswith(f"{embeddings.VERSION}:")


def test_factorisation_suggests_within_a_taste_group() -> None:
    # Two groups of shoppers; in each, one person hasn't seen one of the group's products.
    users = [
        {0: 4.0, 1: 4.0, 2: 4.0},
        {0: 4.0, 1: 4.0, 2: 4.0},
        {0: 4.0, 1: 4.0},
        {3: 4.0, 4: 4.0, 5: 4.0},
        {3: 4.0, 4: 4.0, 5: 4.0},
        {3: 4.0, 4: 4.0},
    ]
    user_factors, item_factors = als.factorize(users, 6)
    first = user_factors[2] @ item_factors.T
    second = user_factors[5] @ item_factors.T
    assert first[2] > max(first[3:]) and second[5] > max(second[:3])
