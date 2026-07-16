from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, get_current_user
from app.models import Supplier, UserRole, PurchaseOrder
from app.schemas import SupplierCreate, SupplierUpdate, SupplierOut, PurchaseOrderOut

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])

MANAGE_ROLES = (UserRole.SUPER_ADMIN, UserRole.PROCUREMENT_OFFICER)


@router.post("", response_model=SupplierOut, status_code=201)
def add_supplier(payload: SupplierCreate, db: Session = Depends(get_db), _=Depends(require_roles(*MANAGE_ROLES))):
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.get("", response_model=List[SupplierOut])
def list_suppliers(search: Optional[str] = None, db: Session = Depends(get_db), _=Depends(get_current_user)):
    query = db.query(Supplier)
    if search:
        query = query.filter(Supplier.name.ilike(f"%{search}%"))
    return query.all()


@router.get("/{supplier_id}", response_model=SupplierOut)
def get_supplier(supplier_id: str, db: Session = Depends(get_db), _=Depends(get_current_user)):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")
    return supplier


@router.get("/{supplier_id}/purchase-history", response_model=List[PurchaseOrderOut])
def supplier_purchase_history(supplier_id: str, db: Session = Depends(get_db), _=Depends(get_current_user)):
    return db.query(PurchaseOrder).filter(PurchaseOrder.supplier_id == supplier_id).all()


@router.put("/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: str, payload: SupplierUpdate, db: Session = Depends(get_db), _=Depends(require_roles(*MANAGE_ROLES))
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(supplier, field, value)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.delete("/{supplier_id}", status_code=204)
def suspend_supplier(supplier_id: str, db: Session = Depends(get_db), _=Depends(require_roles(*MANAGE_ROLES))):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")
    supplier.status = "suspended"
    db.commit()
    return None
