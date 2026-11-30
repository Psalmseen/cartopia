"""Storefront drafts, publishing, brand assets and app icons (plan §5.14)."""

import io
from datetime import UTC, datetime
from uuid import UUID, uuid4

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import UploadRejected, public_storage, public_url, validate_upload
from app.models import (
    Category,
    Product,
    ProductStatus,
    SellerProfile,
    Storefront,
    VerificationStatus,
)
from app.schemas.storefront import (
    AssetKind,
    Section,
    SellerStorefrontConfig,
    StoreCategory,
    StorefrontConfigIn,
    StorefrontConfigOut,
)
from app.services.errors import OrderError

ASSET_KEY = {"logo": "logo_key", "banner": "banner_key"}


def default_config(seller: SellerProfile) -> dict:
    """A live, sensible storefront before the seller customises anything."""
    config = StorefrontConfigIn().model_dump(exclude={"sections"})
    config["content"]["about"] = seller.description or ""
    return config


def _public_parts(config: dict) -> dict:
    logo, banner = config.get("logo_key"), config.get("banner_key")
    return {
        **{k: config.get(k, {}) for k in ("brand", "content", "social")},
        "logo_url": public_url(logo) if logo else None,
        "banner_url": public_url(banner) if banner else None,
    }


def config_out(config: dict) -> StorefrontConfigOut:
    return StorefrontConfigOut(**_public_parts(config))


def seller_config_out(config: dict) -> SellerStorefrontConfig:
    return SellerStorefrontConfig(**_public_parts(config), sections=config.get("sections", []))


def sections_of(config: dict) -> list[Section]:
    return seller_config_out(config).sections


async def find(session: AsyncSession, seller_id: UUID) -> Storefront | None:
    return await session.scalar(select(Storefront).where(Storefront.seller_id == seller_id))


async def get_or_create(session: AsyncSession, seller: SellerProfile) -> Storefront:
    storefront = await find(session, seller.id)
    if storefront is None:
        storefront = Storefront(seller_id=seller.id, draft_config=default_config(seller))
        session.add(storefront)
        await session.flush()
    return storefront


def merge_draft(storefront: Storefront, body: StorefrontConfigIn, *, premium: bool) -> dict:
    """The draft as it would be after saving `body`. Sections are a premium feature: without
    it, what's saved stays as it is (so nothing is lost when a plan lapses)."""
    assets = {k: storefront.draft_config.get(k) for k in ASSET_KEY.values()}
    saved = storefront.draft_config.get("sections", [])
    config = body.model_dump(mode="json", exclude={"sections"})
    sections = saved
    if body.sections is not None:
        sections = [s.model_dump(mode="json") for s in body.sections]
        if not premium and sections != saved:
            raise OrderError("Arranging your store's sections is part of Premium.", 403)
    if sections:
        config["sections"] = sections
    return {**config, **{k: v for k, v in assets.items() if v}}


def has_unpublished_changes(storefront: Storefront) -> bool:
    return storefront.published_config != storefront.draft_config


def _referenced_keys(*configs: dict | None) -> set[str]:
    return {c[k] for c in configs if c for k in ASSET_KEY.values() if c.get(k)}


def unreferenced(old: dict | None, storefront: Storefront) -> set[str]:
    """Replaced files that neither the draft nor the live store points at any more."""
    keep = _referenced_keys(storefront.draft_config, storefront.published_config)
    return _referenced_keys(old) - keep


def delete_files(keys: set[str]) -> None:
    for key in keys:
        public_storage.delete(key)


def publish(storefront: Storefront) -> set[str]:
    """Makes the draft live. Returns replaced files, to delete once the change is saved."""
    previous = storefront.published_config
    storefront.published_config = dict(storefront.draft_config)
    storefront.published_at = datetime.now(UTC)
    return unreferenced(previous, storefront)


def _open_image(data: bytes) -> Image.Image:
    content_type, _ = validate_upload(data)
    if content_type == "application/pdf":
        raise UploadRejected("Upload a JPG, PNG or WEBP image.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise UploadRejected("We couldn't read that image. Try another file.") from None
    return ImageOps.exif_transpose(img)


def store_asset(data: bytes, kind: AssetKind, seller_id: UUID) -> str:
    img = _open_image(data)
    buf = io.BytesIO()
    if kind == "logo":
        if min(img.size) < 128:
            raise UploadRejected("Logos must be at least 128 by 128 pixels.")
        img = img.convert("RGBA")  # keep transparency
        img.thumbnail((512, 512), Image.Resampling.LANCZOS)
        img.save(buf, "PNG", optimize=True)
        ext = "png"
    else:
        if img.width < 600 or img.height < 200:
            raise UploadRejected("Banners must be at least 600 wide and 200 tall.")
        img = img.convert("RGB")
        img.thumbnail((1920, 1080), Image.Resampling.LANCZOS)
        img.save(buf, "WEBP", quality=82, method=4)
        ext = "webp"
    return public_storage.save(
        f"stores/{seller_id}", buf.getvalue(), ext, name=f"{kind}-{uuid4().hex}"
    )


def app_icon(config: dict, store_name: str, size: int) -> bytes:
    """Square PNG app icon for installing the store: the logo on white, or the store's initial
    on its brand colour. Content stays inside the maskable safe zone (centre 80%)."""
    logo_key = config.get("logo_key")
    logo_path = public_storage.path_for(logo_key) if logo_key else None
    if logo_path and logo_path.exists():
        canvas = Image.new("RGB", (size, size), "white")
        logo = Image.open(logo_path).convert("RGBA")
        box = int(size * 0.68)
        logo = ImageOps.contain(logo, (box, box), Image.Resampling.LANCZOS)
        canvas.paste(logo, ((size - logo.width) // 2, (size - logo.height) // 2), logo)
    else:
        primary = config.get("brand", {}).get("primary", "#0d6e4f")
        canvas = Image.new("RGB", (size, size), primary)
        r, g, b = canvas.getpixel((0, 0))
        text = "#111111" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#ffffff"
        initial = next((c for c in store_name if c.isalnum()), "S").upper()
        ImageDraw.Draw(canvas).text(
            (size / 2, size / 2),
            initial,
            font=ImageFont.load_default(size=int(size * 0.5)),
            fill=text,
            anchor="mm",
        )
    buf = io.BytesIO()
    canvas.save(buf, "PNG", optimize=True)
    return buf.getvalue()


async def verified_seller(session: AsyncSession, slug: str) -> SellerProfile | None:
    return await session.scalar(
        select(SellerProfile).where(
            SellerProfile.slug == slug,
            SellerProfile.verification_status == VerificationStatus.VERIFIED,
        )
    )


async def live_config(session: AsyncSession, seller: SellerProfile) -> tuple[dict, datetime | None]:
    storefront = await find(session, seller.id)
    if storefront is None or storefront.published_config is None:
        return default_config(seller), None
    return storefront.published_config, storefront.published_at


async def store_categories(session: AsyncSession, seller_id: UUID) -> list[StoreCategory]:
    rows = await session.execute(
        select(Category.slug, Category.name, func.count())
        .join(Product, Product.category_id == Category.id)
        .where(Product.seller_id == seller_id, Product.status == ProductStatus.ACTIVE)
        .group_by(Category.id)
        .order_by(func.count().desc(), Category.name)
    )
    return [StoreCategory(slug=s, name=n, count=c) for s, n, c in rows]
