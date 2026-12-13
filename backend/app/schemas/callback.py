from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import OptionalStr, validate_phone


class CallbackCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=6, max_length=30)
    preferred_time: str = Field(min_length=1, max_length=50)
    message: OptionalStr = Field(default=None, max_length=500)
    vehicle_id: OptionalStr = Field(default=None, max_length=36)

    @field_validator("name", "preferred_time")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Must not be blank")
        return value

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str) -> str:
        return validate_phone(value)


class CallbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    phone: str
    preferred_time: str
    message: str | None
    vehicle_id: str | None
    created_at: datetime
