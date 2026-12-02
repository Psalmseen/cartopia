from fastapi import APIRouter

from app.api.v1.endpoints import (
    addresses,
    admin,
    admin_commerce,
    auth,
    availability,
    cart,
    checkout,
    conversations,
    disputes,
    events,
    health,
    notifications,
    offers,
    orders,
    payouts,
    pilot,
    premium,
    products,
    quotes,
    recommendations,
    returns,
    reviews,
    seller_products,
    sellers,
    seo,
    storefront_session,
    storefronts,
    users,
)
from app.ws import gateway

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(sellers.router)
api_router.include_router(admin.router)
api_router.include_router(seller_products.router)
api_router.include_router(products.router)
api_router.include_router(events.router)
api_router.include_router(storefronts.router)
api_router.include_router(conversations.router)
api_router.include_router(notifications.router)
api_router.include_router(gateway.router)
for module in (
    cart,
    addresses,
    checkout,
    orders,
    payouts,
    admin_commerce,
    availability,
    pilot,
    offers,
    quotes,
    reviews,
    returns,
    disputes,
    recommendations,
    premium,
    storefront_session,
    seo,
):
    api_router.include_router(module.router)
