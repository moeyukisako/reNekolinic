from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text, UUID as SqlUUID
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.access import Role
from app.infrastructure.database.base import Base, MutableRecordMixin
from app.shared.ids import uuid7


class User(MutableRecordMixin, Base):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    real_name: Mapped[str] = mapped_column(String(50), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), nullable=False)
    permission_overrides: Mapped[list[str] | None] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("role IN ('doc', 'nurse', 'admin')", name="user_role_valid"),)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    user_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserPreference(Base):
    __tablename__ = "user_preferences"
    user_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    language: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'zh-CN'"))
    theme: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'light'"))
    table_density: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'middle'"))
    page_size: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("20"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"), onupdate=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        CheckConstraint("language IN ('zh-CN', 'en-US', 'ja-JP')", name="user_preference_language_valid"),
        CheckConstraint("theme IN ('light', 'dark')", name="user_preference_theme_valid"),
        CheckConstraint("table_density IN ('small', 'middle', 'large')", name="user_preference_density_valid"),
        CheckConstraint("page_size BETWEEN 10 AND 100", name="user_preference_page_size_valid"),
    )


class IcdCode(Base):
    """Authoritative ICD-10 catalogue used by medical-record snapshots."""
    __tablename__ = "icd_codes"
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    disease_name: Mapped[str] = mapped_column(String(500), nullable=False)
    pinyin_name: Mapped[str] = mapped_column(String(1000), nullable=False)
    pinyin_code: Mapped[str] = mapped_column(String(100), nullable=False)
    source_version: Mapped[str] = mapped_column(String(30), nullable=False)
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    __table_args__ = (
        Index("ix_icd_codes_code_btree", "code"),
        Index("ix_icd_codes_disease_name_btree", "disease_name"),
        Index("ix_icd_codes_pinyin_name_btree", "pinyin_name"),
    )


class Patient(MutableRecordMixin, Base):
    __tablename__ = "patients"
    name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    gender: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'UNKNOWN'"))
    phone: Mapped[str | None] = mapped_column(String(20), index=True)
    id_card: Mapped[str | None] = mapped_column(String(20), unique=True)
    # Age is required on a prescription, but a birth date is not always known (walk-in
    # patients, incomplete records). So `age` is the authoritative printable value and
    # is never null; when `birth_date` is known the API derives `age` from it on every
    # write, which keeps a stored age from silently going stale as the years pass.
    birth_date: Mapped[date | None] = mapped_column(Date)
    age: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_deleted: Mapped[bool] = mapped_column(server_default=text("false"), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    merged_into_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), index=True)
    __table_args__ = (
        CheckConstraint("gender IN ('UNKNOWN', 'MALE', 'FEMALE')", name="patient_gender_valid"),
        CheckConstraint("age >= 0 AND age < 200", name="patient_age_plausible"),
    )


class MedicalRecord(Base):
    __tablename__ = "medical_records"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    patient_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    author_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    chief_complaint: Mapped[str | None] = mapped_column(String(1000))
    diagnosis: Mapped[str | None] = mapped_column(String(2000))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    pulse: Mapped[int | None] = mapped_column(BigInteger)
    systolic_bp: Mapped[int | None] = mapped_column(BigInteger)
    diastolic_bp: Mapped[int | None] = mapped_column(BigInteger)
    current_history: Mapped[str | None] = mapped_column(String(4000))
    past_history: Mapped[str | None] = mapped_column(String(4000))
    medical_advice: Mapped[str | None] = mapped_column(String(4000))
    allergy_history: Mapped[str] = mapped_column(String(2000), nullable=False, server_default=text("'无已知过敏史'"))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class MedicalRecordDiagnosis(Base):
    __tablename__ = "medical_record_diagnoses"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    medical_record_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("medical_records.id", ondelete="RESTRICT"), nullable=False, index=True)
    sequence_no: Mapped[int] = mapped_column(BigInteger, nullable=False)
    icd_code: Mapped[str] = mapped_column(String(20), nullable=False)
    disease_name: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), nullable=False)
    __table_args__ = (UniqueConstraint("medical_record_id", "sequence_no", name="medical_record_diagnosis_order"),)


class MedicalRecordAddendum(Base):
    __tablename__ = "medical_record_addenda"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    medical_record_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("medical_records.id", ondelete="RESTRICT"), nullable=False, index=True)
    author_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    content: Mapped[str] = mapped_column(String(4000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class Drug(MutableRecordMixin, Base):
    __tablename__ = "drugs"
    generic_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    product_name: Mapped[str | None] = mapped_column(String(100))
    manufacturer_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    barcode: Mapped[str | None] = mapped_column(String(50), unique=True)
    pinyin_code: Mapped[str | None] = mapped_column(String(50), index=True)
    dosage_form: Mapped[str] = mapped_column(String(50), nullable=False)
    approval_number: Mapped[str | None] = mapped_column(String(100), index=True)
    package_unit: Mapped[str] = mapped_column(String(20), nullable=False)
    min_unit: Mapped[str] = mapped_column(String(20), nullable=False)
    package_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    specification: Mapped[str] = mapped_column(String(100), nullable=False)
    retail_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, server_default=text("0"))
    dispensing_category: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'OTC-GREEN'"))
    reimbursement_category: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'CLASS_C'"))
    # How the drug may be administered. NONE = not injectable (oral/external/inhaled).
    # SOLVENT = large-volume injection usable as an infusion carrier.
    # ADDITIVE = injectable that is added to a carrier or given IM/IV push.
    # Declared once per SKU so the prescription form never has to guess from text.
    injection_role: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'NONE'"))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), nullable=False)
    __table_args__ = (
        CheckConstraint("package_size > 0", name="drug_package_size_positive"),
        CheckConstraint("retail_price >= 0", name="drug_retail_price_nonnegative"),
        CheckConstraint("injection_role IN ('NONE', 'SOLVENT', 'ADDITIVE')", name="drug_injection_role_valid"),
        CheckConstraint("dispensing_category IN ('OTC-GREEN', 'OTC-RED', 'RX', 'RX-SPIRIT-1', 'RX-SPIRIT-2')", name="drug_dispensing_category_valid"),
        CheckConstraint("reimbursement_category IN ('CLASS_A', 'CLASS_B', 'CLASS_C')", name="drug_reimbursement_category_valid"),
        UniqueConstraint("generic_name", "manufacturer_name", "dosage_form", "specification", "package_unit", "min_unit", "package_size", name="drug_sku_identity"),
    )


class InventoryBatch(MutableRecordMixin, Base):
    __tablename__ = "inventory_batches"
    drug_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("drugs.id", ondelete="RESTRICT"), nullable=False)
    batch_number: Mapped[str] = mapped_column(String(50), nullable=False)
    expire_date: Mapped[date] = mapped_column(Date, nullable=False)
    available_quantity_min: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    reserved_quantity_min: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    __table_args__ = (
        UniqueConstraint("drug_id", "batch_number", "expire_date", name="batch_identity"),
        CheckConstraint("available_quantity_min >= 0", name="batch_available_quantity_nonnegative"),
        CheckConstraint("reserved_quantity_min >= 0", name="batch_reserved_quantity_nonnegative"),
        CheckConstraint("reserved_quantity_min <= available_quantity_min", name="batch_reserved_quantity_available"),
        CheckConstraint("purchase_price >= 0", name="batch_purchase_price_nonnegative"),
        Index("ix_inventory_batches_fefo", "drug_id", "expire_date"),
    )


class Prescription(MutableRecordMixin, Base):
    __tablename__ = "prescriptions"
    prescription_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    patient_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=True, index=True)
    medical_record_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("medical_records.id", ondelete="RESTRICT"), index=True)
    doctor_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, server_default=text("0"))
    diagnosed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    usage_summary: Mapped[str | None] = mapped_column(String(1000))
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    order_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PRESCRIPTION'"))
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    __table_args__ = (
        CheckConstraint("status IN ('DRAFT', 'CONFIRMED', 'PAID', 'DISPENSED', 'CANCELLED')", name="prescription_status_valid"),
        CheckConstraint("order_type IN ('PRESCRIPTION', 'RETAIL')", name="prescription_order_type_valid"),
        CheckConstraint("(order_type = 'PRESCRIPTION' AND patient_id IS NOT NULL) OR order_type = 'RETAIL'", name="prescription_order_binding_valid"),
    )


class PrescriptionGroup(MutableRecordMixin, Base):
    """One administration set inside a prescription: a single drug, or an infusion bottle."""

    __tablename__ = "prescription_groups"
    prescription_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, index=True)
    group_no: Mapped[int] = mapped_column(Integer, nullable=False)
    group_type: Mapped[str] = mapped_column(String(20), nullable=False)
    route: Mapped[str | None] = mapped_column(String(30))
    frequency: Mapped[str | None] = mapped_column(String(20))
    days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    drip_rate: Mapped[int | None] = mapped_column(Integer)
    group_note: Mapped[str | None] = mapped_column(String(255))
    __table_args__ = (
        UniqueConstraint("prescription_id", "group_no", name="prescription_group_no_unique"),
        CheckConstraint("group_type IN ('SINGLE', 'INFUSION')", name="prescription_group_type_valid"),
        CheckConstraint("group_no > 0", name="prescription_group_no_positive"),
        CheckConstraint("days > 0", name="prescription_group_days_positive"),
        CheckConstraint("drip_rate IS NULL OR drip_rate > 0", name="prescription_group_drip_rate_positive"),
    )


class PrescriptionItem(MutableRecordMixin, Base):
    __tablename__ = "prescription_items"
    prescription_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, index=True)
    group_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescription_groups.id", ondelete="RESTRICT"), nullable=True, index=True)
    drug_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("drugs.id", ondelete="RESTRICT"), nullable=False)
    quantity_min_unit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    role: Mapped[str | None] = mapped_column(String(20))
    dose_per_admin: Mapped[int | None] = mapped_column(BigInteger)
    snapshot_unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    snapshot_name: Mapped[str] = mapped_column(String(100), nullable=False)
    snapshot_specification: Mapped[str] = mapped_column(String(100), nullable=False)
    usage: Mapped[str | None] = mapped_column(String(255))
    __table_args__ = (
        CheckConstraint("quantity_min_unit > 0", name="prescription_item_quantity_positive"),
        CheckConstraint("snapshot_unit_price >= 0", name="prescription_item_price_nonnegative"),
        CheckConstraint("role IS NULL OR role IN ('SINGLE', 'SOLVENT', 'ADDITIVE')", name="prescription_item_role_valid"),
        CheckConstraint("dose_per_admin IS NULL OR dose_per_admin > 0", name="prescription_item_dose_positive"),
    )


class PrescriptionReservation(Base):
    __tablename__ = "prescription_reservations"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    prescription_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, index=True)
    prescription_item_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescription_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity_min_unit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    __table_args__ = (
        UniqueConstraint("prescription_item_id", "batch_id", name="prescription_reservation_item_batch"),
        CheckConstraint("quantity_min_unit > 0", name="prescription_reservation_quantity_positive"),
    )


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    batch_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False, index=True)
    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity_delta_min_unit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), nullable=False)
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    __table_args__ = (
        CheckConstraint("quantity_delta_min_unit <> 0", name="inventory_transaction_quantity_nonzero"),
        CheckConstraint("transaction_type IN ('PURCHASE', 'DISPENSE', 'RETURN', 'SUPPLIER_RETURN', 'ADJUSTMENT', 'EXPIRE')", name="inventory_transaction_type_valid"),
        CheckConstraint("(transaction_type = 'DISPENSE' AND quantity_delta_min_unit < 0) OR (transaction_type IN ('PURCHASE', 'RETURN') AND quantity_delta_min_unit > 0) OR (transaction_type = 'SUPPLIER_RETURN' AND quantity_delta_min_unit < 0) OR transaction_type IN ('ADJUSTMENT', 'EXPIRE')", name="inventory_transaction_direction_valid"),
    )


class InventoryAdjustment(MutableRecordMixin, Base):
    __tablename__ = "inventory_adjustments"
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    adjustment_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'ADJUSTMENT'"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'ACTIVE'"))
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversed_by_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    reversal_reason: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (
        CheckConstraint("adjustment_type IN ('ADJUSTMENT', 'EXPIRE')", name="inventory_adjustment_type_valid"),
        CheckConstraint("status IN ('ACTIVE', 'REVERSED')", name="inventory_adjustment_status_valid"),
    )


class PurchaseReceipt(MutableRecordMixin, Base):
    __tablename__ = "purchase_receipts"
    receipt_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    supplier_name: Mapped[str] = mapped_column(String(200), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'RECEIVED'"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, server_default=text("0"))
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    idempotency_fingerprint: Mapped[str | None] = mapped_column(String(64))
    attachments: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    __table_args__ = (CheckConstraint("status IN ('RECEIVED', 'VOID')", name="purchase_receipt_status_valid"),)


class PurchaseReceiptItem(Base):
    __tablename__ = "purchase_receipt_items"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    receipt_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("purchase_receipts.id", ondelete="RESTRICT"), nullable=False, index=True)
    drug_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("drugs.id", ondelete="RESTRICT"), nullable=False)
    batch_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False)
    quantity_min_unit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    __table_args__ = (CheckConstraint("quantity_min_unit > 0", name="purchase_item_quantity_positive"), CheckConstraint("unit_price >= 0", name="purchase_item_price_nonnegative"))


class PaymentOrder(MutableRecordMixin, Base):
    __tablename__ = "payment_orders"
    order_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    prescription_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, unique=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    channel: Mapped[str] = mapped_column(String(30), nullable=False)
    platform_order_no: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDING'"))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    __table_args__ = (
        CheckConstraint("amount >= 0", name="payment_order_amount_nonnegative"),
        CheckConstraint("status IN ('PENDING', 'PAID', 'VOID')", name="payment_order_status_valid"),
        UniqueConstraint("channel", "platform_order_no", name="payment_platform_order_identity"),
    )


class PatientReturn(MutableRecordMixin, Base):
    __tablename__ = "patient_returns"
    return_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    prescription_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, index=True)
    patient_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=True, index=True)
    medical_record_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("medical_records.id", ondelete="RESTRICT"), index=True)
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'COMPLETED'"))
    __table_args__ = (
        CheckConstraint("amount <= 0", name="patient_return_amount_nonpositive"),
        CheckConstraint("status IN ('PENDING', 'COMPLETED', 'VOID')", name="patient_return_status_valid"),
    )


class PatientReturnItem(Base):
    __tablename__ = "patient_return_items"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    return_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("patient_returns.id", ondelete="RESTRICT"), nullable=False, index=True)
    prescription_item_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescription_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    drug_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("drugs.id", ondelete="RESTRICT"), nullable=False)
    batch_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="RESTRICT"))
    quantity_min_unit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (
        CheckConstraint("quantity_min_unit > 0", name="patient_return_item_quantity_positive"),
        CheckConstraint("action IN ('RESTOCK', 'DISPOSE')", name="patient_return_action_valid"),
    )


class PaymentRefundOrder(MutableRecordMixin, Base):
    __tablename__ = "payment_refund_orders"
    refund_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    prescription_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, index=True)
    original_payment_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("payment_orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    patient_return_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("patient_returns.id", ondelete="RESTRICT"), unique=True)
    refund_type: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    channel: Mapped[str] = mapped_column(String(30), nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    platform_refund_no: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDING'"))
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    __table_args__ = (
        CheckConstraint("refund_type IN ('PRE_DISPENSE', 'MEDICATION_RETURN')", name="payment_refund_type_valid"),
        CheckConstraint("amount < 0", name="payment_refund_amount_negative"),
        CheckConstraint("status IN ('PENDING', 'COMPLETED', 'VOID')", name="payment_refund_status_valid"),
        UniqueConstraint("channel", "platform_refund_no", name="payment_refund_platform_identity"),
    )


class SupplierReturn(MutableRecordMixin, Base):
    __tablename__ = "supplier_returns"
    return_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    receipt_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("purchase_receipts.id", ondelete="RESTRICT"), nullable=False, index=True)
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'COMPLETED'"))
    __table_args__ = (
        CheckConstraint("amount <= 0", name="supplier_return_amount_nonpositive"),
        CheckConstraint("status IN ('COMPLETED', 'VOID')", name="supplier_return_status_valid"),
    )


class SupplierReturnItem(Base):
    __tablename__ = "supplier_return_items"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    return_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("supplier_returns.id", ondelete="RESTRICT"), nullable=False, index=True)
    receipt_item_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("purchase_receipt_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    drug_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("drugs.id", ondelete="RESTRICT"), nullable=False)
    batch_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False)
    quantity_min_unit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    __table_args__ = (CheckConstraint("quantity_min_unit > 0", name="supplier_return_item_quantity_positive"),)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    event_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("workflow_events.id", ondelete="SET NULL"), index=True)
    table_name: Mapped[str] = mapped_column(String(63), nullable=False)
    record_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(10), nullable=False)
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    __table_args__ = (Index("ix_audit_logs_record", "table_name", "record_id"),)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    idempotency_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    prescription_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False)
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    dispensed_item_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_idempotency_keys_key"),)


class WorkflowEvent(Base):
    """Immutable business event used to derive durable workflow tasks."""
    __tablename__ = "workflow_events"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    aggregate_type: Mapped[str] = mapped_column(String(50), nullable=False)
    aggregate_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), nullable=False, index=True)
    operator_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    request_id: Mapped[str | None] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)


class WorkflowTask(MutableRecordMixin, Base):
    """Durable operator task generated from a workflow event."""
    __tablename__ = "workflow_tasks"
    event_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("workflow_events.id", ondelete="RESTRICT"), nullable=False, index=True)
    task_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    aggregate_type: Mapped[str] = mapped_column(String(50), nullable=False)
    aggregate_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'OPEN'"), index=True)
    priority: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    audience_role: Mapped[str] = mapped_column(String(20), nullable=False)
    assignee_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(String(500))
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    __table_args__ = (
        CheckConstraint("status IN ('OPEN', 'CLAIMED', 'RESOLVED', 'CANCELLED', 'EXPIRED')", name="workflow_task_status_valid"),
        CheckConstraint("priority >= 0", name="workflow_task_priority_nonnegative"),
    )


class NotificationOutbox(Base):
    """Reliable notification record; LISTEN/NOTIFY is only a wake-up signal."""
    __tablename__ = "notification_outbox"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    event_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("workflow_events.id", ondelete="RESTRICT"), nullable=False, index=True)
    task_id: Mapped[UUID | None] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("workflow_tasks.id", ondelete="RESTRICT"), index=True)
    channel: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'SSE'"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDING'"), index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    attempt_count: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    __table_args__ = (UniqueConstraint("event_id", "channel", name="notification_outbox_event_channel"),)


class ClinicProfile(MutableRecordMixin, Base):
    """The clinic's own identity, as printed on the header of every document.

    Exactly one row exists: `singleton` is pinned to true by a check constraint and
    made unique, so a second profile cannot be inserted. Unlike `user_preferences`
    this is institution-wide, and `document_language` deliberately does not follow
    the operator's UI language — a clinic in China still prints Chinese
    prescriptions for a member of staff working in a Japanese interface.
    """
    __tablename__ = "clinic_profile"
    singleton: Mapped[bool] = mapped_column(nullable=False, server_default=text("true"), unique=True)
    clinic_name: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("''"))
    license_no: Mapped[str] = mapped_column(String(100), nullable=False, server_default=text("''"))
    address: Mapped[str] = mapped_column(String(300), nullable=False, server_default=text("''"))
    phone: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("''"))
    logo_path: Mapped[str | None] = mapped_column(String(300))
    document_language: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'zh-CN'"))
    receipt_footer_note: Mapped[str] = mapped_column(String(300), nullable=False, server_default=text("''"))
    __table_args__ = (
        CheckConstraint("singleton IS TRUE", name="clinic_profile_is_singleton"),
        CheckConstraint("document_language IN ('zh-CN', 'en-US', 'ja-JP')", name="clinic_profile_language_valid"),
    )


class PrintRecord(Base):
    """One row per sheet sent to a printer.

    Insert-only, and registered with the audit trigger, so the audit trail records
    who printed which document and when without a parallel logging path. `copy_no`
    is assigned per document by counting existing rows under a lock: 1 is the
    original and anything above it is a reprint, which matters because a reprinted
    prescription can be dispensed twice.
    """
    __tablename__ = "print_records"
    id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), primary_key=True, default=uuid7)
    document_kind: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    document_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), nullable=False, index=True)
    copy_no: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    paper: Mapped[str] = mapped_column(String(20), nullable=False)
    operator_id: Mapped[UUID] = mapped_column(SqlUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    __table_args__ = (
        CheckConstraint("document_kind IN ('PRESCRIPTION', 'RETAIL_RECEIPT', 'MEDICAL_RECORD')", name="print_record_kind_valid"),
        CheckConstraint("copy_no >= 1", name="print_record_copy_no_positive"),
        UniqueConstraint("document_kind", "document_id", "copy_no", name="print_record_copy_unique"),
        Index("ix_print_records_document", "document_kind", "document_id"),
    )
