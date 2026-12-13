from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_admin
from app.core.pagination import Page, pagination, set_pagination_headers
from app.models.vehicle import Vehicle
from app.schemas.vehicle import VehicleCreate, VehicleResponse, VehicleSearchParams, VehicleUpdate
from app.services.inventory_service import InventoryService
from app.services.storage_service import store_vehicle_image
from app.services.vehicle_service import VehicleService

router = APIRouter(prefix="/api/vehicles", tags=["Vehicles"])

# The catalogue UI filters and pages client-side, so the default window is
# large; API clients can page with limit/offset and read X-Total-Count.
vehicle_page = pagination(default_limit=500, max_limit=500)


def _get_vehicle_or_404(service: VehicleService, vehicle_id: str) -> Vehicle:
    vehicle = service.get_vehicle(vehicle_id)
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
    return vehicle


@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
def create_vehicle(
    payload: VehicleCreate,
    db: Session = Depends(get_db),
    _current_admin=Depends(get_current_admin),
) -> VehicleResponse:
    vehicle = VehicleService(db).create_vehicle(payload)
    return VehicleResponse.model_validate(vehicle)


@router.post("/images", status_code=status.HTTP_201_CREATED)
async def upload_vehicle_image(
    file: UploadFile = File(...),
    current_admin=Depends(get_current_admin),
) -> dict[str, str]:
    """Admin-only: store an image in Supabase Storage and return its public URL."""
    from app.core.settings import get_settings

    limit = get_settings().max_image_bytes
    data = await file.read(limit + 1)  # never read more than the limit allows
    return {"url": store_vehicle_image(data, actor_id=current_admin.id)}


@router.get("/search", response_model=list[VehicleResponse])
def search_vehicles(
    response: Response,
    make: str | None = Query(default=None, max_length=100),
    model: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=100),
    min_price: float | None = Query(default=None, gt=0),
    max_price: float | None = Query(default=None, gt=0),
    year: int | None = Query(default=None, ge=1900, le=2100),
    fuel_type: str | None = Query(default=None, max_length=50),
    transmission: str | None = Query(default=None, max_length=50),
    page: Page = Depends(vehicle_page),
    db: Session = Depends(get_db),
) -> list[VehicleResponse]:
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="min_price cannot exceed max_price")
    vehicles, total = VehicleService(db).search_vehicles(
        VehicleSearchParams(
            make=make,
            model=model,
            category=category,
            min_price=min_price,
            max_price=max_price,
            year=year,
            fuel_type=fuel_type,
            transmission=transmission,
        ),
        offset=page.offset,
        limit=page.limit,
    )
    set_pagination_headers(response, total=total, page=page)
    return [VehicleResponse.model_validate(vehicle) for vehicle in vehicles]


@router.get("", response_model=list[VehicleResponse])
def list_vehicles(
    response: Response,
    page: Page = Depends(vehicle_page),
    db: Session = Depends(get_db),
) -> list[VehicleResponse]:
    vehicles, total = VehicleService(db).get_all_vehicles(offset=page.offset, limit=page.limit)
    set_pagination_headers(response, total=total, page=page)
    return [VehicleResponse.model_validate(vehicle) for vehicle in vehicles]


@router.get("/{vehicle_id}", response_model=VehicleResponse)
def get_vehicle(vehicle_id: str, db: Session = Depends(get_db)) -> VehicleResponse:
    vehicle = _get_vehicle_or_404(VehicleService(db), vehicle_id)
    return VehicleResponse.model_validate(vehicle)


@router.put("/{vehicle_id}", response_model=VehicleResponse)
def update_vehicle(
    vehicle_id: str,
    payload: VehicleUpdate,
    db: Session = Depends(get_db),
    _current_admin=Depends(get_current_admin),
) -> VehicleResponse:
    service = VehicleService(db)
    vehicle = _get_vehicle_or_404(service, vehicle_id)
    updated = service.update_vehicle(vehicle, payload)
    return VehicleResponse.model_validate(updated)


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vehicle(
    vehicle_id: str,
    db: Session = Depends(get_db),
    _current_admin=Depends(get_current_admin),
) -> Response:
    service = VehicleService(db)
    vehicle = _get_vehicle_or_404(service, vehicle_id)
    service.delete_vehicle(vehicle)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# NOTE: the legacy ``POST /api/vehicles/{id}/purchase`` endpoint was removed.
# It duplicated ``POST /api/purchases`` (the canonical reservation endpoint)
# and the frontend never used it.


@router.post("/{vehicle_id}/restock", response_model=VehicleResponse)
def restock_vehicle(
    vehicle_id: str,
    quantity: int = Query(default=1, ge=1, le=1000),
    db: Session = Depends(get_db),
    _current_admin=Depends(get_current_admin),
) -> VehicleResponse:
    service = VehicleService(db)
    _get_vehicle_or_404(service, vehicle_id)
    try:
        InventoryService(db).restock(vehicle_id, quantity)  # atomic increment
        db.commit()
    except Exception:
        db.rollback()
        raise
    vehicle = _get_vehicle_or_404(service, vehicle_id)
    db.refresh(vehicle)
    return VehicleResponse.model_validate(vehicle)
