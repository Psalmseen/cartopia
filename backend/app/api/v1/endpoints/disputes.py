"""Problem reports: the buyer, the seller and admins (plan §5.5)."""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SellerUser, SessionDep
from app.api.v1.endpoints.deals_common import finish, run
from app.core import queue
from app.core.config import settings
from app.core.rate_limit import enforce_rate_limit
from app.core.storage import UploadRejected, public_url, storage
from app.models import (
    OPEN_DISPUTE,
    AuditLog,
    Conversation,
    Dispute,
    DisputeEvidence,
    DisputeStatus,
    Order,
    Party,
    Return,
    SellerOrder,
    User,
    UserRole,
)
from app.schemas.chat import MessageOut
from app.schemas.dispute import (
    DisputeableItem,
    DisputeEvent,
    DisputeIn,
    DisputeMessageOut,
    DisputeOptions,
    DisputeOut,
    DisputeSummary,
    EvidenceOut,
    LinkedReturn,
    MessageBody,
    ProposeIn,
    ReplacementIn,
    RulingIn,
)
from app.schemas.returns import NoteIn, ReturnItemOut
from app.services import chat_service, order_service, return_service
from app.services import dispute_service as disputes
from app.services.chat_service import buyer_display_name
from app.services.errors import OrderError
from app.services.platform import Outbox, get_settings

router = APIRouter(tags=["disputes"])

MAX_PER_UPLOAD = 6


def _summary(d: Dispute) -> dict:
    so = d.seller_order
    return {
        "id": d.id,
        "reference": d.reference,
        "status": d.status,
        "reason": d.reason,
        "seller_order_id": so.id,
        "order_id": so.order_id,
        "order_number": so.number,
        "store_name": so.seller.store_name,
        "claim_amount": d.claim_amount,
        "created_at": d.created_at,
        "deadline_at": d.deadline_at,
        "items": [
            ReturnItemOut(
                title=line.order_item.title,
                variant_label=line.order_item.variant_label,
                product_slug=line.order_item.product_slug,
                thumb_url=public_url(line.order_item.thumb_key)
                if line.order_item.thumb_key
                else None,
                unit_price=line.order_item.unit_price,
                quantity=line.quantity,
            )
            for line in d.items
        ],
    }


async def _summaries(session, where) -> list[DisputeSummary]:
    rows = list(
        await session.scalars(
            disputes.query().where(*where).order_by(Dispute.created_at.desc()).limit(100)
        )
    )
    buyers = {
        u.id: u
        for u in await session.scalars(select(User).where(User.id.in_([d.buyer_id for d in rows])))
    }
    return [
        DisputeSummary(**_summary(d), buyer_name=buyer_display_name(buyers[d.buyer_id]))
        for d in rows
    ]


def _party(user: User, d: Dispute) -> Party:
    """Which side the user is on. Anyone else gets a 404."""
    if d.buyer_id == user.id:
        return Party.BUYER
    if user.seller_profile and d.seller_id == user.seller_profile.id:
        return Party.SELLER
    if user.has_role(UserRole.ADMIN):
        return Party.ADMIN
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")


async def _fetch(session, user: User, dispute_id: UUID) -> tuple[Dispute, Party]:
    d = await session.scalar(
        disputes.query().where(Dispute.id == dispute_id).execution_options(populate_existing=True)
    )
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return d, _party(user, d)


async def _detail(session, user: User, dispute_id: UUID) -> DisputeOut:
    d, viewer = await _fetch(session, user, dispute_id)
    buyer = await session.get(User, d.buyer_id)
    linked = await session.scalar(select(Return).where(Return.dispute_id == d.id))
    events = await session.scalars(
        select(AuditLog)
        .where(AuditLog.entity == "dispute", AuditLog.entity_id == d.id)
        .order_by(AuditLog.id)
    )
    base = f"{settings.api_public_url}{settings.api_v1_prefix}/disputes/{d.id}/evidence"
    return DisputeOut(
        **_summary(d),
        buyer_name=buyer_display_name(buyer),
        description=d.description,
        proposal=d.proposal,
        proposal_amount=d.proposal_amount,
        seller_note=d.seller_note,
        escalation=d.escalation,
        admin_note=d.admin_note,
        resolution=d.resolution,
        resolved_amount=d.resolved_amount,
        replacement_carrier=d.replacement_carrier,
        replacement_tracking=d.replacement_tracking,
        replacement_sent_at=d.replacement_sent_at,
        linked_return=LinkedReturn(id=linked.id, reference=linked.reference, status=linked.status)
        if linked
        else None,
        messages=[
            DisputeMessageOut(
                id=m.id,
                party=m.party,
                mine=m.author_id == user.id,
                body=m.body,
                created_at=m.created_at,
            )
            for m in d.messages
        ],
        evidence=[
            EvidenceOut(
                id=e.id,
                party=e.party,
                kind="video" if e.content_type.startswith("video/") else "image",
                url=f"{base}/{e.id}",
                created_at=e.created_at,
            )
            for e in d.evidence
        ],
        timeline=[DisputeEvent(status=e.to_status, at=e.created_at, note=e.note) for e in events],
        can_add=d.status in OPEN_DISPUTE,
        actions=disputes.actions(d, viewer),
    )


async def _read(files: list[UploadFile]) -> list[bytes]:
    if len(files) > MAX_PER_UPLOAD:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Add up to {MAX_PER_UPLOAD} files at a time"
        )
    limit = max(settings.max_upload_mb, settings.max_video_mb) * 1024 * 1024
    out = []
    for file in files:
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That file is too large")
        out.append(data)
    return out


async def _store(files: list[bytes], prefix: str):
    try:
        return await asyncio.to_thread(disputes.store_evidence, files, prefix)
    except UploadRejected as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None


async def _act(session, user: User, dispute_id: UUID, side: Party, action) -> DisputeOut:
    """Lock the order, check the caller is on `side`, apply `action`, then show the result."""
    d, viewer = await _fetch(session, user, dispute_id)
    if viewer != side:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That isn't yours to do")
    outbox = Outbox()
    d, so = await run(disputes.load(session, dispute_id))
    await run(action(outbox, d, so))
    await finish(session, outbox)
    await queue.enqueue("process_refunds")
    await queue.enqueue("process_payouts")
    return await _detail(session, user, dispute_id)


# ---------- opening ----------


@router.get("/me/seller-orders/{seller_order_id}/dispute-options", response_model=DisputeOptions)
async def options(seller_order_id: UUID, user: CurrentUser, session: SessionDep):
    row = (
        await session.execute(
            select(Order.buyer_id, Order.id)
            .join(SellerOrder, SellerOrder.order_id == Order.id)
            .where(SellerOrder.id == seller_order_id)
        )
    ).first()
    if row is None or row.buyer_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    order = await order_service.load_order(session, row.id)
    so = next(s for s in order.seller_orders if s.id == seller_order_id)
    window = (await get_settings(session))["return_window_days"]
    left = disputes.claimable(so)
    return DisputeOptions(
        seller_order_id=so.id,
        order_id=order.id,
        number=so.number,
        store_name=so.seller.store_name,
        problem=disputes.problem_with(so, window),
        can_report_missing=disputes.can_report_missing(so),
        report_by=return_service.return_by(so, window),
        items=[
            DisputeableItem(
                order_item_id=i.id,
                title=i.title,
                variant_label=i.variant_label,
                thumb_url=public_url(i.thumb_key) if i.thumb_key else None,
                unit_price=i.unit_price,
                quantity=left[i.id],
            )
            for i in so.items
        ],
        max_files=MAX_PER_UPLOAD,
        max_photo_mb=settings.max_upload_mb,
        max_video_mb=settings.max_video_mb,
    )


@router.post("/disputes", response_model=DisputeOut, status_code=201)
async def open_dispute(
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    data: Annotated[str, Form(description="DisputeIn as JSON")],
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    """Report a problem, with photos or videos of it."""
    await enforce_rate_limit(request, "dispute", str(user.id), 10)
    try:
        body = DisputeIn.model_validate_json(data)
    except ValidationError as e:
        message = e.errors()[0]["msg"].removeprefix("Value error, ")
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message) from None
    uploads = await _store(await _read(files or []), f"disputes/{body.seller_order_id}")
    outbox = Outbox()
    try:
        d = await run(
            disputes.open_(
                session,
                outbox,
                user,
                body.seller_order_id,
                body.reason,
                body.description,
                {line.order_item_id: line.quantity for line in body.items},
                uploads,
            )
        )
        await finish(session, outbox)
    except Exception:
        await asyncio.to_thread(disputes.discard, uploads)
        raise
    return await _detail(session, user, d.id)


# ---------- reading ----------


@router.get("/me/disputes", response_model=list[DisputeSummary])
async def mine(user: CurrentUser, session: SessionDep):
    return await _summaries(session, [Dispute.buyer_id == user.id])


@router.get("/seller/disputes", response_model=list[DisputeSummary])
async def seller_queue(user: SellerUser, session: SessionDep, open: bool = False):
    if user.seller_profile is None:
        return []
    where = [Dispute.seller_id == user.seller_profile.id]
    if open:
        where.append(Dispute.status.in_(OPEN_DISPUTE))
    return await _summaries(session, where)


@router.get("/admin/disputes", response_model=list[DisputeSummary])
async def admin_queue(
    _: AdminUser, session: SessionDep, state: Literal["escalated", "open", "all"] = "escalated"
):
    where = {
        "escalated": [Dispute.status == DisputeStatus.ESCALATED],
        "open": [Dispute.status.in_(OPEN_DISPUTE)],
        "all": [],
    }[state]
    return await _summaries(session, where)


@router.get("/disputes/{dispute_id}", response_model=DisputeOut)
async def detail(dispute_id: UUID, user: CurrentUser, session: SessionDep):
    return await _detail(session, user, dispute_id)


@router.get("/disputes/{dispute_id}/evidence/{evidence_id}", response_class=FileResponse)
async def evidence_file(
    dispute_id: UUID, evidence_id: UUID, user: CurrentUser, session: SessionDep
):
    """Private: only the two parties and admins."""
    await _fetch(session, user, dispute_id)
    item = await session.get(DisputeEvidence, evidence_id)
    if item is None or item.dispute_id != dispute_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    path = await asyncio.to_thread(storage.path_for, item.storage_key)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return FileResponse(
        path,
        media_type=item.content_type,
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/admin/disputes/{dispute_id}/chat", response_model=list[MessageOut])
async def related_chat(dispute_id: UUID, admin: AdminUser, session: SessionDep):
    """The buyer's chat with the seller, read-only, as evidence."""
    d, _ = await _fetch(session, admin, dispute_id)
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.buyer_id == d.buyer_id, Conversation.seller_id == d.seller_id
        )
    )
    if conversation is None:
        return []
    rows, _ = await chat_service.messages_page(session, conversation.id, None, None, 100)
    seller_user = await chat_service.seller_user_id(session, d.seller_id)
    return [chat_service.message_out(m, None, seller_user) for m in rows]


# ---------- thread ----------


@router.post("/disputes/{dispute_id}/messages", response_model=DisputeOut, status_code=201)
async def post_message(
    dispute_id: UUID,
    body: MessageBody,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
):
    await enforce_rate_limit(request, "dispute-message", str(user.id), 20)
    _, party = await _fetch(session, user, dispute_id)
    outbox = Outbox()
    d, _ = await run(disputes.load(session, dispute_id))
    await run(disputes.say(session, outbox, d, user, party, body.body))
    await finish(session, outbox)
    return await _detail(session, user, dispute_id)


@router.post("/disputes/{dispute_id}/evidence", response_model=DisputeOut, status_code=201)
async def add_files(
    dispute_id: UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    files: Annotated[list[UploadFile], File()],
):
    await enforce_rate_limit(request, "dispute-evidence", str(user.id), 20)
    _, party = await _fetch(session, user, dispute_id)  # authorise before saving anything
    uploads = await _store(await _read(files), f"disputes/{dispute_id}")
    try:
        d, _ = await run(disputes.load(session, dispute_id))
        try:
            disputes.add_evidence(d, user, party, uploads)
        except OrderError as e:
            raise HTTPException(e.status, e.detail) from None
        await session.commit()
    except Exception:
        await asyncio.to_thread(disputes.discard, uploads)
        raise
    return await _detail(session, user, dispute_id)


# ---------- actions ----------


@router.post("/disputes/{dispute_id}/accept", response_model=DisputeOut)
async def accept(dispute_id: UUID, user: CurrentUser, session: SessionDep):
    """Seller: accept the report. Buyer: accept the seller's offer or answer."""
    _, party = await _fetch(session, user, dispute_id)
    if party == Party.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins decide with a ruling")
    handler = disputes.seller_accept if party == Party.SELLER else disputes.buyer_accept
    return await _act(
        session,
        user,
        dispute_id,
        party,
        lambda out, d, so: handler(session, out, d, so, user.id),
    )


@router.post("/disputes/{dispute_id}/propose", response_model=DisputeOut)
async def propose(dispute_id: UUID, body: ProposeIn, user: CurrentUser, session: SessionDep):
    return await _act(
        session,
        user,
        dispute_id,
        Party.SELLER,
        lambda out, d, so: disputes.propose(
            session, out, d, user.id, body.remedy, body.amount, body.note
        ),
    )


@router.post("/disputes/{dispute_id}/reject", response_model=DisputeOut)
async def reject(dispute_id: UUID, body: NoteIn, user: CurrentUser, session: SessionDep):
    return await _act(
        session,
        user,
        dispute_id,
        Party.SELLER,
        lambda out, d, so: disputes.reject(session, out, d, user.id, body.note),
    )


@router.post("/disputes/{dispute_id}/escalate", response_model=DisputeOut)
async def escalate(dispute_id: UUID, body: NoteIn, user: CurrentUser, session: SessionDep):
    return await _act(
        session,
        user,
        dispute_id,
        Party.BUYER,
        lambda out, d, so: disputes.escalate(session, out, d, user.id, body.note),
    )


@router.post("/disputes/{dispute_id}/withdraw", response_model=DisputeOut)
async def withdraw(dispute_id: UUID, user: CurrentUser, session: SessionDep):
    return await _act(
        session,
        user,
        dispute_id,
        Party.BUYER,
        lambda out, d, so: disputes.withdraw(session, out, d, so, user.id),
    )


@router.post("/disputes/{dispute_id}/replacement-sent", response_model=DisputeOut)
async def replacement_sent(
    dispute_id: UUID, body: ReplacementIn, user: CurrentUser, session: SessionDep
):
    return await _act(
        session,
        user,
        dispute_id,
        Party.SELLER,
        lambda out, d, so: disputes.send_replacement(
            session, out, d, user.id, body.carrier, body.tracking_number
        ),
    )


@router.post("/disputes/{dispute_id}/replacement-received", response_model=DisputeOut)
async def replacement_received(dispute_id: UUID, user: CurrentUser, session: SessionDep):
    return await _act(
        session,
        user,
        dispute_id,
        Party.BUYER,
        lambda out, d, so: disputes.confirm_replacement(session, out, d, so, user.id),
    )


@router.post("/admin/disputes/{dispute_id}/resolve", response_model=DisputeOut)
async def resolve(dispute_id: UUID, body: RulingIn, admin: AdminUser, session: SessionDep):
    outbox = Outbox()
    d, so = await run(disputes.load(session, dispute_id))
    await run(
        disputes.resolve(
            session,
            outbox,
            d,
            so,
            admin.id,
            body.buyer_wins,
            body.remedy,
            body.amount,
            body.reason,
        )
    )
    await finish(session, outbox)
    await queue.enqueue("process_refunds")
    await queue.enqueue("process_payouts")
    return await _detail(session, admin, dispute_id)
