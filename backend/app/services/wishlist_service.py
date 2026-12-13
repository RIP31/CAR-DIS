from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.vehicle import Vehicle
from app.models.wishlist import WishlistItem
from app.repositories.wishlist_repository import WishlistRepository


class WishlistService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repository = WishlistRepository(db)

    def toggle_wishlist(self, user_id: str, vehicle_id: str) -> dict:
        if self.repository.is_in_wishlist(user_id, vehicle_id):
            self.repository.remove_item(user_id, vehicle_id)
            return {"action": "removed"}
        if self.db.get(Vehicle, vehicle_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
        try:
            self.repository.add_item(user_id=user_id, vehicle_id=vehicle_id)
        except IntegrityError:
            # Concurrent duplicate add (unique constraint) - the item is in the wishlist.
            self.db.rollback()
            if self.db.get(Vehicle, vehicle_id) is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
        return {"action": "added"}

    def get_user_wishlist(self, user_id: str) -> list[WishlistItem]:
        return [item for item in self.repository.get_user_wishlist(user_id) if item.vehicle is not None]

    def get_count(self, user_id: str) -> int:
        return self.repository.get_count(user_id)

    def check_item(self, user_id: str, vehicle_id: str) -> bool:
        return self.repository.is_in_wishlist(user_id, vehicle_id)
