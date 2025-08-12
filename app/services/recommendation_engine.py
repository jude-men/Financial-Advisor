from typing import List, Dict, Tuple
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, extract
import pandas as pd
import numpy as np
from app.models import User, Expense, Budget, Recommendation, ExpenseCategory, RecommendationType

class FinancialRecommendationEngine:
    """Intelligent financial recommendation engine."""
    
    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user
        self.current_month = datetime.utcnow().replace(day=1)
        
    def generate_all_recommendations(self) -> List[Dict]:
        """Generate comprehensive financial recommendations."""
        recommendations = []
        
        # Generate different types of recommendations
        recommendations.extend(self._analyze_spending_patterns())
        recommendations.extend(self._analyze_budget_optimization())
        recommendations.extend(self._analyze_savings_opportunities())
        recommendations.extend(self._analyze_salary_management())
        recommendations.extend(self._detect_unusual_spending())
        
        # Sort by priority and potential savings
        recommendations.sort(key=lambda x: (x.get('priority', 1), x.get('potential_savings', 0)), reverse=True)
        
        return recommendations
    
    def _get_monthly_expenses(self, months_back: int = 3) -> pd.DataFrame:
        """Get expense data for analysis."""
        start_date = self.current_month - timedelta(days=30 * months_back)
        
        expenses = self.db.query(Expense).filter(
            and_(
                Expense.user_id == self.user.id,
                Expense.date >= start_date
            )
        ).all()
        
        if not expenses:
            return pd.DataFrame()
        
        data = []
        for expense in expenses:
            data.append({
                'amount': expense.amount,
                'category': expense.category.value,
                'date': expense.date,
                'month': expense.date.strftime('%Y-%m')
            })
        
        return pd.DataFrame(data)
    
    def _analyze_spending_patterns(self) -> List[Dict]:
        """Analyze spending patterns and suggest optimizations."""
        recommendations = []
        df = self._get_monthly_expenses()
        
        if df.empty:
            return recommendations
        
        # Analyze category spending
        category_spending = df.groupby('category')['amount'].agg(['sum', 'mean', 'count']).reset_index()
        category_spending = category_spending.sort_values('sum', ascending=False)
        
        total_spending = category_spending['sum'].sum()
        
        for _, row in category_spending.head(3).iterrows():
            category = row['category']
            amount = row['sum']
            percentage = (amount / total_spending) * 100
            
            if percentage > 30:  # High spending category
                recommendations.append({
                    'type': RecommendationType.SPENDING,
                    'title': f'High Spending Alert: {category.title()}',
                    'description': f'You\'ve spent ${amount:.2f} ({percentage:.1f}% of total) on {category}. '
                                 f'Consider setting a budget or finding ways to reduce this expense.',
                    'priority': 3 if percentage > 50 else 2,
                    'potential_savings': amount * 0.15,  # Assume 15% potential reduction
                    'category': category
                })
        
        # Analyze monthly trends
        monthly_spending = df.groupby('month')['amount'].sum()
        if len(monthly_spending) >= 2:
            trend = monthly_spending.pct_change().iloc[-1]
            if trend > 0.2:  # 20% increase
                recommendations.append({
                    'type': RecommendationType.SPENDING,
                    'title': 'Spending Increase Alert',
                    'description': f'Your spending has increased by {trend*100:.1f}% this month. '
                                 f'Review your expenses and consider adjusting your budget.',
                    'priority': 2,
                    'potential_savings': monthly_spending.iloc[-1] * 0.1
                })
        
        return recommendations
    
    def _analyze_budget_optimization(self) -> List[Dict]:
        """Analyze budget performance and suggest optimizations."""
        recommendations = []
        
        # Get active budgets
        active_budgets = self.db.query(Budget).filter(
            and_(
                Budget.user_id == self.user.id,
                Budget.is_active == True,
                Budget.end_date >= datetime.utcnow()
            )
        ).all()
        
        for budget in active_budgets:
            # Calculate current spending
            spending = self.db.query(func.sum(Expense.amount)).filter(
                and_(
                    Expense.user_id == self.user.id,
                    Expense.category == budget.category,
                    Expense.date >= budget.start_date,
                    Expense.date <= budget.end_date
                )
            ).scalar() or 0
            
            percentage_used = (spending / budget.amount_limit) * 100 if budget.amount_limit > 0 else 0
            
            if percentage_used > 90:
                recommendations.append({
                    'type': RecommendationType.BUDGET,
                    'title': f'Budget Alert: {budget.category.value.title()}',
                    'description': f'You\'ve used {percentage_used:.1f}% of your {budget.category.value} budget. '
                                 f'Consider reducing spending or adjusting your budget limit.',
                    'priority': 3,
                    'category': budget.category.value
                })
            elif percentage_used < 50 and spending > 0:
                # Under-utilized budget
                excess = budget.amount_limit - spending
                recommendations.append({
                    'type': RecommendationType.BUDGET,
                    'title': f'Budget Optimization: {budget.category.value.title()}',
                    'description': f'You\'re only using {percentage_used:.1f}% of your {budget.category.value} budget. '
                                 f'You could reduce this budget by ${excess:.2f} and allocate it elsewhere.',
                    'priority': 1,
                    'potential_savings': excess,
                    'category': budget.category.value
                })
        
        # Suggest missing budgets
        categories_with_spending = self.db.query(Expense.category).filter(
            and_(
                Expense.user_id == self.user.id,
                Expense.date >= self.current_month
            )
        ).distinct().all()
        
        categories_with_budgets = [b.category for b in active_budgets]
        
        for category_tuple in categories_with_spending:
            category = category_tuple[0]
            if category not in categories_with_budgets:
                # Calculate average monthly spending for this category
                avg_spending = self.db.query(func.avg(
                    func.sum(Expense.amount)
                )).filter(
                    and_(
                        Expense.user_id == self.user.id,
                        Expense.category == category
                    )
                ).group_by(
                    extract('year', Expense.date),
                    extract('month', Expense.date)
                ).scalar() or 0
                
                if avg_spending > 0:
                    recommendations.append({
                        'type': RecommendationType.BUDGET,
                        'title': f'Create Budget: {category.value.title()}',
                        'description': f'You spend an average of ${avg_spending:.2f} monthly on {category.value}. '
                                     f'Setting a budget can help you control this expense.',
                        'priority': 1,
                        'suggested_budget': avg_spending * 1.1,  # 10% buffer
                        'category': category.value
                    })
        
        return recommendations
    
    def _analyze_savings_opportunities(self) -> List[Dict]:
        """Identify potential savings opportunities."""
        recommendations = []
        
        # Calculate savings rate
        monthly_expenses = self.db.query(func.sum(Expense.amount)).filter(
            and_(
                Expense.user_id == self.user.id,
                extract('year', Expense.date) == datetime.utcnow().year,
                extract('month', Expense.date) == datetime.utcnow().month
            )
        ).scalar() or 0
        
        if self.user.monthly_salary > 0:
            savings_rate = ((self.user.monthly_salary - monthly_expenses) / self.user.monthly_salary) * 100
            
            if savings_rate < 10:
                recommendations.append({
                    'type': RecommendationType.SAVING,
                    'title': 'Low Savings Rate Alert',
                    'description': f'Your current savings rate is {savings_rate:.1f}%. '
                                 f'Financial experts recommend saving at least 10-20% of income. '
                                 f'Consider reducing expenses or finding additional income sources.',
                    'priority': 3,
                    'target_savings': self.user.monthly_salary * 0.15,
                    'current_savings': self.user.monthly_salary - monthly_expenses
                })
            elif savings_rate > 30:
                recommendations.append({
                    'type': RecommendationType.INVESTMENT,
                    'title': 'Investment Opportunity',
                    'description': f'Great job! Your savings rate is {savings_rate:.1f}%. '
                                 f'Consider investing your excess savings for better returns.',
                    'priority': 1,
                    'potential_investment': (self.user.monthly_salary - monthly_expenses) * 0.5
                })
        
        # Analyze recurring expenses
        recurring_expenses = self.db.query(Expense).filter(
            and_(
                Expense.user_id == self.user.id,
                Expense.is_recurring == True
            )
        ).all()
        
        if recurring_expenses:
            total_recurring = sum(exp.amount for exp in recurring_expenses)
            recommendations.append({
                'type': RecommendationType.SAVING,
                'title': 'Review Recurring Expenses',
                'description': f'You have ${total_recurring:.2f} in recurring expenses. '
                             f'Review these regularly to ensure they\'re still necessary.',
                'priority': 1,
                'recurring_total': total_recurring
            })
        
        return recommendations
    
    def _analyze_salary_management(self) -> List[Dict]:
        """Provide salary and income management recommendations."""
        recommendations = []
        
        if self.user.monthly_salary <= 0:
            recommendations.append({
                'type': RecommendationType.BUDGET,
                'title': 'Add Your Salary Information',
                'description': 'Adding your monthly salary will help us provide better '
                             'budgeting and savings recommendations.',
                'priority': 2
            })
            return recommendations
        
        # Calculate expense-to-income ratio
        monthly_expenses = self.db.query(func.sum(Expense.amount)).filter(
            and_(
                Expense.user_id == self.user.id,
                extract('year', Expense.date) == datetime.utcnow().year,
                extract('month', Expense.date) == datetime.utcnow().month
            )
        ).scalar() or 0
        
        expense_ratio = (monthly_expenses / self.user.monthly_salary) * 100
        
        if expense_ratio > 80:
            recommendations.append({
                'type': RecommendationType.BUDGET,
                'title': 'High Expense-to-Income Ratio',
                'description': f'You\'re spending {expense_ratio:.1f}% of your income. '
                             f'This leaves little room for savings and emergencies. '
                             f'Consider reducing expenses or increasing income.',
                'priority': 3,
                'current_ratio': expense_ratio
            })
        
        # Suggest emergency fund if savings are low
        current_savings = self.user.monthly_salary - monthly_expenses
        emergency_fund_target = self.user.monthly_salary * 3  # 3 months of salary
        
        if current_savings < emergency_fund_target * 0.1:  # Less than 10% of target
            recommendations.append({
                'type': RecommendationType.SAVING,
                'title': 'Build Emergency Fund',
                'description': f'Aim to save 3-6 months of expenses (${emergency_fund_target:.2f}) '
                             f'for emergencies. Start with small, regular contributions.',
                'priority': 2,
                'target_amount': emergency_fund_target,
                'monthly_target': emergency_fund_target / 12
            })
        
        return recommendations
    
    def _detect_unusual_spending(self) -> List[Dict]:
        """Detect unusual spending patterns."""
        recommendations = []
        df = self._get_monthly_expenses(6)  # Look at 6 months of data
        
        if df.empty or len(df) < 10:  # Need sufficient data
            return recommendations
        
        # Detect spending spikes
        df['month_year'] = df['date'].dt.to_period('M')
        monthly_totals = df.groupby('month_year')['amount'].sum()
        
        if len(monthly_totals) >= 3:
            mean_spending = monthly_totals.mean()
            std_spending = monthly_totals.std()
            current_month_spending = monthly_totals.iloc[-1]
            
            if current_month_spending > mean_spending + (2 * std_spending):
                recommendations.append({
                    'type': RecommendationType.SPENDING,
                    'title': 'Unusual Spending Detected',
                    'description': f'This month\'s spending (${current_month_spending:.2f}) is unusually high '
                                 f'compared to your average (${mean_spending:.2f}). '
                                 f'Review your recent expenses.',
                    'priority': 2,
                    'difference': current_month_spending - mean_spending
                })
        
        # Detect large single transactions
        large_transactions = df[df['amount'] > df['amount'].quantile(0.95)]
        if not large_transactions.empty:
            recent_large = large_transactions[
                large_transactions['date'] >= datetime.utcnow() - timedelta(days=7)
            ]
            
            if not recent_large.empty:
                total_large = recent_large['amount'].sum()
                recommendations.append({
                    'type': RecommendationType.SPENDING,
                    'title': 'Recent Large Expenses',
                    'description': f'You\'ve had ${total_large:.2f} in large expenses this week. '
                                 f'Make sure these align with your budget and financial goals.',
                    'priority': 1,
                    'amount': total_large
                })
        
        return recommendations
    
    def save_recommendations(self, recommendations: List[Dict]) -> List[Recommendation]:
        """Save recommendations to database."""
        saved_recommendations = []
        
        for rec_data in recommendations:
            # Check if similar recommendation already exists
            existing = self.db.query(Recommendation).filter(
                and_(
                    Recommendation.user_id == self.user.id,
                    Recommendation.title == rec_data['title'],
                    Recommendation.is_read == False
                )
            ).first()
            
            if not existing:
                recommendation = Recommendation(
                    user_id=self.user.id,
                    type=rec_data['type'],
                    title=rec_data['title'],
                    description=rec_data['description'],
                    priority=rec_data.get('priority', 1),
                    potential_savings=rec_data.get('potential_savings')
                )
                self.db.add(recommendation)
                saved_recommendations.append(recommendation)
        
        self.db.commit()
        return saved_recommendations
