# Database Schema Summary

## Core tables
- users
- warehouses
- suppliers
- products
- inventory
- inventory_transactions
- purchase_orders
- purchase_order_items
- stock_transfers
- stock_transfer_items
- alerts

## Relationships
- warehouses.manager_id -> users.id
- inventory.product_id -> products.id
- inventory.warehouse_id -> warehouses.id
- purchase_orders.supplier_id -> suppliers.id
- purchase_orders.warehouse_id -> warehouses.id
- alerts.product_id -> products.id
- alerts.warehouse_id -> warehouses.id
