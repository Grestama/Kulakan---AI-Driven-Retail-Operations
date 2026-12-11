"""Database ORM models package exporting Base, mixins, and Phase 3-12 domain entities."""

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.audit_log import AuditLog
from app.db.models.cashier_shift import CashierShift
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.consignment_receipt_item import ConsignmentReceiptItem
from app.db.models.consignment_shipment import (
    ConsignmentShipment,
    ConsignmentShipmentItem,
    ConsignmentShipmentRevision,
)
from app.db.models.financial import (
    Expense,
    FinancialReport,
    FinancialReportRevision,
    SupplierSettlementLine,
    SupplierSettlementStatement,
)
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.kitchen_tracking import (
    KitchenWasteRecord,
    SaleConsumption,
    SaleConsumptionAllocation,
    SaleConsumptionLine,
    SaleConsumptionReversal,
    StockCountItem,
    StockCountSession,
)
from app.db.models.notification import Notification
from app.db.models.ocr_document import (
    OCRDocument,
    OCRDuplicateMatch,
    OCRExtraction,
    OCRExtractionField,
    OCRExtractionLineItem,
    OCRFailureRecord,
    OCRFieldCorrection,
    OCRRevisionHistory,
)
from app.db.models.payment import (
    Payment,
    PaymentAttempt,
    PaymentNotificationEvent,
    PaymentStatusHistory,
)
from app.db.models.payment_config import StorePaymentConfig
from app.db.models.procurement import (
    PriceChangeAlert,
    ShoppingList,
    ShoppingListItem,
)
from app.db.models.product import Product
from app.db.models.product_alias import ProductAlias
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.recipe import Recipe, RecipeIngredient
from app.db.models.refresh_token import RefreshToken
from app.db.models.sale import Sale
from app.db.models.sale_item import SaleItem
from app.db.models.stock_movement import StockMovement
from app.db.models.stock_reservation import StockReservation
from app.db.models.store import Store
from app.db.models.supplier import (
    Supplier,
    SupplierActivationInvitation,
    SupplierQRIdentity,
)
from app.db.models.supplier_product import SupplierProduct
from app.db.models.user import User
from app.db.models.user_auth_identity import OAuthAuthChallenge, UserAuthIdentity
from app.db.models.user_session import UserSession
from app.db.models.whatsapp import WhatsAppConversationSession, WhatsAppInboundMessage
from app.db.models.whatsapp_ops import (
    WhatsAppMessageTemplate,
    WhatsAppReceiptIntake,
    WhatsAppStoreQuota,
    WhatsAppUsageRecord,
    WhatsAppUserLink,
)

__all__ = [
    "AuditLog",
    "Base",
    "CashierShift",
    "ConsignmentAgreement",
    "ConsignmentReceipt",
    "ConsignmentReceiptItem",
    "ConsignmentShipment",
    "ConsignmentShipmentItem",
    "ConsignmentShipmentRevision",
    "Expense",
    "FinancialReport",
    "FinancialReportRevision",
    "InventoryBatch",
    "KitchenWasteRecord",
    "Notification",
    "OAuthAuthChallenge",
    "OCRDocument",
    "OCRDuplicateMatch",
    "OCRExtraction",
    "OCRExtractionField",
    "OCRExtractionLineItem",
    "OCRFailureRecord",
    "OCRFieldCorrection",
    "OCRRevisionHistory",
    "Payment",
    "PaymentAttempt",
    "PaymentNotificationEvent",
    "PaymentStatusHistory",
    "PriceChangeAlert",
    "Product",
    "ProductAlias",
    "Purchase",
    "PurchaseItem",
    "Recipe",
    "RecipeIngredient",
    "RefreshToken",
    "Sale",
    "SaleConsumption",
    "SaleConsumptionAllocation",
    "SaleConsumptionLine",
    "SaleConsumptionReversal",
    "SaleItem",
    "ShoppingList",
    "ShoppingListItem",
    "SoftDeleteMixin",
    "StockCountItem",
    "StockCountSession",
    "StockMovement",
    "StockReservation",
    "Store",
    "StorePaymentConfig",
    "Supplier",
    "SupplierActivationInvitation",
    "SupplierProduct",
    "SupplierQRIdentity",
    "SupplierSettlementLine",
    "SupplierSettlementStatement",
    "TimestampMixin",
    "UUIDPrimaryKeyMixin",
    "User",
    "UserAuthIdentity",
    "UserSession",
    "WhatsAppConversationSession",
    "WhatsAppInboundMessage",
    "WhatsAppMessageTemplate",
    "WhatsAppReceiptIntake",
    "WhatsAppStoreQuota",
    "WhatsAppUsageRecord",
    "WhatsAppUserLink",
]
