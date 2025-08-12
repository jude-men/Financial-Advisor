from typing import List
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from app.database import get_db
from app.auth import get_current_active_user
from app.models import User, Budget, Expense, BudgetPeriod, ExpenseCategory
from app.schemas import (
    Budget as BudgetSchema,
    BudgetCreate,
    BudgetUpdate,
    BudgetWithSpending
)

router = APIRouter()

def calculate_budget_period_dates(start_date: datetime, period: BudgetPeriod):
    """Calculate end date based on budget period."""
    if period == BudgetPeriod.WEEKLY:
        return start_date + timedelta(days=7)
    elif period == BudgetPeriod.MONTHLY:
        # Add one month (approximately)
        if start_date.month == 12:
            return start_date.replace(year=start_date.year + 1, month=1)
        else:
            return start_date.replace(month=start_date.month + 1)
    elif period == BudgetPeriod.QUARTERLY:
        # Add 3 months
        month = start_date.month + 3
        year = start_date.year
        if month > 12:
            month -= 12
            year += 1
        return start_date.replace(year=year, month=month)
    elif period == BudgetPeriod.YEARLY:
        return start_date.replace(year=start_date.year + 1)
    return start_date

@router.post("/", response_model=BudgetSchema)
async def create_budget(
    budget: BudgetCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Create a new budget."""
    # Check if an active budget already exists for this category and period
    existing_budget = db.query(Budget).filter(
        and_(
            Budget.user_id == current_user.id,
            Budget.category == budget.category,
            Budget.period == budget.period,
            Budget.is_active == True,
            Budget.end_date >= datetime.utcnow()
        )
    ).first()
    
    if existing_budget:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Active budget already exists for {budget.category.value} ({budget.period.value})"
        )
    
    # Auto-calculate end date if not provided
    end_date = budget.end_date
    if not end_date or end_date <= budget.start_date:
        end_date = calculate_budget_period_dates(budget.start_date, budget.period)
    
    db_budget = Budget(
        user_id=current_user.id,
        category=budget.category,
        amount_limit=budget.amount_limit,
        period=budget.period,
        start_date=budget.start_date,
        end_date=end_date
    )
    db.add(db_budget)
    db.commit()
    db.refresh(db_budget)
    return db_budget

@router.get("/", response_model=List[BudgetWithSpending])
async def read_budgets(
    active_only: bool = Query(True),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's budgets with spending information."""
    query = db.query(Budget).filter(Budget.user_id == current_user.id)
    
    if active_only:
        query = query.filter(
            and_(Budget.is_active == True, Budget.end_date >= datetime.utcnow())
        )
    
    budgets = query.order_by(Budget.created_at.desc()).all()
    
    # Calculate spending for each budget
    budgets_with_spending = []
    for budget in budgets:
        # Get total spending for this category within the budget period
        spending = db.query(func.sum(Expense.amount)).filter(
            and_(
                Expense.user_id == current_user.id,
                Expense.category == budget.category,
                Expense.date >= budget.start_date,
                Expense.date <= budget.end_date
            )
        ).scalar() or 0
        
        remaining_budget = budget.amount_limit - spending
        percentage_used = (spending / budget.amount_limit * 100) if budget.amount_limit > 0 else 0
        
        budget_dict = {
            **budget.__dict__,
            "current_spending": spending,
            "remaining_budget": remaining_budget,
            "percentage_used": round(percentage_used, 2)
        }
        budgets_with_spending.append(BudgetWithSpending(**budget_dict))
    
    return budgets_with_spending

@router.get("/{budget_id}", response_model=BudgetWithSpending)
async def read_budget(
    budget_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get a specific budget with spending information."""
    budget = db.query(Budget).filter(
        and_(Budget.id == budget_id, Budget.user_id == current_user.id)
    ).first()
    
    if not budget:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Budget not found"
        )
    
    # Calculate spending
    spending = db.query(func.sum(Expense.amount)).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.category == budget.category,
            Expense.date >= budget.start_date,
            Expense.date <= budget.end_date
        )
    ).scalar() or 0
    
    remaining_budget = budget.amount_limit - spending
    percentage_used = (spending / budget.amount_limit * 100) if budget.amount_limit > 0 else 0
    
    budget_dict = {
        **budget.__dict__,
        "current_spending": spending,
        "remaining_budget": remaining_budget,
        "percentage_used": round(percentage_used, 2)
    }
    
    return BudgetWithSpending(**budget_dict)

@router.put("/{budget_id}", response_model=BudgetSchema)
async def update_budget(
    budget_id: int,
    budget_update: BudgetUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Update a budget."""
    budget = db.query(Budget).filter(
        and_(Budget.id == budget_id, Budget.user_id == current_user.id)
    ).first()
    
    if not budget:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Budget not found"
        )
    
    # Update budget fields
    update_data = budget_update.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(budget, field, value)
    
    # Recalculate end date if period or start date changed
    if 'period' in update_data or 'start_date' in update_data:
        if not update_data.get('end_date'):
            budget.end_date = calculate_budget_period_dates(budget.start_date, budget.period)
    
    db.commit()
    db.refresh(budget)
    return budget

@router.delete("/{budget_id}")
async def delete_budget(
    budget_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Delete a budget."""
    budget = db.query(Budget).filter(
        and_(Budget.id == budget_id, Budget.user_id == current_user.id)
    ).first()
    
    if not budget:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Budget not found"
        )
    
    db.delete(budget)
    db.commit()
    return {"message": "Budget deleted successfully"}

@router.get("/categories/alerts")
async def get_budget_alerts(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get budget alerts for categories exceeding thresholds."""
    current_time = datetime.utcnow()
    
    # Get active budgets
    budgets = db.query(Budget).filter(
        and_(
            Budget.user_id == current_user.id,
            Budget.is_active == True,
            Budget.end_date >= current_time
        )
    ).all()
    
    alerts = []
    
    for budget in budgets:
        # Calculate current spending
        spending = db.query(func.sum(Expense.amount)).filter(
            and_(
                Expense.user_id == current_user.id,
                Expense.category == budget.category,
                Expense.date >= budget.start_date,
                Expense.date <= budget.end_date
            )
        ).scalar() or 0
        
        percentage_used = (spending / budget.amount_limit * 100) if budget.amount_limit > 0 else 0
        
        # Create alerts based on thresholds
        if percentage_used >= 100:
            alerts.append({
                "category": budget.category.value,
                "type": "exceeded",
                "message": f"Budget exceeded for {budget.category.value}",
                "current_spending": spending,
                "budget_limit": budget.amount_limit,
                "percentage_used": round(percentage_used, 2),
                "amount_over": spending - budget.amount_limit
            })
        elif percentage_used >= 80:
            alerts.append({
                "category": budget.category.value,
                "type": "warning",
                "message": f"80% of budget used for {budget.category.value}",
                "current_spending": spending,
                "budget_limit": budget.amount_limit,
                "percentage_used": round(percentage_used, 2),
                "remaining_budget": budget.amount_limit - spending
            })
    
    return {"alerts": alerts, "total_alerts": len(alerts)}

@router.post("/categories/{category}/quick-budget")
async def create_quick_monthly_budget(
    category: ExpenseCategory,
    amount: float = Query(..., gt=0),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Quickly create a monthly budget for a category."""
    start_date = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end_date = calculate_budget_period_dates(start_date, BudgetPeriod.MONTHLY)
    
    # Check for existing budget
    existing_budget = db.query(Budget).filter(
        and_(
            Budget.user_id == current_user.id,
            Budget.category == category,
            Budget.period == BudgetPeriod.MONTHLY,
            Budget.is_active == True,
            Budget.end_date >= datetime.utcnow()
        )
    ).first()
    
    if existing_budget:
        # Update existing budget
        existing_budget.amount_limit = amount
        db.commit()
        db.refresh(existing_budget)
        return existing_budget
    else:
        # Create new budget
        db_budget = Budget(
            user_id=current_user.id,
            category=category,
            amount_limit=amount,
            period=BudgetPeriod.MONTHLY,
            start_date=start_date,
            end_date=end_date
        )
        db.add(db_budget)
        db.commit()
        db.refresh(db_budget)
        return db_budget
