-- Execute after applying the SQLAlchemy/Alembic table migration generated from
-- app.infrastructure.database.models.Base.metadata.

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION write_audit_log() RETURNS trigger AS $$
DECLARE
    actor UUID;
    request TEXT;
BEGIN
    actor := NULLIF(current_setting('application.current_operator_id', true), '')::UUID;
    IF actor IS NULL THEN
        RAISE EXCEPTION 'audit operator context is required';
    END IF;
    request := NULLIF(current_setting('application.request_id', true), '');
    IF TG_OP = 'INSERT' THEN
        INSERT INTO audit_logs (id, table_name, record_id, action, after_data, operator_id, request_id)
        VALUES (gen_random_uuid(), TG_TABLE_NAME, NEW.id, TG_OP, to_jsonb(NEW) - 'password_hash', actor, request);
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        INSERT INTO audit_logs (id, table_name, record_id, action, before_data, after_data, operator_id, request_id)
        VALUES (gen_random_uuid(), TG_TABLE_NAME, NEW.id, TG_OP, to_jsonb(OLD) - 'password_hash', to_jsonb(NEW) - 'password_hash', actor, request);
        RETURN NEW;
    END IF;
    INSERT INTO audit_logs (id, table_name, record_id, action, before_data, operator_id, request_id)
    VALUES (gen_random_uuid(), TG_TABLE_NAME, OLD.id, TG_OP, to_jsonb(OLD) - 'password_hash', actor, request);
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION prevent_ledger_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'inventory_transactions is immutable';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS users_set_updated_at ON users;
DROP TRIGGER IF EXISTS patients_set_updated_at ON patients;
DROP TRIGGER IF EXISTS drugs_set_updated_at ON drugs;
DROP TRIGGER IF EXISTS inventory_batches_set_updated_at ON inventory_batches;
DROP TRIGGER IF EXISTS prescriptions_set_updated_at ON prescriptions;
DROP TRIGGER IF EXISTS prescription_items_set_updated_at ON prescription_items;
DROP TRIGGER IF EXISTS users_audit ON users;
DROP TRIGGER IF EXISTS patients_audit ON patients;
DROP TRIGGER IF EXISTS drugs_audit ON drugs;
DROP TRIGGER IF EXISTS inventory_batches_audit ON inventory_batches;
DROP TRIGGER IF EXISTS prescriptions_audit ON prescriptions;
DROP TRIGGER IF EXISTS prescription_items_audit ON prescription_items;
DROP TRIGGER IF EXISTS inventory_transactions_audit ON inventory_transactions;
DROP TRIGGER IF EXISTS inventory_transactions_immutable ON inventory_transactions;

CREATE TRIGGER users_set_updated_at BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER patients_set_updated_at BEFORE UPDATE ON patients FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER drugs_set_updated_at BEFORE UPDATE ON drugs FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER inventory_batches_set_updated_at BEFORE UPDATE ON inventory_batches FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER prescriptions_set_updated_at BEFORE UPDATE ON prescriptions FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER prescription_items_set_updated_at BEFORE UPDATE ON prescription_items FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER users_audit AFTER INSERT OR UPDATE OR DELETE ON users FOR EACH ROW EXECUTE FUNCTION write_audit_log();
CREATE TRIGGER patients_audit AFTER INSERT OR UPDATE OR DELETE ON patients FOR EACH ROW EXECUTE FUNCTION write_audit_log();
CREATE TRIGGER drugs_audit AFTER INSERT OR UPDATE OR DELETE ON drugs FOR EACH ROW EXECUTE FUNCTION write_audit_log();
CREATE TRIGGER inventory_batches_audit AFTER INSERT OR UPDATE OR DELETE ON inventory_batches FOR EACH ROW EXECUTE FUNCTION write_audit_log();
CREATE TRIGGER prescriptions_audit AFTER INSERT OR UPDATE OR DELETE ON prescriptions FOR EACH ROW EXECUTE FUNCTION write_audit_log();
CREATE TRIGGER prescription_items_audit AFTER INSERT OR UPDATE OR DELETE ON prescription_items FOR EACH ROW EXECUTE FUNCTION write_audit_log();
CREATE TRIGGER inventory_transactions_audit AFTER INSERT OR UPDATE OR DELETE ON inventory_transactions FOR EACH ROW EXECUTE FUNCTION write_audit_log();
CREATE TRIGGER inventory_transactions_immutable BEFORE UPDATE OR DELETE ON inventory_transactions FOR EACH ROW EXECUTE FUNCTION prevent_ledger_mutation();