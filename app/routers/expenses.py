from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, extract, func
from app.database import get_db
from app.auth import get_current_active_user
from app.models import User, Expense, ExpenseCategory
from app.schemas import (
    Expense as ExpenseSchema,
    ExpenseCreate,
    ExpenseUpdate,
    CategorySpending
)

router = APIRouter()

@router.post("/", response_model=ExpenseSchema)
async def create_expense(
    expense: ExpenseCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Create a new expense."""
    db_expense = Expense(
        user_id=current_user.id,
        amount=expense.amount,
        category=expense.category,
        description=expense.description,
        date=expense.date or datetime.utcnow(),
        is_recurring=expense.is_recurring,
        recurring_frequency=expense.recurring_frequency,
        tags=expense.tags
    )
    db.add(db_expense)
    db.commit()
    db.refresh(db_expense)
    return db_expense

@router.get("/", response_model=List[ExpenseSchema])
async def read_expenses(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    category: Optional[ExpenseCategory] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's expenses with optional filtering."""
    query = db.query(Expense).filter(Expense.user_id == current_user.id)
    
    if category:
        query = query.filter(Expense.category == category)
    
    if start_date:
        query = query.filter(Expense.date >= start_date)
    
    if end_date:
        query = query.filter(Expense.date <= end_date)
    
    expenses = query.order_by(Expense.date.desc()).offset(skip).limit(limit).all()
    return expenses

@router.get("/{expense_id}", response_model=ExpenseSchema)
async def read_expense(
    expense_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get a specific expense."""
    expense = db.query(Expense).filter(
        and_(Expense.id == expense_id, Expense.user_id == current_user.id)
    ).first()
    
    if not expense:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense not found"
        )
    
    return expense

@router.put("/{expense_id}", response_model=ExpenseSchema)
async def update_expense(
    expense_id: int,
    expense_update: ExpenseUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Update an expense."""
    expense = db.query(Expense).filter(
        and_(Expense.id == expense_id, Expense.user_id == current_user.id)
    ).first()
    
    if not expense:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense not found"
        )
    
    # Update expense fields
    update_data = expense_update.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(expense, field, value)
    
    db.commit()
    db.refresh(expense)
    return expense

@router.delete("/{expense_id}")
async def delete_expense(
    expense_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Delete an expense."""
    expense = db.query(Expense).filter(
        and_(Expense.id == expense_id, Expense.user_id == current_user.id)
    ).first()
    
    if not expense:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense not found"
        )
    
    db.delete(expense)
    db.commit()
    return {"message": "Expense deleted successfully"}

@router.get("/categories/spending", response_model=List[CategorySpending])
async def get_category_spending(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get spending breakdown by category."""
    query = db.query(
        Expense.category,
        func.sum(Expense.amount).label('total_amount'),
        func.count(Expense.id).label('transaction_count')
    ).filter(Expense.user_id == current_user.id)
    
    if start_date:
        query = query.filter(Expense.date >= start_date)
    
    if end_date:
        query = query.filter(Expense.date <= end_date)
    
    results = query.group_by(Expense.category).all()
    
    # Calculate total for percentage calculation
    total_spending = sum(result.total_amount for result in results)
    
    category_spending = []
    for result in results:
        percentage = (result.total_amount / total_spending * 100) if total_spending > 0 else 0
        category_spending.append(CategorySpending(
            category=result.category,
            total_amount=result.total_amount,
            percentage=round(percentage, 2),
            transaction_count=result.transaction_count
        ))
    
    return sorted(category_spending, key=lambda x: x.total_amount, reverse=True)

@router.get("/monthly/summary")
async def get_monthly_summary(
    year: int = Query(..., ge=2000, le=3000),
    month: int = Query(..., ge=1, le=12),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get monthly expense summary."""
    total_expenses = db.query(func.sum(Expense.amount)).filter(
        and_(
            Expense.user_id == current_user.id,
            extract('year', Expense.date) == year,
            extract('month', Expense.date) == month
        )
    ).scalar() or 0
    
    category_breakdown = db.query(
        Expense.category,
        func.sum(Expense.amount).label('total'),
        func.count(Expense.id).label('count')
    ).filter(
        and_(
            Expense.user_id == current_user.id,
            extract('year', Expense.date) == year,
            extract('month', Expense.date) == month
        )
    ).group_by(Expense.category).all()
    
    return {
        "year": year,
        "month": month,
        "total_expenses": total_expenses,
        "category_breakdown": [
            {
                "category": item.category,
                "amount": item.total,
                "transaction_count": item.count,
                "percentage": round((item.total / total_expenses * 100) if total_expenses > 0 else 0, 2)
            }
            for item in category_breakdown
        ]
    }
