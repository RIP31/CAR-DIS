from datetime import date, datetime, time
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_serializer, field_validator

from app.core.crypto import mask_date_of_birth, mask_value
from app.models.purchase import PurchaseStatus
from app.schemas.common import OptionalDate, OptionalStr, OptionalTime, Phone, reject_ciphertext, validate_birth_date

ProtectedStr = Annotated[OptionalStr, AfterValidator(reject_ciphertext)]


class PurchaseCreate(BaseModel):
    vehicle_id: str = Field(min_length=1, max_length=36)
    quantity: int = Field(default=1, ge=1, le=10)

    # Step 1: Personal info (prefilled or custom)
    customer_name: OptionalStr = Field(default=None, max_length=255)
    customer_email: OptionalStr = Field(default=None, max_length=255)
    phone: Phone = None
    alternate_phone: Phone = None

    # Step 2: Address
    address_line: OptionalStr = Field(default=None, max_length=255)
    city: OptionalStr = Field(default=None, max_length=100)
    state: OptionalStr = Field(default=None, max_length=100)
    country: OptionalStr = Field(default=None, max_length=100)
    postal_code: OptionalStr = Field(default=None, max_length=20)

    # Step 3: Identity info - optional, encrypted at rest, masked in responses.
    govt_id_type: OptionalStr = Field(default=None, max_length=100)
    govt_id_number: ProtectedStr = Field(default=None, max_length=64)
    driving_license_number: ProtectedStr = Field(default=None, max_length=64)
    date_of_birth: Annotated[OptionalDate, AfterValidator(validate_birth_date)] = None

    # Step 4: Purchase Preferences
    finance_required: bool | None = False
    trade_in_required: bool | None = False
    preferred_visit_date: OptionalDate = None
    preferred_visit_time: OptionalTime = None
    customer_notes: OptionalStr = Field(default=None, max_length=1000)

    @field_validator("preferred_visit_date")
    @classmethod
    def _visit_not_in_past(cls, value: date | None) -> date | None:
        if value is not None and value < date.today():
            raise ValueError("Preferred visit date cannot be in the past")
        return value


class PurchaseStatusUpdate(BaseModel):
    status: PurchaseStatus
    dealer_notes: OptionalStr = Field(default=None, max_length=1000)
    expected_delivery_date: OptionalDate = None


class PurchaseCancel(BaseModel):
    reason: OptionalStr = Field(default=None, max_length=500)


class TimelineEntry(BaseModel):
    status: str
    timestamp: str
    note: str | None = None
    actor: str | None = None


class PurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    customer_name: str
    customer_email: str
    vehicle_id: str | None
    vehicle_name: str
    manufacturer: str
    model: str
    variant: str
    purchase_price: float
    quantity: int
    invoice_number: str
    status: PurchaseStatus
    purchase_date: datetime
    created_at: datetime
    updated_at: datetime

    # Reservation workflow fields
    reservation_number: str | None = None
    phone: str | None = None
    alternate_phone: str | None = None
    address_line: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    postal_code: str | None = None
    govt_id_type: str | None = None
    govt_id_number: str | None = None
    driving_license_number: str | None = None
    date_of_birth: str | None = None
    preferred_visit_date: date | None = None
    preferred_visit_time: time | None = None
    finance_required: bool | None = None
    trade_in_required: bool | None = None
    customer_notes: str | None = None
    dealer_notes: str | None = None
    expected_delivery_date: date | None = None
    timeline: list[TimelineEntry] = Field(default_factory=list)
    reservation_status: str | None = None
    can_cancel: bool = False

    @field_validator("timeline", mode="before")
    @classmethod
    def _timeline_list(cls, value: Any) -> Any:
        return value or []

    # Sensitive identity fields are always masked in standard responses.
    # Authorised staff use GET /api/admin/purchases/{id}/identity for full values.
    @field_serializer("govt_id_number", "driving_license_number")
    def _mask_identifier(self, value: str | None) -> str | None:
        return mask_value(value)

    @field_serializer("date_of_birth")
    def _mask_dob(self, value: str | None) -> str | None:
        return mask_date_of_birth(value)

    @field_serializer("preferred_visit_time")
    def _time_hhmm(self, value: time | None) -> str | None:
        return value.strftime("%H:%M") if value else None


class PurchaseIdentityResponse(BaseModel):
    """Unmasked identity data - admin only, every access is audit-logged."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    reservation_number: str | None = None
    customer_name: str
    govt_id_type: str | None = None
    govt_id_number: str | None = None
    driving_license_number: str | None = None
    date_of_birth: str | None = None
