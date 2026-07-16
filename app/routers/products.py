import csv
import io
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, get_current_user
from app.models import Product, UserRole
from app.schemas import ProductCreate, ProductUpdate, ProductOut

router = APIRouter(prefix="/products", tags=["Products"])

MANAGE_ROLES = (UserRole.SUPER_ADMIN, UserRole.WAREHOUSE_MANAGER, UserRole.PROCUREMENT_OFFICER)


def _generate_barcode(sku: str) -> str:
    """Generates a Code128 barcode value derived from the SKU (bonus feature)."""
    try:
        import barcode
        from barcode.writer import ImageWriter
        code = barcode.get("code128", sku, writer=ImageWriter())
        return code.get_fullcode()
    except Exception:
        # Falls back to a deterministic pseudo-barcode if the barcode lib/image backend is unavailable.
        return f"BC{abs(hash(sku)) % (10 ** 10)}"


@router.post("", response_model=ProductOut, status_code=201)
def add_product(payload: ProductCreate, db: Session = Depends(get_db), _=Depends(require_roles(*MANAGE_ROLES))):
    if db.query(Product).filter(Product.sku == payload.sku).first():
        raise HTTPException(status_code=400, detail="SKU already exists")
    product = Product(**payload.model_dump(), barcode=_generate_barcode(payload.sku))
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@router.post("/import-csv")
async def import_products_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _=Depends(require_roles(*MANAGE_ROLES)),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a CSV file")

    contents = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(contents))

    imported = 0
    skipped = 0
    for row in reader:
        if not row:
            continue

        sku = (row.get("sku") or "").strip()
        name = (row.get("name") or "").strip()
        if not sku or not name:
            skipped += 1
            continue

        if db.query(Product).filter(Product.sku == sku).first():
            skipped += 1
            continue

        product_payload = {
            "sku": sku,
            "name": name,
            "category": (row.get("category") or None),
            "brand": (row.get("brand") or None),
            "unit": (row.get("unit") or "pcs"),
            "cost_price": float(row.get("cost_price") or 0),
            "selling_price": float(row.get("selling_price") or 0),
            "reorder_level": int(row.get("reorder_level") or 10),
        }
        product = Product(**product_payload, barcode=_generate_barcode(sku))
        db.add(product)
        imported += 1

    db.commit()
    return {"imported": imported, "skipped": skipped}


@router.get("", response_model=List[ProductOut])
def list_products(
    search: Optional[str] = None,
    category: Optional[str] = None,
    include_archived: bool = False,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    query = db.query(Product)
    if not include_archived:
        query = query.filter(Product.is_archived == False)  # noqa: E712
    if search:
        query = query.filter((Product.name.ilike(f"%{search}%")) | (Product.sku.ilike(f"%{search}%")))
    if category:
        query = query.filter(Product.category == category)
    return query.all()


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: str, db: Session = Depends(get_db), _=Depends(get_current_user)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.put("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: str, payload: ProductUpdate, db: Session = Depends(get_db), _=Depends(require_roles(*MANAGE_ROLES))
):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(product, field, value)
    db.commit()
    db.refresh(product)
    return product


@router.delete("/{product_id}", status_code=204)
def archive_product(product_id: str, db: Session = Depends(get_db), _=Depends(require_roles(*MANAGE_ROLES))):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product.is_archived = True
    db.commit()
    return None
