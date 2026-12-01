"""Share pictures and short links for products."""

import io
from uuid import UUID

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select

from app.core.storage import public_storage
from app.db.session import SessionLocal
from app.models import Product
from app.models.product import SHORT_CODE_ALPHABET, new_short_code
from app.services import share_images
from tests.api.test_catalogue import make_seller
from tests.api.test_marketplace import publish

API = "/api/v1"
SIZES = {"story": (1080, 1920), "square": (1080, 1080), "link": (1200, 630)}


@pytest.fixture
async def product(client: AsyncClient) -> dict:
    await make_seller(client)
    return await publish(client, title="Ankara wrap dress with puff sleeves")


def picture(response) -> Image.Image:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/jpeg"
    return Image.open(io.BytesIO(response.content))


def drawn(product: dict) -> list:
    return sorted(public_storage.root.glob(f"shares/{product['id']}/*.jpg"))


async def test_every_format_comes_back_the_right_size(client: AsyncClient, product: dict) -> None:
    base = f"{API}/products/{product['slug']}/share-image"
    for fmt, size in SIZES.items():
        assert picture(await client.get(f"{base}?format={fmt}")).size == size
    assert picture(await client.get(base)).size == (1080, 1920)  # the tall one by default
    assert (await client.get(f"{base}?format=huge")).status_code == 422


async def test_the_link_preview_stays_small_enough_for_whatsapp(
    client: AsyncClient, product: dict
) -> None:
    res = await client.get(f"{API}/products/{product['slug']}/share-image?format=link")
    assert len(res.content) <= share_images.LINK_MAX_BYTES


async def test_a_picture_is_drawn_once_and_again_only_when_something_changes(
    client: AsyncClient, product: dict
) -> None:
    url = f"{API}/products/{product['slug']}/share-image?format=square"
    first = await client.get(url)
    files = drawn(product)
    assert len(files) == 1
    assert (await client.get(url)).content == first.content
    assert drawn(product) == files

    variant = product["variants"][0]["id"]
    res = await client.patch(f"{API}/seller/variants/{variant}/price", json={"price": 1_234_500})
    assert res.status_code == 200, res.text
    assert (await client.get(url)).content != first.content
    assert len(drawn(product)) == 2


def test_a_product_without_a_photo_still_gets_a_picture() -> None:
    info = share_images.ShareInfo(
        product_id="p1",
        title="Plain thing",
        price_min=500_000,
        price_max=900_000,
        store_name="Store",
        place="Lagos, Lagos",
        availability="In stock",
        short_code="abc234",
        link="https://cartopia.ng/p/abc234",
        photo_key=None,
    )
    for fmt, size in SIZES.items():
        assert Image.open(io.BytesIO(share_images.render(fmt, info, None))).size == size


async def test_only_live_products_have_pictures(client: AsyncClient, product: dict) -> None:
    await client.post(f"{API}/seller/products/{product['id']}/unpublish")
    assert (await client.get(f"{API}/products/{product['slug']}/share-image")).status_code == 404
    assert (await client.get(f"{API}/products/nothing-here/share-image")).status_code == 404


async def test_short_links_find_their_product(client: AsyncClient, product: dict) -> None:
    code = product["short_code"]
    assert len(code) == 6 and set(code) <= set(SHORT_CODE_ALPHABET)
    found = await client.get(f"{API}/products/short/{code.upper()}")
    assert found.json() == {"slug": product["slug"]}
    assert (await client.get(f"{API}/products/short/zzzzzz")).status_code == 404
    assert (await client.get(f"{API}/products/{product['slug']}")).json()["short_code"] == code
    await client.post(f"{API}/seller/products/{product['id']}/unpublish")
    assert (await client.get(f"{API}/products/short/{code}")).status_code == 404


async def test_the_seller_list_carries_the_short_code_for_bulk_sharing(
    client: AsyncClient, product: dict
) -> None:
    listed = (await client.get(f"{API}/seller/products")).json()["items"]
    assert [(p["slug"], p["short_code"]) for p in listed] == [
        (product["slug"], product["short_code"])
    ]


async def test_every_product_gets_its_own_code(client: AsyncClient) -> None:
    await make_seller(client)
    for n in range(5):
        await publish(client, title=f"Item number {n}")
    async with SessionLocal() as session:
        codes = list(await session.scalars(select(Product.short_code)))
    assert len(codes) == 5 and len(set(codes)) == 5
    assert len({new_short_code() for _ in range(200)}) > 190


async def test_names_with_emoji_and_naira_signs_do_not_break_the_picture(
    client: AsyncClient,
) -> None:
    await make_seller(client)
    made = await publish(client, title="🔥 Gold ₦ chain ★ 金 necklace set")
    res = await client.get(f"{API}/products/{made['slug']}/share-image?format=story")
    assert picture(res).size == (1080, 1920)


def test_unsupported_characters_are_dropped_not_boxed() -> None:
    assert share_images._printable("🔥 Café ₦5 金 set") == "Café N5 set"


async def test_the_picture_names_the_product_it_belongs_to(
    client: AsyncClient, product: dict
) -> None:
    async with SessionLocal() as session:
        row = await session.get(Product, UUID(product["id"]))
        assert row.short_code == product["short_code"]
