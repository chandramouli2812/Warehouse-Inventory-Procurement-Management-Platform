# Celery Workflow

- check_low_stock_alerts: scans inventory and creates low-stock/out-of-stock/overstock alerts.
- check_expired_products: flags expired inventory batches.
- generate_daily_inventory_report: writes a daily snapshot to Redis.
- calculate_supplier_performance: updates supplier ratings from completed purchase orders.
- reconcile_inventory: compares ledger transactions with live inventory balances.
