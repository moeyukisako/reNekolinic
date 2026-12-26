from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from fastapi.testclient import TestClient

from app.application.auth import hash_password
from app.infrastructure.database.models import InventoryBatch, User
from app.infrastructure.database.session import SessionLocal
from app.main import app


def auth_headers(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


@pytest.mark.postgres
def test_postgres_end_to_end_mutation_workflow(postgres_database_url):
    """Exercise every currently exposed mutation chain against real PostgreSQL.

    The fixture deliberately does not roll back or delete rows.  The printed UUIDs
    and the expected state below are intended for manual database inspection after
    the test completes:
    - the active patient owns one medical record and one dispensed prescription;
    - the merged duplicate is soft-deleted and points at the active patient;
    - the received batch has purchase + dispense + adjustment inventory transactions;
    - the payment and purchase receipt are paid/received;
    - audit_logs contains API changes with operator IDs (the bootstrap admin insert
      is direct SQL and therefore has no audit context).
    """
    del postgres_database_url  # The application reads the same development .env.
    suffix = uuid4().hex[:12]
    admin_password = "yukisaki39"
    doc_password = "DoctorPassword123!"
    nurse_password = "NursePassword123!"

    admin_username = f"workflow-admin-{suffix}"
    with SessionLocal() as session:
        admin = User(
            username=admin_username,
            password_hash=hash_password(admin_password),
            real_name="Workflow Admin",
            role="admin",
        )
        session.add(admin)
        session.commit()
        admin_id = admin.id

    with TestClient(app) as client:
        def request(method: str, path: str, token: str, expected: int, **kwargs):
            headers = auth_headers(token)
            headers.update(kwargs.pop("headers", {}))
            response = client.request(method, path, headers=headers, **kwargs)
            assert response.status_code == expected, response.text
            return response

        login = client.post(
            "/api/v1/auth/login",
            json={"username": admin_username, "password": admin_password},
        )
        assert login.status_code == 200, login.text
        admin_tokens = login.json()
        admin_token = admin_tokens["access_token"]
        system_logs = request("GET", "/api/v1/system/logs", admin_token, 200, params={"level": "all", "limit": 20}).json()
        assert isinstance(system_logs["items"], list)
        log_files = request("GET", "/api/v1/system/logs/files", admin_token, 200).json()
        assert any(item["name"].startswith("NekolinicLogs-") for item in log_files["items"])
        latest_log = log_files["items"][0]["name"]
        log_download = client.get(f"/api/v1/system/logs/files/{latest_log}", headers=auth_headers(admin_token))
        assert log_download.status_code == 200, log_download.text
        assert log_download.headers["content-type"].startswith("text/plain")

        refresh = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": admin_tokens["refresh_token"]},
        )
        assert refresh.status_code == 200, refresh.text
        refreshed_admin_tokens = refresh.json()
        assert refreshed_admin_tokens["refresh_token"] != admin_tokens["refresh_token"]

        doc = request(
            "POST",
            "/api/v1/users",
            admin_token,
            201,
            json={
                "username": f"workflow-doc-{suffix}",
                "password": doc_password,
                "real_name": "Workflow Doctor",
                "role": "doc",
            },
        ).json()
        nurse = request(
            "POST",
            "/api/v1/users",
            admin_token,
            201,
            json={
                "username": f"workflow-nurse-{suffix}",
                "password": nurse_password,
                "real_name": "Workflow Nurse",
                "role": "nurse",
            },
        ).json()

        doc_login = client.post(
            "/api/v1/auth/login",
            json={"username": f"workflow-doc-{suffix}", "password": doc_password},
        )
        nurse_login = client.post(
            "/api/v1/auth/login",
            json={"username": f"workflow-nurse-{suffix}", "password": nurse_password},
        )
        assert doc_login.status_code == nurse_login.status_code == 200
        doc_token = doc_login.json()["access_token"]
        nurse_token = nurse_login.json()["access_token"]
        nurse_refresh_token = nurse_login.json()["refresh_token"]

        patient = request(
            "POST",
            "/api/v1/patients",
            admin_token,
            201,
            json={"name": f"Workflow Patient {suffix}", "gender": "MALE", "age": 32, "phone": "13800000000"},
        ).json()
        patient_id = patient["id"]
        request(
            "PATCH",
            f"/api/v1/patients/{patient_id}",
            admin_token,
            200,
            json={"phone": "13900000000"},
        )
        medical_record = request(
            "POST",
            f"/api/v1/patients/{patient_id}/medical-records",
            admin_token,
            201,
            json={"chief_complaint": "Workflow cough", "diagnoses": [{"icd_code": "J00.000", "disease_name": "Acute nasopharyngitis", "description": "Workflow diagnosis"}], "medical_advice": "Workflow advice", "details": {"source": "integration-test"}},
        ).json()
        icd_results = request("GET", "/api/v1/icd-codes", admin_token, 200, params={"search": "J00", "limit": 50}).json()
        assert len(icd_results) <= 50
        assert icd_results[0]["code"] == "J00.000"
        assert medical_record["diagnoses"][0]["disease_name"] == icd_results[0]["disease_name"]
        invalid_record = client.post(
                f"/api/v1/patients/{patient_id}/medical-records",
                headers=auth_headers(admin_token),
                json={"chief_complaint": "Invalid ICD", "diagnoses": [{"icd_code": "Z99.999", "description": "Should fail"}], "medical_advice": "No"},
        )
        assert invalid_record.status_code == 422

        drug = request(
            "POST",
            "/api/v1/inventory/drugs",
            admin_token,
            201,
            json={
                "generic_name": f"Workflow Drug {suffix}",
                "product_name": "Workflow Tablet",
                "manufacturer_name": "Nekolinic Test Manufacturer",
                "pinyin_code": "WFDRUG",
                "dosage_form": "tablet",
                "package_unit": "box",
                "min_unit": "tablet",
                "package_size": 10,
                "specification": "10mg",
            },
        ).json()
        drug_id = drug["id"]
        pinyin_search = request("GET", "/api/v1/inventory/drugs", admin_token, 200, params={"search": "WFDRUG", "page_size": 50}).json()
        assert any(item["id"] == drug_id for item in pinyin_search["items"])
        request(
            "PATCH",
            f"/api/v1/inventory/drugs/{drug_id}/retail-price",
            admin_token,
            200,
            json={"retail_price": "2.00"},
        )
        classified_drug = request(
            "PATCH",
            f"/api/v1/inventory/drugs/{drug_id}/classification",
            admin_token,
            200,
            json={"dispensing_category": "OTC-RED", "reimbursement_category": "CLASS_B"},
        ).json()
        assert classified_drug["dispensing_category"] == "OTC-RED"
        assert classified_drug["reimbursement_category"] == "CLASS_B"
        batch = request(
            "POST",
            f"/api/v1/inventory/drugs/{drug_id}/batches",
            admin_token,
            201,
            json={
                "batch_number": f"WF-{suffix}",
                "expire_date": "2035-01-01",
                "purchase_price": "1.00",
            },
        ).json()
        batch_id = batch["id"]
        initial_batch_count = request(
            "GET",
            f"/api/v1/inventory/drugs/{drug_id}/batches",
            admin_token,
            200,
        ).json()["total"]

        request(
            "POST",
            "/api/v1/purchase-receipts",
            nurse_token,
            404,
            json={
                "receipt_no": f"WF-ROLLBACK-{suffix}",
                "supplier_name": "Rollback Supplier",
                "items": [
                    {"drug_id": drug_id, "new_batch": {"batch_number": f"WF-ROLLBACK-{suffix}", "expire_date": "2035-01-01"}, "quantity_min_unit": 7, "unit_price": "1.00"},
                    {"drug_id": str(uuid4()), "new_batch": {"batch_number": f"WF-ROLLBACK-INVALID-{suffix}", "expire_date": "2035-01-01"}, "quantity_min_unit": 3, "unit_price": "1.00"},
                ],
            },
        )
        batches_after_failed_purchase = request(
            "GET",
            f"/api/v1/inventory/drugs/{drug_id}/batches",
            admin_token,
            200,
        ).json()
        assert batches_after_failed_purchase["total"] == initial_batch_count

        purchase = request(
            "POST",
            "/api/v1/purchase-receipts",
            nurse_token,
            201,
            json={
                "receipt_no": f"WF-RECEIPT-{suffix}",
                "supplier_name": "Workflow Supplier",
                "items": [{
                    "drug_id": drug_id,
                    "new_batch": {
                        "batch_number": f"WF-RECEIVED-{suffix}",
                        "expire_date": "2035-06-01",
                    },
                    "quantity_min_unit": 20,
                    "unit_price": "1.00",
                }],
            },
        ).json()
        near_expiry_purchase = request(
            "POST",
            "/api/v1/purchase-receipts",
            nurse_token,
            201,
            json={
                "receipt_no": f"WF-EXPIRING-{suffix}",
                "supplier_name": "Expiry Supplier",
                "items": [{
                    "drug_id": drug_id,
                    "new_batch": {"batch_number": f"WF-EXPIRING-BATCH-{suffix}", "expire_date": (date.today() + timedelta(days=5)).isoformat()},
                    "quantity_min_unit": 2,
                    "unit_price": "1.00",
                }],
            },
        ).json()
        assert near_expiry_purchase["items"][0]["quantity_min_unit"] == 2
        alert_summary = request("GET", "/api/v1/inventory/alerts", admin_token, 200).json()
        assert alert_summary["expiring_drug_count"] >= 1
        assert alert_summary["total_alert_drug_count"] >= alert_summary["expiring_drug_count"]
        purchase_id = purchase["receipt_id"]
        batch_id = purchase["items"][0]["batch_id"]
        purchase_read = request(
            "GET",
            f"/api/v1/purchase-receipts/{purchase_id}",
            doc_token,
            200,
        ).json()
        assert purchase_read["receipt_id"] == purchase_id
        assert purchase_read["items"][0]["quantity_min_unit"] == 20

        fefo_purchase = request(
            "POST",
            "/api/v1/purchase-receipts",
            nurse_token,
            201,
            json={
                "receipt_no": f"WF-FEFO-{suffix}",
                "supplier_name": "FEFO Supplier",
                "items": [{
                    "drug_id": drug_id,
                    "new_batch": {"batch_number": f"WF-FEFO-BATCH-{suffix}", "expire_date": "2035-01-01"},
                    "quantity_min_unit": 3,
                    "unit_price": "1.00",
                }],
            },
        ).json()
        fefo_rx = request(
            "POST",
            "/api/v1/prescriptions",
            doc_token,
            201,
            json={
                "prescription_no": f"WF-FEFO-RX-{suffix}",
                "patient_id": patient_id,
                "items": [{"drug_id": drug_id, "quantity_min_unit": 2}],
            },
        ).json()
        request("POST", f"/api/v1/prescriptions/{fefo_rx['id']}/confirm", doc_token, 200)
        fefo_batches = request("GET", f"/api/v1/inventory/drugs/{drug_id}/batches", admin_token, 200).json()["items"]
        # The near-expiry batch created immediately above is older in FEFO
        # order than the 2035 batch, so it must receive the reservation first.
        assert next(row for row in fefo_batches if row["id"] == near_expiry_purchase["items"][0]["batch_id"])["reserved_quantity_min"] == 2
        assert next(row for row in fefo_batches if row["id"] == fefo_purchase["items"][0]["batch_id"])["reserved_quantity_min"] == 0
        request("POST", f"/api/v1/prescriptions/{fefo_rx['id']}/cancel", nurse_token, 204, json={"reason": "FEFO allocation verification"})

        solvent = request(
            "POST",
            "/api/v1/inventory/drugs",
            admin_token,
            201,
            json={
                "generic_name": f"Workflow Solvent {suffix}",
                "product_name": "Workflow Glucose Injection",
                "manufacturer_name": "Nekolinic Test Manufacturer",
                "pinyin_code": "WFSOLV",
                "dosage_form": "injection",
                "package_unit": "case",
                "min_unit": "bottle",
                "package_size": 10,
                "specification": "250ml:12.5g",
                "injection_role": "SOLVENT",
            },
        ).json()
        solvent_id = solvent["id"]
        assert solvent["injection_role"] == "SOLVENT"
        request("PATCH", f"/api/v1/inventory/drugs/{solvent_id}/retail-price", admin_token, 200, json={"retail_price": "3.00"})
        # An additive must itself be declared injectable; a tablet is refused below.
        additive = request(
            "POST",
            "/api/v1/inventory/drugs",
            admin_token,
            201,
            json={
                "generic_name": f"Workflow Additive {suffix}",
                "product_name": "Workflow Cefixime For Injection",
                "manufacturer_name": "Nekolinic Test Manufacturer",
                "pinyin_code": "WFADDV",
                "dosage_form": "powder for injection",
                "package_unit": "box",
                "min_unit": "vial",
                "package_size": 10,
                "specification": "1g",
                "injection_role": "ADDITIVE",
            },
        ).json()
        additive_id = additive["id"]
        request("PATCH", f"/api/v1/inventory/drugs/{additive_id}/retail-price", admin_token, 200, json={"retail_price": "8.00"})
        request(
            "POST",
            "/api/v1/purchase-receipts",
            nurse_token,
            201,
            json={
                "receipt_no": f"WF-SOLV-{suffix}",
                "supplier_name": "Solvent Supplier",
                "items": [
                    {
                        "drug_id": solvent_id,
                        "new_batch": {"batch_number": f"WF-SOLV-BATCH-{suffix}", "expire_date": "2035-06-01"},
                        "quantity_min_unit": 20,
                        "unit_price": "1.50",
                    },
                    {
                        "drug_id": additive_id,
                        "new_batch": {"batch_number": f"WF-ADDV-BATCH-{suffix}", "expire_date": "2035-06-01"},
                        "quantity_min_unit": 20,
                        "unit_price": "4.00",
                    },
                ],
            },
        )
        # Two infusion bottles sharing one solvent: grouping must survive the round trip
        # and the repeated solvent must aggregate into a single stock requirement.
        infusion_group = {
            "group_type": "INFUSION",
            "route": "IV_DRIP",
            "frequency": "QD",
            "days": 2,
            "drip_rate": 60,
            "items": [
                {"drug_id": solvent_id, "quantity_min_unit": 2, "dose_per_admin": 1, "role": "SOLVENT"},
                {"drug_id": additive_id, "quantity_min_unit": 4, "dose_per_admin": 2, "role": "ADDITIVE"},
            ],
        }
        infusion_rx = request(
            "POST",
            "/api/v1/prescriptions",
            doc_token,
            201,
            json={
                "prescription_no": f"WF-INFUSION-{suffix}",
                "patient_id": patient_id,
                "groups": [infusion_group, {"group_type": "SINGLE", "route": "PO", "frequency": "TID", "days": 1, "items": [{"drug_id": drug_id, "quantity_min_unit": 3, "dose_per_admin": 1}]}],
            },
        ).json()
        infusion_detail = request("GET", f"/api/v1/prescriptions/{infusion_rx['id']}", doc_token, 200).json()
        assert [group["group_no"] for group in infusion_detail["groups"]] == [1, 2]
        assert infusion_detail["groups"][0]["group_type"] == "INFUSION"
        assert infusion_detail["groups"][0]["drip_rate"] == 60
        assert [item["role"] for item in infusion_detail["groups"][0]["items"]] == ["SOLVENT", "ADDITIVE"]
        assert infusion_detail["groups"][1]["group_type"] == "SINGLE"
        assert sum(len(group["items"]) for group in infusion_detail["groups"]) == len(infusion_detail["items"])
        request("POST", f"/api/v1/prescriptions/{infusion_rx['id']}/confirm", doc_token, 200)
        infusion_batches = request("GET", f"/api/v1/inventory/drugs/{solvent_id}/batches", admin_token, 200).json()["items"]
        assert sum(row["reserved_quantity_min"] for row in infusion_batches) == 2
        rejected_infusion = client.post(
            "/api/v1/prescriptions",
            headers=auth_headers(doc_token),
            json={
                "prescription_no": f"WF-INFUSION-BAD-{suffix}",
                "patient_id": patient_id,
                "groups": [{**infusion_group, "items": [{"drug_id": additive_id, "quantity_min_unit": 4, "dose_per_admin": 2, "role": "ADDITIVE"}]}],
            },
        )
        assert rejected_infusion.status_code == 422
        # A tablet has injection_role NONE, so it cannot ride in a drip even
        # though the payload shape itself is valid.
        oral_in_drip = client.post(
            "/api/v1/prescriptions",
            headers=auth_headers(doc_token),
            json={
                "prescription_no": f"WF-INFUSION-ORAL-{suffix}",
                "patient_id": patient_id,
                "groups": [{**infusion_group, "items": [
                    {"drug_id": solvent_id, "quantity_min_unit": 2, "dose_per_admin": 1, "role": "SOLVENT"},
                    {"drug_id": drug_id, "quantity_min_unit": 2, "dose_per_admin": 1, "role": "ADDITIVE"},
                ]}],
            },
        )
        assert oral_in_drip.status_code == 422
        assert oral_in_drip.json()["error"]["code"] == "INVALID_REQUEST"
        request("POST", f"/api/v1/prescriptions/{infusion_rx['id']}/cancel", nurse_token, 204, json={"reason": "Infusion grouping verification"})

        prescription = request(
            "POST",
            "/api/v1/prescriptions",
            doc_token,
            201,
            json={
                "prescription_no": f"WF-RX-{suffix}",
                "patient_id": patient_id,
                "items": [{"drug_id": drug_id, "quantity_min_unit": 6, "usage": "twice daily"}],
                "usage_summary": "Workflow usage",
            },
        ).json()
        prescription_id = prescription["id"]
        request(
            "PATCH",
            f"/api/v1/prescriptions/{prescription_id}",
            doc_token,
            200,
            json={
                "items": [{"drug_id": drug_id, "quantity_min_unit": 6, "usage": "after meals"}],
                "usage_summary": "Updated workflow usage",
            },
        )
        confirmed = request("POST", f"/api/v1/prescriptions/{prescription_id}/confirm", doc_token, 200).json()
        other_operator_prescription = request(
            "POST",
            "/api/v1/prescriptions",
            admin_token,
            201,
            json={
                "prescription_no": f"WF-ADMIN-RX-{suffix}",
                "patient_id": patient_id,
                "items": [{"drug_id": drug_id, "quantity_min_unit": 1}],
            },
        ).json()
        doctor_prescriptions = request("GET", "/api/v1/prescriptions", doc_token, 200, params={"page_size": 100}).json()
        nurse_prescriptions = request("GET", "/api/v1/prescriptions", nurse_token, 200, params={"page_size": 100}).json()
        assert any(item["id"] == prescription_id for item in doctor_prescriptions["items"])
        assert any(item["id"] == other_operator_prescription["id"] for item in doctor_prescriptions["items"])
        assert any(item["id"] == prescription_id for item in nurse_prescriptions["items"])
        request("GET", f"/api/v1/prescriptions/{other_operator_prescription['id']}", doc_token, 200)
        nurse_tasks = request("GET", "/api/v1/workflow/tasks", nurse_token, 200, params={"page_size": 100}).json()
        doc_tasks = request("GET", "/api/v1/workflow/tasks", doc_token, 200, params={"page_size": 100}).json()
        assert any(item["aggregate_id"] == prescription_id for item in nurse_tasks["items"])
        assert any(item["aggregate_id"] == prescription_id for item in doc_tasks["items"])
        locked_edit = client.patch(
            f"/api/v1/patients/{patient_id}/medical-records/{medical_record['id']}",
            headers=auth_headers(doc_token),
            json={"chief_complaint": "Changed after confirmation", "diagnoses": [{"icd_code": "J00.000", "disease_name": "Acute nasopharyngitis", "description": "Locked"}], "medical_advice": "Locked"},
        )
        assert locked_edit.status_code == 409
        addendum = request(
            "POST",
            f"/api/v1/patients/{patient_id}/medical-records/{medical_record['id']}/addenda",
            doc_token,
            201,
            json={"content": "Patient reports right-leg pain; the original left-leg entry was incorrect."},
        ).json()
        assert addendum["author_name"] == "Workflow Doctor"
        amount = str(Decimal(str(confirmed["total_amount"])))
        reserved_after_confirm = request("GET", f"/api/v1/inventory/drugs/{drug_id}/batches", admin_token, 200).json()
        assert sum(item["reserved_quantity_min"] for item in reserved_after_confirm["items"]) == 6
        payment = request(
            "POST",
            f"/api/v1/prescriptions/{prescription_id}/payments",
            nurse_token,
            201,
            json={"amount": amount, "channel": "cash"},
        ).json()
        assert payment["order_no"].startswith("PAY-")
        payment_read = request(
            "GET",
            f"/api/v1/prescriptions/{prescription_id}/payments",
            doc_token,
            200,
        ).json()
        assert payment_read["status"] == "PENDING"
        request("POST", f"/api/v1/payments/{payment['id']}/confirm", nurse_token, 200)
        payment_read = request(
            "GET",
            f"/api/v1/prescriptions/{prescription_id}/payments",
            doc_token,
            200,
        ).json()
        assert payment_read["status"] == "PAID"
        dispense = request(
            "POST",
            f"/api/v1/prescriptions/{prescription_id}/dispense",
            nurse_token,
            200,
            headers={"Idempotency-Key": f"WF-DISPENSE-{suffix}"},
        )
        assert dispense.json()["status"] == "DISPENSED"
        released_after_dispense = request("GET", f"/api/v1/inventory/drugs/{drug_id}/batches", admin_token, 200).json()
        assert next(item for item in released_after_dispense["items"] if item["id"] == batch_id)["reserved_quantity_min"] == 0

        dispensed_detail = request("GET", f"/api/v1/prescriptions/{prescription_id}", doc_token, 200).json()
        dispensed_item_id = dispensed_detail["items"][0]["id"]
        def physical_stock():
            summary = request("GET", "/api/v1/inventory/drug-summary", admin_token, 200,
                              params={"drug_id": drug_id}).json()
            return summary["items"][0]["available_quantity_min"]

        before_return = physical_stock()
        medication_return = request(
            "POST",
            f"/api/v1/prescriptions/{prescription_id}/returns",
            nurse_token,
            201,
            json={"reason": "Patient returned one unit", "items": [{"prescription_item_id": dispensed_item_id, "quantity_to_return": 1, "action": "RESTOCK"}]},
        ).json()
        assert medication_return["amount"] == "-2.0000"
        assert medication_return["refund_order"]["status"] == "PENDING"
        assert medication_return["status"] == "PENDING"
        assert physical_stock() == before_return
        pending_medication_return = client.post(
            f"/api/v1/prescriptions/{prescription_id}/returns",
            headers=auth_headers(nurse_token),
            json={"reason": "Second return while refund pending", "items": [{"prescription_item_id": dispensed_item_id, "quantity_to_return": 1, "action": "RESTOCK"}]},
        )
        assert pending_medication_return.status_code == 409
        request("POST", f"/api/v1/payments/refunds/{medication_return['refund_order']['id']}/confirm", nurse_token, 200)
        request("POST", f"/api/v1/payments/refunds/{medication_return['refund_order']['id']}/confirm", nurse_token, 409)
        assert physical_stock() == before_return + 1
        excess_medication_return = client.post(
            f"/api/v1/prescriptions/{prescription_id}/returns",
            headers=auth_headers(nurse_token),
            json={"reason": "Excess patient return", "items": [{"prescription_item_id": dispensed_item_id, "quantity_to_return": 6, "action": "RESTOCK"}]},
        )
        assert excess_medication_return.status_code == 422
        duplicate_medication_return = client.post(
            f"/api/v1/prescriptions/{prescription_id}/returns",
            headers=auth_headers(nurse_token),
            json={
                "reason": "Duplicate patient return item",
                "items": [
                    {"prescription_item_id": dispensed_item_id, "quantity_to_return": 1, "action": "RESTOCK"},
                    {"prescription_item_id": dispensed_item_id, "quantity_to_return": 1, "action": "DISPOSE"},
                ],
            },
        )
        assert duplicate_medication_return.status_code == 422
        refund_orders = request("GET", f"/api/v1/payments/refunds?prescription_id={prescription_id}", admin_token, 200).json()
        assert refund_orders["total"] >= 1

        pre_dispense_rx = request(
            "POST",
            "/api/v1/prescriptions",
            doc_token,
            201,
            json={"prescription_no": f"WF-PRE-REFUND-{suffix}", "patient_id": patient_id, "items": [{"drug_id": drug_id, "quantity_min_unit": 1}]},
        ).json()
        pre_dispense_confirmed = request("POST", f"/api/v1/prescriptions/{pre_dispense_rx['id']}/confirm", doc_token, 200).json()
        pre_dispense_payment = request(
            "POST",
            f"/api/v1/prescriptions/{pre_dispense_rx['id']}/payments",
            nurse_token,
            201,
            json={"amount": str(Decimal(str(pre_dispense_confirmed["total_amount"]))), "channel": "cash"},
        ).json()
        request("POST", f"/api/v1/payments/{pre_dispense_payment['id']}/confirm", nurse_token, 200)
        pre_dispense_refund = request(
            "POST",
            f"/api/v1/prescriptions/{pre_dispense_rx['id']}/refunds",
            nurse_token,
            201,
            json={"reason": "Patient cancelled before dispense"},
        ).json()
        assert pre_dispense_refund["refund_type"] == "PRE_DISPENSE"
        assert pre_dispense_refund["amount"] == "-2.0000"
        rejected_pre_dispense = request(
            "POST",
            f"/api/v1/payments/refunds/{pre_dispense_refund['id']}/reject",
            nurse_token,
            200,
            json={"reason": "Refund request rejected during review"},
        ).json()
        assert rejected_pre_dispense["status"] == "VOID"
        restored_pre_dispense = request("GET", f"/api/v1/prescriptions/{pre_dispense_rx['id']}", doc_token, 200).json()
        assert restored_pre_dispense["status"] == "PAID"

        # Simulate expiry after payment on this run's drug only. Even a failed
        # assertion must leave the development database with the original dates.
        source = f"/api/v1/prescriptions/{pre_dispense_rx['id']}"
        with SessionLocal() as session:
            batches = session.scalars(select(InventoryBatch).where(InventoryBatch.drug_id == UUID(drug_id))).all()
            dates = {batch.id: batch.expire_date for batch in batches}
            reserved = {batch.id: batch.reserved_quantity_min for batch in batches}
        assert sum(reserved.values()) == 1
        try:
            with SessionLocal() as session, session.begin():
                for key in dates:
                    session.get(InventoryBatch, key).expire_date = date.today() - timedelta(days=1)
            request("POST", f"{source}/dispense", nurse_token, 409,
                    headers={"Idempotency-Key": f"WF-EXPIRED-{suffix}"})
            request("POST", f"{source}/reallocate", nurse_token, 409)
            with SessionLocal() as session, session.begin():
                assert {k: session.get(InventoryBatch, k).reserved_quantity_min for k in dates} == reserved
            replacement = request("POST", "/api/v1/purchase-receipts", nurse_token, 201, json={
                "receipt_no": f"WF-REPLACE-{suffix}", "supplier_name": "Replacement Supplier",
                "items": [{"drug_id": drug_id, "quantity_min_unit": 1, "unit_price": "1.00",
                           "new_batch": {"batch_number": f"WF-NEW-{suffix}", "expire_date": "2036-06-01"}}],
            }).json()
            replacement_id = UUID(replacement["items"][0]["batch_id"])
            request("POST", f"{source}/reallocate", nurse_token, 204)
            request("POST", f"{source}/reallocate", nurse_token, 409)
            assert request("GET", source, doc_token, 200).json()["status"] == "PAID"
            with SessionLocal() as session:
                assert session.get(InventoryBatch, replacement_id).reserved_quantity_min == 1
                assert sum(session.get(InventoryBatch, k).reserved_quantity_min for k in dates) == 0
        finally:
            with SessionLocal() as session, session.begin():
                for key, original in dates.items():
                    session.get(InventoryBatch, key).expire_date = original
        request("POST", f"/api/v1/prescriptions/{pre_dispense_rx['id']}/dispense", nurse_token, 200, headers={"Idempotency-Key": f"WF-PRE-REFUND-RESTORED-{suffix}"})

        supplier_return = request(
            "POST",
            f"/api/v1/purchase-receipts/{purchase_id}/returns",
            nurse_token,
            201,
            json={"reason": "Supplier quality return", "items": [{"receipt_item_id": purchase["items"][0]["id"], "quantity_to_return": 1}]},
        ).json()
        assert supplier_return["amount"] == "-1.0000"

        boundary_purchase = request(
            "POST",
            "/api/v1/purchase-receipts",
            nurse_token,
            201,
            json={
                "receipt_no": f"WF-RETURN-BOUNDARY-{suffix}",
                "supplier_name": "Boundary Supplier",
                "items": [{
                    "drug_id": drug_id,
                    "new_batch": {"batch_number": f"WF-RETURN-BOUNDARY-BATCH-{suffix}", "expire_date": "2036-01-01"},
                    "quantity_min_unit": 5,
                    "unit_price": "1.00",
                }],
            },
        ).json()
        boundary_item_id = boundary_purchase["items"][0]["id"]
        first_boundary_return = request(
            "POST",
            f"/api/v1/purchase-receipts/{boundary_purchase['receipt_id']}/returns",
            nurse_token,
            201,
            json={"reason": "First boundary return", "items": [{"receipt_item_id": boundary_item_id, "quantity_to_return": 3}]},
        ).json()
        assert first_boundary_return["amount"] == "-3.0000"
        second_boundary_return = client.post(
            f"/api/v1/purchase-receipts/{boundary_purchase['receipt_id']}/returns",
            headers=auth_headers(nurse_token),
            json={"reason": "Excess boundary return", "items": [{"receipt_item_id": boundary_item_id, "quantity_to_return": 3}]},
        )
        assert second_boundary_return.status_code == 422

        concurrent_rx = request(
            "POST",
            "/api/v1/prescriptions",
            doc_token,
            201,
            json={
                "prescription_no": f"WF-CONCURRENT-{suffix}",
                "patient_id": patient_id,
                "items": [{"drug_id": drug_id, "quantity_min_unit": 2}],
            },
        ).json()
        concurrent_rx_id = concurrent_rx["id"]
        concurrent_detail = request(
            "GET",
            f"/api/v1/prescriptions/{concurrent_rx_id}",
            doc_token,
            200,
        ).json()
        concurrent_item_id = concurrent_detail["items"][0]["id"]
        concurrent_confirmed = request(
            "POST",
            f"/api/v1/prescriptions/{concurrent_rx_id}/confirm",
            doc_token,
            200,
        ).json()
        concurrent_payment = request(
            "POST",
            f"/api/v1/prescriptions/{concurrent_rx_id}/payments",
            nurse_token,
            201,
            json={
                "order_no": f"WF-CONCURRENT-PAY-{suffix}",
                "amount": str(Decimal(str(concurrent_confirmed["total_amount"]))),
                "channel": "cash",
            },
        ).json()
        request("POST", f"/api/v1/payments/{concurrent_payment['id']}/confirm", nurse_token, 200)

        def concurrent_dispense(key: str) -> int:
            with TestClient(app) as concurrent_client:
                response = concurrent_client.post(
                    f"/api/v1/prescriptions/{concurrent_rx_id}/dispense",
                    headers={**auth_headers(nurse_token), "Idempotency-Key": key},
                )
                return response.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(
                executor.map(
                    concurrent_dispense,
                    [f"WF-CONCURRENT-A-{suffix}", f"WF-CONCURRENT-B-{suffix}"],
                )
            )
        assert sorted(statuses) == [200, 409]

        concurrent_transactions = request(
            "GET",
            f"/api/v1/inventory/transactions?batch_id={batch_id}",
            admin_token,
            200,
        ).json()
        assert sum(
            1
            for item in concurrent_transactions["items"]
            if item["source_id"] == concurrent_item_id and item["quantity_delta_min_unit"] == -2
        ) == 1

        duplicate = request(
            "POST",
            "/api/v1/patients",
            admin_token,
            201,
            json={"name": f"Workflow Duplicate {suffix}", "gender": "FEMALE", "age": 32},
        ).json()
        duplicate_id = duplicate["id"]
        request(
            "POST",
            f"/api/v1/patients/{duplicate_id}/medical-records",
            admin_token,
            201,
            json={"chief_complaint": "Duplicate complaint", "diagnoses": [{"icd_code": "J00.000", "disease_name": "Acute nasopharyngitis", "description": "Duplicate history"}], "medical_advice": "Duplicate advice"},
        )
        duplicate_rx = request(
            "POST",
            "/api/v1/prescriptions",
            doc_token,
            201,
            json={
                "prescription_no": f"WF-CANCEL-{suffix}",
                "patient_id": duplicate_id,
                "items": [{"drug_id": drug_id, "quantity_min_unit": 1}],
            },
        ).json()
        request("POST", f"/api/v1/prescriptions/{duplicate_rx['id']}/confirm", doc_token, 200)
        request(
            "POST",
            f"/api/v1/prescriptions/{duplicate_rx['id']}/cancel",
            nurse_token,
            204,
            json={"reason": "Duplicate workflow prescription"},
        )
        request(
            "POST",
            f"/api/v1/patients/{patient_id}/merge/{duplicate_id}",
            admin_token,
            200,
        )
        request(
            "GET",
            f"/api/v1/patients/{duplicate_id}/medical-records",
            admin_token,
            404,
        )

        request(
            "POST",
            "/api/v1/inventory/adjustments",
            admin_token,
            201,
            json={
                "reason": "Workflow stock correction",
                "items": [{"batch_id": batch_id, "quantity_delta_min_unit": 2}],
            },
        )
        transactions = request(
            "GET",
            f"/api/v1/inventory/transactions?batch_id={batch_id}",
            admin_token,
            200,
        ).json()
        deltas = [item["quantity_delta_min_unit"] for item in transactions["items"]]
        assert 20 in deltas
        # FEFO may split prescriptions across multiple batches; assert that
        # this batch has at least one dispense/return movement without
        # assuming a fixed allocation amount.
        assert any(delta < 0 for delta in deltas)
        assert 2 in deltas
        drug_summary = request(
            "GET",
            f"/api/v1/inventory/drug-summary?drug_id={drug_id}",
            admin_token,
            200,
        ).json()
        assert drug_summary["items"][0]["sellable_quantity_min"] >= 0

        retail = request(
            "POST",
            "/api/v1/retail-orders",
            admin_token,
            201,
            json={"items": [{"drug_id": drug_id, "quantity_min_unit": 1}]},
        ).json()
        assert retail["prescription_no"].startswith("RET-")
        retail_id = retail["id"]
        retail_detail = request("GET", f"/api/v1/retail-orders/{retail_id}", admin_token, 200).json()
        retail_confirmed = request("POST", f"/api/v1/prescriptions/{retail_id}/confirm", admin_token, 200).json()
        retail_payment = request(
            "POST",
            f"/api/v1/prescriptions/{retail_id}/payments",
            admin_token,
            201,
            json={"amount": retail_confirmed["total_amount"], "channel": "CASH"},
        ).json()
        request("POST", f"/api/v1/payments/{retail_payment['id']}/confirm", admin_token, 200)
        paid_retail_orders = request("GET", "/api/v1/retail-orders", admin_token, 200, params={"status": "PAID", "page_size": 100}).json()
        assert any(item["id"] == retail_id for item in paid_retail_orders["items"])
        request(
            "POST",
            f"/api/v1/prescriptions/{retail_id}/dispense",
            admin_token,
            200,
            headers={"Idempotency-Key": f"retail-{suffix}"},
        )
        before_retail_return = physical_stock()
        retail_return = request(
            "POST",
            f"/api/v1/retail-orders/{retail_id}/returns",
            admin_token,
            201,
            json={
                "reason": "Retail customer return",
                "items": [{"prescription_item_id": retail_detail["items"][0]["id"], "quantity_to_return": 1, "action": "RESTOCK"}],
            },
        ).json()
        assert retail_return["patient_id"] is None
        assert retail_return["refund_order"]["amount"] == "-2.0000"
        assert physical_stock() == before_retail_return
        rejected_retail_refund = request(
            "POST",
            f"/api/v1/payments/refunds/{retail_return['refund_order']['id']}/reject",
            admin_token,
            200,
            json={"reason": "Returned goods did not meet the refund policy"},
        ).json()
        assert rejected_retail_refund["status"] == "VOID"
        assert rejected_retail_refund["reason"] == "Retail customer return"
        assert rejected_retail_refund["rejection_reason"] == "Returned goods did not meet the refund policy"
        assert physical_stock() == before_retail_return
        retail_returns = request("GET", f"/api/v1/retail-orders/{retail_id}/returns", admin_token, 200).json()
        assert retail_returns[0]["status"] == "VOID"
        request(
            "PATCH",
            f"/api/v1/inventory/drugs/{drug_id}/classification",
            admin_token,
            200,
            json={"dispensing_category": "RX", "reimbursement_category": "CLASS_B"},
        )
        restricted_retail = client.post(
            "/api/v1/retail-orders",
            headers=auth_headers(admin_token),
            json={"items": [{"drug_id": drug_id, "quantity_min_unit": 1}]},
        )
        assert restricted_retail.status_code == 422
        historical_candidate = request(
            "POST",
            f"/api/v1/patients/{patient_id}/medical-records",
            doc_token,
            201,
            json={"chief_complaint": "Historical record", "diagnoses": [{"icd_code": "J00.000", "description": "Historical"}]},
        ).json()
        request(
            "POST",
            f"/api/v1/patients/{patient_id}/medical-records",
            doc_token,
            201,
            json={"chief_complaint": "Newest record", "diagnoses": [{"icd_code": "J00.000", "description": "Newest"}]},
        )
        listed_records = request(
            "GET",
            f"/api/v1/patients/{patient_id}/medical-records",
            doc_token,
            200,
            params={"page_size": 100},
        ).json()["items"]
        listed_historical = next(item for item in listed_records if item["id"] == historical_candidate["id"])
        assert listed_historical["is_locked"] is True
        assert listed_historical["allows_addendum"] is False
        historical_edit = client.patch(
            f"/api/v1/patients/{patient_id}/medical-records/{historical_candidate['id']}",
            headers=auth_headers(doc_token),
            json={"chief_complaint": "Should not edit", "diagnoses": [{"icd_code": "J00.000", "description": "Blocked"}]},
        )
        assert historical_edit.status_code == 409
        historical_addendum = client.post(
            f"/api/v1/patients/{patient_id}/medical-records/{historical_candidate['id']}/addenda",
            headers=auth_headers(doc_token),
            json={"content": "Historical records must remain immutable."},
        )
        assert historical_addendum.status_code == 409
        request(
            "PATCH",
            f"/api/v1/users/{doc['id']}/status",
            admin_token,
            200,
            json={"is_active": False},
        )

        password_change = client.post(
            "/api/v1/auth/change-password",
            headers=auth_headers(nurse_token),
            json={"current_password": nurse_password, "new_password": "NursePassword456!"},
        )
        assert password_change.status_code == 204, password_change.text
        revoked_after_password_change = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": nurse_refresh_token},
        )
        assert revoked_after_password_change.status_code == 401

        # Printing: the clinic profile feeds every document header, and each sheet
        # becomes a print_records row so the audit trigger captures the disclosure.
        empty_profile = request("GET", "/api/v1/system/clinic-profile", admin_token, 200).json()
        assert empty_profile["document_language"] in {"zh-CN", "en-US", "ja-JP"}
        try:
            saved_profile = request(
                "PUT",
                "/api/v1/system/clinic-profile",
                admin_token,
                200,
                json={
                    "clinic_name": "Nekolinic Test Clinic",
                    "license_no": "PDY-TEST-0001",
                    "address": "1 Test Street",
                    "phone": "010-0000-0000",
                    "document_language": "zh-CN",
                    "receipt_footer_note": "Thank you.",
                },
            ).json()
            assert saved_profile["clinic_name"] == "Nekolinic Test Clinic"
            assert saved_profile["logo_path"] is None
        finally:
            restored = request("PUT", "/api/v1/system/clinic-profile", admin_token, 200, json=empty_profile)
            assert restored.json() == empty_profile
        # A non-admin can read the profile (it is needed to print) but not rewrite it.
        request("GET", "/api/v1/system/clinic-profile", nurse_token, 200)
        forbidden_profile_write = client.put(
            "/api/v1/system/clinic-profile",
            headers=auth_headers(nurse_token),
            json={"clinic_name": "Should not apply", "document_language": "zh-CN"},
        )
        assert forbidden_profile_write.status_code == 403

        first_copy = request(
            "POST",
            "/api/v1/system/print-records",
            admin_token,
            201,
            json={"document_kind": "PRESCRIPTION", "document_id": prescription_id, "paper": "A5_LANDSCAPE"},
        ).json()
        assert first_copy["copy_no"] == 1
        assert first_copy["operator_name"] == "Workflow Admin"
        reprint = request(
            "POST",
            "/api/v1/system/print-records",
            admin_token,
            201,
            json={"document_kind": "PRESCRIPTION", "document_id": prescription_id, "paper": "A5_LANDSCAPE"},
        ).json()
        assert reprint["copy_no"] == 2, "a second print must be numbered as a reprint"
        receipt_copy = request(
            "POST",
            "/api/v1/system/print-records",
            admin_token,
            201,
            json={"document_kind": "RETAIL_RECEIPT", "document_id": retail_id, "paper": "RECEIPT_80"},
        ).json()
        # Copy numbers are per document, so the receipt starts again at 1.
        assert receipt_copy["copy_no"] == 1
        print_summary = request(
            "GET",
            "/api/v1/system/print-records/summary",
            admin_token,
            200,
            params={"document_kind": "PRESCRIPTION", "document_id": prescription_id},
        ).json()
        assert print_summary["copy_count"] == 2
        assert print_summary["last_printed_at"] is not None
        listed_prints = request(
            "GET",
            "/api/v1/system/print-records",
            admin_token,
            200,
            params={"document_kind": "PRESCRIPTION", "document_id": prescription_id},
        ).json()
        assert [item["copy_no"] for item in listed_prints] == [1, 2]
        # A receipt id is not a prescription, so the kind must be checked, not assumed.
        mismatched_kind = client.post(
            "/api/v1/system/print-records",
            headers=auth_headers(admin_token),
            json={"document_kind": "PRESCRIPTION", "document_id": retail_id, "paper": "A5_LANDSCAPE"},
        )
        assert mismatched_kind.status_code == 404
        missing_document = client.post(
            "/api/v1/system/print-records",
            headers=auth_headers(admin_token),
            json={"document_kind": "MEDICAL_RECORD", "document_id": str(uuid4()), "paper": "A4"},
        )
        assert missing_document.status_code == 404

        printed_audit = request(
            "GET",
            "/api/v1/operations/audit-logs",
            admin_token,
            200,
            params={"table_name": "print_records", "page_size": 100},
        ).json()
        assert printed_audit["total"] >= 3, "printing must land in the audit trail through the row trigger"
        assert {item["after_data"]["copy_no"] for item in printed_audit["items"]} >= {1, 2}

        audit_logs = request("GET", "/api/v1/operations/audit-logs", admin_token, 200).json()
        assert audit_logs["total"] > 0
        assert all("password_hash" not in (item["before_data"] or {}) for item in audit_logs["items"])
        assert all("password_hash" not in (item["after_data"] or {}) for item in audit_logs["items"])
        audit_operations = request("GET", "/api/v1/operations/audit-operations", admin_token, 200).json()
        assert audit_operations["total"] > 0
        operation_id = audit_operations["items"][0]["id"]
        operation_details = request(
            "GET", f"/api/v1/operations/audit-operations/{operation_id}/details", admin_token, 200,
        ).json()
        assert operation_details
        assert all(item["event_id"] == operation_id for item in operation_details)
        audit_export = client.get("/api/v1/operations/audit-logs/export", headers=auth_headers(admin_token))
        assert audit_export.status_code == 200, audit_export.text
        assert audit_export.headers["content-type"].startswith("text/csv")
        assert "table_name" in audit_export.content.decode("utf-8-sig")

        request(
            "POST",
            "/api/v1/auth/logout",
            admin_token,
            204,
            json={"refresh_token": refreshed_admin_tokens["refresh_token"]},
        )
        revoked_after_logout = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refreshed_admin_tokens["refresh_token"]},
        )
        assert revoked_after_logout.status_code == 401

        print(
            {
                "admin_id": str(admin_id),
                "patient_id": patient_id,
                "drug_id": drug_id,
                "batch_id": batch_id,
                "prescription_id": prescription_id,
                "duplicate_patient_id": duplicate_id,
                "audit_log_total": audit_logs["total"],
            }
        )
