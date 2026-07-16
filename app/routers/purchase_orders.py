import random
import string
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, get_current_user
from app.models import (
    PurchaseOrder, PurchaseOrderItem, POStatus, Inventory, InventoryTransaction,
    InventoryTxnType, User, UserRole
)
from app.schemas import PurchaseOrderCreate, PurchaseOrderOut, POReceiveRequest
from app.websocket_manager import safe_broadcast
from app.redis_client import cache_delete_pattern

router = APIRouter(prefix="/purchase-orders", tags=["Purchase Orders"])

CREATE_ROLES = (UserRole.SUPER_ADMIN, UserRole.WAREHOUSE_MANAGER, UserRole.PROCUREMENT_OFFICER)
APPROVE_ROLES = (UserRole.SUPER_ADMIN, UserRole.PROCUREMENT_OFFICER)
RECEIVE_ROLES = (UserRole.SUPER_ADMIN, UserRole.WAREHOUSE_MANAGER)


def _generate_po_number() -> str:
    suffix = "".join(random.choices(string.digits, k=6))
    return f"PO-{suffix}"


@router.post("", response_model=PurchaseOrderOut, status_code=201)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CREATE_ROLES)),
):
    total = sum(item.ordered_quantity * item.unit_price for item in payload.items)
    po = PurchaseOrder(
        po_number=_generate_po_number(),
        supplier_id=payload.supplier_id,
        warehouse_id=payload.warehouse_id,
        expected_delivery_date=payload.expected_delivery_date,
        status=POStatus.PENDING_APPROVAL,
        total_amount=total,
        created_by=current_user.id,
    )
    db.add(po)
    db.flush()

    for item in payload.items:
        db.add(PurchaseOrderItem(
            purchase_order_id=po.id,
            product_id=item.product_id,
            ordered_quantity=item.ordered_quantity,
            unit_price=item.unit_price,
        ))

    db.commit()
    db.refresh(po)
    return po


@router.get("", response_model=List[PurchaseOrderOut])
def list_purchase_orders(
    status: Optional[str] = None,
    supplier_id: Optional[str] = None,
    warehouse_id: Optional[str] = None,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    query = db.query(PurchaseOrder)
    if status:
        query = query.filter(PurchaseOrder.status == status)
    if supplier_id:
        query = query.filter(PurchaseOrder.supplier_id == supplier_id)
    if warehouse_id:
        query = query.filter(PurchaseOrder.warehouse_id == warehouse_id)
    return query.all()


@router.get("/{po_id}", response_model=PurchaseOrderOut)
def get_purchase_order(po_id: str, db: Session = Depends(get_db), _=Depends(get_current_user)):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return po


@router.put("/{po_id}/cancel", response_model=PurchaseOrderOut)
def cancel_purchase_order(po_id: str, db: Session = Depends(get_db), _=Depends(require_roles(*CREATE_ROLES))):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    if po.status in (POStatus.COMPLETED, POStatus.CANCELLED):
        raise HTTPException(status_code=400, detail=f"Cannot cancel a PO in status '{po.status.value}'")
    po.status = POStatus.CANCELLED
    db.commit()
    db.refresh(po)
    return po


@router.post("/{po_id}/approve", response_model=PurchaseOrderOut)
def approve_purchase_order(
    po_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*APPROVE_ROLES)),
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    if po.status != POStatus.PENDING_APPROVAL:
        raise HTTPException(status_code=400, detail="Only PENDING_APPROVAL orders can be approved")
    po.status = POStatus.APPROVED
    po.approved_by = current_user.id
    db.commit()
    db.refresh(po)

    safe_broadcast("transfers", "purchase_order_approved", {
        "po_id": po.id, "po_number": po.po_number,
    })
    return po


@router.post("/{po_id}/reject", response_model=PurchaseOrderOut)
def reject_purchase_order(
    po_id: str, db: Session = Depends(get_db), _=Depends(require_roles(*APPROVE_ROLES))
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    if po.status != POStatus.PENDING_APPROVAL:
        raise HTTPException(status_code=400, detail="Only PENDING_APPROVAL orders can be rejected")
    po.status = POStatus.CANCELLED
    db.commit()
    db.refresh(po)
    return po


@router.post("/{po_id}/receive", response_model=PurchaseOrderOut)
def receive_goods(
    po_id: str,
    payload: POReceiveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*RECEIVE_ROLES)),
):
    """
    Goods Receipt workflow: supports partial receipt + quality check.
    Items that fail quality check are recorded but NOT added to available stock.
    Automatically updates inventory, records transaction history, and marks the
    PO as PARTIALLY_RECEIVED or COMPLETED.
    """
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    if po.status not in (POStatus.APPROVED, POStatus.ORDERED, POStatus.PARTIALLY_RECEIVED):
        raise HTTPException(status_code=400, detail=f"Cannot receive goods for a PO in status '{po.status.value}'")

    items_by_product = {item.product_id: item for item in po.items}

    for receipt in payload.items:
        po_item = items_by_product.get(receipt.product_id)
        if not po_item:
            raise HTTPException(status_code=400, detail=f"Product {receipt.product_id} not part of this PO")
        remaining = po_item.ordered_quantity - po_item.received_quantity
        if receipt.received_quantity > remaining:
            raise HTTPException(
                status_code=400,
                detail=f"Received quantity exceeds remaining order for product {receipt.product_id}",
            )

        po_item.received_quantity += receipt.received_quantity

        if receipt.quality_passed and receipt.received_quantity > 0:
            inv_row = (
                db.query(Inventory)
                .filter(Inventory.product_id == receipt.product_id, Inventory.warehouse_id == po.warehouse_id)
                .first()
            )
            if not inv_row:
                inv_row = Inventory(product_id=receipt.product_id, warehouse_id=po.warehouse_id, available_quantity=0)
                db.add(inv_row)
                db.flush()
            inv_row.available_quantity += receipt.received_quantity

            db.add(InventoryTransaction(
                product_id=receipt.product_id,
                warehouse_id=po.warehouse_id,
                txn_type=InventoryTxnType.PO_RECEIPT,
                quantity=receipt.received_quantity,
                reference=po.po_number,
                performed_by=current_user.id,
                notes="Quality check passed" if receipt.quality_passed else "Quality check failed",
            ))

    db.flush()
    fully_received = all(item.received_quantity >= item.ordered_quantity for item in po.items)
    po.status = POStatus.COMPLETED if fully_received else POStatus.PARTIALLY_RECEIVED

    db.commit()
    db.refresh(po)

    cache_delete_pattern("dashboard:*")
    safe_broadcast("inventory", "stock_received", {
        "po_id": po.id, "po_number": po.po_number, "status": po.status.value,
    })
    return po
