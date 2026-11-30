# ruff: noqa: E501  (demo data tables read better unwrapped)
"""Seed demo sellers and products for local development (never run in production).

Usage (from backend/, or `docker compose exec api ...`):
    SEED_PASSWORD=... uv run python -m scripts.seed_demo
All demo sellers share SEED_PASSWORD. Safe to re-run: existing demo stores are skipped.
"""

import asyncio
import io
import os
import random
from datetime import UTC, datetime

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.crud.user import get_user_by_email
from app.db.session import SessionLocal, engine
from app.models import (
    BusinessType,
    Category,
    FulfilmentType,
    Product,
    ProductCondition,
    ProductImage,
    ProductStatus,
    ProductVariant,
    SellerProfile,
    Storefront,
    User,
    UserRole,
    VerificationStatus,
)
from app.schemas.storefront import StorefrontConfigIn
from app.services.catalog_service import unique_product_slug
from app.services.image_service import process_product_image
from app.services.storefront_service import publish

N = 100  # kobo per naira

SELLERS = [
    ("Nkechi Okafor", "mama-nkechi", "Mama Nkechi Fabrics", "Lagos", "Yaba",
     "Ankara, lace and aso-ebi fabrics, plus made-to-measure outfits."),
    ("Tunde Bakare", "tunde-gadgets", "Tunde Gadgets", "Lagos", "Ikeja",
     "UK-used and brand new phones, laptops and accessories. Computer Village."),
    ("Amina Bello", "amina-beauty", "Amina Beauty Hub", "FCT Abuja", "Wuse 2",
     "Original skincare, fragrances and human hair wigs."),
    ("Chidi Eze", "chidi-home", "Chidi Home & Living", "Enugu", "New Haven",
     "Furniture, kitchenware and home appliances, delivered across the South-East."),
]  # fmt: skip

# (seller slug, category slug, title, brand, condition, fulfilment, lead days, negotiable,
#  options, base price ₦, stock, description)
PRODUCTS = [
    ("mama-nkechi", "fabrics-ankara", "Premium Ankara wax print, 6 yards", "Vlisco", "new",
     "in_stock", None, True, [("Pattern", ["Blue lagoon", "Sunset gold", "Forest"])], 28_000, 12,
     "100% cotton wax print, 6 yards. Colourfast, ideal for gowns, skirts and aso-ebi."),
    ("mama-nkechi", "womens-clothing", "Ankara wrap dress", "Nkechi Couture", "new",
     "in_stock", None, False, [("Size", ["S", "M", "L", "XL"])], 18_500, 5,
     "Hand-sewn wrap dress with puff sleeves. Fully lined. Fits true to size."),
    ("mama-nkechi", "fabrics-ankara", "Swiss voile lace, 5 yards", None, "new",
     "on_request", 5, True, [("Colour", ["Wine", "Champagne", "Emerald", "Royal blue"])], 65_000, None,
     "Original Swiss voile lace with stones. Sourced to order from our Balogun vendor."),
    ("mama-nkechi", "mens-clothing", "Senator kaftan set", "Nkechi Couture", "new",
     "on_request", 7, False, [("Size", ["M", "L", "XL", "XXL"])], 35_000, None,
     "Two-piece senator style kaftan, made to order in cashmere-blend material."),
    ("tunde-gadgets", "smartphones", "iPhone 13 Pro, UK used", "Apple", "used",
     "in_stock", None, True, [("Storage", ["128GB", "256GB"]), ("Colour", ["Graphite", "Sierra blue"])],
     585_000, 2, "Clean UK-used iPhone 13 Pro. Battery health 85%+, Face ID working, 3-month warranty."),
    ("tunde-gadgets", "laptops", "HP EliteBook 840 G6", "HP", "refurbished",
     "in_stock", None, True, [("RAM", ["8GB", "16GB"])], 365_000, 4,
     "Core i5 8th gen, 256GB SSD, 14\" FHD, backlit keyboard. Refurbished with 6-month warranty."),
    ("tunde-gadgets", "smartphones", "Samsung Galaxy S24 Ultra", "Samsung", "new",
     "on_request", 3, True, [("Storage", ["256GB", "512GB"])], 1_650_000, None,
     "Brand new, sealed. Ordered from our distributor when you confirm."),
    ("tunde-gadgets", "phone-accessories", "Oraimo 20,000mAh power bank", "Oraimo", "new",
     "in_stock", None, False, [], 24_500, 30, "Fast-charging power bank with 2 USB-A ports and USB-C PD 22.5W."),
    ("tunde-gadgets", "power-solar", "1.5kVA inverter + 2 batteries", "Felicity", "new",
     "on_request", 10, True, [], 780_000, None,
     "Complete backup kit: 1.5kVA pure sine wave inverter with 2 x 200Ah tubular batteries. Installation in Lagos available."),
    ("amina-beauty", "hair-wigs", "Bone straight human hair wig", "Amina Hair", "new",
     "in_stock", None, True, [("Length", ["12 inches", "16 inches", "20 inches", "24 inches"])],
     145_000, 3, "Double-drawn Vietnamese bone straight, 13x4 frontal, 200% density."),
    ("amina-beauty", "skincare", "Vitamin C brightening serum, 30ml", "Glow Lab", "new",
     "in_stock", None, False, [], 12_500, 40, "20% vitamin C with hyaluronic acid. Fades dark spots in 4-6 weeks."),
    ("amina-beauty", "fragrances", "Oud perfume oil, 12ml", "Arabian Nights", "new",
     "in_stock", None, False, [("Scent", ["Oud Royale", "Musk Tahara", "Amber Wood"])], 8_000, 25,
     "Long-lasting alcohol-free perfume oil from Dubai."),
    ("amina-beauty", "makeup", "Full-coverage foundation", "Zaron", "new",
     "in_stock", None, False, [("Shade", ["Honey", "Cocoa", "Espresso", "Mocha"])], 9_500, 18,
     "Matte finish, made for African skin tones. 30ml."),
    ("chidi-home", "furniture", "3-seater fabric sofa", "Chidi Living", "new",
     "on_request", 14, True, [("Colour", ["Grey", "Navy", "Mustard"])], 420_000, None,
     "Hardwood frame, high-density foam. Built to order by our Enugu workshop."),
    ("chidi-home", "kitchen-dining", "Non-stick cookware set, 10 pieces", "Prestige", "new",
     "in_stock", None, False, [], 68_000, 9, "Granite-coated pots and pans with glass lids. Gas and electric safe."),
    ("chidi-home", "home-appliances", "Standing fan, 18 inches", "Binatone", "new",
     "in_stock", None, True, [], 42_000, 15, "Quiet 3-speed standing fan with remote control and timer."),
    ("chidi-home", "home-decor", "Handwoven Aso-oke throw pillows (pair)", None, "new",
     "in_stock", None, False, [("Colour", ["Indigo", "Terracotta"])], 15_000, 0,
     "Pair of 45cm cushions in handwoven aso-oke from Iseyin."),
]  # fmt: skip

# seller slug -> storefront brand and content
STOREFRONTS = {
    "mama-nkechi": ({"primary": "#8b1e5b", "accent": "#f2a900", "font": "playfair", "corners": "pill"},
                    "Fabrics that turn heads at every owambe", "New Ankara prints just landed"),
    "tunde-gadgets": ({"primary": "#1d4ed8", "accent": "#22d3ee", "font": "space-grotesk", "corners": "sharp", "mode": "dark"},
                      "Clean UK-used and brand new gadgets", "3-month warranty on every used phone"),
    "amina-beauty": ({"primary": "#9d174d", "accent": "#f9a8d4", "font": "poppins", "corners": "rounded", "mode": "light"},
                     "Original beauty products, no stories", ""),
    "chidi-home": ({"primary": "#7c4a1e", "accent": "#84cc16", "font": "lora", "corners": "rounded"},
                   "Make your house feel like home", "Delivery across the South-East"),
}  # fmt: skip


async def seed_storefronts(session) -> None:
    """Give each demo store its own published brand (skips stores that already have one)."""
    for slug, (brand, tagline, announcement) in STOREFRONTS.items():
        seller = await session.scalar(select(SellerProfile).where(SellerProfile.slug == slug))
        if seller is None or await session.scalar(
            select(Storefront.id).where(Storefront.seller_id == seller.id)
        ):
            continue
        config = StorefrontConfigIn(
            brand=brand,
            content={
                "tagline": tagline,
                "announcement": announcement,
                "about": seller.description or "",
            },
            social={"instagram": slug.replace("-", "."), "whatsapp": "08030000000"},
        ).model_dump(exclude={"sections"})
        storefront = Storefront(seller_id=seller.id, draft_config=config)
        publish(storefront)
        session.add(storefront)
        print(f"storefront {slug}")


PALETTE = [(13, 110, 79), (180, 83, 9), (29, 78, 216), (157, 23, 77), (71, 85, 105), (124, 58, 237)]


def demo_image(title: str, variant_hint: str, seed: int) -> bytes:
    rnd = random.Random(seed)
    base = rnd.choice(PALETTE)
    img = Image.new("RGB", (1200, 1200), (245, 244, 240))
    d = ImageDraw.Draw(img)
    for i in range(0, 1200, 60):  # simple diagonal pattern
        d.line([(i, 0), (0, i)], fill=tuple(min(255, c + 150) for c in base), width=14)
    d.rounded_rectangle([140, 240, 1060, 960], radius=60, fill=base)
    font = ImageFont.load_default(size=58)
    small = ImageFont.load_default(size=40)
    words, lines, line = title.split(), [], ""
    for w in words:
        if len(line + " " + w) > 22:
            lines.append(line)
            line = w
        else:
            line = (line + " " + w).strip()
    lines.append(line)
    y = 600 - len(lines) * 38
    for text in lines:
        d.text((600, y), text, font=font, fill="white", anchor="mm")
        y += 76
    if variant_hint:
        d.text((600, 900), variant_hint, font=small, fill=(255, 255, 255), anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


async def main() -> None:
    if settings.is_production:
        raise SystemExit("Refusing to seed demo data in production.")
    password = os.environ.get("SEED_PASSWORD")
    if not password or len(password) < 8:
        raise SystemExit("Set SEED_PASSWORD (8+ characters) for the demo seller accounts.")

    async with SessionLocal() as session:
        categories = {c.slug: c for c in await session.scalars(select(Category))}
        sellers: dict[str, SellerProfile] = {}
        for name, slug, store, state, city, about in SELLERS:
            email = f"{slug}@demo.cartopia.ng"
            if await get_user_by_email(session, email):
                print(f"skip {store} (exists)")
                continue
            user = User(
                email=email,
                full_name=name,
                phone="+2348030000000",
                password_hash=hash_password(password),
                roles=[UserRole.BUYER.value, UserRole.SELLER.value],
            )
            profile = SellerProfile(
                user=user, store_name=store, slug=slug, description=about,
                phone="+2348030000000", business_type=BusinessType.INDIVIDUAL,
                state=state, city=city, address="Demo address",
                verification_status=VerificationStatus.VERIFIED,
                submitted_at=datetime.now(UTC), reviewed_at=datetime.now(UTC),
            )  # fmt: skip
            session.add_all([user, profile])
            sellers[slug] = profile
            print(f"seller {store} <{email}>")
        await session.flush()

        for i, (
            s_slug,
            c_slug,
            title,
            brand,
            cond,
            ful,
            lead,
            nego,
            options,
            base,
            stock,
            desc,
        ) in enumerate(PRODUCTS):
            seller = sellers.get(s_slug)
            if seller is None:
                continue
            rnd = random.Random(i)
            opts = [{"name": n, "values": v} for n, v in options]
            combos: list[dict[str, str]] = [{}]
            for n, values in options:
                combos = [{**c, n: v} for c in combos for v in values]
            product = Product(
                seller_id=seller.id, category_id=categories[c_slug].id, title=title,
                slug=await unique_product_slug(session, title), description=desc, brand=brand,
                condition=ProductCondition(cond), fulfilment_type=FulfilmentType(ful),
                lead_time_days=lead, is_negotiable=nego, allow_instalments=base * N >= 5_000_000,
                options=opts, status=ProductStatus.ACTIVE, published_at=datetime.now(UTC), tags=[],
            )  # fmt: skip
            for pos, combo in enumerate(combos):
                bump = (
                    1 + 0.12 * pos
                    if options and options[0][0] in ("Storage", "Length", "RAM")
                    else 1
                )
                price = round(base * bump / 500) * 500 * N
                product.variants.append(
                    ProductVariant(
                        option_values=combo, position=pos, price=price,
                        compare_at_price=round(price * 1.15 / 50_000) * 50_000 if rnd.random() < 0.3 else None,
                        min_offer_price=round(price * 0.85 / 10_000) * 10_000 if nego else None,
                        stock_quantity=None if ful == "on_request" else (stock if pos == 0 else rnd.randint(0, 8)),
                        price_updated_at=datetime.now(UTC),
                    )
                )  # fmt: skip
            session.add(product)
            await session.flush()
            hints = [" / ".join(c.values()) for c in combos[:2]] if options else [""]
            for pos, hint in enumerate(hints):
                stored = process_product_image(
                    demo_image(title, hint, i * 10 + pos), f"products/{product.id}"
                )
                session.add(
                    ProductImage(
                        product_id=product.id, key_full=stored.key_full, key_thumb=stored.key_thumb,
                        width=stored.width, height=stored.height, alt=title, position=pos,
                    )
                )  # fmt: skip
            print(f"  + {title} ({len(combos)} variant{'s' if len(combos) > 1 else ''})")
        await seed_storefronts(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
