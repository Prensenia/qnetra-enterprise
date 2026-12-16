from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..auth import require_admin
from ..db import list_api_keys
from ..store import add_api_key, add_audit

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(default="New Key", max_length=80)


class ApiKeyView(BaseModel):
    id: str
    name: str
    key_prefix: str
    created_at: str
    revoked: bool


class ApiKeyCreated(ApiKeyView):
    # Returned exactly once, at creation.
    key: str


@router.get("/api-keys", response_model=list[ApiKeyView])
def list_keys(user=Depends(require_admin)):
    # Only the prefix is stored, so a leaked table cannot be used to authenticate.
    return list_api_keys()


@router.post("/api-keys", response_model=ApiKeyCreated)
def create_key(payload: ApiKeyCreateRequest, user=Depends(require_admin)):
    name = payload.name.strip() or "New Key"
    # The key works inside the issuing officer's unit, so the unit is stored with
    # it instead of the key skipping every case check.
    key = add_api_key(name, user.get("agency", ""))
    add_audit("*", user["email"], user["role"], "API_KEY_CREATED", name)
    return key
