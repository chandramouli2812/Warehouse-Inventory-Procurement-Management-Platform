from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import (
    Product, Warehouse, Inventory, PurchaseOrder, POStatus, Supplier,
    InventoryTransaction, InventoryTxnType
)
from app.redis_client import cache_get, cache_set

router = APIRouter(prefix="/analytics", tags=["Analytics"])

CACHE_TTL = 120  # seconds


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), _=Depends(get_current_user)):
    cache_key = "dashboard:summary"
    cached = cache_get(cache_key)
    if cached:
        return {**cached, "cached": True}

    total_products = db.query(Product).filter(Product.is_archived == False).count()  # noqa: E712
    total_warehouses = db.query(Warehouse).count()

    inventory_rows = db.query(Inventory).all()
    inventory_value = 0.0
    low_stock_items = 0
    out_of_stock_items = 0
    for inv in inventory_rows:
        if inv.product:
            inventory_value += inv.available_quantity * inv.product.cost_price
            if inv.available_quantity <= 0:
                out_of_stock_items += 1
            elif inv.available_quantity <= inv.product.reorder_level:
                low_stock_items += 1

    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    pos_this_month = db.query(PurchaseOrder).filter(PurchaseOrder.order_date >= month_start).count()

    result = {
        "total_products": total_products,
        "total_warehouses": total_warehouses,
        "inventory_value": round(inventory_value, 2),
        "low_stock_items": low_stock_items,
        "out_of_stock_items": out_of_stock_items,
        "purchase_orders_this_month": pos_this_month,
        "generated_at": datetime.utcnow().isoformat(),
    }
    cache_set(cache_key, result, ttl_seconds=CACHE_TTL)
    return {**result, "cached": False}


@router.get("/inventory")
def inventory_analytics(db: Session = Depends(get_db), _=Depends(get_current_user)):
    cache_key = "dashboard:inventory"
    cached = cache_get(cache_key)
    if cached:
        return {**cached, "cached": True}

    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    moved = (
        db.query(
            InventoryTransaction.product_id,
            func.sum(InventoryTransaction.quantity).label("total_moved"),
        )
        .filter(
            InventoryTransaction.created_at >= thirty_days_ago,
            InventoryTransaction.txn_type.in_([InventoryTxnType.STOCK_OUT, InventoryTxnType.TRANSFER_OUT]),
        )
        .group_by(InventoryTransaction.product_id)
        .order_by(func.sum(InventoryTransaction.quantity).desc())
        .limit(10)
        .all()
    )
    most_moved = [{"product_id": pid, "quantity_moved": qty} for pid, qty in moved]

    avg_inventory = db.query(func.avg(Inventory.available_quantity)).scalar() or 0
    total_stock_out = (
        db.query(func.sum(InventoryTransaction.quantity))
        .filter(InventoryTransaction.txn_type == InventoryTxnType.STOCK_OUT)
        .scalar()
        or 0
    )
    turnover = round(total_stock_out / avg_inventory, 2) if avg_inventory else 0

    result = {"most_moved_products": most_moved, "inventory_turnover": turnover}
    cache_set(cache_key, result, ttl_seconds=CACHE_TTL)
    return {**result, "cached": False}


@router.get("/suppliers")
def supplier_analytics(db: Session = Depends(get_db), _=Depends(get_current_user)):
    suppliers = db.query(Supplier).all()
    data = []
    for s in suppliers:
        pos = db.query(PurchaseOrder).filter(PurchaseOrder.supplier_id == s.id).all()
        completed = sum(1 for po in pos if po.status == POStatus.COMPLETED)
        data.append({
            "supplier_id": s.id,
            "name": s.name,
            "rating": s.rating,
            "total_orders": len(pos),
            "completed_orders": completed,
        })
    return {"suppliers": data}


@router.get("/warehouses")
def warehouse_analytics(db: Session = Depends(get_db), _=Depends(get_current_user)):
    warehouses = db.query(Warehouse).all()
    data = []
    for w in warehouses:
        utilization_pct = round((w.current_utilization / w.capacity) * 100, 2) if w.capacity else 0
        data.append({
            "warehouse_id": w.id,
            "name": w.name,
            "capacity": w.capacity,
            "current_utilization": w.current_utilization,
            "utilization_percent": utilization_pct,
        })
    return {"warehouses": data}


@router.get("/forecast")
def forecast(db: Session = Depends(get_db), _=Depends(get_current_user)):
    inventory_rows = db.query(Inventory).all()
    items = []
    for inv in inventory_rows:
        if not inv.product:
            continue
        projected_stock = max(0, inv.available_quantity - max(inv.product.reorder_level, 1))
        items.append({
            "product_id": inv.product_id,
            "product_name": inv.product.name,
            "warehouse_id": inv.warehouse_id,
            "current_stock": inv.available_quantity,
            "reorder_level": inv.product.reorder_level,
            "projected_stock_after_7_days": projected_stock,
        })

    return {"forecast_period_days": 7, "items": items[:10]}
