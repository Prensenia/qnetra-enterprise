"""One case-scope rule, shared by every route that names a case.

F-03: the two audit routes answered a citizen token and showed officer email,
role and client IP. One helper means a route cannot grow its own weaker check.

Status-code convention (P17-F02): 404 means the case or record does not exist;
403 means the caller may not see it (citizen owner mismatch, unverified email,
other unit); 409 means the named object exists and the caller may see it, but a
certificate precondition failed (missing evidence, hash mismatch, unverified
chain). Reporting uses the same split.
"""

from fastapi import HTTPException

from .auth import is_demo_account
from .db import case_is_demo, get_case

SERVICE_ROLE = "service"
CITIZEN_ROLE = "citizen"
# Read-only oversight roles sit outside the unit that works a case; reading
# across units is their value. Every write keeps the unit check (write=True).
OVERSIGHT_ROLES = {"auditor", "compliance auditor"}


def assert_case_access(case_id: str, user: dict, write: bool = False) -> dict:
    """Return the case only if this caller may see it, else 404 or 403.

    A citizen sees only their own complaint, and only once they have proved they
    own that mailbox. Staff and machine keys are scoped to the unit that holds
    the case, except a read-only oversight role on a read. A case with no unit
    on record stays visible to staff: seeded and legacy
    rows carry no owner, and hiding them would hide evidence. A mock demo session
    and a real session never see each other's rows, whatever the unit: the demo
    officer shares the intake unit's agency, so the unit check alone cannot keep
    the showcase queue out of the live one.
    """
    case = get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    role = (user.get("role") or "").strip().lower()
    # Demo isolation runs before every branch: a showcase session reads demo rows
    # only, and a real session never reads a demo row.
    if case_is_demo(case_id) != is_demo_account(user):
        raise HTTPException(status_code=403, detail="Case not available to this session")
    if role == CITIZEN_ROLE:
        email = (user.get("email") or "").strip().lower()
        owner = (case.get("complainant", {}).get("email") or "").strip().lower()
        if owner != email:
            raise HTTPException(status_code=403, detail="Not your case")
        # An unverified address is a claim, not an identity: anyone could register
        # a complainant's mailbox and read the complaint that names it. A case the
        # account filed itself records its creator, so the owner can read it.
        # There is no email-verification flow, so the refusal must not send the
        # victim chasing one: the receipt token from filing is the way back in.
        if not user.get("email_verified") and (case.get("created_by_email") or "").strip().lower() != email:
            raise HTTPException(
                status_code=403,
                detail="Open this case with the receipt token issued when it was filed; this account has no verified email",
            )
        return case
    owner_agency = (case.get("owner_agency") or "").strip()
    agency = (user.get("agency") or "").strip()
    # A machine key carries the unit that issued it, so the same scope applies.
    # Oversight roles are exempt on a read only: intake assigns a case to the
    # working unit, and an auditor from another agency must still be able to
    # oversee it. The write flag keeps the check for every mutating route.
    if owner_agency and agency != owner_agency and not (not write and role in OVERSIGHT_ROLES):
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
