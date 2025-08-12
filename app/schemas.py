from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime
from app.models import ExpenseCategory, BudgetPeriod, RecommendationType

# User Schemas
class UserBase(BaseModel):
    email: EmailStr
    username: str
    full_name: Optional[str] = None
    monthly_salary: Optional[float] = 0.0

class UserCreate(UserBase):
    password: str

class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    username: Optional[str] = None
    full_name: Optional[str] = None
    monthly_salary: Optional[float] = None

class User(UserBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# Authentication Schemas
class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None

# Expense Schemas
class ExpenseBase(BaseModel):
    amount: float = Field(..., gt=0, description="Amount must be greater than 0")
    category: ExpenseCategory
    description: str = Field(..., min_length=1, max_length=500)
    date: Optional[datetime] = None
    is_recurring: Optional[bool] = False
    recurring_frequency: Optional[str] = None
    tags: Optional[str] = None

class ExpenseCreate(ExpenseBase):
    pass

class ExpenseUpdate(BaseModel):
    amount: Optional[float] = Field(None, gt=0)
    category: Optional[ExpenseCategory] = None
    description: Optional[str] = Field(None, min_length=1, max_length=500)
    date: Optional[datetime] = None
    is_recurring: Optional[bool] = None
    recurring_frequency: Optional[str] = None
    tags: Optional[str] = None

class Expense(ExpenseBase):
    id: int
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# Budget Schemas
class BudgetBase(BaseModel):
    category: ExpenseCategory
    amount_limit: float = Field(..., gt=0, description="Budget limit must be greater than 0")
    period: BudgetPeriod
    start_date: datetime
    end_date: datetime

class BudgetCreate(BudgetBase):
    pass

class BudgetUpdate(BaseModel):
    category: Optional[ExpenseCategory] = None
    amount_limit: Optional[float] = Field(None, gt=0)
    period: Optional[BudgetPeriod] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    is_active: Optional[bool] = None

class Budget(BudgetBase):
    id: int
    user_id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

class BudgetWithSpending(Budget):
    current_spending: float
    remaining_budget: float
    percentage_used: float

# Recommendation Schemas
class RecommendationBase(BaseModel):
    type: RecommendationType
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    priority: Optional[int] = Field(1, ge=1, le=3)
    potential_savings: Optional[float] = None

class RecommendationCreate(RecommendationBase):
    pass

class RecommendationUpdate(BaseModel):
    is_read: Optional[bool] = None
    is_implemented: Optional[bool] = None

class Recommendation(RecommendationBase):
    id: int
    user_id: int
    is_read: bool
    is_implemented: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# Financial Goal Schemas
class FinancialGoalBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None
    target_amount: float = Field(..., gt=0)
    current_amount: Optional[float] = 0.0
    target_date: Optional[datetime] = None

class FinancialGoalCreate(FinancialGoalBase):
    pass

class FinancialGoalUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    target_amount: Optional[float] = Field(None, gt=0)
    current_amount: Optional[float] = None
    target_date: Optional[datetime] = None
    is_achieved: Optional[bool] = None

class FinancialGoal(FinancialGoalBase):
    id: int
    user_id: int
    is_achieved: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# Analytics Schemas
class CategorySpending(BaseModel):
    category: ExpenseCategory
    total_amount: float
    percentage: float
    transaction_count: int

class MonthlySpending(BaseModel):
    month: str
    total_amount: float
    categories: List[CategorySpending]

class SpendingAnalytics(BaseModel):
    total_expenses: float
    total_income: float
    savings_rate: float
    top_categories: List[CategorySpending]
    monthly_trend: List[MonthlySpending]
    budget_adherence: float

class FinancialSummary(BaseModel):
    monthly_income: float
    monthly_expenses: float
    monthly_savings: float
    savings_rate: float
    active_budgets: int
    budget_adherence_rate: float
    total_recommendations: int
    unread_recommendations: int
