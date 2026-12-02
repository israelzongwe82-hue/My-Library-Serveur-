from datetime import datetime, timedelta, timezone
import jwt
from pwdlib import PasswordHash
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import Admin

password_hash = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)

def hash_password(password: str) -> str:
    return password_hash.hash(password)

def verify_password(password: str, hashed: str) -> bool:
    try:
        return password_hash.verify(password, hashed)
    except Exception:
        return False

def make_token(admin: Admin) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    return jwt.encode({"sub": str(admin.id), "exp": expires, "typ": "admin"}, settings.jwt_secret, algorithm="HS256")

def current_admin(credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                  db: Session = Depends(get_db)) -> Admin:
    if not credentials:
        raise HTTPException(401, "Authentification administrateur requise")
    try:
        payload = jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=["HS256"])
        if payload.get("typ") != "admin":
            raise ValueError("wrong token type")
        admin_id = int(payload["sub"])
    except Exception:
        raise HTTPException(401, "Session invalide ou expirée")
    admin = db.get(Admin, admin_id)
    if not admin or not admin.active:
        raise HTTPException(401, "Compte administrateur désactivé")
    return admin
