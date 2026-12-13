"""Receiver callback keputusan approval manual Keuangan (202).

Keuangan mengirim POST /api/v1/external/approvals/{id} dengan Idempotency-Key
approval:{id}:{status} dan payload:
    {approval_id, kind, reference, status, reason, decided_by, decided_at, result}
status = APPROVED/REJECTED (row.status saat keputusan). result = body hasil
posting asli bila disetujui (json.loads(result_json)), None bila ditolak.
Hanya modul FINANCE yang boleh memanggil (get_calling_module).
"""
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.clock import local_date
from app.database import get_db
from app.enums import SalesOrderStatus, SourceModule, SyncStatus
from app.models import Complaint, CreditNote, CustomerAdvance, SalesOrder
from app.security import get_calling_module, replay_idempotent, store_idempotent

router = APIRouter(tags=["Integrasi Keuangan"])

SO_KINDS = {"INVOICE", "CUSTOMER_ADVANCE", "CUSTOMER_ADVANCE_REFUND"}


class ApprovalDecisionCallback(BaseModel):
    model_config = ConfigDict(extra="allow")

    approval_id: int | None = None
    kind: str
    reference: str | None = None
    status: str
    reason: str | None = None
    decided_by: str | None = None
    decided_at: str | None = None
    result: dict | None = None


def _result_of(payload: ApprovalDecisionCallback) -> dict:
    return payload.result if isinstance(payload.result, dict) else {}


def _find_order(db: Session, reference: str | None) -> SalesOrder:
    if reference:
        order = (
            db.query(SalesOrder)
            .filter((SalesOrder.order_number == reference) | (SalesOrder.id == reference))
            .first()
        )
        if order is not None:
            return order
    raise HTTPException(status_code=404, detail=f"Sales order '{reference}' tidak dikenal CRM")


def _find_complaint(db: Session, reference: str | None) -> Complaint:
    if reference:
        complaint = (
            db.query(Complaint)
            .filter((Complaint.complaint_number == reference) | (Complaint.id == reference))
            .first()
        )
        if complaint is not None:
            return complaint
    raise HTTPException(status_code=404, detail=f"Komplain '{reference}' tidak dikenal CRM")


def _apply_result(kind: str, entity, result: dict, db: Session) -> None:
    if kind == "INVOICE" and isinstance(entity, SalesOrder):
        invoice_id = result.get("invoice_id") or result.get("id")
        invoice_no = result.get("invoice_no") or result.get("invoice_number")
        if invoice_id or invoice_no:
            entity.invoice_id = str(invoice_id or invoice_no)
            entity.invoice_number = str(invoice_no or invoice_id)
        if result.get("total_minor") is not None:
            entity.invoice_total = result["total_minor"]
        if result.get("due_date"):
            try:
                entity.invoice_due_date = date.fromisoformat(str(result["due_date"])[:10])
            except ValueError:
                pass
        receivable = result.get("receivable_minor")
        if receivable is not None:
            entity.outstanding_amount = receivable
            if result.get("total_minor") is not None:
                entity.paid_amount = result["total_minor"] - receivable
        elif result.get("total_minor") is not None:
            entity.outstanding_amount = result["total_minor"]
        status_map = {"ISSUED": "UNPAID", "PARTIALLY_PAID": "PARTIAL", "PAID": "PAID"}
        if result.get("status"):
            entity.payment_status = status_map.get(str(result["status"]).upper(), entity.payment_status)
    elif kind == "CUSTOMER_ADVANCE_REFUND" and isinstance(entity, SalesOrder):
        from app.routers.sales_orders import _record_status

        _record_status(entity, SalesOrderStatus.CANCELLED, SourceModule.CRM,
                       "Dibatalkan CRM setelah DP direfund Keuangan (approval manual disetujui)")
    elif kind == "CUSTOMER_ADVANCE" and isinstance(entity, SalesOrder):
        ref = result.get("advance_id") or result.get("customer_advance_id") or result.get("id")
        if ref:
            entity.advance_reference = str(ref)
            if not db.query(CustomerAdvance).filter(
                CustomerAdvance.sales_order_id == entity.id,
                CustomerAdvance.finance_advance_id == str(ref),
            ).first():
                try:
                    received_on = date.fromisoformat(str(result["received_on"])[:10])
                except (KeyError, TypeError, ValueError):
                    received_on = local_date(entity.advance_received_at)
                db.add(CustomerAdvance(
                    sales_order_id=entity.id,
                    amount=result.get("amount_minor") if result.get("amount_minor") is not None else entity.advance_amount,
                    received_on=received_on, finance_advance_id=str(ref),
                ))
    elif kind == "CREDIT_NOTE" and isinstance(entity, Complaint):
        ref = result.get("credit_note_id") or result.get("credit_note_no") or result.get("id")
        if ref:
            entity.credit_note_id = str(ref)
        # Samakan dengan alur langsung _send_credit_note: sisa piutang pesanan
        # turun sebesar credit note, dan baris CreditNote cermin tercatat.
        order = entity.sales_order
        if order is not None and result.get("receivable_minor") is not None:
            order.outstanding_amount = result["receivable_minor"]
        if ref and order is not None and entity.credit_amount is not None and entity.credit_issued_on is not None:
            if not db.query(CreditNote).filter(CreditNote.complaint_id == entity.id).first():
                db.add(CreditNote(
                    complaint_id=entity.id, amount=entity.credit_amount,
                    total_amount=result.get("total_minor"), issued_on=entity.credit_issued_on,
                    finance_credit_note_id=str(ref),
                ))


@router.post("/api/v1/external/approvals/{approval_id}")
def approval_decision_callback(
    approval_id: int,
    payload: ApprovalDecisionCallback,
    request: Request,
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_calling_module),
    idempotency_key: str | None = Header(default=None),
):
    """Callback keputusan approval manual dari Keuangan. FINANCE-only."""
    if caller != SourceModule.FINANCE:
        raise HTTPException(status_code=403, detail="Hanya modul Keuangan yang boleh mengirim keputusan approval")

    kind = payload.kind.upper()
    status_value = payload.status.upper()
    hashed_payload = {"approval_id": approval_id, **payload.model_dump(mode="json")}
    cached = replay_idempotent(db, idempotency_key, hashed_payload)
    if cached is not None:
        return cached

    result = _result_of(payload)
    if kind in SO_KINDS:
        entity = _find_order(db, payload.reference)
    elif kind == "CREDIT_NOTE":
        entity = _find_complaint(db, payload.reference)
    else:
        raise HTTPException(
            status_code=422,
            detail={"code": "UNKNOWN_APPROVAL_KIND", "message": f"Kind approval '{kind}' bukan milik CRM"},
        )

    entity.finance_approval_id = str(payload.approval_id or approval_id)
    if status_value == "APPROVED":
        _apply_result(kind, entity, result, db)
        entity.sync_status = SyncStatus.APPROVED
        entity.sync_error = None
        if kind == "CUSTOMER_ADVANCE" and isinstance(entity, SalesOrder):
            # DP disetujui: lanjutkan alur langsung yang tertunda selama 202.
            from app.routers.sales_orders import _needs_production_request, _send_production_request

            if _needs_production_request(entity):
                error = _send_production_request(entity)
                if error:
                    entity.sync_error = error
    elif status_value == "REJECTED":
        entity.sync_status = SyncStatus.REJECTED
        entity.sync_error = payload.reason
    else:
        raise HTTPException(
            status_code=422,
            detail={"code": "UNKNOWN_APPROVAL_STATUS", "message": f"Status approval '{status_value}' tidak dikenal"},
        )

    body = {
        "approval_id": approval_id,
        "kind": kind,
        "status": status_value,
        "reference": payload.reference,
        "finance_approval_id": entity.finance_approval_id,
        "sync_status": entity.sync_status.value,
        "result_applied": bool(result),
    }
    db.commit()
    db.refresh(entity)
    store_idempotent(db, idempotency_key, hashed_payload, body)
    db.commit()
    return body
