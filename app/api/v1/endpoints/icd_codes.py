from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.icd_schemas import IcdCodeResponse
from app.domain.access import PERM_ICD_READ
from app.infrastructure.database.models import IcdCode

router = APIRouter(prefix="/icd-codes", tags=["icd"])


@router.get("", response_model=list[IcdCodeResponse])
def search_icd_codes(
    search: str = Query(default="", max_length=100),
    limit: int = Query(default=20, ge=1, le=20),
    session: Session = Depends(get_database_session),
    _user=Depends(require_permission(PERM_ICD_READ)),
) -> list[IcdCodeResponse]:
    """Search the authoritative catalogue; clients cannot invent disease names."""
    query = select(IcdCode).where(IcdCode.is_active.is_(True))
    term = search.strip()
    if term:
        pattern = f"%{term}%"
        search_vector = func.to_tsvector("simple", func.lower(IcdCode.disease_name + " " + IcdCode.pinyin_name + " " + IcdCode.pinyin_code))
        query = query.where(or_(IcdCode.code.ilike(pattern), IcdCode.disease_name.ilike(pattern), IcdCode.pinyin_name.ilike(pattern), IcdCode.pinyin_code.ilike(pattern), search_vector.op("@@")(func.plainto_tsquery("simple", term))))
    rows = session.scalars(query.order_by(IcdCode.code).limit(limit)).all()
    return [IcdCodeResponse.model_validate(row) for row in rows]


@router.get("/{code}", response_model=IcdCodeResponse)
def get_icd_code(code: str, session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_ICD_READ))) -> IcdCodeResponse:
    from app.domain.exceptions import ResourceNotFoundError
    row = session.get(IcdCode, code.upper())
    if row is None or not row.is_active:
        raise ResourceNotFoundError("ICD code does not exist.")
    return IcdCodeResponse.model_validate(row)
