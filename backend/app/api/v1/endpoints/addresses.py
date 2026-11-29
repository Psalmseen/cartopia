from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select, update

from app.api.deps import CurrentUser, SessionDep
from app.models import Address
from app.schemas.commerce import AddressIn, AddressOut

router = APIRouter(prefix="/me/addresses", tags=["addresses"])

MAX_ADDRESSES = 10


async def _mine(session, user_id: UUID, address_id: UUID) -> Address:
    address = await session.get(Address, address_id)
    if address is None or address.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Address not found")
    return address


async def _make_only_default(session, user_id: UUID, address: Address) -> None:
    await session.execute(
        update(Address)
        .where(Address.user_id == user_id, Address.id != address.id)
        .values(is_default=False)
    )


@router.get("", response_model=list[AddressOut])
async def list_addresses(user: CurrentUser, session: SessionDep):
    return list(
        await session.scalars(
            select(Address)
            .where(Address.user_id == user.id)
            .order_by(Address.is_default.desc(), Address.created_at.desc())
        )
    )


@router.post("", response_model=AddressOut, status_code=201)
async def add_address(body: AddressIn, user: CurrentUser, session: SessionDep):
    count = await session.scalar(
        select(func.count()).select_from(Address).where(Address.user_id == user.id)
    )
    if count >= MAX_ADDRESSES:
        raise HTTPException(status.HTTP_409_CONFLICT, "Remove an address before adding another")
    address = Address(user_id=user.id, **body.model_dump())
    address.is_default = body.is_default or count == 0
    session.add(address)
    await session.flush()
    if address.is_default:
        await _make_only_default(session, user.id, address)
    await session.commit()
    await session.refresh(address)
    return address


@router.put("/{address_id}", response_model=AddressOut)
async def update_address(address_id: UUID, body: AddressIn, user: CurrentUser, session: SessionDep):
    address = await _mine(session, user.id, address_id)
    for key, value in body.model_dump().items():
        setattr(address, key, value)
    if address.is_default:
        await _make_only_default(session, user.id, address)
    await session.commit()
    await session.refresh(address)
    return address


@router.delete("/{address_id}", status_code=204)
async def delete_address(address_id: UUID, user: CurrentUser, session: SessionDep) -> Response:
    await session.delete(await _mine(session, user.id, address_id))
    await session.commit()
    return Response(status_code=204)
