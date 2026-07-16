from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "warehouse_platform",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.tasks"],
)

celery_app.conf.timezone = "UTC"

celery_app.conf.beat_schedule = {
    "reorder-level-check-every-30-min": {
        "task": "app.tasks.check_low_stock_alerts",
        "schedule": crontab(minute=f"*/{settings.LOW_STOCK_CHECK_INTERVAL_MINUTES}"),
    },
    "expired-product-check-daily": {
        "task": "app.tasks.check_expired_products",
        "schedule": crontab(hour=1, minute=0),
    },
    "daily-inventory-report": {
        "task": "app.tasks.generate_daily_inventory_report",
        "schedule": crontab(hour=2, minute=0),
    },
    "supplier-performance-nightly": {
        "task": "app.tasks.calculate_supplier_performance",
        "schedule": crontab(hour=3, minute=0),
    },
    "inventory-reconciliation-nightly": {
        "task": "app.tasks.reconcile_inventory",
        "schedule": crontab(hour=4, minute=0),
    },
}
