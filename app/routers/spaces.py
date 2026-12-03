from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.document import Document
from app.models.space import Space
from app.schemas import SpaceCreate, SpaceOut

router = APIRouter(prefix="/spaces", tags=["spaces"])


@router.post("", response_model=SpaceOut, status_code=201)
def create_space(payload: SpaceCreate, db: Session = Depends(get_db)):
    space = Space(name=payload.name)
    db.add(space)
    db.commit()
    db.refresh(space)
    return space


@router.get("", response_model=list[SpaceOut])
def list_spaces(db: Session = Depends(get_db)):
    return db.query(Space).order_by(Space.created_at.desc()).all()


@router.get("/{space_id}", response_model=SpaceOut)
def get_space(space_id: int, db: Session = Depends(get_db)):
    space = db.get(Space, space_id)
    if space is None:
        raise HTTPException(status_code=404, detail="space not found")
    return space


@router.delete("/{space_id}", status_code=204)
def delete_space(space_id: int, db: Session = Depends(get_db)):
    space = db.get(Space, space_id)
    if space is None:
        raise HTTPException(status_code=404, detail="space not found")

    has_documents = db.query(Document).filter(Document.space_id == space_id).first()
    if has_documents is not None:
        raise HTTPException(status_code=409, detail="space still has documents")

    db.delete(space)
    db.commit()
