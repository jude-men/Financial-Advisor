from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, extract, case
from app.database import get_db
from app.auth import get_current_active_user
from app.models import User, Expense, Budget, Recommendation, ExpenseCategory
from app.schemas import (
    SpendingAnalytics,
    FinancialSummary,
    CategorySpending,
    MonthlySpending
)

router = APIRouter()

@router.get("/dashboard", response_model=FinancialSummary)
async def get_dashboard_summary(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get comprehensive financial dashboard summary."""
    current_month = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    
    # Monthly expenses
    monthly_expenses = db.query(func.sum(Expense.amount)).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.date >= current_month
        )
    ).scalar() or 0
    
    # Monthly income (salary)
    monthly_income = current_user.monthly_salary or 0
    
    # Monthly savings
    monthly_savings = monthly_income - monthly_expenses
    
    # Savings rate
    savings_rate = (monthly_savings / monthly_income * 100) if monthly_income > 0 else 0
    
    # Active budgets count
    active_budgets = db.query(func.count(Budget.id)).filter(
        and_(
            Budget.user_id == current_user.id,
            Budget.is_active == True,
            Budget.end_date >= datetime.utcnow()
        )
    ).scalar()
    
    # Budget adherence rate
    budget_adherence_rate = await _calculate_budget_adherence(current_user.id, db)
    
    # Recommendation counts
    total_recommendations = db.query(func.count(Recommendation.id)).filter(
        Recommendation.user_id == current_user.id
    ).scalar()
    
    unread_recommendations = db.query(func.count(Recommendation.id)).filter(
        and_(
            Recommendation.user_id == current_user.id,
            Recommendation.is_read == False
        )
    ).scalar()
    
    return FinancialSummary(
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        monthly_savings=monthly_savings,
        savings_rate=round(savings_rate, 2),
        active_budgets=active_budgets,
        budget_adherence_rate=round(budget_adherence_rate, 2),
        total_recommendations=total_recommendations,
        unread_recommendations=unread_recommendations
    )

@router.get("/spending-analytics", response_model=SpendingAnalytics)
async def get_spending_analytics(
    months: int = Query(6, ge=1, le=24),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get detailed spending analytics."""
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=30 * months)
    
    # Total expenses and income
    total_expenses = db.query(func.sum(Expense.amount)).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.date >= start_date
        )
    ).scalar() or 0
    
    total_income = (current_user.monthly_salary or 0) * months
    savings_rate = ((total_income - total_expenses) / total_income * 100) if total_income > 0 else 0
    
    # Top categories
    top_categories_query = db.query(
        Expense.category,
        func.sum(Expense.amount).label('total_amount'),
        func.count(Expense.id).label('transaction_count')
    ).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.date >= start_date
        )
    ).group_by(Expense.category).order_by(func.sum(Expense.amount).desc()).all()
    
    top_categories = []
    for category, amount, count in top_categories_query:
        percentage = (amount / total_expenses * 100) if total_expenses > 0 else 0
        top_categories.append(CategorySpending(
            category=category,
            total_amount=amount,
            percentage=round(percentage, 2),
            transaction_count=count
        ))
    
    # Monthly trend
    monthly_trend_query = db.query(
        func.date_trunc('month', Expense.date).label('month'),
        Expense.category,
        func.sum(Expense.amount).label('amount')
    ).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.date >= start_date
        )
    ).group_by(
        func.date_trunc('month', Expense.date),
        Expense.category
    ).order_by('month').all()
    
    # Process monthly trend data
    monthly_data = {}
    for month, category, amount in monthly_trend_query:
        month_str = month.strftime('%Y-%m')
        if month_str not in monthly_data:
            monthly_data[month_str] = {'total': 0, 'categories': {}}
        monthly_data[month_str]['total'] += amount
        monthly_data[month_str]['categories'][category] = amount
    
    monthly_trend = []
    for month_str, data in monthly_data.items():
        categories = []
        for category, amount in data['categories'].items():
            percentage = (amount / data['total'] * 100) if data['total'] > 0 else 0
            categories.append(CategorySpending(
                category=category,
                total_amount=amount,
                percentage=round(percentage, 2),
                transaction_count=0  # Not calculated for monthly trend
            ))
        
        monthly_trend.append(MonthlySpending(
            month=month_str,
            total_amount=data['total'],
            categories=categories
        ))
    
    # Budget adherence
    budget_adherence = await _calculate_budget_adherence(current_user.id, db)
    
    return SpendingAnalytics(
        total_expenses=total_expenses,
        total_income=total_income,
        savings_rate=round(savings_rate, 2),
        top_categories=top_categories,
        monthly_trend=monthly_trend,
        budget_adherence=round(budget_adherence, 2)
    )

@router.get("/category-trends")
async def get_category_trends(
    category: ExpenseCategory,
    months: int = Query(12, ge=3, le=24),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get spending trends for a specific category."""
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=30 * months)
    
    monthly_spending = db.query(
        func.date_trunc('month', Expense.date).label('month'),
        func.sum(Expense.amount).label('amount'),
        func.count(Expense.id).label('transactions'),
        func.avg(Expense.amount).label('avg_transaction')
    ).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.category == category,
            Expense.date >= start_date
        )
    ).group_by(
        func.date_trunc('month', Expense.date)
    ).order_by('month').all()
    
    trend_data = []
    for month, amount, transactions, avg_transaction in monthly_spending:
        trend_data.append({
            'month': month.strftime('%Y-%m'),
            'total_amount': amount,
            'transaction_count': transactions,
            'average_transaction': round(avg_transaction, 2),
            'category': category.value
        })
    
    # Calculate trend analysis
    if len(trend_data) >= 2:
        recent_avg = sum(item['total_amount'] for item in trend_data[-3:]) / min(3, len(trend_data))
        overall_avg = sum(item['total_amount'] for item in trend_data) / len(trend_data)
        trend_direction = 'increasing' if recent_avg > overall_avg else 'decreasing'
    else:
        trend_direction = 'stable'
    
    return {
        'category': category.value,
        'trend_data': trend_data,
        'trend_direction': trend_direction,
        'total_months': len(trend_data)
    }

@router.get("/expense-patterns")
async def get_expense_patterns(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Analyze expense patterns and habits."""
    # Day of week analysis
    dow_spending = db.query(
        extract('dow', Expense.date).label('day_of_week'),
        func.sum(Expense.amount).label('total_amount'),
        func.count(Expense.id).label('transaction_count')
    ).filter(
        Expense.user_id == current_user.id
    ).group_by(extract('dow', Expense.date)).all()
    
    day_names = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    daily_patterns = []
    for dow, amount, count in dow_spending:
        daily_patterns.append({
            'day': day_names[int(dow)],
            'total_amount': amount,
            'transaction_count': count,
            'average_transaction': round(amount / count, 2) if count > 0 else 0
        })
    
    # Time of month analysis (early, mid, late month)
    monthly_pattern = db.query(
        case(
            (extract('day', Expense.date) <= 10, 'Early Month'),
            (extract('day', Expense.date) <= 20, 'Mid Month'),
            else_='Late Month'
        ).label('period'),
        func.sum(Expense.amount).label('total_amount'),
        func.count(Expense.id).label('transaction_count')
    ).filter(
        Expense.user_id == current_user.id
    ).group_by('period').all()
    
    monthly_patterns = []
    for period, amount, count in monthly_pattern:
        monthly_patterns.append({
            'period': period,
            'total_amount': amount,
            'transaction_count': count,
            'average_transaction': round(amount / count, 2) if count > 0 else 0
        })
    
    # Recurring vs one-time expenses
    recurring_vs_onetime = db.query(
        Expense.is_recurring,
        func.sum(Expense.amount).label('total_amount'),
        func.count(Expense.id).label('transaction_count')
    ).filter(
        Expense.user_id == current_user.id
    ).group_by(Expense.is_recurring).all()
    
    expense_types = []
    for is_recurring, amount, count in recurring_vs_onetime:
        expense_types.append({
            'type': 'Recurring' if is_recurring else 'One-time',
            'total_amount': amount,
            'transaction_count': count,
            'percentage': 0  # Will be calculated below
        })
    
    # Calculate percentages
    total_amount = sum(item['total_amount'] for item in expense_types)
    for item in expense_types:
        item['percentage'] = round((item['total_amount'] / total_amount * 100) if total_amount > 0 else 0, 2)
    
    return {
        'daily_patterns': daily_patterns,
        'monthly_patterns': monthly_patterns,
        'expense_types': expense_types
    }

@router.get("/financial-health-score")
async def calculate_financial_health_score(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Calculate a comprehensive financial health score."""
    score = 0
    max_score = 100
    factors = []
    
    current_month = datetime.utcnow().replace(day=1)
    
    # Factor 1: Savings Rate (30 points)
    monthly_expenses = db.query(func.sum(Expense.amount)).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.date >= current_month
        )
    ).scalar() or 0
    
    if current_user.monthly_salary > 0:
        savings_rate = ((current_user.monthly_salary - monthly_expenses) / current_user.monthly_salary) * 100
        if savings_rate >= 20:
            savings_score = 30
        elif savings_rate >= 10:
            savings_score = 20
        elif savings_rate >= 5:
            savings_score = 10
        else:
            savings_score = 0
        score += savings_score
        factors.append({'factor': 'Savings Rate', 'score': savings_score, 'max': 30, 'value': f'{savings_rate:.1f}%'})
    
    # Factor 2: Budget Adherence (25 points)
    budget_adherence = await _calculate_budget_adherence(current_user.id, db)
    if budget_adherence >= 90:
        budget_score = 25
    elif budget_adherence >= 70:
        budget_score = 20
    elif budget_adherence >= 50:
        budget_score = 15
    else:
        budget_score = 10
    score += budget_score
    factors.append({'factor': 'Budget Adherence', 'score': budget_score, 'max': 25, 'value': f'{budget_adherence:.1f}%'})
    
    # Factor 3: Expense Tracking Consistency (20 points)
    days_with_expenses = db.query(func.count(func.distinct(func.date(Expense.date)))).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.date >= datetime.utcnow() - timedelta(days=30)
        )
    ).scalar() or 0
    
    tracking_consistency = (days_with_expenses / 30) * 100
    if tracking_consistency >= 80:
        tracking_score = 20
    elif tracking_consistency >= 60:
        tracking_score = 15
    elif tracking_consistency >= 40:
        tracking_score = 10
    else:
        tracking_score = 5
    score += tracking_score
    factors.append({'factor': 'Expense Tracking', 'score': tracking_score, 'max': 20, 'value': f'{tracking_consistency:.1f}%'})
    
    # Factor 4: Diverse Spending (15 points)
    category_count = db.query(func.count(func.distinct(Expense.category))).filter(
        and_(
            Expense.user_id == current_user.id,
            Expense.date >= current_month
        )
    ).scalar() or 0
    
    if category_count >= 6:
        diversity_score = 15
    elif category_count >= 4:
        diversity_score = 10
    elif category_count >= 2:
        diversity_score = 5
    else:
        diversity_score = 0
    score += diversity_score
    factors.append({'factor': 'Spending Diversity', 'score': diversity_score, 'max': 15, 'value': f'{category_count} categories'})
    
    # Factor 5: Recommendation Implementation (10 points)
    total_recommendations = db.query(func.count(Recommendation.id)).filter(
        Recommendation.user_id == current_user.id
    ).scalar()
    
    implemented_recommendations = db.query(func.count(Recommendation.id)).filter(
        and_(
            Recommendation.user_id == current_user.id,
            Recommendation.is_implemented == True
        )
    ).scalar()
    
    if total_recommendations > 0:
        implementation_rate = (implemented_recommendations / total_recommendations) * 100
        if implementation_rate >= 80:
            implementation_score = 10
        elif implementation_rate >= 50:
            implementation_score = 7
        elif implementation_rate >= 25:
            implementation_score = 5
        else:
            implementation_score = 2
    else:
        implementation_score = 5  # Neutral score if no recommendations yet
    
    score += implementation_score
    factors.append({'factor': 'Goal Achievement', 'score': implementation_score, 'max': 10, 'value': f'{implementation_rate:.1f}%' if total_recommendations > 0 else 'N/A'})
    
    # Determine health level
    if score >= 80:
        health_level = 'Excellent'
        health_color = 'green'
    elif score >= 60:
        health_level = 'Good'
        health_color = 'blue'
    elif score >= 40:
        health_level = 'Fair'
        health_color = 'yellow'
    else:
        health_level = 'Needs Improvement'
        health_color = 'red'
    
    return {
        'overall_score': score,
        'max_score': max_score,
        'percentage': round((score / max_score) * 100, 1),
        'health_level': health_level,
        'health_color': health_color,
        'factors': factors
    }

async def _calculate_budget_adherence(user_id: int, db: Session) -> float:
    """Calculate budget adherence percentage."""
    current_time = datetime.utcnow()
    
    # Get active budgets
    budgets = db.query(Budget).filter(
        and_(
            Budget.user_id == user_id,
            Budget.is_active == True,
            Budget.end_date >= current_time
        )
    ).all()
    
    if not budgets:
        return 100.0  # Perfect score if no budgets set
    
    adherence_scores = []
    
    for budget in budgets:
        # Calculate spending for this budget
        spending = db.query(func.sum(Expense.amount)).filter(
            and_(
                Expense.user_id == user_id,
                Expense.category == budget.category,
                Expense.date >= budget.start_date,
                Expense.date <= budget.end_date
            )
        ).scalar() or 0
        
        # Calculate adherence (100% if under budget, decreasing as overspending increases)
        if spending <= budget.amount_limit:
            adherence_scores.append(100.0)
        else:
            overspend_ratio = spending / budget.amount_limit
            adherence = max(0, 100 - ((overspend_ratio - 1) * 50))  # Decrease by 50 points per 100% overspend
            adherence_scores.append(adherence)
    
    return sum(adherence_scores) / len(adherence_scores) if adherence_scores else 100.0
