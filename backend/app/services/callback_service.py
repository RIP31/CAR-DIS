from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.callback import CallbackRequest
from app.models.vehicle import Vehicle
from app.repositories.callback_repository import CallbackRepository
from app.schemas.callback import CallbackCreate


class CallbackService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repository = CallbackRepository(db)

    def create_request(self, payload: CallbackCreate) -> CallbackRequest:
        if payload.vehicle_id and self.db.get(Vehicle, payload.vehicle_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
        return self.repository.create_request(
            name=payload.name,
            phone=payload.phone,
            preferred_time=payload.preferred_time,
            message=payload.message,
            vehicle_id=payload.vehicle_id,
        )

    def get_all_requests(self, *, offset: int = 0, limit: int = 100) -> tuple[list[CallbackRequest], int]:
        return self.repository.get_all_requests(offset=offset, limit=limit)
