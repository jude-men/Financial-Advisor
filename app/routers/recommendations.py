from typing import List
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from app.database import get_db
from app.auth import get_current_active_user
from app.models import User, Recommendation
from app.schemas import (
    Recommendation as RecommendationSchema,
    RecommendationUpdate
)
from app.services.recommendation_engine import FinancialRecommendationEngine

router = APIRouter()

@router.get("/", response_model=List[RecommendationSchema])
async def get_recommendations(
    unread_only: bool = False,
    limit: int = 20,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's financial recommendations."""
    query = db.query(Recommendation).filter(Recommendation.user_id == current_user.id)
    
    if unread_only:
        query = query.filter(Recommendation.is_read == False)
    
    recommendations = query.order_by(
        Recommendation.priority.desc(),
        Recommendation.created_at.desc()
    ).limit(limit).all()
    
    return recommendations

@router.post("/generate")
async def generate_recommendations(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Generate new financial recommendations."""
    def generate_and_save():
        # Create recommendation engine
        engine = FinancialRecommendationEngine(db, current_user)
        
        # Generate recommendations
        recommendations = engine.generate_all_recommendations()
        
        # Save to database
        saved_recommendations = engine.save_recommendations(recommendations)
        
        return len(saved_recommendations)
    
    # Run in background for better performance
    background_tasks.add_task(generate_and_save)
    
    return {"message": "Recommendations generation started", "status": "processing"}

@router.get("/generate-now", response_model=List[RecommendationSchema])
async def generate_recommendations_now(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Generate recommendations immediately and return them."""
    # Create recommendation engine
    engine = FinancialRecommendationEngine(db, current_user)
    
    # Generate recommendations
    recommendations_data = engine.generate_all_recommendations()
    
    # Save to database
    saved_recommendations = engine.save_recommendations(recommendations_data)
    
    return saved_recommendations

@router.put("/{recommendation_id}", response_model=RecommendationSchema)
async def update_recommendation(
    recommendation_id: int,
    recommendation_update: RecommendationUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Update a recommendation (mark as read/implemented)."""
    recommendation = db.query(Recommendation).filter(
        and_(
            Recommendation.id == recommendation_id,
            Recommendation.user_id == current_user.id
        )
    ).first()
    
    if not recommendation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recommendation not found"
        )
    
    # Update recommendation fields
    update_data = recommendation_update.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(recommendation, field, value)
    
    db.commit()
    db.refresh(recommendation)
    return recommendation

@router.delete("/{recommendation_id}")
async def delete_recommendation(
    recommendation_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Delete a recommendation."""
    recommendation = db.query(Recommendation).filter(
        and_(
            Recommendation.id == recommendation_id,
            Recommendation.user_id == current_user.id
        )
    ).first()
    
    if not recommendation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recommendation not found"
        )
    
    db.delete(recommendation)
    db.commit()
    return {"message": "Recommendation deleted successfully"}

@router.post("/{recommendation_id}/mark-read")
async def mark_recommendation_read(
    recommendation_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Mark a recommendation as read."""
    recommendation = db.query(Recommendation).filter(
        and_(
            Recommendation.id == recommendation_id,
            Recommendation.user_id == current_user.id
        )
    ).first()
    
    if not recommendation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recommendation not found"
        )
    
    recommendation.is_read = True
    db.commit()
    return {"message": "Recommendation marked as read"}

@router.post("/{recommendation_id}/mark-implemented")
async def mark_recommendation_implemented(
    recommendation_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Mark a recommendation as implemented."""
    recommendation = db.query(Recommendation).filter(
        and_(
            Recommendation.id == recommendation_id,
            Recommendation.user_id == current_user.id
        )
    ).first()
    
    if not recommendation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recommendation not found"
        )
    
    recommendation.is_implemented = True
    recommendation.is_read = True  # Auto-mark as read when implemented
    db.commit()
    return {"message": "Recommendation marked as implemented"}

@router.get("/stats")
async def get_recommendation_stats(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get recommendation statistics."""
    total_recommendations = db.query(func.count(Recommendation.id)).filter(
        Recommendation.user_id == current_user.id
    ).scalar()
    
    unread_recommendations = db.query(func.count(Recommendation.id)).filter(
        and_(
            Recommendation.user_id == current_user.id,
            Recommendation.is_read == False
        )
    ).scalar()
    
    implemented_recommendations = db.query(func.count(Recommendation.id)).filter(
        and_(
            Recommendation.user_id == current_user.id,
            Recommendation.is_implemented == True
        )
    ).scalar()
    
    total_potential_savings = db.query(func.sum(Recommendation.potential_savings)).filter(
        and_(
            Recommendation.user_id == current_user.id,
            Recommendation.is_implemented == False,
            Recommendation.potential_savings.isnot(None)
        )
    ).scalar() or 0
    
    return {
        "total_recommendations": total_recommendations,
        "unread_recommendations": unread_recommendations,
        "implemented_recommendations": implemented_recommendations,
        "implementation_rate": (implemented_recommendations / total_recommendations * 100) if total_recommendations > 0 else 0,
        "total_potential_savings": total_potential_savings
    }
