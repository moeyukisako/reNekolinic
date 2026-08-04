from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_operator, get_database_session
from app.api.errors import request_id_for
from app.api.schemas.prescription_schemas import DispensePrescriptionResponse
from app.application.services.dispense_service import DispensePrescriptionService
from app.infrastructure.repositories.sqla_inventory_repo import SqlAlchemyInventoryRepository
from app.infrastructure.repositories.sqla_prescription_repo import SqlAlchemyPrescriptionRepository

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


@router.post("/{prescription_id}/dispense", response_model=DispensePrescriptionResponse, status_code=status.HTTP_200_OK)
def dispense_prescription(
    prescription_id: UUID,
    request: Request,
    operator = Depends(get_current_operator),
    session: Session = Depends(get_database_session),
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=100),
) -> DispensePrescriptionResponse:
    request_id = request_id_for(request)
    service = DispensePrescriptionService(
        session,
        prescriptions=SqlAlchemyPrescriptionRepository(session),
        inventory=SqlAlchemyInventoryRepository(session),
    )
    result = service.execute(
        prescription_id=prescription_id, operator_id=operator.id, request_id=request_id, idempotency_key=idempotency_key
    )

    return DispensePrescriptionResponse(
        prescription_id=result.prescription_id,
        dispensed_item_count=result.dispensed_item_count,
    )




