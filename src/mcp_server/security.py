"""Jetons signés (HMAC-SHA256). Le secret vient de l'environnement (MCP_SECRET), sans valeur par défaut.
- jeton d'appelant : identité de la session (jamais fournie par le modèle) ;
- jeton d'approbation : émis uniquement par l'interface après clic humain, lié à l'utilisateur ET au contenu exact du ticket."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time


class SecurityError(PermissionError):
    pass


def _secret() -> bytes:
    s = os.getenv("MCP_SECRET")
    if not s:
        raise SecurityError("MCP_SECRET non défini")
    return s.encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(kind: str, payload: dict) -> str:
    body = _b64(json.dumps({**payload, "kind": kind}, sort_keys=True).encode())
    return f"{body}.{_b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())}"


def verify(kind: str, token: str) -> dict:
    try:
        body, sig = token.split(".")
        if not hmac.compare_digest(sig, _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())):
            raise SecurityError("signature invalide")
        data = json.loads(_unb64(body))
    except SecurityError:
        raise
    except Exception as e:
        raise SecurityError("jeton illisible") from e
    if data.get("kind") != kind:
        raise SecurityError("type de jeton inattendu")
    if data.get("exp", 0) < time.time():
        raise SecurityError("jeton expiré")
    return data


def content_hash(equipment_id: str, title: str, description: str) -> str:
    return hashlib.sha256(json.dumps([equipment_id, title, description], ensure_ascii=False).encode()).hexdigest()


def issue_caller_token(user_id: str, ttl_s: int = 3600) -> str:
    return sign("caller", {"user": user_id, "exp": time.time() + ttl_s})


def issue_approval_token(user_id: str, equipment_id: str, title: str, description: str, ttl_s: int = 900, nonce: str | None = None) -> str:
    return sign("approval", {"user": user_id, "hash": content_hash(equipment_id, title, description),
                             "nonce": nonce or secrets.token_hex(8), "exp": time.time() + ttl_s})
