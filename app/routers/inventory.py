from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, get_current_user
from app.models import (
    Inventory, InventoryTransaction, InventoryTxnType, Product, User, UserRole
)
from app.schemas import (
    StockInRequest, StockOutRequest, StockAdjustRequest, InventoryOut, InventoryTransactionOut
)
from app.redis_client import cache_delete_pattern
from app.websocket_manager import safe_broadcast

router = APIRouter(prefix="/inventory", tags=["Inventory"])

WRITE_ROLES = (UserRole.SUPER_ADMIN, UserRole.WAREHOUSE_MANAGER, UserRole.INVENTORY_STAFF)


def _get_or_create_inventory_row(db: Session, product_id: str, warehouse_id: str) -> Inventory:
    row = (
        db.query(Inventory)
        .filter(Inventory.product_id == product_id, Inventory.warehouse_id == warehouse_id)
        .first()
    )
    if not row:
        row = Inventory(product_id=product_id, warehouse_id=warehouse_id, available_quantity=0)
        db.add(row)
        db.flush()
    return row


@router.get("", response_model=List[InventoryOut])
def view_inventory(
    warehouse_id: Optional[str] = None,
    product_id: Optional[str] = None,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    query = db.query(Inventory)
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
    if product_id:
        query = query.filter(Inventory.product_id == product_id)
    return query.all()


@router.post("/stock-in", response_model=InventoryOut)
def stock_in(
    payload: StockInRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES)),
):
    product = db.query(Product).filter(Product.id == payload.product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    row = _get_or_create_inventory_row(db, payload.product_id, payload.warehouse_id)
    row.available_quantity += payload.quantity

    db.add(InventoryTransaction(
        product_id=payload.product_id,
        warehouse_id=payload.warehouse_id,
        txn_type=InventoryTxnType.STOCK_IN,
        quantity=payload.quantity,
        performed_by=current_user.id,
        notes=payload.notes,
    ))
    db.commit()
    db.refresh(row)

    cache_delete_pattern("dashboard:*")
    safe_broadcast("inventory", "inventory_updated", {
        "product_id": payload.product_id, "warehouse_id": payload.warehouse_id,
        "available_quantity": row.available_quantity, "action": "stock_in",
    })
    return row


@router.post("/stock-out", response_model=InventoryOut)
def stock_out(
    payload: StockOutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES)),
):
    row = _get_or_create_inventory_row(db, payload.product_id, payload.warehouse_id)
    if row.available_quantity < payload.quantity:
        raise HTTPException(status_code=400, detail="Insufficient available quantity")

    row.available_quantity -= payload.quantity

    db.add(InventoryTransaction(
        product_id=payload.product_id,
        warehouse_id=payload.warehouse_id,
        txn_type=InventoryTxnType.STOCK_OUT,
        quantity=payload.quantity,
        performed_by=current_user.id,
        notes=payload.notes,
    ))
    db.commit()
    db.refresh(row)

    cache_delete_pattern("dashboard:*")
    safe_broadcast("inventory", "inventory_updated", {
        "product_id": payload.product_id, "warehouse_id": payload.warehouse_id,
        "available_quantity": row.available_quantity, "action": "stock_out",
    })
    return row


@router.post("/adjust", response_model=InventoryOut)
def adjust_inventory(
    payload: StockAdjustRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.WAREHOUSE_MANAGER)),
):
    row = _get_or_create_inventory_row(db, payload.product_id, payload.warehouse_id)

    if payload.available_quantity is not None:
        row.available_quantity = payload.available_quantity
        db.add(InventoryTransaction(
            product_id=payload.product_id,
            warehouse_id=payload.warehouse_id,
            txn_type=InventoryTxnType.ADJUSTMENT,
            quantity=payload.available_quantity,
            performed_by=current_user.id,
            notes=payload.notes,
        ))
    if payload.reserved_quantity is not None:
        row.reserved_quantity = payload.reserved_quantity
    if payload.damaged_quantity is not None:
        row.damaged_quantity = payload.damaged_quantity

    db.commit()
    db.refresh(row)
    cache_delete_pattern("dashboard:*")
    return row


@router.get("/history", response_model=List[InventoryTransactionOut])
def inventory_history(
    product_id: Optional[str] = None,
    warehouse_id: Optional[str] = None,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    query = db.query(InventoryTransaction)
    if product_id:
        query = query.filter(InventoryTransaction.product_id == product_id)
    if warehouse_id:
        query = query.filter(InventoryTransaction.warehouse_id == warehouse_id)
    return query.order_by(InventoryTransaction.created_at.desc()).all()
