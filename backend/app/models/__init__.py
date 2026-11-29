"""Import every model here so Alembic autogenerate and relationship strings can see them."""

from app.models.category import Category
from app.models.conversation import (
    Conversation,
    ConversationReport,
    Message,
    MessageType,
    ReportStatus,
)
from app.models.notification import (
    Notification,
    NotificationCategory,
    NotificationPreference,
)
from app.models.product import (
    FulfilmentType,
    PriceHistory,
    Product,
    ProductCondition,
    ProductImage,
    ProductStatus,
    ProductVariant,
)
from app.models.push_subscription import PushSubscription
from app.models.seller_profile import (
    BusinessType,
    DocumentType,
    SellerDocument,
    SellerProfile,
    VerificationStatus,
)
from app.models.storefront import Storefront, StorefrontPlan
from app.models.user import PasswordResetToken, RefreshToken, User, UserRole
from app.models.user_event import EventType, UserEvent

__all__ = [
    "BusinessType",
    "Category",
    "Conversation",
    "ConversationReport",
    "DocumentType",
    "EventType",
    "FulfilmentType",
    "Message",
    "MessageType",
    "Notification",
    "NotificationCategory",
    "NotificationPreference",
    "PasswordResetToken",
    "PriceHistory",
    "Product",
    "ProductCondition",
    "ProductImage",
    "ProductStatus",
    "ProductVariant",
    "PushSubscription",
    "RefreshToken",
    "ReportStatus",
    "SellerDocument",
    "SellerProfile",
    "Storefront",
    "StorefrontPlan",
    "User",
    "UserEvent",
    "UserRole",
    "VerificationStatus",
]
