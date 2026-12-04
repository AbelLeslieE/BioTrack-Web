"""Demand forecasting and equipment reliability indicators from BioTrack history."""

import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from backend.models.asset import Asset
from backend.models.inventory import Inventory
from backend.models.request import Request
from backend.services.repair_costs import incurred_cost_components


def _parts_from_request(request: Request) -> list[dict]:
    value = request.consumed_spare_parts or (request.spare_parts if request.stock_deducted else None)
    try:
        parts = json.loads(value or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    return [part for part in parts if isinstance(part, dict) and part.get("inventory_id")]


def spare_part_forecast(
    db: Session,
    service_team: str | None = None,
    lookback_days: int = 90,
    horizon_days: int = 30,
) -> list[dict]:
    cutoff = datetime.now() - timedelta(days=lookback_days)
    request_query = db.query(Request).filter(Request.call_received_datetime >= cutoff)
    if service_team:
        request_query = request_query.filter(Request.service_team == service_team)
    usage: dict[int, int] = defaultdict(int)
    calls: dict[int, set[int]] = defaultdict(set)
    for request in request_query.all():
        for part in _parts_from_request(request):
            inventory_id = int(part["inventory_id"])
            usage[inventory_id] += max(0, int(part.get("quantity") or 0))
            calls[inventory_id].add(request.id)

    inventory_query = db.query(Inventory)
    if service_team:
        inventory_query = inventory_query.filter(Inventory.service_team == service_team)
    forecasts = []
    for item in inventory_query.order_by(Inventory.service_team, Inventory.item_name).all():
        consumed = usage.get(item.id, 0)
        daily_use = consumed / max(1, lookback_days)
        available = max(0, int(item.current_stock or 0) - int(item.reserved_stock or 0))
        expected = math.ceil(daily_use * horizon_days)
        projected = available - expected
        days_remaining = round(available / daily_use, 1) if daily_use > 0 else None
        threshold = int(item.minimum_stock or 0)
        warning = bool(
            available <= threshold
            or projected <= threshold
            or (days_remaining is not None and days_remaining <= horizon_days)
        )
        reorder_quantity = max(0, math.ceil(expected * 1.25 + threshold - available))
        forecasts.append({
            "inventory_id": item.id,
            "bpk_number": item.bpk_number,
            "item_name": item.item_name,
            "service_team": item.service_team,
            "available_stock": available,
            "minimum_stock": threshold,
            "used_last_90_days": consumed,
            "usage_calls": len(calls.get(item.id, set())),
            "average_daily_use": round(daily_use, 3),
            "expected_30_day_use": expected,
            "projected_stock": projected,
            "days_remaining": days_remaining,
            "warning": warning,
            "reorder_quantity": reorder_quantity,
        })
    return sorted(forecasts, key=lambda row: (not row["warning"], row["days_remaining"] is None, row["days_remaining"] or 999999, row["item_name"]))


def equipment_reliability_insights(
    db: Session,
    service_team: str | None = None,
    lookback_days: int = 180,
) -> list[dict]:
    cutoff = datetime.now() - timedelta(days=lookback_days)
    recent_query = db.query(Request).filter(
        Request.equipment_identifier.is_not(None),
        Request.call_received_datetime >= cutoff,
    )
    all_query = db.query(Request).filter(Request.equipment_identifier.is_not(None))
    if service_team:
        recent_query = recent_query.filter(Request.service_team == service_team)
        all_query = all_query.filter(Request.service_team == service_team)
    recent = recent_query.all()
    all_requests = all_query.all()
    grouped_recent: dict[str, list[Request]] = defaultdict(list)
    grouped_all: dict[str, list[Request]] = defaultdict(list)
    for request in recent:
        grouped_recent[request.equipment_identifier].append(request)
    for request in all_requests:
        grouped_all[request.equipment_identifier].append(request)
    assets = {
        asset.asset_code: asset
        for asset in db.query(Asset).filter(Asset.asset_code.in_(list(grouped_all) or [""])).all()
    }

    results = []
    for asset_code, calls in grouped_recent.items():
        asset = assets.get(asset_code)
        categories = Counter((call.problem_category or "Unspecified") for call in calls)
        repeated_category, repeated_count = categories.most_common(1)[0]
        downtime = round(sum(float(call.final_downtime_hours or 0) for call in calls), 2)
        all_cost = round(sum(sum(incurred_cost_components(call)) for call in grouped_all[asset_code]), 2)
        purchase_value = float(asset.purchase_value or 0) if asset else 0
        cost_ratio = round(all_cost / purchase_value * 100, 1) if purchase_value > 0 else 0
        reasons = []
        if cost_ratio >= 40:
            reasons.append(f"repair cost is {cost_ratio:.1f}% of purchase value")
        if len(calls) >= 3:
            reasons.append(f"{len(calls)} calls in {lookback_days} days")
        if repeated_count >= 2:
            reasons.append(f"{repeated_category} repeated {repeated_count} times")
        if downtime >= 24:
            reasons.append(f"{downtime:.1f} hours cumulative downtime")
        if not reasons:
            continue
        severity = "Critical" if cost_ratio >= 40 or downtime >= 72 else "Warning"
        results.append({
            "asset_code": asset_code,
            "equipment_name": (asset.equipment_name if asset else calls[0].equipment_name) or "Equipment",
            "department": (asset.department if asset else calls[0].department) or "Unassigned",
            "service_team": (asset.service_team if asset else calls[0].service_team) or "Biomedical",
            "call_count": len(calls),
            "repeated_fault": repeated_category,
            "repeated_fault_count": repeated_count,
            "downtime_hours": downtime,
            "cumulative_repair_cost": all_cost,
            "purchase_value": purchase_value,
            "repair_cost_percent": cost_ratio,
            "replacement_recommended": cost_ratio >= 40,
            "severity": severity,
            "recommendation": "Technical review and replacement assessment recommended." if cost_ratio >= 40 else "Technical reliability review recommended.",
            "reasons": reasons,
        })
    return sorted(results, key=lambda row: (row["severity"] != "Critical", -row["repair_cost_percent"], -row["call_count"]))
