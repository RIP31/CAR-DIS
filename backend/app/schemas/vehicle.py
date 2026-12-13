from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import HttpUrl, Money

MAX_PRICE = Decimal("9999999999.99")


class VehicleCreate(BaseModel):
    make: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=100)
    price: Money = Field(gt=0, le=MAX_PRICE)
    quantity: int = Field(ge=0, le=100000)
    year: int = Field(default=2023, ge=1900, le=2100)
    fuel_type: str = Field(default="Gasoline", min_length=1, max_length=50)
    transmission: str = Field(default="Automatic", min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=20000)
    image_url: HttpUrl = Field(default=None, max_length=500)


class VehicleUpdate(VehicleCreate):
    pass


class VehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    make: str
    model: str
    category: str
    price: float
    quantity: int
    year: int
    fuel_type: str
    transmission: str
    description: str | None
    image_url: str | None
    created_at: datetime
    updated_at: datetime


class VehicleSearchParams(BaseModel):
    make: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    min_price: float | None = Field(default=None, gt=0)
    max_price: float | None = Field(default=None, gt=0)
    year: int | None = None
    fuel_type: str | None = Field(default=None, max_length=50)
    transmission: str | None = Field(default=None, max_length=50)
