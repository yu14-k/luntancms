from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.category import Category
from app.models.thread import Thread
from app.models.user import User
from app.routers.auth import get_current_user
from app.schemas.thread import ThreadCreate, ThreadOut

router = APIRouter(prefix="/threads", tags=["threads"])


@router.post("", response_model=ThreadOut)
def create_thread(
    payload: ThreadCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    category = db.query(Category).filter(Category.id == payload.category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="分类不存在")

    thread = Thread(
        title=payload.title,
        content=payload.content,
        category_id=payload.category_id,
        author_id=current_user.id,
    )
    db.add(thread)
    db.commit()
    db.refresh(thread)
    return thread


@router.get("", response_model=list[ThreadOut])
def list_threads(db: Session = Depends(get_db)):
    return db.query(Thread).order_by(Thread.id.desc()).all()


@router.get("/{thread_id}", response_model=ThreadOut)
def get_thread(thread_id: int, db: Session = Depends(get_db)):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="主题不存在")
    return thread


@router.delete("/{thread_id}")
def delete_thread(
    thread_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="主题不存在")

    if thread.author_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="无权限删除")

    db.delete(thread)
    db.commit()
    return {"message": "主题已删除"}
