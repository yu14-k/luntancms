from pydantic import BaseModel, Field


class CategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)


class CategoryOut(BaseModel):
    id: int
    name: str
    description: str

    model_config = {"from_attributes": True}
