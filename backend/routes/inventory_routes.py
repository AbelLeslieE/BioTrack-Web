# ==========================================
# IMPORTS
# ==========================================

from fastapi import (
    APIRouter,
    Depends,
    Body,
    HTTPException,
    Query
)

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.database import get_db

from backend.models.inventory import Inventory
from fastapi import UploadFile, File

from backend.services.inventory_excel_service import import_inventory_excel
from backend.auth import get_current_user, require_roles
from backend.models.user import User
from backend.services.service_team import scope_to_team, team_for_user
from backend.services.reliability_intelligence import spare_part_forecast
# ==========================================
# ROUTER
# ==========================================

router = APIRouter(
    prefix="/api/inventory",
    tags=["Inventory"],
    dependencies=[Depends(require_roles("Manager", "BME", "Electrical", "IT"))],
)


@router.get("/forecast")
def get_spare_part_forecast(
    service_team: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    selected_team = (
        team_for_user(current_user, service_team)
        if current_user.role == "Manager" and service_team
        else None if current_user.role == "Manager"
        else team_for_user(current_user)
    )
    rows = spare_part_forecast(db, selected_team)
    return {
        "service_team": selected_team or "All",
        "horizon_days": 30,
        "warnings": sum(row["warning"] for row in rows),
        "items": rows,
    }
# ==========================================
# GET INVENTORY
# ==========================================

@router.get("/")
def get_inventory(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    service_team: str | None = Query(default=None),
):

    inventory_query = scope_to_team(db.query(Inventory), Inventory, current_user)
    if current_user.role == "Manager" and service_team:
        inventory_query = inventory_query.filter(
            Inventory.service_team == team_for_user(current_user, service_team)
        )
    items = inventory_query.order_by(Inventory.item_name).all()

    return [

        {

            "id": item.id,

            "bpk_number": item.bpk_number,

            "item_name": item.item_name,

            "category": item.category,

            "manufacturer": item.manufacturer,

            "supplier": item.supplier,

            "unit": item.unit,

            "current_stock": item.current_stock,

            "reserved_stock": item.reserved_stock or 0,

            "available_stock": max(0, (item.current_stock or 0) - (item.reserved_stock or 0)),

            "minimum_stock": item.minimum_stock,

            "maximum_stock": item.maximum_stock,

            "location": item.location,

            "rack": item.rack,

            "batch_number": item.batch_number,

            "purchase_price": item.purchase_price,

            "remarks": item.remarks,

            "service_team": item.service_team,

            "status": (

                "Out of Stock"

                if (item.current_stock or 0) - (item.reserved_stock or 0) <= 0

                else

                "Low Stock"

                if (item.current_stock or 0) - (item.reserved_stock or 0) <= item.minimum_stock

                else

                "Available"

            )

        }

        for item in items

    ]
# ==========================================
# CREATE INVENTORY ITEM
# ==========================================

def _required_inventory_text(data: dict, field: str, label: str) -> str:
    value = str(data.get(field) or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail=f"{label} is required.")
    return value

@router.post("/")
def create_inventory_item(

    data: dict = Body(...),

    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),

):

    item = Inventory(

        bpk_number=_required_inventory_text(data, "bpk_number", "BPK number"),

        item_name=_required_inventory_text(data, "item_name", "Item name"),

        category=data.get("category"),

        manufacturer=data.get("manufacturer"),

        supplier=data.get("supplier"),

        unit=data.get("unit"),

        current_stock=data.get("current_stock",0),

        minimum_stock=data.get("minimum_stock",5),

        maximum_stock=data.get("maximum_stock",100),

        location=data.get("location"),

        rack=data.get("rack"),

        batch_number=data.get("batch_number"),

        purchase_price=data.get("purchase_price",0),

        remarks=data.get("remarks"),

        service_team=team_for_user(current_user, data.get("service_team"))

    )

    try:
        db.add(item)
        db.commit()
        db.refresh(item)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An item with this BPK number already exists in this department inventory.",
        ) from exc

    return {

        "success":True,

        "id":item.id

    }
# ==========================================
# UPDATE INVENTORY ITEM
# ==========================================

@router.put("/{item_id}")
def update_inventory_item(
    item_id: int,
    data: dict = Body(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    item = (
        scope_to_team(db.query(Inventory), Inventory, current_user)
        .filter(Inventory.id == item_id)
        .first()
    )

    if not item:

        raise HTTPException(
            status_code=404,
            detail="Inventory item not found"
        )

    item.bpk_number = _required_inventory_text(data, "bpk_number", "BPK number")
    item.item_name = _required_inventory_text(data, "item_name", "Item name")
    item.category = data.get("category")
    item.manufacturer = data.get("manufacturer")
    item.supplier = data.get("supplier")
    item.unit = data.get("unit")

    item.current_stock = data.get("current_stock", 0)
    item.minimum_stock = data.get("minimum_stock", 5)
    item.maximum_stock = data.get("maximum_stock", 100)

    item.location = data.get("location")
    item.rack = data.get("rack")
    item.batch_number = data.get("batch_number")
    item.purchase_price = data.get("purchase_price", 0)
    item.remarks = data.get("remarks")
    item.service_team = team_for_user(current_user, data.get("service_team") or item.service_team)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An item with this BPK number already exists in this department inventory.",
        ) from exc

    return {
        "success": True
    }

# ==========================================
# DELETE INVENTORY ITEM
# ==========================================

@router.delete("/{item_id}")
def delete_inventory_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    item = (
        scope_to_team(db.query(Inventory), Inventory, current_user)
        .filter(Inventory.id == item_id)
        .first()
    )

    if not item:

        raise HTTPException(
            status_code=404,
            detail="Inventory item not found"
        )

    try:
        db.delete(item)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This inventory item is linked to maintenance records and cannot be deleted.",
        ) from exc

    return {

        "success": True

    }
# ==========================================
# INVENTORY STATISTICS
# ==========================================

@router.get("/stats")
def inventory_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    service_team: str | None = Query(default=None),
):

    inventory_query = scope_to_team(db.query(Inventory), Inventory, current_user)
    if current_user.role == "Manager" and service_team:
        inventory_query = inventory_query.filter(
            Inventory.service_team == team_for_user(current_user, service_team)
        )
    items = inventory_query.all()

    total_items = len(items)

    low_stock = len([

        i for i in items

        if (i.current_stock or 0) - (i.reserved_stock or 0) > 0
        and (i.current_stock or 0) - (i.reserved_stock or 0) <= i.minimum_stock

    ])

    out_stock = len([

        i for i in items

        if (i.current_stock or 0) - (i.reserved_stock or 0) <= 0

    ])

    total_value = sum(

        (i.purchase_price or 0)
        *
        (i.current_stock or 0)

        for i in items

    )

    return {

        "total_items": total_items,

        "low_stock": low_stock,

        "out_stock": out_stock,

        "total_value": total_value

    }
# ==========================================
# IMPORT INVENTORY EXCEL
# ==========================================

@router.post("/upload")
async def upload_inventory_excel(

    file: UploadFile = File(...),

    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    service_team: str | None = Query(default=None),

):

    if current_user.role == "Manager" and not service_team:
        raise HTTPException(
            status_code=422,
            detail="Select Biomedical, Electrical, or IT before importing inventory.",
        )

    return import_inventory_excel(

        file.file,

        db,

        team_for_user(current_user, service_team)

    )
    
