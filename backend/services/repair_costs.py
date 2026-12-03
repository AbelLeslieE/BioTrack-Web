"""Cost accounting shared by engineer tickets and QR asset history."""

from sqlalchemy import case, func, or_

from backend.models.request import Request


def incurred_cost_components(ticket: Request) -> tuple[float, float]:
    """Return finalized costs, even while the next repair attempt is in progress."""
    legacy_settled = bool(ticket.fixed_datetime or ticket.stock_deducted or ticket.reopen_count)
    return (
        ticket.incurred_parts_cost
        if ticket.incurred_parts_cost is not None
        else (ticket.parts_cost or 0) if legacy_settled else 0,
        ticket.incurred_service_cost
        if ticket.incurred_service_cost is not None
        else (ticket.service_cost or 0) if legacy_settled else 0,
    )


def incurred_cost_expression():
    """SQL equivalent for cumulative cost calculations."""
    legacy_settled = or_(
        Request.fixed_datetime.is_not(None),
        Request.stock_deducted.is_(True),
        Request.reopen_count > 0,
    )
    return func.coalesce(
        Request.incurred_parts_cost, case((legacy_settled, Request.parts_cost), else_=0), 0
    ) + func.coalesce(
        Request.incurred_service_cost, case((legacy_settled, Request.service_cost), else_=0), 0
    )
