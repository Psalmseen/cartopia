"""Marketplace listing, search, facets and autocomplete (plan §5.1)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Select, and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import public_url
from app.models import (
    Category,
    FulfilmentType,
    Product,
    ProductCondition,
    ProductImage,
    ProductStatus,
    ProductVariant,
    SellerProfile,
    UserEvent,
    VerificationStatus,
)
from app.schemas.marketplace import (
    Facets,
    FacetValue,
    ProductCard,
    ProductSearchResult,
    SortOption,
    Suggestion,
)

CONDITION_LABELS = {"new": "Brand new", "used": "Used (Tokunbo)", "refurbished": "Refurbished"}
FULFILMENT_LABELS = {"in_stock": "In stock", "on_request": "Pre-order"}
FUZZY_THRESHOLD = 0.4  # word_similarity cut-off for typo tolerance
TOP_RATED = 4  # stars


@dataclass
class SearchParams:
    q: str | None = None
    category_ids: list[UUID] = field(default_factory=list)
    min_price: int | None = None
    max_price: int | None = None
    conditions: list[ProductCondition] = field(default_factory=list)
    fulfilment: FulfilmentType | None = None
    negotiable: bool = False
    instalments: bool = False
    states: list[str] = field(default_factory=list)
    store_slug: str | None = None
    in_stock_only: bool = False
    top_rated: bool = False
    sort: SortOption | None = None
    page: int = 1
    limit: int = 24


def _tsquery(q: str):
    return func.websearch_to_tsquery("english", q)


def _filters(p: SearchParams, skip: str | None = None) -> list:
    """WHERE clauses. `skip` leaves one facet's own filter out, so its counts show alternatives."""
    where = [
        Product.status == ProductStatus.ACTIVE,
        SellerProfile.verification_status == VerificationStatus.VERIFIED,
    ]
    if p.q:
        where.append(
            or_(
                Product.search_vector.op("@@")(_tsquery(p.q)),
                func.word_similarity(p.q, Product.title) >= FUZZY_THRESHOLD,
            )
        )
    if p.category_ids and skip != "category":
        where.append(Product.category_id.in_(p.category_ids))
    if skip != "price":
        if p.min_price is not None:
            where.append(Product.price_max >= p.min_price)
        if p.max_price is not None:
            where.append(Product.price_min <= p.max_price)
    if p.conditions and skip != "condition":
        where.append(Product.condition.in_(p.conditions))
    if p.fulfilment and skip != "fulfilment":
        where.append(Product.fulfilment_type == p.fulfilment)
    if p.negotiable:
        where.append(Product.is_negotiable.is_(True))
    if p.instalments:
        where.append(Product.allow_instalments.is_(True))
    if p.states and skip != "state":
        where.append(SellerProfile.state.in_(p.states))
    if p.store_slug:
        where.append(SellerProfile.slug == p.store_slug)
    if p.in_stock_only:
        where.append(Product.in_stock.is_(True))
    if p.top_rated and skip != "rating":
        where.append(Product.rating_avg >= TOP_RATED)
    return where


def _base(*cols) -> Select:
    return (
        select(*cols)
        .select_from(Product)
        .join(SellerProfile, SellerProfile.id == Product.seller_id)
    )


async def category_ids_for_slug(
    session: AsyncSession, slug: str
) -> tuple[Category | None, list[UUID]]:
    """A department slug expands to all its categories."""
    cat = await session.scalar(select(Category).where(Category.slug == slug, Category.is_active))
    if cat is None:
        return None, []
    if cat.parent_id is None:
        children = await session.scalars(select(Category.id).where(Category.parent_id == cat.id))
        return cat, list(children)
    return cat, [cat.id]


async def category_affinity(
    session: AsyncSession, user_id: UUID | None, session_id: UUID | None
) -> dict[UUID, int]:
    """Categories this visitor engaged with recently (views weigh 1, searches clicks 2)."""
    who = []
    if user_id:
        who.append(UserEvent.user_id == user_id)
    if session_id:
        who.append(UserEvent.session_id == session_id)
    if not who:
        return {}
    cat = func.coalesce(UserEvent.category_id, Product.category_id)
    rows = await session.execute(
        select(cat, func.count())
        .select_from(UserEvent)
        .outerjoin(Product, Product.id == UserEvent.product_id)
        .where(
            or_(*who),
            UserEvent.created_at >= datetime.now(UTC) - timedelta(days=30),
            cat.is_not(None),
        )
        .group_by(cat)
        .order_by(func.count().desc())
        .limit(8)
    )
    return {c: n for c, n in rows}


async def search_products(
    session: AsyncSession,
    p: SearchParams,
    user_id: UUID | None = None,
    session_id: UUID | None = None,
) -> ProductSearchResult:
    sort: SortOption = p.sort or ("relevance" if p.q else "recommended")
    if sort == "relevance" and not p.q:
        sort = "recommended"
    where = _filters(p)

    total = await session.scalar(_base(func.count()).where(*where)) or 0

    popularity = func.ln(Product.view_count + 2)  # dampened views
    order: list = []
    personalized = False
    if sort == "relevance" and p.q:
        rank = func.ts_rank_cd(Product.search_vector, _tsquery(p.q)) + func.word_similarity(
            p.q, Product.title
        )
        order = [rank.desc(), popularity.desc()]
    elif sort == "newest":
        order = [Product.published_at.desc()]
    elif sort == "price_asc":
        order = [Product.price_min.asc()]
    elif sort == "price_desc":
        order = [Product.price_max.desc()]
    elif sort == "rating":
        # Average first, then how many agree; unrated products last.
        order = [
            Product.rating_avg.desc().nulls_last(),
            Product.rating_count.desc(),
            popularity.desc(),
        ]
    elif sort == "popular":
        order = [Product.view_count.desc(), Product.published_at.desc()]
    else:  # recommended: personalised by category affinity, then popularity
        affinity = await category_affinity(session, user_id, session_id)
        if affinity:
            personalized = True
            boost = case(
                *[(Product.category_id == cid, literal(n)) for cid, n in affinity.items()],
                else_=literal(0),
            )
            order = [func.ln(boost + 1).desc(), popularity.desc(), Product.published_at.desc()]
        else:
            order = [popularity.desc(), Product.published_at.desc()]

    limit = max(1, min(p.limit, 60))
    page = max(1, p.page)
    rows = (
        await session.execute(
            _base(Product, SellerProfile)
            .where(*where)
            .order_by(*order, Product.id)
            .limit(limit)
            .offset((page - 1) * limit)
        )
    ).all()
    cards = await _cards(session, rows)

    return ProductSearchResult(
        items=cards,
        total=total,
        page=page,
        pages=max(1, -(-total // limit)),
        sort=sort,
        facets=await _facets(session, p),
        personalized=personalized,
    )


async def _cards(session: AsyncSession, rows) -> list[ProductCard]:
    ids = [prod.id for prod, _ in rows]
    if not ids:
        return []
    covers = dict(
        (
            await session.execute(
                select(ProductImage.product_id, ProductImage.key_thumb).where(
                    ProductImage.product_id.in_(ids), ProductImage.position == 0
                )
            )
        ).all()
    )
    variant_stats = {
        pid: (compare, updated)
        for pid, compare, updated in (
            await session.execute(
                select(
                    ProductVariant.product_id,
                    func.max(ProductVariant.compare_at_price),
                    func.max(ProductVariant.price_updated_at),
                )
                .where(ProductVariant.product_id.in_(ids), ProductVariant.is_active)
                .group_by(ProductVariant.product_id)
            )
        ).all()
    }
    return [
        ProductCard(
            id=prod.id,
            slug=prod.slug,
            title=prod.title,
            thumb_url=public_url(covers[prod.id]) if prod.id in covers else None,
            price_min=prod.price_min or 0,
            price_max=prod.price_max or 0,
            compare_at_price=variant_stats.get(prod.id, (None, None))[0],
            condition=prod.condition,
            fulfilment_type=prod.fulfilment_type,
            lead_time_days=prod.lead_time_days,
            is_negotiable=prod.is_negotiable,
            allow_instalments=prod.allow_instalments,
            in_stock=prod.in_stock,
            rating_avg=float(prod.rating_avg) if prod.rating_avg is not None else None,
            rating_count=prod.rating_count,
            price_updated_at=variant_stats.get(prod.id, (None, None))[1],
            store_name=seller.store_name,
            store_slug=seller.slug,
            store_state=seller.state,
        )
        for prod, seller in rows
    ]


async def _facets(session: AsyncSession, p: SearchParams) -> Facets:
    async def grouped(col, skip):
        rows = await session.execute(
            _base(col, func.count()).where(*_filters(p, skip)).group_by(col)
        )
        return [(v, n) for v, n in rows if v is not None]

    cats = await grouped(Product.category_id, "category")
    names: dict = {}
    if cats:
        rows = await session.execute(
            select(Category.id, Category.slug, Category.name).where(
                Category.id.in_([c for c, _ in cats])
            )
        )
        names = {cid: (slug, name) for cid, slug, name in rows}
    conds = await grouped(Product.condition, "condition")
    fulf = await grouped(Product.fulfilment_type, "fulfilment")
    states = await grouped(SellerProfile.state, "state")
    where = _filters(p)
    flags = (
        await session.execute(
            _base(
                func.count().filter(Product.is_negotiable),
                func.count().filter(Product.allow_instalments),
            ).where(*where)
        )
    ).one()
    top_rated = await session.scalar(
        _base(func.count()).where(*_filters(p, "rating"), Product.rating_avg >= TOP_RATED)
    )
    bounds = (
        await session.execute(
            _base(func.min(Product.price_min), func.max(Product.price_max)).where(
                *_filters(p, "price")
            )
        )
    ).one()

    def fv(rows, labels=None):
        out = [
            FacetValue(
                value=str(getattr(v, "value", v)),
                label=(labels or {}).get(getattr(v, "value", v), str(v)),
                count=n,
            )
            for v, n in rows
        ]
        return sorted(out, key=lambda f: (-f.count, f.label))

    return Facets(
        categories=sorted(
            [
                FacetValue(value=names[c][0], label=names[c][1], count=n)
                for c, n in cats
                if c in names
            ],
            key=lambda f: (-f.count, f.label),
        ),
        conditions=fv(conds, CONDITION_LABELS),
        fulfilment=fv(fulf, FULFILMENT_LABELS),
        states=fv(states),
        negotiable=flags[0],
        instalments=flags[1],
        top_rated=top_rated or 0,
        price_min=bounds[0],
        price_max=bounds[1],
    )


async def suggest(session: AsyncSession, q: str, store_slug: str | None = None) -> list[Suggestion]:
    """Marketplace autocomplete; with `store_slug`, only that store's products."""
    q = q.strip()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    visible = and_(
        Product.status == ProductStatus.ACTIVE,
        SellerProfile.verification_status == VerificationStatus.VERIFIED,
        *([SellerProfile.slug == store_slug] if store_slug else []),
    )
    sim = func.word_similarity(q, Product.title)
    products = (
        await session.execute(
            _base(Product.title, Product.slug, Product.id)
            .where(visible, or_(Product.title.ilike(like), sim >= FUZZY_THRESHOLD))
            .order_by(Product.title.ilike(f"{q}%").desc(), sim.desc(), Product.view_count.desc())
            .limit(6)
        )
    ).all()
    covers = (
        dict(
            (
                await session.execute(
                    select(ProductImage.product_id, ProductImage.key_thumb).where(
                        ProductImage.product_id.in_([r.id for r in products]),
                        ProductImage.position == 0,
                    )
                )
            ).all()
        )
        if products
        else {}
    )
    if store_slug:
        # Inside a storefront, never suggest other stores or marketplace-wide categories.
        return [
            Suggestion(
                kind="product",
                label=r.title,
                slug=r.slug,
                thumb_url=public_url(covers[r.id]) if r.id in covers else None,
            )
            for r in products
        ]
    categories = (
        await session.execute(
            select(Category.name, Category.slug, Category.parent_id)
            .where(Category.is_active, Category.name.ilike(like))
            .order_by(Category.parent_id.is_(None).desc(), Category.name)
            .limit(3)
        )
    ).all()
    stores = (
        await session.execute(
            select(SellerProfile.store_name, SellerProfile.slug, SellerProfile.state)
            .where(
                SellerProfile.verification_status == VerificationStatus.VERIFIED,
                or_(
                    SellerProfile.store_name.ilike(like),
                    func.word_similarity(q, SellerProfile.store_name) >= FUZZY_THRESHOLD,
                ),
            )
            .limit(3)
        )
    ).all()
    return (
        [
            Suggestion(
                kind="product",
                label=r.title,
                slug=r.slug,
                thumb_url=public_url(covers[r.id]) if r.id in covers else None,
            )
            for r in products
        ]
        + [
            Suggestion(
                kind="category",
                label=r.name,
                slug=r.slug,
                hint="Department" if r.parent_id is None else "Category",
            )
            for r in categories
        ]
        + [Suggestion(kind="store", label=r.store_name, slug=r.slug, hint=r.state) for r in stores]
    )
