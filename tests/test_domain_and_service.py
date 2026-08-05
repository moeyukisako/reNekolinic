from datetime import date, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.application.services.dispense_service import DispensePrescriptionService, DispenseResult
from app.domain.exceptions import EmptyPrescriptionError, InvalidStateTransitionError, OutOfStockError
from app.domain.prescriptions import PrescriptionStatus, assert_prescription_transition
from app.domain.repositories.inventory_repo import BatchAllocation
from app.domain.repositories.prescription_repo import PrescriptionForDispense, PrescriptionLine
from app.infrastructure.database.models import AuditLog, Drug, InventoryBatch, InventoryTransaction, User
from app.infrastructure.repositories.sqla_inventory_repo import SqlAlchemyInventoryRepository



class FakeSession:
    def __init__(self) -> None:
        self.committed = False
        self.rolled_back = False

    def begin(self):
        session = self

        class Transaction:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                session.rolled_back = exc_type is not None
                session.committed = exc_type is None
                return False

        return Transaction()

    def execute(self, statement, params=None):
        if "idempotency_keys" in str(statement):
            class Result:
                rowcount = 1

                def mappings(self):
                    return self

                def first(self):
                    return None

            return Result()
        return None


class ReplaySession(FakeSession):
    def execute(self, statement, params=None):
        if "idempotency_keys" in str(statement):
            class Result:
                rowcount = 0

                def mappings(self):
                    return self

                def first(self):
                    return {"prescription_id": 10, "operator_id": 7, "dispensed_item_count": 2}

            return Result()
        return None


class FakePrescriptionRepository:
    def __init__(self, prescription):
        self.prescription = prescription
        self.marked = False

    def get_for_dispense(self, prescription_id):
        return self.prescription

    def mark_dispensed(self, prescription_id):
        self.marked = True


class FakeInventoryRepository:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def dispense_fefo(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise OutOfStockError("not enough stock")
        return (BatchAllocation(batch_id=1, quantity_min_unit=kwargs["quantity_min_unit"]),)


def paid_prescription(items=()):
    return PrescriptionForDispense(
        id=10,
        status=PrescriptionStatus.PAID,
        items=tuple(items),
    )


def test_domain_rejects_illegal_transition():
    with pytest.raises(InvalidStateTransitionError):
        assert_prescription_transition(PrescriptionStatus.DRAFT, PrescriptionStatus.DISPENSED)


def test_dispense_marks_prescription_without_owning_the_transaction():
    session = FakeSession()
    prescriptions = FakePrescriptionRepository(paid_prescription([PrescriptionLine(1, 2, 3)]))
    inventory = FakeInventoryRepository()

    result = DispensePrescriptionService(session, prescriptions, inventory).execute(
        prescription_id=10, operator_id=7
    )

    assert result.dispensed_item_count == 1
    assert session.committed is False
    assert prescriptions.marked is True
    assert len(inventory.calls) == 1


def test_dispense_propagates_inventory_failure_to_the_transaction_owner():
    session = FakeSession()
    prescriptions = FakePrescriptionRepository(paid_prescription([PrescriptionLine(1, 2, 3)]))

    with pytest.raises(OutOfStockError):
        DispensePrescriptionService(session, prescriptions, FakeInventoryRepository(fail=True)).execute(
            prescription_id=10, operator_id=7
        )

    assert session.rolled_back is False
    assert prescriptions.marked is False


def test_empty_prescription_is_rejected():
    session = FakeSession()
    with pytest.raises(EmptyPrescriptionError):
        DispensePrescriptionService(
            session,
            FakePrescriptionRepository(paid_prescription()),
            FakeInventoryRepository(),
        ).execute(prescription_id=10, operator_id=7)

    assert session.rolled_back is False


def test_dispense_requires_no_idempotency_key_for_application_service_compatibility():
    session = FakeSession()
    prescriptions = FakePrescriptionRepository(paid_prescription([PrescriptionLine(1, 1, 3)]))
    result = DispensePrescriptionService(session, prescriptions, FakeInventoryRepository()).execute(
        prescription_id=10, operator_id=7
    )
    assert result.prescription_id == 10


def test_dispense_replays_idempotent_result_without_touching_inventory():
    session = ReplaySession()
    prescriptions = FakePrescriptionRepository(paid_prescription([PrescriptionLine(1, 1, 3)]))
    inventory = FakeInventoryRepository()

    result = DispensePrescriptionService(session, prescriptions, inventory).execute(
        prescription_id=10, operator_id=7, idempotency_key="dispense-1"
    )

    assert result == DispenseResult(prescription_id=10, dispensed_item_count=2)
    assert inventory.calls == []
    assert prescriptions.marked is False


@pytest.mark.postgres
def test_postgres_dispense_out_of_stock_rolls_back_all_mutations(postgres_database_url):
    engine = create_engine(postgres_database_url)
    with Session(engine) as session:
        operator = User(username=f"rollback-{uuid4().hex[:12]}", password_hash="test", real_name="Rollback Nurse", role="nurse")
        session.add(operator)
        session.flush()
        drug = Drug(
            generic_name=f"Rollback drug {uuid4().hex}", manufacturer_name="Test", dosage_form="tablet",
            package_unit="box", min_unit="tablet", package_size=10, specification="10mg",
        )
        session.add(drug)
        session.flush()
        batch = InventoryBatch(drug_id=drug.id, batch_number="R", expire_date=date.today() + timedelta(days=30), available_quantity_min=2, purchase_price=1, retail_price=2)
        session.add(batch)
        session.commit()
        batch_id = batch.id
        drug_id = drug.id
        operator_id = operator.id
        item_id = uuid4()
        prescription = PrescriptionForDispense(
            id=uuid4(), status=PrescriptionStatus.PAID,
            items=(PrescriptionLine(item_id, drug_id, 5),),
        )
        prescriptions = FakePrescriptionRepository(prescription)
        with pytest.raises(OutOfStockError):
            DispensePrescriptionService(
                session,
                prescriptions,
                SqlAlchemyInventoryRepository(session),
            ).execute(prescription_id=prescription.id, operator_id=operator_id)
        session.rollback()
        assert prescriptions.marked is False

    with Session(engine) as verification:
        assert verification.get(InventoryBatch, batch_id).available_quantity_min == 2
        assert verification.scalar(
            select(InventoryTransaction).where(InventoryTransaction.source_id == item_id)
        ) is None


@pytest.mark.postgres
def test_postgres_fefo_allocates_earliest_expiry_first(postgres_database_url):
    url = postgres_database_url
    engine = create_engine(url)
    with Session(engine) as session, session.begin():
        operator = User(username=f"fefo-{uuid4().hex[:12]}", password_hash="test", real_name="Test Nurse", role="nurse")
        session.add(operator)
        session.flush()
        drug = Drug(
            generic_name=f"FEFO test {uuid4().hex}", manufacturer_name="Test", dosage_form="tablet",
            package_unit="box", min_unit="tablet", package_size=10, specification="10mg",
        )
        session.add(drug)
        session.flush()
        first = InventoryBatch(drug_id=drug.id, batch_number="A", expire_date=date.today() + timedelta(days=5), available_quantity_min=3, purchase_price=1, retail_price=2)
        second = InventoryBatch(drug_id=drug.id, batch_number="B", expire_date=date.today() + timedelta(days=20), available_quantity_min=5, purchase_price=1, retail_price=2)
        session.add_all([first, second])
        session.flush()
        source_id = uuid4()
        allocations = SqlAlchemyInventoryRepository(session).dispense_fefo(
            drug_id=drug.id,
            quantity_min_unit=6,
            source_id=source_id,
            operator_id=operator.id,
        )
        assert [(a.batch_id, a.quantity_min_unit) for a in allocations] == [(first.id, 3), (second.id, 3)]
        assert session.scalar(select(InventoryBatch.available_quantity_min).where(InventoryBatch.id == first.id)) == 0
        assert session.scalar(select(InventoryBatch.available_quantity_min).where(InventoryBatch.id == second.id)) == 2
        assert session.scalars(
            select(InventoryTransaction.quantity_delta_min_unit)
            .where(InventoryTransaction.source_id == source_id)
            .order_by(InventoryTransaction.id)
        ).all() == [-3, -3]


@pytest.mark.postgres
def test_postgres_audit_trigger_records_changes_with_operator_context(postgres_database_url):
    engine = create_engine(postgres_database_url)
    with Session(engine) as session, session.begin():
        operator = User(
            username=f"audit-{uuid4().hex[:12]}",
            password_hash="test",
            real_name="Audit User",
            role="admin",
        )
        session.add(operator)
        session.flush()
        session.execute(
            text("SELECT set_config('application.current_operator_id', :operator_id, true)"),
            {"operator_id": str(operator.id)},
        )
        session.execute(
            text("SELECT set_config('application.request_id', :request_id, true)"),
            {"request_id": str(uuid4())},
        )
        operator.real_name = "Audited User"
        session.flush()
        audit = session.scalar(
            select(AuditLog)
            .where(AuditLog.table_name == "users", AuditLog.record_id == operator.id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        )
        assert audit is not None
        assert audit.action == "UPDATE"
        assert audit.operator_id == operator.id
