"""What search engines should index: the marketplace sitemap's contents."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import Category, Product, ProductStatus, SellerProfile, VerificationStatus

router = APIRouter(prefix="/seo", tags=["seo"])

# A sitemap file may list 50,000 addresses; split into several when the catalogue outgrows this.
MAX_PRODUCTS = 45_000


class SitemapProduct(BaseModel):
    slug: str
    updated_at: datetime


class SitemapOut(BaseModel):
    categories: list[str]
    products: list[SitemapProduct]


@router.get("/sitemap", response_model=SitemapOut)
async def sitemap(session: SessionDep) -> SitemapOut:
    categories = await session.scalars(
        select(Category.slug).where(Category.is_active).order_by(Category.slug)
    )
    products = await session.execute(
        select(Product.slug, Product.updated_at)
        .join(SellerProfile, SellerProfile.id == Product.seller_id)
        .where(
            Product.status == ProductStatus.ACTIVE,
            SellerProfile.verification_status == VerificationStatus.VERIFIED,
        )
        .order_by(Product.updated_at.desc())
        .limit(MAX_PRODUCTS)
    )
    return SitemapOut(
        categories=list(categories),
        products=[SitemapProduct(slug=p.slug, updated_at=p.updated_at) for p in products],
    )
