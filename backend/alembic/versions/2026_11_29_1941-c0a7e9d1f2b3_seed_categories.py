"""seed the category tree (departments → categories)

Reference data for the marketplace (plan §5.1). IDs are deterministic (uuid5 of the slug) so
the seed is stable across environments; admins can extend it later.

Revision ID: c0a7e9d1f2b3
Revises: dfd4774493c1
Create Date: 2026-11-29
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "c0a7e9d1f2b3"
down_revision: str | None = "dfd4774493c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (department name, slug, lucide icon, [(category name, slug), ...])
TREE = [
    ("Fashion", "fashion", "shirt", [
        ("Women's Clothing", "womens-clothing"), ("Men's Clothing", "mens-clothing"),
        ("Fabrics & Ankara", "fabrics-ankara"), ("Shoes", "shoes"), ("Bags", "bags"),
        ("Jewellery & Watches", "jewellery-watches"), ("Kids' Fashion", "kids-fashion"),
    ]),
    ("Phones & Tablets", "phones-tablets", "smartphone", [
        ("Smartphones", "smartphones"), ("Tablets", "tablets"),
        ("Phone Accessories", "phone-accessories"), ("Feature Phones", "feature-phones"),
    ]),
    ("Computing", "computing", "laptop", [
        ("Laptops", "laptops"), ("Desktops & Monitors", "desktops-monitors"),
        ("Computer Accessories", "computer-accessories"), ("Storage", "storage"),
    ]),
    ("Electronics", "electronics", "tv", [
        ("TVs & Audio", "tvs-audio"), ("Cameras", "cameras"), ("Gaming", "gaming"),
        ("Power & Solar", "power-solar"),
    ]),
    ("Home & Kitchen", "home-kitchen", "sofa", [
        ("Furniture", "furniture"), ("Kitchen & Dining", "kitchen-dining"),
        ("Home Decor", "home-decor"), ("Bedding", "bedding"),
        ("Home Appliances", "home-appliances"),
    ]),
    ("Beauty & Health", "beauty-health", "sparkles", [
        ("Hair & Wigs", "hair-wigs"), ("Makeup", "makeup"), ("Skincare", "skincare"),
        ("Fragrances", "fragrances"), ("Health & Wellness", "health-wellness"),
    ]),
    ("Groceries", "groceries", "shopping-basket", [
        ("Food Cupboard", "food-cupboard"), ("Beverages", "beverages"),
        ("Household Supplies", "household-supplies"),
    ]),
    ("Baby & Kids", "baby-kids", "baby", [
        ("Baby Care", "baby-care"), ("Toys & Games", "toys-games"),
        ("School Supplies", "school-supplies"),
    ]),
    ("Sports & Outdoors", "sports-outdoors", "dumbbell", [
        ("Fitness", "fitness"), ("Sportswear", "sportswear"), ("Outdoor", "outdoor"),
    ]),
    ("Automotive", "automotive", "car", [
        ("Car Parts", "car-parts"), ("Car Accessories", "car-accessories"),
        ("Car Care", "car-care"),
    ]),
]  # fmt: skip


def _id(slug: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"cartopia:category:{slug}"))


categories = sa.table(
    "categories",
    sa.column("id", sa.Uuid),
    sa.column("parent_id", sa.Uuid),
    sa.column("name", sa.String),
    sa.column("slug", sa.String),
    sa.column("icon", sa.String),
    sa.column("sort_order", sa.Integer),
)


def upgrade() -> None:
    rows = []
    for d_i, (name, slug, icon, children) in enumerate(TREE):
        rows.append(
            {"id": _id(slug), "parent_id": None, "name": name, "slug": slug, "icon": icon,
             "sort_order": d_i}
        )  # fmt: skip
        for c_i, (c_name, c_slug) in enumerate(children):
            rows.append(
                {"id": _id(c_slug), "parent_id": _id(slug), "name": c_name, "slug": c_slug,
                 "icon": None, "sort_order": c_i}
            )  # fmt: skip
    op.bulk_insert(categories, rows)


def downgrade() -> None:
    slugs = [c for _, _, _, ch in TREE for _, c in ch] + [s for _, s, _, _ in TREE]
    op.execute(categories.delete().where(categories.c.slug.in_(slugs[: -len(TREE)])))
    op.execute(categories.delete().where(categories.c.slug.in_(slugs[-len(TREE) :])))
