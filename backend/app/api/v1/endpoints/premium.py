"""Premium storefronts: the monthly subscription, custom domains and certificate approval."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select

from app.api.deps import SellerUser, SessionDep, internal_only
from app.core.config import settings
from app.core.rate_limit import enforce_rate_limit
from app.models import (
    CustomDomain,
    SellerProfile,
    SellerSubscription,
    Storefront,
    SubscriptionCharge,
    User,
    VerificationStatus,
)
from app.schemas.storefront import (
    BillingOut,
    ChargeOut,
    CheckoutUrl,
    DnsRecord,
    DomainIn,
    DomainOut,
    PaymentConfirmIn,
    PremiumPriceOut,
    SellerDomain,
    SubscriptionOut,
)
from app.services import domain_service, paystack, storefront_service, subscription_service
from app.services.errors import OrderError
from app.services.platform import Outbox, audit

router = APIRouter(tags=["premium"])


def _seller(user: User) -> SellerProfile:
    if user.seller_profile is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up your seller profile first")
    return user.seller_profile


async def _run(action):
    try:
        return await action
    except OrderError as e:
        raise HTTPException(e.status, e.detail) from None
    except paystack.PaymentError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from None


# ---------- plans and billing ----------


@router.get("/plans/premium", response_model=PremiumPriceOut)
async def premium_plan(session: SessionDep) -> PremiumPriceOut:
    return PremiumPriceOut(price=await subscription_service.price(session))


async def _billing(session: SessionDep, seller: SellerProfile) -> BillingOut:
    storefront = await storefront_service.find(session, seller.id)
    current = await subscription_service.live(session, seller.id)
    charges = await session.scalars(
        select(SubscriptionCharge)
        .join(SellerSubscription, SellerSubscription.id == SubscriptionCharge.subscription_id)
        .where(SellerSubscription.seller_id == seller.id)
        .order_by(SubscriptionCharge.paid_at.desc())
        .limit(24)
    )
    return BillingOut(
        premium=subscription_service.is_premium(storefront),
        premium_until=storefront.premium_until if storefront else None,
        price=await subscription_service.price(session),
        verified=seller.verification_status == VerificationStatus.VERIFIED,
        subscription=SubscriptionOut(
            status=current.status.value,
            amount=current.amount,
            current_period_end=current.current_period_end,
        )
        if current
        else None,
        charges=[
            ChargeOut(reference=c.reference, amount=c.amount, paid_at=c.paid_at) for c in charges
        ],
    )


@router.get("/seller/subscription", response_model=BillingOut)
async def billing(user: SellerUser, session: SessionDep) -> BillingOut:
    return await _billing(session, _seller(user))


@router.post("/seller/subscription", response_model=CheckoutUrl)
async def subscribe(request: Request, user: SellerUser, session: SessionDep) -> CheckoutUrl:
    seller = _seller(user)
    await enforce_rate_limit(request, "subscribe", str(user.id), 10)
    return CheckoutUrl(url=await _run(subscription_service.start(session, seller, user)))


@router.post("/seller/subscription/confirm", response_model=BillingOut)
async def confirm(body: PaymentConfirmIn, user: SellerUser, session: SessionDep) -> BillingOut:
    """Called when the seller returns from the payment page."""
    seller = _seller(user)
    mine = await session.scalar(
        select(SellerSubscription.id).where(
            SellerSubscription.reference == body.reference,
            SellerSubscription.seller_id == seller.id,
        )
    )
    if mine is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    await _run(subscription_service.confirm(session, body.reference))
    return await _billing(session, seller)


@router.post("/seller/subscription/cancel", response_model=BillingOut)
async def cancel(user: SellerUser, session: SessionDep) -> BillingOut:
    seller = _seller(user)
    await _run(subscription_service.set_renewal(session, seller.id, renew=False))
    return await _billing(session, seller)


@router.post("/seller/subscription/resume", response_model=BillingOut)
async def resume(user: SellerUser, session: SessionDep) -> BillingOut:
    seller = _seller(user)
    await _run(subscription_service.set_renewal(session, seller.id, renew=True))
    return await _billing(session, seller)


@router.get("/seller/subscription/card", response_model=CheckoutUrl)
async def change_card(user: SellerUser, session: SessionDep) -> CheckoutUrl:
    seller = _seller(user)
    return CheckoutUrl(url=await _run(subscription_service.manage_link(session, seller.id)))


# ---------- custom domain ----------


def _domain_out(domain: CustomDomain) -> DomainOut:
    return DomainOut(
        hostname=domain.hostname,
        status=domain.status.value,
        problem=domain.problem,
        records=[
            DnsRecord(type="CNAME", name=domain.hostname, value=settings.custom_domain_target),
            DnsRecord(
                type="TXT",
                name=domain_service.txt_name(domain.hostname),
                value=domain_service.txt_value(domain),
            ),
        ],
        last_checked_at=domain.last_checked_at,
        url=settings.host_url(domain.hostname),
    )


async def _my_domain(session: SessionDep, storefront: Storefront) -> SellerDomain:
    domain = await domain_service.for_storefront(session, storefront.id)
    return SellerDomain(
        premium=subscription_service.is_premium(storefront),
        domain=_domain_out(domain) if domain else None,
        addresses=domain_service.platform_ips(),
    )


@router.get("/seller/storefront/domain", response_model=SellerDomain)
async def my_domain(user: SellerUser, session: SessionDep) -> SellerDomain:
    storefront = await storefront_service.get_or_create(session, _seller(user))
    await session.commit()
    return await _my_domain(session, storefront)


@router.post("/seller/storefront/domain", response_model=SellerDomain)
async def connect_domain(body: DomainIn, user: SellerUser, session: SessionDep) -> SellerDomain:
    storefront = await storefront_service.get_or_create(session, _seller(user))
    await _run(domain_service.add(session, storefront, body.hostname))
    await session.commit()
    return await _my_domain(session, storefront)


@router.post("/seller/storefront/domain/verify", response_model=SellerDomain)
async def verify_domain(request: Request, user: SellerUser, session: SessionDep) -> SellerDomain:
    storefront = await storefront_service.get_or_create(session, _seller(user))
    await enforce_rate_limit(request, "domain-check", str(user.id), 10)
    domain = await domain_service.for_storefront(session, storefront.id)
    if domain is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Add your domain first")
    if not subscription_service.is_premium(storefront):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your own domain is part of Premium.")
    outbox = Outbox()
    await domain_service.check(session, outbox, domain)
    await session.commit()
    await outbox.send()
    return await _my_domain(session, storefront)


@router.delete("/seller/storefront/domain", response_model=SellerDomain)
async def remove_domain(user: SellerUser, session: SessionDep) -> SellerDomain:
    storefront = await storefront_service.get_or_create(session, _seller(user))
    domain = await domain_service.for_storefront(session, storefront.id)
    if domain:
        audit(session, "custom_domain", domain.id, domain.status.value, "removed", user.id)
        await session.delete(domain)
    await session.commit()
    return await _my_domain(session, storefront)


@router.get("/internal/tls/ask", include_in_schema=False, dependencies=[Depends(internal_only)])
async def tls_ask(session: SessionDep, domain: Annotated[str, Query(max_length=253)]) -> Response:
    """Caddy's on-demand TLS check: 200 means "yes, get a certificate for this name"."""
    if await domain_service.may_have_certificate(session, domain):
        return Response(status_code=status.HTTP_200_OK)
    return Response(status_code=status.HTTP_404_NOT_FOUND)
