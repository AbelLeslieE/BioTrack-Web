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
from sqlalchemy.orm import Session

from backend.auth import get_current_user, require_roles
from backend.database import get_db
from backend.models.asset import Asset
from backend.models.asset_gate_pass import AssetGatePass
from backend.models.user import User
from backend.services.operational_audit import record_operational_audit
from backend.services.service_team import scope_to_team


router = APIRouter(prefix="/api/gate-passes", tags=["Asset gate passes"], dependencies=[Depends(get_current_user)])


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


def _visible_passes(db: Session, current_user: User):
    query = db.query(AssetGatePass).join(Asset, Asset.id == AssetGatePass.asset_id)
    return scope_to_team(query, Asset, current_user)


def _asset_visible(db: Session, current_user: User, asset_id: int) -> Asset:
    asset = scope_to_team(db.query(Asset), Asset, current_user).filter(Asset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found or not available to this service team.")
    return asset


def _serialize(gate_pass: AssetGatePass, asset: Asset) -> dict:
    return {
        "id": gate_pass.id, "pass_number": gate_pass.pass_number, "asset_id": gate_pass.asset_id,
        "asset_code": asset.asset_code, "equipment_name": asset.equipment_name, "serial_number": asset.serial_number,
        "department": asset.department, "location": asset.location, "service_team": asset.service_team,
        "pass_type": gate_pass.pass_type, "purpose": gate_pass.purpose, "destination": gate_pass.destination,
        "recipient_name": gate_pass.recipient_name, "carrier_name": gate_pass.carrier_name,
        "vehicle_number": gate_pass.vehicle_number, "expected_exit_at": gate_pass.expected_exit_at,
        "expected_return_at": gate_pass.expected_return_at, "actual_exit_at": gate_pass.actual_exit_at,
        "actual_return_at": gate_pass.actual_return_at, "return_condition": gate_pass.return_condition,
        "status": gate_pass.status, "requested_by": gate_pass.requested_by_name or gate_pass.requested_by,
        "approved_by": gate_pass.approved_by_name or gate_pass.approved_by, "approval_note": gate_pass.approval_note,
        "created_at": gate_pass.created_at, "approved_at": gate_pass.approved_at,
    }


@router.get("/")
def list_gate_passes(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    rows = _visible_passes(db, current_user).order_by(AssetGatePass.id.desc()).limit(500).all()
    assets = {asset.id: asset for asset in db.query(Asset).filter(Asset.id.in_([row.asset_id for row in rows] or [-1])).all()}
    return [_serialize(row, assets[row.asset_id]) for row in rows if row.asset_id in assets]


@router.post("/", dependencies=[Depends(require_roles("Manager", "BME", "Electrical", "IT"))])
def create_gate_pass(payload: GatePassCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    asset = _asset_visible(db, current_user, payload.asset_id)
    active = db.query(AssetGatePass).filter(AssetGatePass.asset_id == asset.id, AssetGatePass.status.in_(["Pending Approval", "Approved", "Exited"])).first()
    if active:
        raise HTTPException(status_code=409, detail=f"{active.pass_number} is already active for this asset.")
    row = AssetGatePass(
        pass_number="PENDING", asset_id=asset.id, pass_type=payload.pass_type, purpose=payload.purpose.strip(),
        destination=payload.destination.strip(), recipient_name=payload.recipient_name.strip() or None,
        carrier_name=payload.carrier_name.strip() or None, vehicle_number=payload.vehicle_number.strip() or None,
        expected_exit_at=payload.expected_exit_at, expected_return_at=payload.expected_return_at,
        requested_by=current_user.username, requested_by_name=current_user.name or current_user.username,
        previous_asset_status=asset.status,
    )
    db.add(row)
    db.flush()
    row.pass_number = f"GP-{datetime.now().year}-{row.id:06d}"
    record_operational_audit(db, "asset_gate_pass", row.id, "gate_pass_requested", row.purpose, current_user, after={"pass_number": row.pass_number, "asset_code": asset.asset_code, "destination": row.destination})
    db.commit()
    db.refresh(row)
    return {"success": True, "gate_pass": _serialize(row, asset)}


@router.patch("/{pass_id}/decision", dependencies=[Depends(require_roles("Manager"))])
def decide_gate_pass(pass_id: int, payload: GatePassDecision, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    row = db.get(AssetGatePass, pass_id)
    if not row or row.status != "Pending Approval":
        raise HTTPException(status_code=409, detail="Only a pending gate pass can be approved or rejected.")
    before = {"status": row.status}
    row.status = "Approved" if payload.approved else "Rejected"
    row.approved_by = current_user.username
    row.approved_by_name = current_user.name or current_user.username
    row.approval_note = payload.note.strip()
    row.approved_at = datetime.now()
    record_operational_audit(db, "asset_gate_pass", row.id, "gate_pass_approved" if payload.approved else "gate_pass_rejected", payload.note, current_user, before, {"status": row.status})
    db.commit()
    return {"success": True, "status": row.status}


@router.patch("/{pass_id}/exit", dependencies=[Depends(require_roles("Manager", "BME", "Electrical", "IT"))])
def record_gate_exit(pass_id: int, payload: GateMovement, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    row = db.get(AssetGatePass, pass_id)
    if not row or row.status != "Approved":
        raise HTTPException(status_code=409, detail="The gate pass must be approved before the asset can leave.")
    asset = _asset_visible(db, current_user, row.asset_id)
    row.status = "Exited"
    row.actual_exit_at = payload.occurred_at or datetime.now()
    row.gate_exit_by = current_user.username
    asset.status = "Outside Hospital"
    record_operational_audit(db, "asset_gate_pass", row.id, "asset_exited", payload.note, current_user, {"asset_status": row.previous_asset_status}, {"asset_status": asset.status, "actual_exit_at": row.actual_exit_at})
    db.commit()
    return {"success": True, "status": row.status}


@router.patch("/{pass_id}/return", dependencies=[Depends(require_roles("Manager", "BME", "Electrical", "IT"))])
def record_gate_return(pass_id: int, payload: GateMovement, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    row = db.get(AssetGatePass, pass_id)
    if not row or row.status != "Exited" or row.pass_type != "Returnable":
        raise HTTPException(status_code=409, detail="Only an exited returnable asset can be received back.")
    asset = _asset_visible(db, current_user, row.asset_id)
    row.status = "Returned"
    row.actual_return_at = payload.occurred_at or datetime.now()
    row.gate_return_by = current_user.username
    row.return_condition = payload.return_condition.strip() or payload.note.strip()
    asset.status = row.previous_asset_status or "Active"
    record_operational_audit(db, "asset_gate_pass", row.id, "asset_returned", payload.note, current_user, {"asset_status": "Outside Hospital"}, {"asset_status": asset.status, "condition": row.return_condition})
    db.commit()
    return {"success": True, "status": row.status}


@router.get("/{pass_id}/print.pdf")
def print_gate_pass(pass_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    row = _visible_passes(db, current_user).filter(AssetGatePass.id == pass_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Gate pass not found.")
    if row.status not in {"Approved", "Exited", "Returned"}:
        raise HTTPException(status_code=409, detail="A printable pass is available only after approval.")
    asset = db.get(Asset, row.asset_id)
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    styles = getSampleStyleSheet()
    story = [Paragraph("LITTLE FLOWER HOSPITAL", styles["Title"]), Paragraph("ASSET OUTWARD GATE PASS", styles["Heading2"]), Spacer(1, 5 * mm)]
    data = [
        ["Gate pass", row.pass_number, "Status", row.status],
        ["Asset code", asset.asset_code, "Service team", asset.service_team],
        ["Equipment", asset.equipment_name, "Serial number", asset.serial_number or "—"],
        ["Department / location", f"{asset.department or '—'} / {asset.location or '—'}", "Pass type", row.pass_type],
        ["Destination", row.destination, "Recipient", row.recipient_name or "—"],
        ["Carrier / vehicle", f"{row.carrier_name or '—'} / {row.vehicle_number or '—'}", "Planned exit", str(row.expected_exit_at or "—")],
        ["Expected return", str(row.expected_return_at or "Not applicable"), "Actual exit", str(row.actual_exit_at or "Not yet")],
    ]
    table = Table(data, colWidths=[32 * mm, 56 * mm, 31 * mm, 56 * mm])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.HexColor("#cbd5e1")), ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eff6ff")), ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eff6ff")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story += [table, Spacer(1, 6 * mm), Paragraph(f"<b>Purpose:</b> {xml_escape(row.purpose)}", styles["BodyText"]), Spacer(1, 12 * mm), Table([["Requested by", "Approved by", "Security / Gate"], [row.requested_by_name or row.requested_by, row.approved_by_name or row.approved_by or "", "Signature & time"]], colWidths=[58 * mm] * 3, rowHeights=[8 * mm, 18 * mm], style=TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eff6ff")), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))]
    document.build(story)
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{row.pass_number}.pdf"'})
