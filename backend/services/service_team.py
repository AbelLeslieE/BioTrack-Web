"""Service-team ownership and query scoping for Biomedical, Electrical and IT data."""

from fastapi import HTTPException


SERVICE_TEAMS = {"Biomedical", "Electrical", "IT"}
SERVICE_TEAM_NAMES = {team.casefold(): team for team in SERVICE_TEAMS}
ROLE_TEAMS = {
    "BME": "Biomedical",
    "BiomedicalHOD": "Biomedical",
    "Electrical": "Electrical",
    "ElectricalHOD": "Electrical",
    "IT": "IT",
    "ITHOD": "IT",
}


def team_for_user(current_user, requested_team: str | None = None) -> str | None:
    """Return the enforced team for engineers; managers may work across every team."""
    if current_user.role in ROLE_TEAMS:
        return ROLE_TEAMS[current_user.role]
    if current_user.role == "Manager":
        if requested_team is None:
            return "Biomedical"
        team = SERVICE_TEAM_NAMES.get(requested_team.strip().casefold())
        if team:
            return team
        raise HTTPException(status_code=422, detail="Select Biomedical, Electrical, or IT service.")
    raise HTTPException(status_code=403, detail="This role cannot access engineering data.")


def scope_to_team(query, model, current_user):
    """Managers retain oversight; engineers never receive the other team's records."""
    if current_user.role in ROLE_TEAMS:
        return query.filter(model.service_team == ROLE_TEAMS[current_user.role])
    return query
