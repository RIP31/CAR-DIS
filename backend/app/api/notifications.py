from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session
from sqlalchemy import func, select, update

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.pagination import Page, pagination, set_pagination_headers
from app.models.user import User
from app.models.notification import Notification
from app.schemas.notification import NotificationResponse

router = APIRouter(tags=["Notifications"])

@router.get("/api/notifications", response_model=list[NotificationResponse])
def get_my_notifications(
    response: Response,
    page: Page = Depends(pagination(default_limit=50, max_limit=200)),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[NotificationResponse]:
    total = db.execute(
        select(func.count()).select_from(Notification).where(Notification.user_id == current_user.id)
    ).scalar_one()
    set_pagination_headers(response, total=total, page=page)
    statement = (
        select(Notification)
        .where(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc(), Notification.id)
        .offset(page.offset)
        .limit(page.limit)
    )
    notifications = db.execute(statement).scalars().all()
    return [NotificationResponse.model_validate(n) for n in notifications]

@router.post("/api/notifications/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_as_read(
    notification_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> NotificationResponse:
    notification = db.get(Notification, notification_id)
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )
    if notification.user_id != current_user.id:
        # 404 rather than 403 so notification ids cannot be probed.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )
    notification.is_read = True
    db.commit()
    db.refresh(notification)
    return NotificationResponse.model_validate(notification)


@router.post("/api/notifications/read-all", status_code=status.HTTP_204_NO_CONTENT)
def mark_all_notifications_as_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    db.execute(
        update(Notification)
        .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
