"""One case-scope rule, shared by every route that names a case.

F-03: the two audit routes answered a citizen token and showed officer email,
role and client IP. One helper means a route cannot grow its own weaker check.
"""

from fastapi import HTTPException

from .store import CASES

SERVICE_ROLE = "service"
CITIZEN_ROLE = "citizen"


def assert_case_access(case_id: str, user: dict) -> dict:
    """Return the case only if this caller may see it, else 404 or 403.

    A citizen sees only their own complaint, and only once they have proved they
    own that mailbox. Staff and machine keys are scoped to the unit that holds the
    case. A case with no unit on record stays visible to staff: seeded and legacy
    rows carry no owner, and hiding them would hide evidence.
    """
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    role = (user.get("role") or "").strip().lower()
    if role == CITIZEN_ROLE:
        owner = (case.get("complainant", {}).get("email") or "").lower()
        if owner != (user.get("email") or "").lower():
            raise HTTPException(status_code=403, detail="Not your case")
        # An unverified address is a claim, not an identity: anyone could register
        # a complainant's mailbox and read the complaint that names it.
        if not user.get("email_verified"):
            raise HTTPException(
                status_code=403,
                detail="Verify this email address, or open the case with its receipt token",
            )
        return case
    owner_agency = (case.get("owner_agency") or "").strip()
    agency = (user.get("agency") or "").strip()
    # A machine key carries the unit that issued it, so the same scope applies.
    if owner_agency and agency != owner_agency:
        raise HTTPException(status_code=403, detail="Case belongs to another unit")
    return case


def claim_case(case: dict, user: dict) -> None:
    """Record the unit that first worked the case, so scope has a value to check.

    Only a staff caller claims a case; a citizen filing a complaint must not put
    an agency on it, because the complaint belongs to the police desk that picks
    it up, not to the victim.
    """
    if case.get("owner_agency"):
        return
    role = (user.get("role") or "").strip().lower()
    agency = (user.get("agency") or "").strip()
    if agency and role not in {CITIZEN_ROLE, SERVICE_ROLE}:
        case["owner_agency"] = agency
