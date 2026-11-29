from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.crud.user import get_user_with_profile
from app.schemas.user import MeOut, MeUpdate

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
