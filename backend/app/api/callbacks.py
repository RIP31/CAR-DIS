from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_admin
from app.core.pagination import Page, pagination, set_pagination_headers
from app.core.rate_limit import rate_limit
from app.schemas.callback import CallbackCreate, CallbackResponse
from app.services.callback_service import CallbackService

router = APIRouter(prefix="/api/callbacks", tags=["Callbacks"])

@router.post(
    "",
    response_model=CallbackResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("callback", "rate_limit_callback"))],
)
def create_callback(
    payload: CallbackCreate,
    db: Session = Depends(get_db),
) -> CallbackResponse:
    callback = CallbackService(db).create_request(payload)
    return CallbackResponse.model_validate(callback)

@router.get("", response_model=list[CallbackResponse])
def list_callbacks(
    response: Response,
    page: Page = Depends(pagination(default_limit=100, max_limit=200)),
    db: Session = Depends(get_db),
    _current_admin=Depends(get_current_admin),
) -> list[CallbackResponse]:
    callbacks, total = CallbackService(db).get_all_requests(offset=page.offset, limit=page.limit)
    set_pagination_headers(response, total=total, page=page)
    return [CallbackResponse.model_validate(cb) for cb in callbacks]
