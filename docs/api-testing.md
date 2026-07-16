# API Testing Guide

This page explains how to test the API endpoints, obtain and use Bearer tokens, and where to check schemas, services and models in the codebase.

**Quick start**

- Start the server:

```bash
python -m uvicorn app.main:app --reload
```

- Open Swagger UI: http://127.0.0.1:8000/docs

**Authorize (Bearer token)**

1. Get a token by calling `POST /auth/login` with credentials.

Request body (example):

```json
{
  "email": "mouli@example.com",
  "password": "Mouli@123"
}
```

cURL example:

```bash
curl -X POST "http://127.0.0.1:8000/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"mouli@example.com","password":"Mouli@123"}'
```

Response (example):

```json
{
  "access_token": "<JWT_ACCESS_TOKEN>",
  "refresh_token": "<JWT_REFRESH_TOKEN>",
  "token_type": "bearer"
}
```

2. In Swagger UI click "Authorize" and paste the access token value only (no extra text). Example value: `eyJ...`.

3. For cURL / HTTP clients add header:

```
Authorization: Bearer <JWT_ACCESS_TOKEN>
```


**Auth endpoints**

- POST /auth/register
  - Request body (example):

```json
{
  "full_name": "string",
  "email": "user@example.com",
  "password": "string",
  "role": "inventory_staff",
  "assigned_warehouse_id": "string"
}
```
  - Response 201 (example):

```json
{
  "id": "string",
  "full_name": "string",
  "email": "user@example.com",
  "role": "super_admin",
  "assigned_warehouse_id": "string",
  "is_active": true
}
```

- POST /auth/login
  - Request body (example): same as above `email` + `password`.
  - Response 200: `access_token`, `refresh_token`, `token_type`.

- POST /auth/refresh
  - Request body:

```json
{
  "refresh_token": "<REFRESH_TOKEN>"
}
```

- POST /auth/reset-password/request
  - Request body:

```json
{
  "email": "user@example.com"
}
```

- POST /auth/reset-password
  - Request body:

```json
{
  "token": "<RESET_TOKEN>",
  "new_password": "NewPass@123"
}
```

- GET /auth/users (protected)
  - Header: `Authorization: Bearer <ACCESS_TOKEN>`


**Warehouses**

- POST /warehouses (protected)

```json
{
  "name": "Oil_warehouse",
  "code": "WH-01",
  "address": "MAS",
  "capacity": 10000,
  "manager_id": "string"
}
```

- GET /warehouses (protected)
  - Optional query: `status` (string)

- GET /warehouses/{warehouse_id} (protected)
- PUT /warehouses/{warehouse_id} (protected) — request body same shape as create
- DELETE /warehouses/{warehouse_id} (protected)


**Products**

- POST /products (protected)

```json
{
  "sku": "SKU-001",
  "name": "CRB Castrol 20-40W",
  "category": "Engine oil",
  "brand": "CRB",
  "unit": "ltr",
  "cost_price": 450,
  "selling_price": 489,
  "reorder_level": 10
}
```

- GET /products (protected)
  - Query params: `search`, `category`, `include_archived` (boolean)

- GET /products/{product_id}, PUT /products/{product_id}, DELETE /products/{product_id}

- POST /products/import-csv — multipart/form-data file=@sales.csv


**Suppliers**

- POST /suppliers (protected)

```json
{
  "name": "CRB Castrol",
  "contact_person": "Sri siva sai agency",
  "email": "siva@example.com",
  "phone": "1234567890",
  "gst_number": "AP1564SAD6546352S",
  "address": "Hyderabad"
}
```

- GET /suppliers, GET /suppliers/{id}, PUT, DELETE
- GET /suppliers/{id}/purchase-history (path param: `supplier_id`)


**Inventory**

- GET /inventory (protected) — query `warehouse_id`, `product_id`

- POST /inventory/stock-in

```json
{
  "product_id": "string",
  "warehouse_id": "string",
  "quantity": 10,
  "notes": "optional"
}
```

- POST /inventory/stock-out
  - Request body same as stock-in.

- POST /inventory/adjust

```json
{
  "product_id": "string",
  "warehouse_id": "string",
  "available_quantity": 10,
  "reserved_quantity": 0,
  "damaged_quantity": 0,
  "notes": "reason"
}
```

- GET /inventory/history — query `product_id`, `warehouse_id`


**Purchase Orders**

- POST /purchase-orders

```json
{
  "supplier_id": "string",
  "warehouse_id": "string",
  "expected_delivery_date": "2026-07-16T03:42:21.653Z",
  "items": [
    {
      "product_id": "string",
      "ordered_quantity": 10,
      "unit_price": 100
    }
  ]
}
```

- GET /purchase-orders, GET /purchase-orders/{po_id}
- PUT /purchase-orders/{po_id}/cancel
- POST /purchase-orders/{po_id}/approve
- POST /purchase-orders/{po_id}/reject
- POST /purchase-orders/{po_id}/receive — body:

```json
{
  "items": [
    { "product_id": "string", "received_quantity": 5, "quality_passed": true }
  ]
}
```


**Stock Transfers**

- POST /transfers

```json
{
  "source_warehouse_id": "string",
  "destination_warehouse_id": "string",
  "items": [ { "product_id": "string", "quantity": 5 } ]
}
```

- GET /transfers, POST /transfers/{id}/approve, /reject, /receive


**Alerts & Analytics**

- GET /alerts — optional query `warehouse_id`, `alert_type`, `acknowledged`
- PUT /alerts/{alert_id}/acknowledge
- GET /analytics/* endpoints (protected) — no request body


**Check schemas, services and models**

- Pydantic request/response schemas: see [app/schemas.py](app/schemas.py)
- SQLAlchemy models and fields: see [app/models.py](app/models.py)
- Auth logic / JWT helpers: see [app/security.py](app/security.py)
- Dependency that enforces Bearer auth and current user lookup: see [app/deps.py](app/deps.py)
- OpenAPI customization that exposes HTTPBearer in Swagger: see [app/main.py](app/main.py)


**Tips for testing**

- Use Swagger UI for quick manual tests (click "Authorize" then try protected endpoints).
- Use the `access_token` returned by `/auth/login` in the `Authorization` header.
- For repeated integration tests, write small `curl` or `httpie` commands, or use Postman with the Bearer token.
- To inspect valid request/response shapes, check the `components/schemas` in http://127.0.0.1:8000/openapi.json


**Example curl sequence**

1. Register (optional):

```bash
curl -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"full_name":"Alice","email":"alice@example.com","password":"Passw0rd!","role":"super_admin"}'
```

2. Login to obtain token:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@example.com","password":"Passw0rd!"}'
```

3. Use token to call protected endpoint:

```bash
curl -X GET http://127.0.0.1:8000/warehouses \
  -H "Authorization: Bearer <ACCESS_TOKEN>" \
  -H "accept: application/json"
```


---

If you want, I can add cURL examples for any other endpoint from the Swagger output or create a Postman collection from the current OpenAPI spec.