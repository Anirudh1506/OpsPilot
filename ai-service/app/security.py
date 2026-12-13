import hmac
import os

from fastapi import Header, HTTPException

INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "dev-internal-token")


def require_internal_token(x_internal_token: str = Header(default="")) -> None:
    """Only Spring Boot may call /internal/*. It authorizes the user; Python trusts the org id it sends."""
    if not hmac.compare_digest(x_internal_token.encode(), INTERNAL_API_TOKEN.encode()):
        raise HTTPException(status_code=401, detail="invalid internal token")
