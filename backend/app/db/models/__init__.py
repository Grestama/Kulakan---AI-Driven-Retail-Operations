"""Database ORM models package exporting Base, mixins, and Phase 3-12 domain entities."""

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.audit_log import AuditLog
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.consignment_receipt_item import ConsignmentReceiptItem
from app.db.models.financial import (
    Expense,
    FinancialReport,
    FinancialReportRevision,
    SupplierSettlementLine,
    SupplierSettlementStatement,
)
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.notification import Notification
from app.db.models.ocr_document import (
    OCRDocument,
    OCRDuplicateMatch,
    OCRExtraction,
    OCRExtractionField,
    OCRExtractionLineItem,
    OCRRevisionHistory,
)
from app.db.models.payment import (
    Payment,
    PaymentAttempt,
    PaymentNotificationEvent,
    PaymentStatusHistory,
)
from app.db.models.product import Product
from app.db.models.product_alias import ProductAlias
from app.db.models.refresh_token import RefreshToken
from app.db.models.sale import Sale
from app.db.models.sale_item import SaleItem
from app.db.models.stock_movement import StockMovement
from app.db.models.stock_reservation import StockReservation
from app.db.models.store import Store
from app.db.models.supplier import Supplier, SupplierQRIdentity
from app.db.models.supplier_product import SupplierProduct
from app.db.models.user import User
from app.db.models.user_session import UserSession

__all__ = [
    "AuditLog",
    "Base",
    "ConsignmentAgreement",
    "ConsignmentReceipt",
    "ConsignmentReceiptItem",
    "Expense",
    "FinancialReport",
    "FinancialReportRevision",
    "InventoryBatch",
    "Notification",
    "OCRDocument",
    "OCRDuplicateMatch",
    "OCRExtraction",
    "OCRExtractionField",
    "OCRExtractionLineItem",
    "OCRRevisionHistory",
    "Payment",
    "PaymentAttempt",
    "PaymentNotificationEvent",
    "PaymentStatusHistory",
    "Product",
    "ProductAlias",
    "RefreshToken",
    "Sale",
    "SaleItem",
    "SoftDeleteMixin",
    "StockMovement",
    "StockReservation",
    "Store",
    "Supplier",
    "SupplierProduct",
    "SupplierQRIdentity",
    "SupplierSettlementLine",
    "SupplierSettlementStatement",
    "TimestampMixin",
    "UUIDPrimaryKeyMixin",
    "User",
    "UserSession",
]
