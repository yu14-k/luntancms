from datetime import datetime

from pydantic import BaseModel, Field


class PostCreate(BaseModel):
    content: str = Field(min_length=1)


class PostOut(BaseModel):
    id: int
    content: str
    thread_id: int
    author_id: int
    created_at: datetime

    model_config = {"from_attributes": True}
