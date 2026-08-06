"""PostgreSQL LISTEN/NOTIFY bridge for workflow outbox records."""
import asyncio
import logging
from datetime import datetime, timezone
from sqlalchemy import select

from app.application.workflow_hub import workflow_hub
from app.infrastructure.database.models import NotificationOutbox, PaymentOrder, PaymentRefundOrder, Prescription
from app.application.workflow_service import create_task, record_event
from app.infrastructure.database.session import SessionLocal
from app.shared.config import get_settings

logger = logging.getLogger(__name__)


def _async_dsn(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


async def _publish_pending() -> None:
    with SessionLocal() as session:
        rows = session.scalars(select(NotificationOutbox).where(NotificationOutbox.status == "PENDING").order_by(NotificationOutbox.created_at).limit(100)).all()
        for row in rows:
            message = dict(row.payload or {})
            message["outbox_id"] = str(row.id)
            await workflow_hub.publish(message)
            row.status = "SENT"
            row.delivered_at = datetime.now(timezone.utc)
            row.attempt_count += 1
        if rows:
            session.commit()


def reconcile_workflow_tasks() -> None:
    """Idempotently rebuild missing tasks after downtime or a lost NOTIFY wake-up."""
    with SessionLocal() as session:
        confirmed = session.scalars(select(Prescription).where(Prescription.status == "CONFIRMED")).all()
        for prescription in confirmed:
            payment = session.scalar(select(PaymentOrder.id).where(PaymentOrder.prescription_id == prescription.id))
            if payment is None:
                event = record_event(session, event_type="prescription.confirmed", aggregate_type="prescription", aggregate_id=prescription.id, operator_id=None, payload={}, dedupe_key=f"prescription.confirmed:{prescription.id}")
                create_task(session, event, task_type="PAYMENT_REQUIRED", audience_role="nurse", priority=50, dedupe_key=f"PAYMENT_REQUIRED:{prescription.id}")
        pending = session.scalars(select(PaymentOrder).where(PaymentOrder.status == "PENDING")).all()
        for payment in pending:
            event = record_event(session, event_type="payment.pending", aggregate_type="payment", aggregate_id=payment.id, operator_id=None, payload={}, dedupe_key=f"payment.pending:{payment.id}")
            create_task(session, event, task_type="PAYMENT_CONFIRM_PENDING", audience_role="nurse", priority=70, dedupe_key=f"PAYMENT_CONFIRM:{payment.id}")
        paid = session.scalars(select(Prescription).where(Prescription.status == "PAID")).all()
        for prescription in paid:
            event = record_event(session, event_type="prescription.paid", aggregate_type="prescription", aggregate_id=prescription.id, operator_id=None, payload={}, dedupe_key=f"prescription.paid:{prescription.id}")
            create_task(session, event, task_type="DISPENSE_PENDING", audience_role="nurse", priority=80, dedupe_key=f"DISPENSE:{prescription.id}")
        refunds = session.scalars(select(PaymentRefundOrder).where(PaymentRefundOrder.status == "PENDING")).all()
        for refund in refunds:
            event = record_event(session, event_type="refund.pending", aggregate_type="refund", aggregate_id=refund.id, operator_id=None, payload={}, dedupe_key=f"refund.pending:{refund.id}")
            create_task(session, event, task_type="REFUND_CONFIRM_PENDING", audience_role="nurse", priority=60, dedupe_key=f"REFUND_CONFIRM:{refund.id}")
        session.commit()


async def listen_workflow_outbox(stop_event: asyncio.Event) -> None:
    """Listen when PostgreSQL is available; fallback to safe compensation polling."""
    try:
        reconcile_workflow_tasks()
    except Exception:
        logger.exception("workflow reconciliation failed during startup")
    await _publish_pending()
    try:
        import psycopg
        conn = await psycopg.AsyncConnection.connect(_async_dsn(get_settings().database_url), autocommit=True)
        await conn.execute("LISTEN nekolinic_workflow_outbox")
        async with conn:
            async for notification in conn.notifies():
                await _publish_pending()
                if stop_event.is_set():
                    break
    except Exception:
        logger.exception("workflow LISTEN unavailable; using compensation polling")
        while not stop_event.is_set():
            try:
                await _publish_pending()
            except Exception:
                logger.exception("workflow outbox compensation scan failed")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=30)
            except asyncio.TimeoutError:
                pass
