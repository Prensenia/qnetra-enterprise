from fastapi import APIRouter, Depends
from ..auth import require_staff
from ..vasp_intel import VASP_DIRECTORY, BANK_DIRECTORY

router = APIRouter(prefix="/api/v1", tags=["vasp"])


@router.get("/vasp/directory")
def vasp_directory(_user=Depends(require_staff)):
    """Static VASP and bank directory: a non-case read, so no audit row (P16-F03).

    Staff only, as SPEC section 3 states: the nodal compliance contacts are not
    public material.
    """
    return {"vasps": VASP_DIRECTORY, "banks": BANK_DIRECTORY}
