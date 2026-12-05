"""Version 1 API router aggregating endpoint modules."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    audit,
    auth,
    consignment,
    dashboard,
    financial,
    health,
    inventory,
    notifications,
    ocr,
    payments,
    pos,
    products,
    settings,
    supplier_qr,
    suppliers,
    users,
    voice,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router, prefix="/health", tags=["Health"])
api_v1_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_v1_router.include_router(users.router, prefix="/users", tags=["Users"])
api_v1_router.include_router(products.router, prefix="/products", tags=["Products"])
api_v1_router.include_router(supplier_qr.router, prefix="/suppliers", tags=["Supplier QR"])
api_v1_router.include_router(suppliers.router, prefix="/suppliers", tags=["Suppliers"])
api_v1_router.include_router(consignment.router, prefix="/consignment", tags=["Consignment"])
api_v1_router.include_router(inventory.router, prefix="/inventory", tags=["Inventory"])
api_v1_router.include_router(voice.router, prefix="/voice", tags=["Voice AI"])
api_v1_router.include_router(pos.router, prefix="/pos", tags=["POS & Transactions"])
api_v1_router.include_router(payments.router, prefix="/payments", tags=["Payments & QRIS"])
api_v1_router.include_router(ocr.router, prefix="/ocr", tags=["Vision OCR"])
api_v1_router.include_router(
    financial.router,
    prefix="/financial",
    tags=["Financial Reporting & Settlement"],
)
api_v1_router.include_router(
    dashboard.router,
    prefix="/dashboard",
    tags=["Operational Dashboard"],
)
api_v1_router.include_router(
    notifications.router,
    prefix="/notifications",
    tags=["Notifications & Alerts"],
)
api_v1_router.include_router(
    settings.router,
    prefix="/settings",
    tags=["Store Settings"],
)
api_v1_router.include_router(
    audit.router,
    prefix="/audit-logs",
    tags=["Activity Logging & Audit Trail"],
)
