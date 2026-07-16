import asyncio
from datetime import datetime

from app.celery_app import celery_app
from app.database import SessionLocal
from app.models import (
    Inventory, Alert, AlertType, PurchaseOrder, POStatus, Supplier
)
from app.redis_client import cache_delete_pattern
from app.websocket_manager import manager


def _broadcast(channel: str, event: str, payload: dict):
    """Run the async broadcast from sync Celery task context."""
    try:
        loop = asyncio.new_event_loop()
        loop.run_until_complete(manager.broadcast(channel, event, payload))
        loop.close()
    except Exception:
        pass


@celery_app.task
def check_low_stock_alerts():
    """Scans all inventory rows and generates low-stock / out-of-stock / overstock alerts."""
    db = SessionLocal()
    created = 0
    try:
        rows = db.query(Inventory).all()
        for inv in rows:
            product = inv.product
            if product is None:
                continue
            alert_type = None
            if inv.available_quantity <= 0:
                alert_type = AlertType.OUT_OF_STOCK
            elif inv.available_quantity <= product.reorder_level:
                alert_type = AlertType.LOW_STOCK
            elif product.reorder_level > 0 and inv.available_quantity > product.reorder_level * 10:
                alert_type = AlertType.OVERSTOCK

            if alert_type:
                exists = (
                    db.query(Alert)
                    .filter(
                        Alert.product_id == inv.product_id,
                        Alert.warehouse_id == inv.warehouse_id,
                        Alert.alert_type == alert_type,
                        Alert.acknowledged == False,  # noqa: E712
                    )
                    .first()
                )
                if not exists:
                    alert = Alert(
                        product_id=inv.product_id,
                        warehouse_id=inv.warehouse_id,
                        alert_type=alert_type,
                        current_quantity=inv.available_quantity,
                    )
                    db.add(alert)
                    created += 1
        db.commit()
        cache_delete_pattern("dashboard:*")
        if created:
            _broadcast("alerts", "low_stock_alert", {"new_alerts": created})
        return f"{created} alerts created"
    finally:
        db.close()


@celery_app.task
def check_expired_products():
    """Flags inventory batches past their expiry_date."""
    db = SessionLocal()
    created = 0
    try:
        now = datetime.utcnow()
        rows = db.query(Inventory).filter(Inventory.expiry_date != None).all()  # noqa: E711
        for inv in rows:
            if inv.expiry_date and inv.expiry_date < now and inv.available_quantity > 0:
                exists = (
                    db.query(Alert)
                    .filter(
                        Alert.product_id == inv.product_id,
                        Alert.warehouse_id == inv.warehouse_id,
                        Alert.alert_type == AlertType.EXPIRED,
                        Alert.acknowledged == False,  # noqa: E712
                    )
                    .first()
                )
                if not exists:
                    db.add(Alert(
                        product_id=inv.product_id,
                        warehouse_id=inv.warehouse_id,
                        alert_type=AlertType.EXPIRED,
                        current_quantity=inv.available_quantity,
                    ))
                    created += 1
        db.commit()
        return f"{created} expiry alerts created"
    finally:
        db.close()


@celery_app.task
def generate_daily_inventory_report():
    """Computes a snapshot of inventory value and stock health, caches it in Redis."""
    from app.redis_client import cache_set

    db = SessionLocal()
    try:
        rows = db.query(Inventory).all()
        total_value = 0.0
        low_stock = 0
        out_of_stock = 0
        for inv in rows:
            if inv.product:
                total_value += inv.available_quantity * inv.product.cost_price
                if inv.available_quantity <= 0:
                    out_of_stock += 1
                elif inv.available_quantity <= inv.product.reorder_level:
                    low_stock += 1
        report = {
            "date": datetime.utcnow().isoformat(),
            "total_inventory_value": total_value,
            "low_stock_items": low_stock,
            "out_of_stock_items": out_of_stock,
        }
        cache_set(f"reports:daily:{datetime.utcnow().date()}", report, ttl_seconds=60 * 60 * 48)
        return report
    finally:
        db.close()


@celery_app.task
def calculate_supplier_performance():
    """Scores suppliers based on completed vs cancelled/late purchase orders."""
    db = SessionLocal()
    try:
        suppliers = db.query(Supplier).all()
        for supplier in suppliers:
            pos = db.query(PurchaseOrder).filter(PurchaseOrder.supplier_id == supplier.id).all()
            if not pos:
                continue
            completed = sum(1 for po in pos if po.status == POStatus.COMPLETED)
            cancelled = sum(1 for po in pos if po.status == POStatus.CANCELLED)
            total = len(pos)
            score = max(0.0, min(5.0, ((completed - cancelled) / total) * 5)) if total else 0
            supplier.rating = round(score, 2)
        db.commit()
        return f"Updated ratings for {len(suppliers)} suppliers"
    finally:
        db.close()


@celery_app.task
def reconcile_inventory():
    """
    Recomputes available_quantity from the transaction ledger to catch drift
    caused by concurrent writes, and flags mismatches for manual review.
    """
    from app.models import InventoryTransaction, InventoryTxnType

    db = SessionLocal()
    mismatches = []
    try:
        rows = db.query(Inventory).all()
        for inv in rows:
            txns = db.query(InventoryTransaction).filter(
                InventoryTransaction.product_id == inv.product_id,
                InventoryTransaction.warehouse_id == inv.warehouse_id,
            ).all()
            computed = 0
            for t in txns:
                if t.txn_type in (InventoryTxnType.STOCK_IN, InventoryTxnType.TRANSFER_IN, InventoryTxnType.PO_RECEIPT):
                    computed += t.quantity
                elif t.txn_type in (InventoryTxnType.STOCK_OUT, InventoryTxnType.TRANSFER_OUT):
                    computed -= t.quantity
                elif t.txn_type == InventoryTxnType.ADJUSTMENT:
                    computed = t.quantity  # adjustments set an absolute value
            if computed != inv.available_quantity:
                mismatches.append({
                    "product_id": inv.product_id,
                    "warehouse_id": inv.warehouse_id,
                    "recorded": inv.available_quantity,
                    "computed": computed,
                })
        return {"mismatches_found": len(mismatches), "details": mismatches}
    finally:
        db.close()
