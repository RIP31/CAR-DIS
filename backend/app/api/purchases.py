import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_admin, get_current_user
from app.core.pagination import Page, pagination, set_pagination_headers
from app.models.purchase import Purchase, PurchaseStatus
from app.models.user import User, UserRole
from app.schemas.purchase import (
    PurchaseCancel,
    PurchaseCreate,
    PurchaseIdentityResponse,
    PurchaseResponse,
    PurchaseStatusUpdate,
)
from app.services.purchase_service import PurchaseService, can_customer_cancel

audit_logger = logging.getLogger("app.audit")

router = APIRouter(tags=["Purchases"])


def to_response(purchase: Purchase) -> PurchaseResponse:
    response = PurchaseResponse.model_validate(purchase)
    response.can_cancel = can_customer_cancel(purchase)
    return response


@router.post("/api/purchases", response_model=PurchaseResponse, status_code=status.HTTP_201_CREATED)
def create_purchase(
    payload: PurchaseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PurchaseResponse:
    from app.core.settings import get_settings

    if get_settings().require_email_verification and not current_user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before making a reservation.",
        )
    return to_response(PurchaseService(db).create_purchase(current_user.id, payload))


@router.get("/api/purchases/my-purchases", response_model=list[PurchaseResponse])
def get_my_purchases(
    response: Response,
    page: Page = Depends(pagination(default_limit=100, max_limit=200)),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PurchaseResponse]:
    purchases, total = PurchaseService(db).get_user_purchases(current_user.id, offset=page.offset, limit=page.limit)
    set_pagination_headers(response, total=total, page=page)
    return [to_response(p) for p in purchases]


@router.get("/api/purchases/{purchaseId}", response_model=PurchaseResponse)
def get_purchase(
    purchaseId: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PurchaseResponse:
    purchase = PurchaseService(db).get_purchase(purchaseId)
    if not purchase:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")
    # Users can only view their own purchases; admins can view all.
    if current_user.role != UserRole.ADMIN and purchase.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access forbidden to this purchase")
    return to_response(purchase)


@router.post("/api/purchases/{purchaseId}/cancel", response_model=PurchaseResponse)
def cancel_my_purchase(
    purchaseId: str,
    payload: PurchaseCancel | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PurchaseResponse:
    purchase = PurchaseService(db).cancel_by_customer(current_user, purchaseId, payload or PurchaseCancel())
    return to_response(purchase)


# --------------------------------------------------------------------------- admin
@router.get("/api/admin/purchases", response_model=list[PurchaseResponse])
def get_admin_purchases(
    response: Response,
    status_filter: PurchaseStatus | None = Query(default=None, alias="status"),
    page: Page = Depends(pagination(default_limit=100, max_limit=200)),
    db: Session = Depends(get_db),
    _current_admin: User = Depends(get_current_admin),
) -> list[PurchaseResponse]:
    purchases, total = PurchaseService(db).get_all_purchases(offset=page.offset, limit=page.limit, status=status_filter)
    set_pagination_headers(response, total=total, page=page)
    return [to_response(p) for p in purchases]


@router.get("/api/admin/purchases/{purchaseId}", response_model=PurchaseResponse)
def get_admin_purchase(
    purchaseId: str,
    db: Session = Depends(get_db),
    _current_admin: User = Depends(get_current_admin),
) -> PurchaseResponse:
    purchase = PurchaseService(db).get_purchase(purchaseId)
    if not purchase:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")
    return to_response(purchase)


@router.patch("/api/admin/purchases/{purchaseId}/status", response_model=PurchaseResponse)
def update_purchase_status(
    purchaseId: str,
    payload: PurchaseStatusUpdate,
    db: Session = Depends(get_db),
    _current_admin: User = Depends(get_current_admin),
) -> PurchaseResponse:
    return to_response(PurchaseService(db).update_status(purchaseId, payload))


@router.get("/api/admin/purchases/{purchaseId}/identity", response_model=PurchaseIdentityResponse)
def get_purchase_identity(
    purchaseId: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
) -> PurchaseIdentityResponse:
    """Full (unmasked) identity documents for one reservation. Admin only, audit-logged."""
    purchase = PurchaseService(db).get_purchase(purchaseId)
    if not purchase:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")
    # Audit who looked at which record - never the values themselves.
    audit_logger.info("pii_identity_viewed", extra={"actor_id": current_admin.id, "purchase_id": purchase.id})
    return PurchaseIdentityResponse.model_validate(purchase)
