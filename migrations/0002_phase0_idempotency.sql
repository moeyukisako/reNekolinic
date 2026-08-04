-- Phase 0 is intentionally additive. It is safe to run once after 0001.
BEGIN;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key VARCHAR(100) PRIMARY KEY,
    prescription_id BIGINT NOT NULL REFERENCES prescriptions(id) ON DELETE RESTRICT,
    operator_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    dispensed_item_count BIGINT NOT NULL CHECK (dispensed_item_count >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_idempotency_keys_prescription
    ON idempotency_keys(prescription_id);

COMMIT;