from fastapi import APIRouter
from ..vasp_intel import VASP_DIRECTORY, BANK_DIRECTORY

router = APIRouter(prefix="/api/v1", tags=["vasp"])


@router.get("/vasp/directory")
def vasp_directory():
    """Static VASP and bank directory: a non-case read, so no audit row (P16-F03)."""
    return {"vasps": VASP_DIRECTORY, "banks": BANK_DIRECTORY}
