from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, ConfigDict

from app.models import (
    UserRole, WarehouseStatus, SupplierStatus, POStatus, TransferStatus, AlertType
)


# ---------------- Auth ----------------

class UserRegister(BaseModel):
    full_name: str
    email: EmailStr
    password: str
    role: UserRole = UserRole.INVENTORY_STAFF
    assigned_warehouse_id: Optional[str] = None


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    full_name: str
    email: EmailStr
    role: UserRole
    assigned_warehouse_id: Optional[str] = None
    is_active: bool


class UserUpdate(BaseModel):
    role: Optional[UserRole] = None
    assigned_warehouse_id: Optional[str] = None
    is_active: Optional[bool] = None


# ---------------- Warehouse ----------------

class WarehouseCreate(BaseModel):
    name: str
    code: str
    address: Optional[str] = None
    capacity: float = 0
    manager_id: Optional[str] = None


class WarehouseUpdate(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    capacity: Optional[float] = None
    manager_id: Optional[str] = None
    status: Optional[WarehouseStatus] = None


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    code: str
    address: Optional[str]
    capacity: float
    current_utilization: float
    status: WarehouseStatus
    manager_id: Optional[str]


# ---------------- Supplier ----------------

class SupplierCreate(BaseModel):
    name: str
    contact_person: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    gst_number: Optional[str] = None
    address: Optional[str] = None


class SupplierUpdate(BaseModel):
    name: Optional[str] = None
    contact_person: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    gst_number: Optional[str] = None
    address: Optional[str] = None
    rating: Optional[float] = None
    status: Optional[SupplierStatus] = None


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    contact_person: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    gst_number: Optional[str]
    address: Optional[str]
    rating: float
    status: SupplierStatus


# ---------------- Product ----------------

class ProductCreate(BaseModel):
    sku: str
    name: str
    category: Optional[str] = None
    brand: Optional[str] = None
    unit: str = "pcs"
    cost_price: float = 0
    selling_price: float = 0
    reorder_level: int = 10


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    brand: Optional[str] = None
    unit: Optional[str] = None
    cost_price: Optional[float] = None
    selling_price: Optional[float] = None
    reorder_level: Optional[int] = None
    is_archived: Optional[bool] = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    sku: str
    name: str
    category: Optional[str]
    brand: Optional[str]
    unit: str
    cost_price: float
    selling_price: float
    reorder_level: int
    barcode: Optional[str]
    is_archived: bool


# ---------------- Inventory ----------------

class StockInRequest(BaseModel):
    product_id: str
    warehouse_id: str
    quantity: int
    notes: Optional[str] = None


class StockOutRequest(BaseModel):
    product_id: str
    warehouse_id: str
    quantity: int
    notes: Optional[str] = None


class StockAdjustRequest(BaseModel):
    product_id: str
    warehouse_id: str
    available_quantity: Optional[int] = None
    reserved_quantity: Optional[int] = None
    damaged_quantity: Optional[int] = None
    notes: Optional[str] = None


class InventoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    product_id: str
    warehouse_id: str
    available_quantity: int
    reserved_quantity: int
    damaged_quantity: int
    last_updated: datetime


class InventoryTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    product_id: str
    warehouse_id: str
    txn_type: str
    quantity: int
    reference: Optional[str]
    created_at: datetime


# ---------------- Purchase Orders ----------------

class POItemCreate(BaseModel):
    product_id: str
    ordered_quantity: int
    unit_price: float


class PurchaseOrderCreate(BaseModel):
    supplier_id: str
    warehouse_id: str
    expected_delivery_date: Optional[datetime] = None
    items: List[POItemCreate]


class POReceiveItem(BaseModel):
    product_id: str
    received_quantity: int
    quality_passed: bool = True


class POReceiveRequest(BaseModel):
    items: List[POReceiveItem]


class PurchaseOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    po_number: str
    supplier_id: str
    warehouse_id: str
    order_date: datetime
    expected_delivery_date: Optional[datetime]
    status: POStatus
    total_amount: float


# ---------------- Stock Transfers ----------------

class TransferItemCreate(BaseModel):
    product_id: str
    quantity: int


class TransferCreate(BaseModel):
    source_warehouse_id: str
    destination_warehouse_id: str
    items: List[TransferItemCreate]


class TransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    source_warehouse_id: str
    destination_warehouse_id: str
    status: TransferStatus
    created_at: datetime


# ---------------- Alerts ----------------

class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    product_id: str
    warehouse_id: str
    alert_type: AlertType
    current_quantity: int
    acknowledged: bool
    created_at: datetime
