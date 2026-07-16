from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi

from app.config import settings
from app.database import Base, engine, init_db
from app.routers import (
    auth, warehouses, suppliers, products, inventory,
    purchase_orders, transfers, alerts, analytics, websockets
)

# For local/dev convenience. In production, use Alembic migrations instead.
init_db()

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Backend platform for managing warehouses, inventory, suppliers, "
                 "purchase orders, stock transfers, and procurement workflows.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(warehouses.router)
app.include_router(suppliers.router)
app.include_router(products.router)
app.include_router(inventory.router)
app.include_router(purchase_orders.router)
app.include_router(transfers.router)
app.include_router(alerts.router)
app.include_router(analytics.router)
app.include_router(websockets.router)


@app.get("/", tags=["Health"])
def health_check():
    return {"status": "ok", "service": settings.PROJECT_NAME}


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    openapi_schema.setdefault("components", {})
    openapi_schema["components"].setdefault("securitySchemes", {})
    openapi_schema["components"]["securitySchemes"]["HTTPBearer"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }
    # Apply bearer security globally (optional). Individual routes can override.
    openapi_schema.setdefault("security", [])
    openapi_schema["security"].append({"HTTPBearer": []})
    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi
