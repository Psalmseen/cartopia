"""Product suggestions from the shopper's activity (plan §5.2).

T0  the footprint (`user_events`)
T1  simple rules: trending in your categories, frequently bought together
T2  similarity between product vectors and the shopper's recency-weighted taste
T3  "shoppers like you", rebuilt nightly by matrix factorisation

Turning personalization off stops new activity being recorded and stops any of it being used.
Everything shown is checked again when served: only listed, in-stock products of verified
sellers, never the shopper's own, and nothing they've already bought.
"""

import asyncio
import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

import numpy as np
from sqlalchemy import and_, case, delete, distinct, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.redis import redis_client
from app.models import (
    EMBEDDING_DIM,
    Category,
    CollaborativePick,
    EventType,
    FulfilmentStatus,
    Order,
    OrderItem,
    OrderStatus,
    Product,
    ProductEmbedding,
    ProductStatus,
    SellerOrder,
    SellerProfile,
    User,
    UserEvent,
    VerificationStatus,
)
from app.schemas.recommendation import Rail, Recommendations
from app.services import als, embeddings, product_cards

# How much each kind of activity says about what someone wants.
WEIGHTS = {
    EventType.VIEW_PRODUCT: 1.0,
    EventType.SHARE_PRODUCT: 2.0,
    EventType.WISHLIST_ADD: 3.0,
    EventType.CHAT_STARTED: 3.0,
    EventType.AVAILABILITY_ASKED: 3.5,
    EventType.OFFER_MADE: 4.0,
    EventType.ADD_TO_CART: 4.0,
    EventType.PURCHASE: 5.0,
    EventType.REVIEW: 3.0,  # only a good one (4 stars or more)
}
REPEATS = 3  # the same action on the same product counts at most this often
HALF_LIFE_DAYS = 14
HISTORY_DAYS = 90
HISTORY_LIMIT = 500
SEARCHES = 5
SEARCH_WEIGHT = 1.5

MIN_SIMILARITY = 0.12  # below this, two products have nothing real in common
MIN_BUYERS_TOGETHER = 2  # never reveal what a single buyer bought
TRENDING_DAYS = 7
RAIL = 12
MIN_RAIL = 2  # a "for you" row of one looks broken

CACHE_SECONDS = 300
VERSION_SECONDS = 86400

# Collaborative filtering (T3)
CF_DAYS = 180
CF_MIN_USERS = 3
CF_MIN_PRODUCTS = 3
CF_MAX_STRENGTH = 10.0
CF_MIN_SCORE = 0.05
CF_PICKS = 24
CF_LOCK = 7_411_001  # advisory lock: one rebuild at a time

NOT_BOUGHT = (FulfilmentStatus.PENDING_PAYMENT, FulfilmentStatus.CANCELLED)


@dataclass(frozen=True)
class Visitor:
    user: User | None = None
    session_id: UUID | None = None

    @property
    def enabled(self) -> bool:
        return self.user is None or self.user.personalization_enabled

    def history(self):
        """A WHERE clause for this visitor's own activity, or None if there's none to use.

        A browser id only reaches activity done while signed out: what a signed-in person did
        belongs to their account, and isn't shown to whoever uses the browser next."""
        if not self.enabled:
            return None
        mine = []
        if self.user:
            mine.append(UserEvent.user_id == self.user.id)
        if self.session_id:
            mine.append(and_(UserEvent.session_id == self.session_id, UserEvent.user_id.is_(None)))
        return or_(*mine) if mine else None


# ----- recording (T0) -----


async def touch(*identities: UUID | None) -> None:
    """Forget cached suggestions for these shoppers."""
    for identity in identities:
        if identity:
            key = f"recs:version:{identity}"
            await redis_client.incr(key)
            await redis_client.expire(key, VERSION_SECONDS)


async def record(
    session: AsyncSession,
    user_id: UUID,
    type_: EventType,
    *,
    product_id: UUID | None = None,
    category_id: UUID | None = None,
    properties: dict | None = None,
) -> None:
    """Note something a signed-in shopper did on the server side. The caller commits."""
    user = await session.get(User, user_id)
    if user is None or not user.personalization_enabled:
        return
    session.add(
        UserEvent(
            user_id=user_id,
            session_id=user_id,
            event_type=type_,
            product_id=product_id,
            category_id=category_id,
            properties=properties or {},
        )
    )
    await touch(user_id)


# ----- what we know about a shopper -----


def _strength(type_: EventType, properties: dict | None) -> float:
    if type_ == EventType.REVIEW:
        rating = (properties or {}).get("rating")
        if not isinstance(rating, int) or rating < 4:
            return 0.0
    return WEIGHTS.get(type_, 0.0)


def _decay(when: datetime, now: datetime) -> float:
    return 0.5 ** (max(0.0, (now - when).total_seconds()) / 86400 / HALF_LIFE_DAYS)


@dataclass
class Profile:
    products: dict[UUID, float] = field(default_factory=dict)  # recency-weighted interest
    latest: list[UUID] = field(default_factory=list)  # most recent first
    categories: dict[UUID, float] = field(default_factory=dict)  # share of interest, 0 to 1
    vector: list[float] | None = None
    bought: set[UUID] = field(default_factory=set)


async def bought_by(session: AsyncSession, user_id: UUID) -> set[UUID]:
    rows = await session.scalars(
        select(OrderItem.product_id)
        .join(SellerOrder, SellerOrder.id == OrderItem.seller_order_id)
        .join(Order, Order.id == SellerOrder.order_id)
        .where(
            Order.buyer_id == user_id,
            Order.status == OrderStatus.PAID,
            SellerOrder.status.not_in(NOT_BOUGHT),
            OrderItem.product_id.is_not(None),
        )
    )
    return set(rows)


async def _already_bought(session: AsyncSession, visitor: Visitor) -> set[UUID]:
    if visitor.user and visitor.enabled:
        return await bought_by(session, visitor.user.id)
    return set()


async def profile(session: AsyncSession, visitor: Visitor) -> Profile:
    found = Profile(bought=await _already_bought(session, visitor))
    mine = visitor.history()
    if mine is None:
        return found
    now = datetime.now(UTC)
    events = (
        await session.execute(
            select(
                UserEvent.event_type,
                UserEvent.product_id,
                UserEvent.category_id,
                UserEvent.query,
                UserEvent.properties,
                UserEvent.created_at,
            )
            .where(mine, UserEvent.created_at >= now - timedelta(days=HISTORY_DAYS))
            .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
            .limit(HISTORY_LIMIT)
        )
    ).all()

    products: dict[UUID, float] = defaultdict(float)
    categories: dict[UUID, float] = defaultdict(float)
    repeats: dict[tuple, int] = defaultdict(int)
    searches: dict[str, float] = {}
    for e in events:
        recency = _decay(e.created_at, now)
        if e.event_type == EventType.SEARCH and e.query and len(searches) < SEARCHES:
            searches.setdefault(e.query.lower(), recency)
        elif e.event_type == EventType.VIEW_CATEGORY and e.category_id:
            key = (e.event_type, e.category_id)
            repeats[key] += 1
            if repeats[key] <= REPEATS:
                categories[e.category_id] += recency
        elif e.product_id and (strength := _strength(e.event_type, e.properties)):
            key = (e.event_type, e.product_id)
            repeats[key] += 1
            if repeats[key] <= REPEATS:
                if e.product_id not in products:
                    found.latest.append(e.product_id)
                products[e.product_id] += strength * recency
    found.products = dict(products)

    vectors = await product_vectors(session, list(products))
    if products:
        owners = await session.execute(
            select(Product.id, Product.category_id).where(Product.id.in_(list(products)))
        )
        for product_id, category_id in owners:
            categories[category_id] += products[product_id]
    if total := sum(categories.values()):
        found.categories = {c: w / total for c, w in categories.items()}

    taste = np.zeros(EMBEDDING_DIM)
    for product_id, vector in vectors.items():
        taste += np.asarray(vector) * products[product_id]
    for query, recency in searches.items():
        words = {f"word:{w}": 1.0 for w in embeddings.words(query)}
        taste += np.asarray(embeddings.embed(words)) * recency * SEARCH_WEIGHT
    if taste.any():
        found.vector = embeddings.normalize(taste.tolist())
    return found


async def product_vectors(session: AsyncSession, ids: list[UUID]) -> dict[UUID, list[float]]:
    if not ids:
        return {}
    rows = await session.execute(
        select(ProductEmbedding.product_id, ProductEmbedding.embedding).where(
            ProductEmbedding.product_id.in_(ids)
        )
    )
    return {pid: [float(v) for v in vector] for pid, vector in rows}


async def ranking(session: AsyncSession, visitor: Visitor):
    """The "recommended" sort order as a SQL expression over `Product`, or None when there's
    nothing to personalise with."""
    who = await profile(session, visitor)
    if not who.categories and who.vector is None:
        return None
    score = literal(0.0)
    if who.categories:
        top = sorted(who.categories.items(), key=lambda c: -c[1])[:8]
        score = score + case(
            *[(Product.category_id == cid, literal(1 + share)) for cid, share in top],
            else_=literal(0.0),
        )
    if who.vector is not None:
        similarity = (
            select(1 - ProductEmbedding.embedding.cosine_distance(who.vector))
            .where(ProductEmbedding.product_id == Product.id)
            .scalar_subquery()
        )
        score = score + func.greatest(func.coalesce(similarity, 0.0), 0.0)
    return score


# ----- candidate lists -----


def visible(visitor: Visitor, store: str | None = None) -> list:
    """What may be suggested to this visitor (over `Product` joined to `SellerProfile`)."""
    where = [
        Product.status == ProductStatus.ACTIVE,
        Product.in_stock.is_(True),
        SellerProfile.verification_status == VerificationStatus.VERIFIED,
    ]
    if store:
        where.append(SellerProfile.slug == store)
    if visitor.user:
        where.append(SellerProfile.user_id != visitor.user.id)
    return where


def _listing(*columns, where: list, exclude: set[UUID]):
    query = (
        select(*columns)
        .select_from(Product)
        .join(SellerProfile, SellerProfile.id == Product.seller_id)
        .where(*where)
    )
    return query.where(Product.id.not_in(exclude)) if exclude else query


async def similar(
    session: AsyncSession,
    vector: list[float],
    where: list,
    exclude: set[UUID],
    limit: int = RAIL,
) -> list[tuple[UUID, float]]:
    """(product, similarity), closest first."""
    distance = ProductEmbedding.embedding.cosine_distance(vector)
    rows = await session.execute(
        _listing(Product.id, distance, where=where, exclude=exclude)
        .join(ProductEmbedding, ProductEmbedding.product_id == Product.id)
        .where(distance <= 1 - MIN_SIMILARITY)
        .order_by(distance, Product.id)
        .limit(limit)
    )
    return [(pid, 1 - float(d)) for pid, d in rows]


async def popular(
    session: AsyncSession,
    where: list,
    exclude: set[UUID],
    *,
    category_ids: list[UUID] | None = None,
    limit: int = RAIL,
) -> list[UUID]:
    """Most visitors in the last week first, then most viewed overall."""
    opted_out = select(User.id).where(User.personalization_enabled.is_(False))
    recent = (
        select(
            UserEvent.product_id,
            func.count(distinct(func.coalesce(UserEvent.user_id, UserEvent.session_id))).label(
                "visitors"
            ),
        )
        .where(
            UserEvent.created_at >= datetime.now(UTC) - timedelta(days=TRENDING_DAYS),
            UserEvent.product_id.is_not(None),
            or_(UserEvent.user_id.is_(None), UserEvent.user_id.not_in(opted_out)),
        )
        .group_by(UserEvent.product_id)
        .subquery()
    )
    query = _listing(Product.id, where=where, exclude=exclude).outerjoin(
        recent, recent.c.product_id == Product.id
    )
    if category_ids is not None:
        query = query.where(Product.category_id.in_(category_ids))
    return list(
        await session.scalars(
            query.order_by(
                func.coalesce(recent.c.visitors, 0).desc(),
                Product.view_count.desc(),
                Product.published_at.desc(),
                Product.id,
            ).limit(limit)
        )
    )


async def bought_together(
    session: AsyncSession,
    product_ids: list[UUID],
    where: list,
    exclude: set[UUID],
    limit: int = RAIL,
) -> list[UUID]:
    """Products that several different buyers paid for in the same checkout as these."""
    first, second = aliased(OrderItem), aliased(OrderItem)
    first_part, second_part = aliased(SellerOrder), aliased(SellerOrder)
    buyers = func.count(distinct(Order.buyer_id))
    pairs = (
        select(second.product_id.label("product_id"), buyers.label("buyers"))
        .select_from(first)
        .join(first_part, first_part.id == first.seller_order_id)
        .join(Order, Order.id == first_part.order_id)
        .join(second_part, second_part.order_id == Order.id)
        .join(second, second.seller_order_id == second_part.id)
        .where(
            first.product_id.in_(product_ids),
            second.product_id.not_in(product_ids),
            Order.status == OrderStatus.PAID,
            first_part.status.not_in(NOT_BOUGHT),
            second_part.status.not_in(NOT_BOUGHT),
        )
        .group_by(second.product_id)
        .having(buyers >= MIN_BUYERS_TOGETHER)
        .subquery()
    )
    return list(
        await session.scalars(
            _listing(Product.id, where=where, exclude=exclude)
            .join(pairs, pairs.c.product_id == Product.id)
            .order_by(pairs.c.buyers.desc(), Product.view_count.desc(), Product.id)
            .limit(limit)
        )
    )


async def picks(
    session: AsyncSession, user_id: UUID, where: list, exclude: set[UUID], limit: int = RAIL
) -> list[tuple[UUID, float]]:
    rows = await session.execute(
        _listing(Product.id, CollaborativePick.score, where=where, exclude=exclude)
        .join(
            CollaborativePick,
            and_(CollaborativePick.product_id == Product.id, CollaborativePick.user_id == user_id),
        )
        .order_by(CollaborativePick.score.desc(), Product.id)
        .limit(limit)
    )
    return [(pid, float(score)) for pid, score in rows]


# ----- rails -----

# (key, title, subtitle, product ids)
Row = tuple[str, str, str | None, list[UUID]]


async def _home(session: AsyncSession, visitor: Visitor, store: str | None) -> list[Row]:
    who = await profile(session, visitor)
    where = visible(visitor, store)
    rows: list[Row] = []

    chosen = (
        await picks(session, visitor.user.id, where, who.bought, 40)
        if visitor.user and visitor.enabled
        else []
    )
    top_categories = [c for c, _ in sorted(who.categories.items(), key=lambda c: -c[1])[:3]]

    # "For you" blends similarity, shoppers like you and the categories you keep returning to.
    close = dict(await similar(session, who.vector, where, who.bought, 40)) if who.vector else {}
    best_pick = max((s for _, s in chosen), default=0.0)
    picked = {pid: s / best_pick for pid, s in chosen} if best_pick > 0 else {}
    in_category = (
        await popular(session, where, who.bought, category_ids=top_categories, limit=40)
        if top_categories
        else []
    )
    candidates = set(close) | set(picked) | set(in_category)
    if candidates:
        owners = dict(
            (
                await session.execute(
                    select(Product.id, Product.category_id).where(Product.id.in_(candidates))
                )
            ).all()
        )

        def rank(pid: UUID) -> tuple:
            score = (
                0.6 * close.get(pid, 0.0)
                + 0.5 * picked.get(pid, 0.0)
                + 0.4 * who.categories.get(owners.get(pid), 0.0)
            )
            # Things they haven't opened yet come first: "recently viewed" covers the rest.
            return (pid in who.products, -score, str(pid))

        order = sorted(candidates, key=rank)[:RAIL]
        if len(order) >= MIN_RAIL:
            rows.append(
                ("for_you", "Picked for you", "Based on what you've browsed and bought", order)
            )

    # "Because you viewed X": neighbours of the latest thing they showed interest in.
    for anchor in who.latest[:3]:
        title = await session.scalar(
            _listing(Product.title, where=visible(Visitor(), store), exclude=set()).where(
                Product.id == anchor
            )
        )
        vector = (await product_vectors(session, [anchor])).get(anchor)
        if not title or not vector:
            continue
        found = [p for p, _ in await similar(session, vector, where, who.bought | {anchor})]
        if len(found) >= MIN_RAIL:
            rows.append(("because_viewed", f"Because you viewed {title}", None, found))
            break

    if len(chosen) >= MIN_RAIL:
        rows.append(
            (
                "shoppers_like_you",
                "Shoppers like you also liked",
                None,
                [p for p, _ in chosen[:RAIL]],
            )
        )

    if top_categories:
        category = await session.get(Category, top_categories[0])
        found = await popular(session, where, who.bought, category_ids=[category.id])
        if len(found) >= MIN_RAIL:
            rows.append(("trending", f"Trending in {category.name}", None, found))
    return rows


async def _product(
    session: AsyncSession, visitor: Visitor, product_id: UUID, store: str | None
) -> list[Row]:
    product = await session.get(Product, product_id)
    if product is None:
        return []
    bought = await _already_bought(session, visitor)
    where = visible(visitor, store)
    exclude = bought | {product_id}
    rows: list[Row] = []

    together = await bought_together(session, [product_id], where, exclude)
    if together:
        rows.append(("bought_together", "Frequently bought together", None, together))

    vector = (await product_vectors(session, [product_id])).get(product_id)
    found = (
        [p for p, _ in await similar(session, vector, where, exclude | set(together))]
        if vector
        else []
    )
    if len(found) < RAIL:
        # Top up: the rest of the store on a store's own site, else the same department.
        category_ids = None
        if not store:
            category = await session.get(Category, product.category_id)
            department = category.parent_id or category.id
            category_ids = list(
                await session.scalars(
                    select(Category.id).where(
                        or_(Category.id == department, Category.parent_id == department)
                    )
                )
            )
        found += await popular(
            session,
            where,
            exclude | set(together) | set(found),
            category_ids=category_ids,
            limit=RAIL - len(found),
        )
    if found:
        title = "More from this store" if store else "Similar items"
        rows.append(("similar", title, None, found))
    return rows


async def _cart(
    session: AsyncSession, visitor: Visitor, product_ids: list[UUID], store: str | None
) -> list[Row]:
    if not product_ids:
        return []
    bought = await _already_bought(session, visitor)
    where = visible(visitor, store)
    exclude = bought | set(product_ids)
    rows: list[Row] = []

    together = await bought_together(session, product_ids, where, exclude)
    if together:
        rows.append(("bought_together", "Frequently bought together", None, together))

    exclude |= set(together)
    vectors = await product_vectors(session, product_ids)
    found: list[UUID] = []
    if vectors:
        middle = embeddings.normalize(
            [sum(values) for values in zip(*vectors.values(), strict=True)]
        )
        found = [p for p, _ in await similar(session, middle, where, exclude)]
    if found:
        rows.append(("you_might_like", "You might also like", None, found))
    return rows


async def _cache_key(
    visitor: Visitor, context: str, product_ids: list[UUID], store: str | None
) -> str:
    identities = [visitor.user.id if visitor.user else None, visitor.session_id]
    versions = [
        (await redis_client.get(f"recs:version:{i}") or "0") if i else "-" for i in identities
    ]
    parts = [context, store or "-", ",".join(sorted(map(str, product_ids))) or "-"]
    parts += [str(i or "-") for i in identities] + versions
    return "recs:rails:" + ":".join(parts)


async def recommend(
    session: AsyncSession,
    visitor: Visitor,
    context: str,
    product_ids: list[UUID],
    store: str | None = None,
) -> Recommendations:
    """The rails for one page. Which products go where is cached briefly; whether each can
    still be shown (and its price) is read fresh."""
    key = await _cache_key(visitor, context, product_ids, store)
    if cached := await redis_client.get(key):
        rows = [(k, t, s, [UUID(i) for i in ids]) for k, t, s, ids in json.loads(cached)]
    else:
        if context == "home":
            rows = await _home(session, visitor, store)
        elif context == "product":
            rows = await _product(session, visitor, product_ids[0], store) if product_ids else []
        else:
            rows = await _cart(session, visitor, product_ids, store)
        await redis_client.set(
            key,
            json.dumps([(k, t, s, [str(i) for i in ids]) for k, t, s, ids in rows]),
            ex=CACHE_SECONDS,
        )

    wanted = {pid for *_, ids in rows for pid in ids}
    cards = {}
    if wanted:
        found = (
            await session.execute(
                select(Product, SellerProfile)
                .join(SellerProfile, SellerProfile.id == Product.seller_id)
                .where(Product.id.in_(wanted), *visible(visitor, store))
            )
        ).all()
        cards = {card.id: card for card in await product_cards.cards(session, found)}
    rails = [
        Rail(key=k, title=t, subtitle=s, items=[cards[i] for i in ids if i in cards])
        for k, t, s, ids in rows
    ]
    return Recommendations(rails=[r for r in rails if r.items])


# ----- scheduled builds -----


async def refresh_embeddings(session: AsyncSession, limit: int = 500) -> int:
    """Build vectors for listed products that are new or have changed. Returns how many were
    looked at; call again while it equals `limit`."""
    department = aliased(Category)
    rows = (
        await session.execute(
            select(Product, Category.slug, department.slug)
            .join(Category, Category.id == Product.category_id)
            .outerjoin(department, department.id == Category.parent_id)
            .outerjoin(ProductEmbedding, ProductEmbedding.product_id == Product.id)
            .where(
                Product.status == ProductStatus.ACTIVE,
                or_(
                    ProductEmbedding.product_id.is_(None),
                    Product.updated_at > ProductEmbedding.checked_at,
                    ProductEmbedding.content_hash.not_like(f"{embeddings.VERSION}:%"),
                ),
            )
            .order_by(Product.updated_at, Product.id)
            .limit(limit)
        )
    ).all()
    for product, category, parent in rows:
        found = embeddings.features(
            title=product.title,
            description=product.description,
            brand=product.brand,
            tags=product.tags,
            category=category,
            department=parent,
            condition=product.condition.value,
            price=product.price_min,
        )
        statement = insert(ProductEmbedding).values(
            product_id=product.id,
            embedding=embeddings.embed(found),
            content_hash=embeddings.content_hash(found),
            checked_at=product.updated_at,  # a later edit is newer than this
        )
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["product_id"],
                set_={
                    "embedding": statement.excluded.embedding,
                    "content_hash": statement.excluded.content_hash,
                    "checked_at": statement.excluded.checked_at,
                },
            )
        )
    await session.commit()
    return len(rows)


async def build_collaborative(session: AsyncSession) -> int:
    """Rebuild every "shoppers like you" pick. Returns how many were stored.

    Only signed-in shoppers with personalization on take part, a product needs at least two of
    them, and it's only suggested to someone who shares another product with those shoppers."""
    await session.execute(select(func.pg_advisory_xact_lock(CF_LOCK)))
    now = datetime.now(UTC)
    events = await session.execute(
        select(
            UserEvent.user_id,
            UserEvent.product_id,
            UserEvent.event_type,
            UserEvent.properties,
            UserEvent.created_at,
        )
        .join(User, User.id == UserEvent.user_id)
        .where(
            User.personalization_enabled,
            User.is_active,
            UserEvent.product_id.is_not(None),
            UserEvent.created_at >= now - timedelta(days=CF_DAYS),
        )
        .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
    )
    interest: dict[UUID, dict[UUID, float]] = defaultdict(lambda: defaultdict(float))
    repeats: dict[tuple, int] = defaultdict(int)
    for e in events:
        key = (e.user_id, e.product_id, e.event_type)
        repeats[key] += 1
        if repeats[key] <= REPEATS and (strength := _strength(e.event_type, e.properties)):
            current = interest[e.user_id][e.product_id]
            interest[e.user_id][e.product_id] = min(CF_MAX_STRENGTH, current + strength)

    audience: dict[UUID, int] = defaultdict(int)
    for row in interest.values():
        for product_id in row:
            audience[product_id] += 1
    shared = {p for p, n in audience.items() if n >= 2}
    users = {u: row for u, row in interest.items() if len(shared & set(row)) >= 2}
    products = sorted({p for row in users.values() for p in row if p in shared}, key=str)

    await session.execute(delete(CollaborativePick))
    stored: list[dict] = []
    if len(users) >= CF_MIN_USERS and len(products) >= CF_MIN_PRODUCTS:
        index = {p: i for i, p in enumerate(products)}
        ids = sorted(users, key=str)
        matrix = [{index[p]: w for p, w in users[u].items() if p in index} for u in ids]
        user_factors, item_factors = await asyncio.to_thread(als.factorize, matrix, len(products))
        engaged: list[set[int]] = [set() for _ in products]  # product -> users
        for u, row in enumerate(matrix):
            for i in row:
                engaged[i].add(u)
        for u, user_id in enumerate(ids):
            mine = matrix[u]
            peers = set().union(*(engaged[i] for i in mine)) - {u}
            reachable = {i for peer in peers for i in matrix[peer]} - set(mine)
            # Anything they've touched at all is left out, shared or not.
            reachable = {i for i in reachable if products[i] not in interest[user_id]}
            scores = {i: float(user_factors[u] @ item_factors[i]) for i in reachable}
            best = sorted(scores, key=lambda i: (-scores[i], i))[:CF_PICKS]
            stored += [
                {"user_id": user_id, "product_id": products[i], "score": scores[i]}
                for i in best
                if math.isfinite(scores[i]) and scores[i] >= CF_MIN_SCORE
            ]
    if stored:
        await session.execute(insert(CollaborativePick), stored)
    await session.commit()
    return len(stored)


# ----- the shopper's controls -----


async def history_size(session: AsyncSession, user_id: UUID) -> int:
    return (
        await session.scalar(
            select(func.count()).select_from(UserEvent).where(UserEvent.user_id == user_id)
        )
        or 0
    )


async def set_enabled(session: AsyncSession, user: User, enabled: bool) -> None:
    user.personalization_enabled = enabled
    if not enabled:
        await session.execute(delete(CollaborativePick).where(CollaborativePick.user_id == user.id))
    await session.commit()
    await touch(user.id)


async def clear_history(session: AsyncSession, user: User, session_id: UUID | None) -> None:
    """Delete the shopper's browsing and activity trail. Orders and reviews aren't touched."""
    mine = [UserEvent.user_id == user.id]
    if session_id:
        mine.append(and_(UserEvent.session_id == session_id, UserEvent.user_id.is_(None)))
    await session.execute(delete(UserEvent).where(or_(*mine)))
    await session.execute(delete(CollaborativePick).where(CollaborativePick.user_id == user.id))
    await session.commit()
    await touch(user.id, session_id)
