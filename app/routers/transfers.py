from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, get_current_user
from app.models import (
    StockTransfer, StockTransferItem, TransferStatus, Inventory,
    InventoryTransaction, InventoryTxnType, User, UserRole
)
from app.schemas import TransferCreate, TransferOut
from app.websocket_manager import safe_broadcast
from app.redis_client import cache_delete_pattern

router = APIRouter(prefix="/transfers", tags=["Stock Transfers"])

REQUEST_ROLES = (UserRole.SUPER_ADMIN, UserRole.WAREHOUSE_MANAGER, UserRole.INVENTORY_STAFF)
APPROVE_ROLES = (UserRole.SUPER_ADMIN, UserRole.WAREHOUSE_MANAGER)


@router.post("", response_model=TransferOut, status_code=201)
def create_transfer(
    payload: TransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*REQUEST_ROLES)),
):
    if payload.source_warehouse_id == payload.destination_warehouse_id:
        raise HTTPException(status_code=400, detail="Source and destination warehouses must differ")

    # Validate available stock at source before allowing the request.
    for item in payload.items:
        inv = (
            db.query(Inventory)
            .filter(Inventory.product_id == item.product_id, Inventory.warehouse_id == payload.source_warehouse_id)
            .first()
        )
        if not inv or inv.available_quantity < item.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient stock for product {item.product_id} at source warehouse",
            )

    transfer = StockTransfer(
        source_warehouse_id=payload.source_warehouse_id,
        destination_warehouse_id=payload.destination_warehouse_id,
        requested_by=current_user.id,
        status=TransferStatus.REQUESTED,
    )
    db.add(transfer)
    db.flush()

    for item in payload.items:
        db.add(StockTransferItem(transfer_id=transfer.id, product_id=item.product_id, quantity=item.quantity))

    db.commit()
    db.refresh(transfer)
    return transfer


@router.get("", response_model=List[TransferOut])
def list_transfers(
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    query = db.query(StockTransfer)
    if status:
        query = query.filter(StockTransfer.status == status)
    return query.all()


@router.post("/{transfer_id}/approve", response_model=TransferOut)
def approve_transfer(
    transfer_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*APPROVE_ROLES)),
):
    transfer = db.query(StockTransfer).filter(StockTransfer.id == transfer_id).first()
    if not transfer:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if transfer.status != TransferStatus.REQUESTED:
        raise HTTPException(status_code=400, detail="Only REQUESTED transfers can be approved")

    # Deduct from source warehouse now that the transfer is approved and in transit.
    for item in transfer.items:
        inv = (
            db.query(Inventory)
            .filter(Inventory.product_id == item.product_id, Inventory.warehouse_id == transfer.source_warehouse_id)
            .first()
        )
        if not inv or inv.available_quantity < item.quantity:
            raise HTTPException(status_code=400, detail=f"Insufficient stock for product {item.product_id}")
        inv.available_quantity -= item.quantity
        db.add(InventoryTransaction(
            product_id=item.product_id,
            warehouse_id=transfer.source_warehouse_id,
            txn_type=InventoryTxnType.TRANSFER_OUT,
            quantity=item.quantity,
            reference=transfer.id,
            performed_by=current_user.id,
        ))

    transfer.status = TransferStatus.IN_TRANSIT
    transfer.approved_by = current_user.id
    db.commit()
    db.refresh(transfer)

    cache_delete_pattern("dashboard:*")
    safe_broadcast("transfers", "transfer_approved", {"transfer_id": transfer.id})
    return transfer


@router.post("/{transfer_id}/reject", response_model=TransferOut)
def reject_transfer(transfer_id: str, db: Session = Depends(get_db), _=Depends(require_roles(*APPROVE_ROLES))):
    transfer = db.query(StockTransfer).filter(StockTransfer.id == transfer_id).first()
    if not transfer:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if transfer.status != TransferStatus.REQUESTED:
        raise HTTPException(status_code=400, detail="Only REQUESTED transfers can be rejected")
    transfer.status = TransferStatus.REJECTED
    db.commit()
    db.refresh(transfer)
    return transfer


@router.post("/{transfer_id}/receive", response_model=TransferOut)
def receive_transfer(
    transfer_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*APPROVE_ROLES)),
):
    transfer = db.query(StockTransfer).filter(StockTransfer.id == transfer_id).first()
    if not transfer:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if transfer.status != TransferStatus.IN_TRANSIT:
        raise HTTPException(status_code=400, detail="Only IN_TRANSIT transfers can be received")

    for item in transfer.items:
        inv = (
            db.query(Inventory)
            .filter(Inventory.product_id == item.product_id, Inventory.warehouse_id == transfer.destination_warehouse_id)
            .first()
        )
        if not inv:
            inv = Inventory(product_id=item.product_id, warehouse_id=transfer.destination_warehouse_id, available_quantity=0)
            db.add(inv)
            db.flush()
        inv.available_quantity += item.quantity
        db.add(InventoryTransaction(
            product_id=item.product_id,
            warehouse_id=transfer.destination_warehouse_id,
            txn_type=InventoryTxnType.TRANSFER_IN,
            quantity=item.quantity,
            reference=transfer.id,
            performed_by=current_user.id,
        ))

    transfer.status = TransferStatus.RECEIVED
    db.commit()
    db.refresh(transfer)

    cache_delete_pattern("dashboard:*")
    safe_broadcast("inventory", "inventory_updated", {"transfer_id": transfer.id, "action": "transfer_received"})
    return transfer
