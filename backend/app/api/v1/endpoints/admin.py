"""Admin: seller KYC review and reported chats. Later phases add disputes and commission."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, SessionDep
from app.api.v1.endpoints.sellers import document_response
from app.core.config import settings
from app.models import (
    Conversation,
    ConversationReport,
    NotificationCategory,
    ReportStatus,
    SellerProfile,
    User,
    VerificationStatus,
)
from app.schemas.chat import ReportDetail, ReportSummary, ResolveIn
from app.schemas.seller import (
    AdminSellerDetail,
    AdminSellerListItem,
    InitialPayoutIn,
    RejectIn,
)
from app.services import chat_service, notification_service, seller_service
from app.services.email_service import send_email
from app.services.platform import audit

router = APIRouter(prefix="/admin", tags=["admin"])


async def _get_seller(session, seller_id: UUID) -> SellerProfile:
    profile = await session.scalar(
        select(SellerProfile)
        .where(SellerProfile.id == seller_id)
        .options(selectinload(SellerProfile.documents), selectinload(SellerProfile.user))
        .execution_options(populate_existing=True)
    )
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seller not found")
    return profile


def _detail(profile: SellerProfile) -> AdminSellerDetail:
    return AdminSellerDetail.model_validate(
        {
            **{
                c: getattr(profile, c)
                for c in AdminSellerDetail.model_fields
                if hasattr(profile, c)
            },
            "documents": profile.documents,
            "required_documents": seller_service.required_documents(profile),
            "owner_name": profile.user.full_name,
            "owner_email": profile.user.email,
            "owner_phone": profile.user.phone,
        }
    )


@router.get("/sellers", response_model=list[AdminSellerListItem])
async def list_sellers(
    _: AdminUser,
    session: SessionDep,
    status_: Annotated[VerificationStatus, Query(alias="status")] = VerificationStatus.PENDING,
) -> list[AdminSellerListItem]:
    rows = await session.scalars(
        select(SellerProfile)
        .where(SellerProfile.verification_status == status_)
        .options(selectinload(SellerProfile.user))
        .order_by(SellerProfile.submitted_at.asc().nulls_last(), SellerProfile.created_at)
        .limit(200)
    )
    return [
        AdminSellerListItem(
            id=p.id,
            store_name=p.store_name,
            slug=p.slug,
            owner_name=p.user.full_name,
            owner_email=p.user.email,
            business_type=p.business_type,
            state=p.state,
            verification_status=p.verification_status,
            submitted_at=p.submitted_at,
        )
        for p in rows
    ]


@router.get("/sellers/{seller_id}", response_model=AdminSellerDetail)
async def get_seller(seller_id: UUID, _: AdminUser, session: SessionDep) -> AdminSellerDetail:
    return _detail(await _get_seller(session, seller_id))


@router.put("/sellers/{seller_id}/initial-payout", response_model=AdminSellerDetail)
async def set_initial_payout(
    seller_id: UUID, body: InitialPayoutIn, admin: AdminUser, session: SessionDep
) -> AdminSellerDetail:
    """The share of a pre-order paid to this seller up front when payouts are made by hand."""
    profile = await _get_seller(session, seller_id)
    audit(
        session,
        "seller",
        profile.id,
        str(profile.initial_payout_pct),
        str(body.percent),
        admin.id,
        "initial payout share",
    )
    profile.initial_payout_pct = body.percent
    await session.commit()
    return _detail(await _get_seller(session, seller_id))


@router.get("/sellers/{seller_id}/documents/{doc_id}/file", response_class=FileResponse)
async def seller_document_file(
    seller_id: UUID, doc_id: UUID, _: AdminUser, session: SessionDep
) -> FileResponse:
    profile = await _get_seller(session, seller_id)
    doc = next((d for d in profile.documents if d.id == doc_id), None)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return await document_response(doc)


@router.post("/sellers/{seller_id}/verify", response_model=AdminSellerDetail)
async def verify_seller(seller_id: UUID, admin: AdminUser, session: SessionDep):
    profile = await _get_seller(session, seller_id)
    try:
        seller_service.review(profile, admin.id, approve=True)
    except seller_service.SellerStateError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    notification = await notification_service.create(
        session,
        profile.user_id,
        NotificationCategory.ACCOUNT,
        "seller_verified",
        "Your store is approved",
        f"{profile.store_name} is verified. Your products and storefront can go live.",
        "/seller",
    )
    await session.commit()
    await notification_service.dispatch(notification)
    await send_email(
        profile.user.email,
        "Your Cartopia store is approved 🎉",
        f"Good news! {profile.store_name} has been verified. You can now publish products:\n\n"
        f"{settings.frontend_url}/seller\n\n— Cartopia",
    )
    return _detail(await _get_seller(session, seller_id))


@router.post("/sellers/{seller_id}/reject", response_model=AdminSellerDetail)
async def reject_seller(seller_id: UUID, body: RejectIn, admin: AdminUser, session: SessionDep):
    profile = await _get_seller(session, seller_id)
    try:
        seller_service.review(profile, admin.id, approve=False, reason=body.reason)
    except seller_service.SellerStateError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    notification = await notification_service.create(
        session,
        profile.user_id,
        NotificationCategory.ACCOUNT,
        "seller_rejected",
        "Your seller application needs changes",
        body.reason,
        "/sell/apply",
    )
    await session.commit()
    await notification_service.dispatch(notification)
    await send_email(
        profile.user.email,
        "Action needed on your Cartopia seller application",
        f"We couldn't verify {profile.store_name} yet. Reason:\n\n{body.reason}\n\n"
        f"Update your details and resubmit here:\n{settings.frontend_url}/sell\n\n— Cartopia",
    )
    return _detail(await _get_seller(session, seller_id))


# ---------- chat reports (plan §5.12 moderation) ----------


def _report_query():
    return (
        select(ConversationReport, Conversation, User)
        .join(Conversation, Conversation.id == ConversationReport.conversation_id)
        .join(User, User.id == ConversationReport.reporter_id)
        .options(selectinload(Conversation.buyer), selectinload(Conversation.seller))
    )


def _report_summary(report: ConversationReport, c: Conversation, reporter: User) -> dict:
    return {
        "id": report.id,
        "status": report.status,
        "reason": report.reason,
        "created_at": report.created_at,
        "reporter_name": reporter.full_name,
        "reporter_is_seller": reporter.id == c.seller.user_id,
        "buyer_name": c.buyer.full_name,
        "store_name": c.seller.store_name,
        "resolution_note": report.resolution_note,
    }


async def _get_report(session, report_id: UUID):
    row = (
        await session.execute(
            _report_query()
            .where(ConversationReport.id == report_id)
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return row


@router.get("/reports", response_model=list[ReportSummary])
async def list_reports(
    _: AdminUser,
    session: SessionDep,
    status_: Annotated[ReportStatus, Query(alias="status")] = ReportStatus.OPEN,
):
    rows = await session.execute(
        _report_query()
        .where(ConversationReport.status == status_)
        .order_by(ConversationReport.created_at)
        .limit(100)
    )
    return [_report_summary(*row) for row in rows]


async def _report_detail(session, admin: User, report_id: UUID) -> ReportDetail:
    report, conversation, reporter = await _get_report(session, report_id)
    # Admins can read a conversation only because someone reported it.
    messages, _ = await chat_service.messages_page(session, conversation.id, None, None, 100)
    return ReportDetail(
        **_report_summary(report, conversation, reporter),
        messages=[chat_service.message_out(m, None, conversation.seller.user_id) for m in messages],
    )


@router.get("/reports/{report_id}", response_model=ReportDetail)
async def get_report(report_id: UUID, admin: AdminUser, session: SessionDep):
    return await _report_detail(session, admin, report_id)


@router.post("/reports/{report_id}/resolve", response_model=ReportDetail)
async def resolve_report(report_id: UUID, body: ResolveIn, admin: AdminUser, session: SessionDep):
    report, _, _ = await _get_report(session, report_id)
    if report.status != ReportStatus.OPEN:
        raise HTTPException(status.HTTP_409_CONFLICT, "This report is already resolved")
    report.status = ReportStatus.RESOLVED
    report.resolution_note = body.note
    report.resolved_by_id = admin.id
    report.resolved_at = datetime.now(UTC)
    await session.commit()
    return await _report_detail(session, admin, report_id)
