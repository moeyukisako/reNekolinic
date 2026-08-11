from pydantic import BaseModel, Field, model_validator

from app.api.schemas.prescription_schemas import PrescriptionItemCreateRequest


class RetailOrderCreateRequest(BaseModel):
    items: list[PrescriptionItemCreateRequest] = Field(min_length=1)
    usage_summary: str | None = Field(default=None, max_length=1000)
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def reject_duplicate_drugs(self) -> "RetailOrderCreateRequest":
        drug_ids = [item.drug_id for item in self.items]
        if len(drug_ids) != len(set(drug_ids)):
            raise ValueError("A retail order cannot contain the same drug more than once.")
        # Retail sales are counter transactions, never grouped administrations.
        if any(item.role is not None or item.dose_per_admin is not None for item in self.items):
            raise ValueError("Retail orders cannot carry infusion grouping fields.")
        return self
