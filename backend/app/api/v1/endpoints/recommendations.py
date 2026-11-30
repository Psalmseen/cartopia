"""Product suggestions (plan §5.2)."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request

from app.api.deps import OptionalUser, SessionDep
from app.core.rate_limit import enforce_rate_limit
from app.schemas.recommendation import Recommendations
from app.services import recommendation_service as svc

router = APIRouter(tags=["recommendations"])


@router.get("/recommendations", response_model=Recommendations)
async def recommendations(
    request: Request,
    session: SessionDep,
    user: OptionalUser,
    context: Literal["home", "product", "cart"] = "home",
    product: Annotated[
        list[UUID] | None,
        Query(max_length=20, description="The product being viewed, or the cart's products"),
    ] = None,
    store: Annotated[
        str | None, Query(max_length=40, description="Only this store's products")
    ] = None,
    x_session_id: Annotated[UUID | None, Header()] = None,
) -> Recommendations:
    await enforce_rate_limit(
        request, "recommendations", str(user.id if user else x_session_id or "-"), 120
    )
    return await svc.recommend(
        session, svc.Visitor(user, x_session_id), context, product or [], store
    )
