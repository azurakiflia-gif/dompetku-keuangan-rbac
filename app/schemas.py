from typing import List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=100)


class WalletCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    wallet_type: str = Field(..., pattern="^(bank|cash|ewallet|investment)$")
    account_number: Optional[str] = Field(default="", max_length=60)
    balance: float = Field(default=0.0, ge=0)
    color: str = Field(default="#2563eb", max_length=20)


class WalletUpdate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    wallet_type: str = Field(..., pattern="^(bank|cash|ewallet|investment)$")
    account_number: Optional[str] = Field(default="", max_length=60)
    balance: float = Field(..., ge=0)
    color: str = Field(default="#2563eb", max_length=20)


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    type: str = Field(..., pattern="^(income|expense)$")
    icon: str = Field(default="tag", max_length=30)
    color: str = Field(default="#6366f1", max_length=20)


class CategoryUpdate(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    type: str = Field(..., pattern="^(income|expense)$")
    icon: str = Field(default="tag", max_length=30)
    color: str = Field(default="#6366f1", max_length=20)


class TransactionCreate(BaseModel):
    wallet_id: int
    category_id: int
    tx_type: str = Field(..., pattern="^(income|expense)$")
    amount: float = Field(..., gt=0)
    tx_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    description: str = Field(..., min_length=2, max_length=180)
    notes: Optional[str] = Field(default="", max_length=500)


class TransactionUpdate(BaseModel):
    wallet_id: int
    category_id: int
    tx_type: str = Field(..., pattern="^(income|expense)$")
    amount: float = Field(..., gt=0)
    tx_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    description: str = Field(..., min_length=2, max_length=180)
    notes: Optional[str] = Field(default="", max_length=500)


class BudgetCreate(BaseModel):
    category_id: int
    month: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    limit_amount: float = Field(..., gt=0)
    notes: Optional[str] = Field(default="", max_length=300)


class BudgetUpdate(BaseModel):
    category_id: int
    month: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    limit_amount: float = Field(..., gt=0)
    notes: Optional[str] = Field(default="", max_length=300)


class GoalCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=100)
    target_amount: float = Field(..., gt=0)
    current_amount: float = Field(default=0.0, ge=0)
    deadline: Optional[str] = Field(default="", max_length=20)
    wallet_id: Optional[int] = None
    notes: Optional[str] = Field(default="", max_length=300)


class GoalUpdate(BaseModel):
    title: str = Field(..., min_length=2, max_length=100)
    target_amount: float = Field(..., gt=0)
    current_amount: float = Field(..., ge=0)
    deadline: Optional[str] = Field(default="", max_length=20)
    wallet_id: Optional[int] = None
    status: str = Field(default="active", pattern="^(active|completed)$")
    notes: Optional[str] = Field(default="", max_length=300)


class GoalDepositRequest(BaseModel):
    amount: float = Field(..., gt=0)


class RoleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=40, pattern="^[a-z0-9_-]+$")
    display_name: str = Field(..., min_length=2, max_length=60)
    description: str = Field(..., min_length=3, max_length=250)


class RoleUpdate(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=60)
    description: str = Field(..., min_length=3, max_length=250)


class RolePermissionsUpdate(BaseModel):
    permission_codes: List[str]


class UserCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=100)
    role_id: int
    is_active: bool = True


class UserUpdate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=120)
    role_id: int
    is_active: bool = True
    password: Optional[str] = Field(default=None, max_length=100)
