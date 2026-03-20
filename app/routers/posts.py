from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.post import Post
from app.models.thread import Thread
from app.models.user import User
from app.routers.auth import get_current_user
from app.schemas.post import PostCreate, PostOut

router = APIRouter(prefix="/threads/{thread_id}/posts", tags=["posts"])


@router.post("", response_model=PostOut)
def create_post(
    thread_id: int,
    payload: PostCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="主题不存在")

    post = Post(content=payload.content, thread_id=thread_id, author_id=current_user.id)
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


@router.get("", response_model=list[PostOut])
def list_posts(thread_id: int, db: Session = Depends(get_db)):
    return db.query(Post).filter(Post.thread_id == thread_id).order_by(Post.id.asc()).all()
