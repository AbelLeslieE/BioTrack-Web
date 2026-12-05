from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.auth import get_current_user, require_roles
from backend.database import get_db
from backend.models.asset import Asset
from backend.models.asset_gate_pass import AssetGatePass
from backend.models.operational_audit import OperationalAudit
from backend.models.user import User
from backend.services.operational_audit import record_operational_audit


router = APIRouter(prefix="/api/gate-passes", tags=["Asset gate passes"], dependencies=[Depends(get_current_user)])

ACTIVE_STATUSES = {"Biomedical Review", "Pending HOD Approval", "Approved", "Exited", "Pending Approval"}
AUDIT_LABELS = {
    "gate_pass_requested": "Department submitted outward request",
    "biomedical_verified": "Biomedical Engineering verified and forwarded",
    "biomedical_rejected": "Biomedical Engineering rejected request",
    "gate_pass_approved": "Biomedical HOD approved and generated gate pass",
    "gate_pass_rejected": "Biomedical HOD rejected request",
    "asset_exited": "Asset left the hospital",
    "asset_returned": "Asset returned to the hospital",
}


class GatePassCreate(BaseModel):
    asset_id: int
    pass_type: str = "Returnable"
    purpose: str = Field(min_length=3, max_length=2000)
    destination: str = Field(min_length=2, max_length=300)
    recipient_name: str = Field(default="", max_length=200)
    carrier_name: str = Field(default="", max_length=200)
    vehicle_number: str = Field(default="", max_length=100)
    expected_exit_at: datetime | None = None
    expected_return_at: datetime | None = None

    @model_validator(mode="after")
    def validate_pass(self):
        if self.pass_type not in {"Returnable", "Non-returnable"}:
            raise ValueError("Pass type must be Returnable or Non-returnable.")
        if self.pass_type == "Returnable" and not self.expected_return_at:
            raise ValueError("Expected return date is required for a returnable gate pass.")
        if self.expected_exit_at and self.expected_return_at and self.expected_return_at <= self.expected_exit_at:
            raise ValueError("Expected return must be after the planned exit.")
        return self


class GatePassDecision(BaseModel):
    approved: bool
    note: str = Field(min_length=3, max_length=1000)


class GateMovement(BaseModel):
    note: str = Field(min_length=3, max_length=1000)
    occurred_at: datetime | None = None
    return_condition: str = Field(default="", max_length=1000)


def _require_role(current_user: User, *roles: str) -> None:
    if current_user.role not in roles:
        raise HTTPException(status_code=403, detail="This workflow action is not available to your role.")


def _visible_passes(db: Session, current_user: User):
    query = db.query(AssetGatePass).join(Asset, Asset.id == AssetGatePass.asset_id)
    if current_user.role == "User":
        department = (current_user.department or "").strip()
        if not department:
            return query.filter(AssetGatePass.id == -1)
        return query.filter(or_(AssetGatePass.requested_by == current_user.username, AssetGatePass.requester_department == department))
    if current_user.role in {"Manager", "BME", "BiomedicalHOD"}:
        return query
    if current_user.role in {"Electrical", "ElectricalHOD"}:
        return query.filter(Asset.service_team == "Electrical")
    if current_user.role in {"IT", "ITHOD"}:
        return query.filter(Asset.service_team == "IT")
    return query.filter(AssetGatePass.id == -1)


def _asset_for_department_request(db: Session, current_user: User, asset_id: int) -> Asset:
    asset = db.get(Asset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found.")
    if current_user.role == "User":
        user_department = (current_user.department or "").strip().casefold()
        if not user_department or user_department != (asset.department or "").strip().casefold():
            raise HTTPException(status_code=403, detail="You can request a gate pass only for an asset assigned to your department.")
    return asset


def _asset_for_biomedical_workflow(db: Session, asset_id: int) -> Asset:
    asset = db.get(Asset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="The asset linked to this request no longer exists.")
    return asset


def _serialize(gate_pass: AssetGatePass, asset: Asset) -> dict:
    return {
        "id": gate_pass.id,
        "request_number": gate_pass.request_number or gate_pass.pass_number,
        "pass_number": gate_pass.pass_number if gate_pass.status in {"Approved", "Exited", "Returned"} else None,
        "asset_id": gate_pass.asset_id,
        "asset_code": asset.asset_code,
        "equipment_name": asset.equipment_name,
        "manufacturer": asset.manufacturer,
        "model": asset.model,
        "serial_number": asset.serial_number,
        "department": asset.department,
        "location": asset.location,
        "service_team": asset.service_team,
        "pass_type": gate_pass.pass_type,
        "purpose": gate_pass.purpose,
        "destination": gate_pass.destination,
        "recipient_name": gate_pass.recipient_name,
        "carrier_name": gate_pass.carrier_name,
        "vehicle_number": gate_pass.vehicle_number,
        "expected_exit_at": gate_pass.expected_exit_at,
        "expected_return_at": gate_pass.expected_return_at,
        "actual_exit_at": gate_pass.actual_exit_at,
        "actual_return_at": gate_pass.actual_return_at,
        "return_condition": gate_pass.return_condition,
        "status": gate_pass.status,
        "requester_department": gate_pass.requester_department,
        "requested_by": gate_pass.requested_by_name or gate_pass.requested_by,
        "biomedical_received_by": gate_pass.biomedical_received_by_name or gate_pass.biomedical_received_by,
        "biomedical_review_note": gate_pass.biomedical_review_note,
        "biomedical_received_at": gate_pass.biomedical_received_at,
        "approved_by": gate_pass.approved_by_name or gate_pass.approved_by,
        "approval_note": gate_pass.approval_note,
        "created_at": gate_pass.created_at,
        "approved_at": gate_pass.approved_at,
    }


@router.get("/")
def list_gate_passes(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    rows = _visible_passes(db, current_user).order_by(AssetGatePass.id.desc()).limit(500).all()
    assets = {asset.id: asset for asset in db.query(Asset).filter(Asset.id.in_([row.asset_id for row in rows] or [-1])).all()}
    return [_serialize(row, assets[row.asset_id]) for row in rows if row.asset_id in assets]


@router.post("/", dependencies=[Depends(require_roles("User", "Manager"))])
def create_gate_pass(payload: GatePassCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _require_role(current_user, "User", "Manager")
    asset = _asset_for_department_request(db, current_user, payload.asset_id)
    active = db.query(AssetGatePass).filter(AssetGatePass.asset_id == asset.id, AssetGatePass.status.in_(ACTIVE_STATUSES)).first()
    if active:
        raise HTTPException(status_code=409, detail=f"{active.request_number or active.pass_number} is already active for this asset.")
    requester_department = (current_user.department or asset.department or "").strip()
    row = AssetGatePass(
        pass_number="PENDING", asset_id=asset.id, pass_type=payload.pass_type, purpose=payload.purpose.strip(),
        destination=payload.destination.strip(), recipient_name=payload.recipient_name.strip() or None,
        carrier_name=payload.carrier_name.strip() or None, vehicle_number=payload.vehicle_number.strip() or None,
        expected_exit_at=payload.expected_exit_at, expected_return_at=payload.expected_return_at,
        requested_by=current_user.username, requested_by_name=current_user.name or current_user.username,
        requester_department=requester_department or None, previous_asset_status=asset.status, status="Biomedical Review",
    )
    db.add(row)
    db.flush()
    row.request_number = f"GPR-{datetime.now().year}-{row.id:06d}"
    row.pass_number = row.request_number
    record_operational_audit(db, "asset_gate_pass", row.id, "gate_pass_requested", row.purpose, current_user, after={"request_number": row.request_number, "asset_code": asset.asset_code, "destination": row.destination, "status": row.status})
    db.commit()
    db.refresh(row)
    return {"success": True, "gate_pass": _serialize(row, asset)}


@router.patch("/{pass_id}/biomedical-review", dependencies=[Depends(require_roles("BME"))])
def biomedical_review(pass_id: int, payload: GatePassDecision, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _require_role(current_user, "BME")
    row = db.get(AssetGatePass, pass_id)
    if not row or row.status not in {"Biomedical Review", "Pending Approval"}:
        raise HTTPException(status_code=409, detail="Only a request awaiting Biomedical review can be processed.")
    _asset_for_biomedical_workflow(db, row.asset_id)
    before = {"status": row.status}
    row.biomedical_received_by = current_user.username
    row.biomedical_received_by_name = current_user.name or current_user.username
    row.biomedical_review_note = payload.note.strip()
    row.biomedical_received_at = datetime.now()
    row.status = "Pending HOD Approval" if payload.approved else "Rejected"
    action = "biomedical_verified" if payload.approved else "biomedical_rejected"
    record_operational_audit(db, "asset_gate_pass", row.id, action, payload.note, current_user, before, {"status": row.status})
    db.commit()
    return {"success": True, "status": row.status}


@router.patch("/{pass_id}/hod-decision", dependencies=[Depends(require_roles("BiomedicalHOD"))])
def hod_decision(pass_id: int, payload: GatePassDecision, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _require_role(current_user, "BiomedicalHOD")
    row = db.get(AssetGatePass, pass_id)
    if not row or row.status != "Pending HOD Approval":
        raise HTTPException(status_code=409, detail="Only a Biomedical-verified request can be decided by the Biomedical HOD.")
    _asset_for_biomedical_workflow(db, row.asset_id)
    before = {"status": row.status, "pass_number": row.pass_number}
    row.status = "Approved" if payload.approved else "Rejected"
    row.approved_by = current_user.username
    row.approved_by_name = current_user.name or current_user.username
    row.approval_note = payload.note.strip()
    row.approved_at = datetime.now()
    if payload.approved:
        row.pass_number = f"GP-{datetime.now().year}-{row.id:06d}"
    record_operational_audit(db, "asset_gate_pass", row.id, "gate_pass_approved" if payload.approved else "gate_pass_rejected", payload.note, current_user, before, {"status": row.status, "pass_number": row.pass_number if payload.approved else None})
    db.commit()
    return {"success": True, "status": row.status, "pass_number": row.pass_number if payload.approved else None}


@router.patch("/{pass_id}/exit", dependencies=[Depends(require_roles("Manager", "BME"))])
def record_gate_exit(pass_id: int, payload: GateMovement, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _require_role(current_user, "Manager", "BME", "BiomedicalHOD")
    row = db.get(AssetGatePass, pass_id)
    if not row or row.status != "Approved":
        raise HTTPException(status_code=409, detail="The Biomedical HOD must approve the gate pass before the asset can leave.")
    asset = _asset_for_biomedical_workflow(db, row.asset_id)
    row.status = "Exited"
    row.actual_exit_at = payload.occurred_at or datetime.now()
    row.gate_exit_by = current_user.username
    asset.status = "Outside Hospital"
    record_operational_audit(db, "asset_gate_pass", row.id, "asset_exited", payload.note, current_user, {"asset_status": row.previous_asset_status}, {"asset_status": asset.status, "actual_exit_at": row.actual_exit_at})
    db.commit()
    return {"success": True, "status": row.status}


@router.patch("/{pass_id}/return", dependencies=[Depends(require_roles("Manager", "BME"))])
def record_gate_return(pass_id: int, payload: GateMovement, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _require_role(current_user, "Manager", "BME", "BiomedicalHOD")
    row = db.get(AssetGatePass, pass_id)
    if not row or row.status != "Exited" or row.pass_type != "Returnable":
        raise HTTPException(status_code=409, detail="Only an exited returnable asset can be received back.")
    asset = _asset_for_biomedical_workflow(db, row.asset_id)
    row.status = "Returned"
    row.actual_return_at = payload.occurred_at or datetime.now()
    row.gate_return_by = current_user.username
    row.return_condition = payload.return_condition.strip() or payload.note.strip()
    asset.status = row.previous_asset_status or "Active"
    record_operational_audit(db, "asset_gate_pass", row.id, "asset_returned", payload.note, current_user, {"asset_status": "Outside Hospital"}, {"asset_status": asset.status, "condition": row.return_condition})
    db.commit()
    return {"success": True, "status": row.status}


@router.get("/{pass_id}/history")
def gate_pass_history(pass_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    row = _visible_passes(db, current_user).filter(AssetGatePass.id == pass_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Gate-pass request not found.")
    entries = db.query(OperationalAudit).filter(OperationalAudit.entity_type == "asset_gate_pass", OperationalAudit.entity_id == str(row.id)).order_by(OperationalAudit.created_at.asc(), OperationalAudit.id.asc()).all()
    return [{"id": entry.id, "action": entry.action, "label": AUDIT_LABELS.get(entry.action, entry.action.replace("_", " ").title()), "reason": entry.reason, "actor": entry.actor_name or entry.actor_username or "System", "actor_role": entry.actor_role, "created_at": entry.created_at} for entry in entries]


def _display_date(value: datetime | None, fallback: str = "—") -> str:
    return value.strftime("%d %b %Y, %I:%M %p") if value else fallback


@router.get("/{pass_id}/print.pdf")
def print_gate_pass(pass_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    row = _visible_passes(db, current_user).filter(AssetGatePass.id == pass_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Gate pass not found.")
    if row.status not in {"Approved", "Exited", "Returned"}:
        raise HTTPException(status_code=409, detail="The printable gate pass is generated only after Biomedical HOD approval.")
    asset = _asset_for_biomedical_workflow(db, row.asset_id)
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=15 * mm, leftMargin=15 * mm, topMargin=13 * mm, bottomMargin=13 * mm)
    styles = getSampleStyleSheet()
    story = [Paragraph("LITTLE FLOWER HOSPITAL", styles["Title"]), Paragraph("ASSET OUTWARD GATE PASS", styles["Heading2"]), Paragraph(f"Gate Pass No: <b>{xml_escape(row.pass_number)}</b> &nbsp;&nbsp; Request No: {xml_escape(row.request_number or row.pass_number)}", styles["BodyText"]), Spacer(1, 4 * mm)]
    data = [
        ["Asset code", asset.asset_code or "—", "Status", row.status],
        ["Equipment", asset.equipment_name or "—", "Model", asset.model or "—"],
        ["Manufacturer", asset.manufacturer or "—", "Serial number", asset.serial_number or "—"],
        ["Department", asset.department or "—", "Location", asset.location or "—"],
        ["Destination", row.destination, "Pass type", row.pass_type],
        ["Recipient", row.recipient_name or "—", "Carrier", row.carrier_name or "—"],
        ["Vehicle number", row.vehicle_number or "—", "Planned exit", _display_date(row.expected_exit_at)],
        ["Expected return", _display_date(row.expected_return_at, "Not applicable"), "Actual exit", _display_date(row.actual_exit_at, "Not yet")],
    ]
    table = Table(data, colWidths=[31 * mm, 57 * mm, 30 * mm, 57 * mm])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.HexColor("#cbd5e1")), ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eff6ff")), ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eff6ff")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    approval_table = Table([
        ["Department requester", "Biomedical verification", "Biomedical HOD approval", "Security / Gate"],
        [f"{row.requested_by_name or row.requested_by}\n{_display_date(row.created_at)}", f"{row.biomedical_received_by_name or row.biomedical_received_by or '—'}\n{_display_date(row.biomedical_received_at)}", f"{row.approved_by_name or row.approved_by or '—'}\n{_display_date(row.approved_at)}", "Signature, date & time"],
    ], colWidths=[44 * mm] * 4, rowHeights=[9 * mm, 24 * mm])
    approval_table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eff6ff")), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [table, Spacer(1, 5 * mm), Paragraph(f"<b>Purpose:</b> {xml_escape(row.purpose)}", styles["BodyText"]), Paragraph(f"<b>Biomedical verification note:</b> {xml_escape(row.biomedical_review_note or '—')}", styles["BodyText"]), Paragraph(f"<b>HOD approval note:</b> {xml_escape(row.approval_note or '—')}", styles["BodyText"]), Spacer(1, 9 * mm), approval_table, Spacer(1, 5 * mm), Paragraph("This gate pass is valid only for the asset, destination and movement recorded above. Security must record the actual exit and return.", styles["BodyText"])]
    document.build(story)
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{row.pass_number}.pdf"'})
