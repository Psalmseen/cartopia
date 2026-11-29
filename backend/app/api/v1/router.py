from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    auth,
    events,
    health,
    products,
    seller_products,
    sellers,
    storefronts,
    users,
)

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
