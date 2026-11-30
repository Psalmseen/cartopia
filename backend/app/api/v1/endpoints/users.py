from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, SessionDep
from app.crud.user import get_user_with_profile
from app.schemas.recommendation import PersonalizationOut, PersonalizationUpdate
from app.schemas.user import MeOut, MeUpdate
from app.services import recommendation_service as recommendations

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=MeOut)
async def read_me(user: CurrentUser) -> object:
    return user


@router.patch("", response_model=MeOut)
async def update_me(body: MeUpdate, user: CurrentUser, session: SessionDep) -> object:
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "full_name" and value is None:
            continue
        setattr(user, field, value)
    await session.commit()
    return await get_user_with_profile(session, user.id)


@router.get("/personalization", response_model=PersonalizationOut)
async def personalization(user: CurrentUser, session: SessionDep) -> PersonalizationOut:
    return PersonalizationOut(
        enabled=user.personalization_enabled,
        history=await recommendations.history_size(session, user.id),
    )


@router.patch("/personalization", response_model=PersonalizationOut)
async def set_personalization(
    body: PersonalizationUpdate, user: CurrentUser, session: SessionDep
) -> PersonalizationOut:
    await recommendations.set_enabled(session, user, body.enabled)
    return await personalization(user, session)


@router.delete("/personalization/history", status_code=status.HTTP_204_NO_CONTENT)
async def clear_history(
    user: CurrentUser,
    session: SessionDep,
    session_id: Annotated[UUID | None, Query(description="This browser's visitor id")] = None,
):
    await recommendations.clear_history(session, user, session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
