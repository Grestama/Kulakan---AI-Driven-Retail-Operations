"""Unit & DB-backed tests for Subphases 8.2 (Cart Management) and 8.3 (Pricing Engine)."""

import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.confidence.schemas import VoiceProcessingStatus
from app.ai.nlu.schemas import QuantityValidationStatus, VoiceIntent
from app.ai.product_matching.schemas import MatchStatus
from app.core.security.dependencies import AuthContext
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import Base, Product, Store, User
from app.modules.pos.cart_service import CartService
from app.modules.pos.enums import SaleInputSource, SaleStatus
from app.modules.pos.exceptions import (
    InactiveProductSaleError,
    InvalidCatalogPriceError,
    InvalidPOSDataError,
    UnresolvedVoiceItemsError,
)
from app.modules.pos.pricing_service import (
    PricingService,
    compute_grand_total,
    compute_line_subtotal,
)
from app.modules.pos.schemas import (
    AddCartItemRequest,
    CartItemInput,
    CreateCartFromVoiceRequest,
    CreateCartRequest,
    UpdateCartItemRequest,
    VoiceCartItemInput,
)
from app.modules.products.exceptions import ProductNotFoundError


def _setup_catalog_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with sf() as db:
        store_a = Store(name="Toko Jogja A", status="active")
        store_b = Store(name="Toko Jogja B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        cashier = User(
            store_id=store_a.id,
            email="kasir@jogja-a.id",
            full_name="Kasir A",
            password_hash=hash_password("SecurePass123"),
            role="cashier",
            is_active=True,
        )
        db.add(cashier)
        db.flush()

        bakpia_ori = Product(
            store_id=store_a.id,
            name="Bakpia Original",
            normalized_name="bakpia original",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        bakpia_cok = Product(
            store_id=store_a.id,
            name="Bakpia Cokelat",
            normalized_name="bakpia cokelat",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("28000.00"),
            status="active",
        )
        geplak = Product(
            store_id=store_a.id,
            name="Geplak",
            normalized_name="geplak",
            category="Oleh-Oleh Manis",
            unit="besek",
            sale_price=Decimal("15000.00"),
            status="active",
        )
        inactive_prod = Product(
            store_id=store_a.id,
            name="Yangko Lama",
            normalized_name="yangko lama",
            category="Oleh-Oleh Manis",
            unit="kotak",
            sale_price=Decimal("20000.00"),
            status="inactive",
        )
        zero_price_prod = Product(
            store_id=store_a.id,
            name="Sample Gratis",
            normalized_name="sample gratis",
            category="Promo",
            unit="pcs",
            sale_price=Decimal("0.00"),
            status="active",
        )
        foreign_prod = Product(
            store_id=store_b.id,
            name="Bakpia Toko B",
            normalized_name="bakpia toko b",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("30000.00"),
            status="active",
        )
        db.add_all([bakpia_ori, bakpia_cok, geplak, inactive_prod, zero_price_prod, foreign_prod])
        db.commit()

        actor = AuthContext(
            user_id=cashier.id,
            session_id=uuid.uuid4(),
            email=cashier.email,
            full_name=cashier.full_name,
            role=UserRole.CASHIER,
            store_id=store_a.id,
            is_active=True,
            permissions=get_permissions_for_role(UserRole.CASHIER),
        )
        ids = {
            "store_a": store_a.id,
            "bakpia_ori": bakpia_ori.id,
            "bakpia_cok": bakpia_cok.id,
            "geplak": geplak.id,
            "inactive": inactive_prod.id,
            "zero_price": zero_price_prod.id,
            "foreign": foreign_prod.id,
        }
    return engine, sf, actor, ids


@pytest.mark.unit
def test_deterministic_decimal_pricing_rejects_floats_and_client_price_injection() -> None:
    assert compute_line_subtotal(Decimal("25000.00"), 2) == Decimal("50000.00")
    assert compute_line_subtotal(Decimal("28000.00"), 1) == Decimal("28000.00")
    assert compute_line_subtotal(Decimal("15000.00"), 3) == Decimal("45000.00")
    assert compute_grand_total(
        [Decimal("50000.00"), Decimal("28000.00"), Decimal("45000.00")]
    ) == Decimal("123000.00")

    # Exact fractional cent precision without IEEE-754 drift (0.1 + 0.2 == 0.30)
    assert compute_grand_total([Decimal("100.10"), Decimal("200.20")]) == Decimal("300.30")

    with pytest.raises(InvalidPOSDataError):
        compute_line_subtotal(Decimal("25000.00"), 0)
    with pytest.raises(InvalidPOSDataError):
        compute_line_subtotal(Decimal("25000.00"), True)  # type: ignore[arg-type]

    # Request schemas strictly forbid client/AI-injected prices or totals
    with pytest.raises(ValidationError):
        CartItemInput(
            product_id=uuid.uuid4(),
            quantity=2,
            unit_price="1000.00",  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        VoiceCartItemInput(
            product_mention="bakpia ori",
            match_status=MatchStatus.MATCHED,
            matched_product_id=uuid.uuid4(),
            quantity=2,
            price=1000,  # type: ignore[call-arg]
        )


@pytest.mark.unit
def test_cart_manual_crud_price_drift_detection_and_catalog_guards() -> None:
    engine, sf, actor, ids = _setup_catalog_db()
    try:
        with sf() as db:
            cart_svc = CartService(db)

            # Create cart with PRD example quantities: 2x25k + 1x28k + 3x15k = 123k
            cart = cart_svc.create_cart(
                actor,
                CreateCartRequest(
                    items=[
                        CartItemInput(product_id=ids["bakpia_ori"], quantity=2),
                        CartItemInput(product_id=ids["bakpia_cok"], quantity=1),
                        CartItemInput(product_id=ids["geplak"], quantity=3),
                    ],
                    idempotency_key="manual-cart-001",
                ),
            )
            assert cart.status == SaleStatus.DRAFT
            assert cart.transaction_number is None  # Cart is NOT an order
            assert cart.grand_total == Decimal("123000.00")
            assert len(cart.items) == 3

            # Idempotent replay on create_cart
            replay = cart_svc.create_cart(
                actor,
                CreateCartRequest(items=[], idempotency_key="manual-cart-001"),
            )
            assert replay.id == cart.id
            assert replay.idempotent_replay is True

            # Adding an already-present product merges quantity & recalculates total
            cart = cart_svc.add_item(
                actor,
                cart.id,
                AddCartItemRequest(product_id=ids["bakpia_ori"], quantity=1),
            )
            ori_item = next(i for i in cart.items if i.product_id == ids["bakpia_ori"])
            assert ori_item.quantity == 3
            assert ori_item.subtotal == Decimal("75000.00")
            assert cart.grand_total == Decimal("148000.00")

            # Update quantity & remove item
            cart = cart_svc.update_item_quantity(
                actor,
                cart.id,
                ori_item.id,
                UpdateCartItemRequest(quantity=2),
            )
            assert cart.grand_total == Decimal("123000.00")

            geplak_item = next(i for i in cart.items if i.product_id == ids["geplak"])
            cart = cart_svc.remove_item(actor, cart.id, geplak_item.id)
            assert len(cart.items) == 2
            assert cart.grand_total == Decimal("78000.00")

            # Catalog price changes while cart is open -> detected & disclosed!
            prod_ori = db.get(Product, ids["bakpia_ori"])
            assert prod_ori is not None
            prod_ori.sale_price = Decimal("27000.00")
            db.commit()

            viewed = cart_svc.get_cart(actor, cart.id)
            assert viewed.pricing_summary is not None
            assert viewed.pricing_summary.has_price_changes is True
            assert viewed.pricing_summary.price_changes[0].previous_unit_price == Decimal(
                "25000.00"
            )
            assert viewed.pricing_summary.price_changes[0].current_unit_price == Decimal("27000.00")
            assert viewed.pricing_summary.grand_total == Decimal("82000.00")

            # Recalculate updates snapshots & totals cleanly
            recalced = cart_svc.recalculate_cart(actor, cart.id)
            assert recalced.grand_total == Decimal("82000.00")
            assert recalced.pricing_summary is not None
            assert recalced.pricing_summary.has_price_changes is True

            # Reject inactive, zero-price, unknown, and cross-store products
            with pytest.raises(InactiveProductSaleError):
                cart_svc.add_item(
                    actor,
                    cart.id,
                    AddCartItemRequest(product_id=ids["inactive"], quantity=1),
                )
            with pytest.raises(InvalidCatalogPriceError):
                cart_svc.add_item(
                    actor,
                    cart.id,
                    AddCartItemRequest(product_id=ids["zero_price"], quantity=1),
                )
            with pytest.raises(ProductNotFoundError):
                cart_svc.add_item(
                    actor,
                    cart.id,
                    AddCartItemRequest(product_id=ids["foreign"], quantity=1),
                )
            with pytest.raises(ProductNotFoundError):
                cart_svc.add_item(
                    actor,
                    cart.id,
                    AddCartItemRequest(product_id=uuid.uuid4(), quantity=1),
                )

            # Clear cart resets to empty at Rp0
            cleared = cart_svc.clear_cart(actor, cart.id)
            assert cleared.items == []
            assert cleared.grand_total == Decimal("0.00")

            # PricingService helper sanity check
            assert PricingService(db) is not None
    finally:
        engine.dispose()


@pytest.mark.unit
def test_voice_cart_generation_blocks_ambiguous_unknown_and_revalidates_db() -> None:
    engine, sf, actor, ids = _setup_catalog_db()
    try:
        with sf() as db:
            cart_svc = CartService(db)

            # Strict mode rejects ambiguous / NOT_FOUND / missing quantity voice items
            with pytest.raises(UnresolvedVoiceItemsError) as exc_info:
                cart_svc.create_cart_from_voice(
                    actor,
                    CreateCartFromVoiceRequest(
                        voice_status=VoiceProcessingStatus.NEEDS_CONFIRMATION,
                        intent=VoiceIntent.ADD_TO_CART,
                        items=[
                            VoiceCartItemInput(
                                product_mention="bakpia original",
                                match_status=MatchStatus.MATCHED,
                                matched_product_id=ids["bakpia_ori"],
                                quantity=2,
                                quantity_status=QuantityValidationStatus.VALID,
                                ready_for_cart_draft=True,
                            ),
                            VoiceCartItemInput(
                                product_mention="bakpia",
                                match_status=MatchStatus.AMBIGUOUS,
                                matched_product_id=None,
                                quantity=1,
                                quantity_status=QuantityValidationStatus.VALID,
                                ready_for_cart_draft=False,
                            ),
                        ],
                    ),
                )
            assert len(exc_info.value.details) == 1

            # Partial mode accepts ONLY matched items and reports unresolved items separately
            partial_cart = cart_svc.create_cart_from_voice(
                actor,
                CreateCartFromVoiceRequest(
                    voice_status=VoiceProcessingStatus.NEEDS_CONFIRMATION,
                    intent=VoiceIntent.ADD_TO_CART,
                    allow_partial_valid=True,
                    items=[
                        VoiceCartItemInput(
                            product_mention="bakpia original",
                            match_status=MatchStatus.MATCHED,
                            matched_product_id=ids["bakpia_ori"],
                            quantity=2,
                            quantity_status=QuantityValidationStatus.VALID,
                            ready_for_cart_draft=True,
                        ),
                        VoiceCartItemInput(
                            product_mention="bakpia durian",
                            match_status=MatchStatus.NOT_FOUND,
                            matched_product_id=None,
                            quantity=1,
                            quantity_status=QuantityValidationStatus.VALID,
                            ready_for_cart_draft=False,
                        ),
                    ],
                ),
            )
            assert partial_cart.input_source == SaleInputSource.VOICE
            assert len(partial_cart.items) == 1
            assert partial_cart.items[0].product_id == ids["bakpia_ori"]
            assert partial_cart.grand_total == Decimal("50000.00")
            assert len(partial_cart.unresolved_voice_items) == 1

            # Cashier resolving an ambiguous item via explicit resolved_product_id succeeds
            resolved_cart = cart_svc.create_cart_from_voice(
                actor,
                CreateCartFromVoiceRequest(
                    voice_status=VoiceProcessingStatus.NEEDS_CONFIRMATION,
                    intent=VoiceIntent.ADD_TO_CART,
                    items=[
                        VoiceCartItemInput(
                            product_mention="bakpia",
                            match_status=MatchStatus.AMBIGUOUS,
                            matched_product_id=None,
                            resolved_product_id=ids["bakpia_cok"],
                            quantity=1,
                            quantity_status=QuantityValidationStatus.VALID,
                            ready_for_cart_draft=False,
                        ),
                    ],
                ),
            )
            assert resolved_cart.grand_total == Decimal("28000.00")

            # Even if AI claims MATCHED + ready_for_cart_draft=True, inactive product is blocked!
            with pytest.raises(InactiveProductSaleError):
                cart_svc.create_cart_from_voice(
                    actor,
                    CreateCartFromVoiceRequest(
                        voice_status=VoiceProcessingStatus.COMPLETED,
                        intent=VoiceIntent.ADD_TO_CART,
                        items=[
                            VoiceCartItemInput(
                                product_mention="yangko lama",
                                match_status=MatchStatus.MATCHED,
                                matched_product_id=ids["inactive"],
                                quantity=1,
                                quantity_status=QuantityValidationStatus.VALID,
                                ready_for_cart_draft=True,
                            ),
                        ],
                    ),
                )
    finally:
        engine.dispose()
