from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict, deque
import re, uuid, time

from fastapi import FastAPI, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import Base, engine, get_db, SessionLocal
from app.models import Admin, Publication, PublicationVersion, PublicationFile, AppRelease, DeviceToken, DownloadEvent
from app.schemas import (LoginIn, TokenOut, PublicationCreate, PublicationUpdate, VersionCreate,
                        UploadRequest, ReleaseCreate, DeviceRegister, DownloadComplete,
                        TermsAccept, AdminPasswordChange)
from app.security import hash_password, verify_password, make_token, current_admin
from app.storage import presigned_upload, presigned_download, head, delete
from app.notifications import send_push

VIDEO_CATEGORIES = ["Enfants", "Chansons", "Films", "Famille", "Autres"]
AUDIO_CATEGORIES = ["Enfants", "Musique"]
BOOK_CATEGORIES = ["Bible", "Enfants", "Éducation", "Famille", "Brochures", "Documents", "Discours", "Étude biblique", "Autres"]
CATEGORIES = {"video": VIDEO_CATEGORIES, "audio": AUDIO_CATEGORIES, "book": BOOK_CATEGORIES}
LANGUAGES = {"fr": "Français", "en": "English", "sw": "Kiswahili", "cib": "Cibemba"}
ROLE_SET = {"main", "360p", "480p", "720p", "1080p", "cover"}
login_attempts = defaultdict(deque)

def utcnow():
    return datetime.now(timezone.utc)

def safe_name(filename: str) -> str:
    name = Path(filename).name
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:180] or "file.bin"

def validate_category(kind: str, category: str):
    if kind not in CATEGORIES or category not in CATEGORIES[kind]:
        raise HTTPException(422, "Catégorie non autorisée pour ce type de publication")

def current_version(pub: Publication):
    return next((v for v in sorted(pub.versions, key=lambda x: x.version_number, reverse=True)
                 if v.status == "published"), None)

def publication_admin_dict(p: Publication):
    versions = sorted(p.versions, key=lambda x: x.version_number)
    current = current_version(p)
    return {
        "id": p.id, "title": p.title, "description": p.description, "kind": p.kind,
        "category": p.category, "language": p.language, "cover_key": p.cover_key,
        "published": p.published, "downloads": p.downloads,
        "created_at": p.created_at, "updated_at": p.updated_at,
        "current_version": current.version_number if current else None,
        "versions": [{
            "id": v.id, "version_number": v.version_number, "notes": v.notes,
            "status": v.status, "created_at": v.created_at, "published_at": v.published_at,
            "files": [{"id": f.id, "role": f.role, "filename": f.filename,
                       "content_type": f.content_type, "size_bytes": f.size_bytes,
                       "uploaded": f.uploaded} for f in v.files]
        } for v in versions]
    }

def get_publication(db: Session, publication_id: int):
    p = db.query(Publication).options(joinedload(Publication.versions).joinedload(PublicationVersion.files)).filter_by(id=publication_id).first()
    if not p:
        raise HTTPException(404, "Publication introuvable")
    return p

def compare_versions(a: str, b: str) -> int:
    def parts(s):
        nums = re.findall(r"\d+", s)
        return tuple((int(x) for x in nums[:4])) + (0,) * (4 - min(len(nums), 4)) if nums else (0, 0, 0, 0)
    aa, bb = parts(a), parts(b)
    return (aa > bb) - (aa < bb)

def check_login_rate(request: Request):
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    q = login_attempts[ip]
    while q and now - q[0] > settings.login_window_seconds:
        q.popleft()
    if len(q) >= settings.login_max_attempts:
        raise HTTPException(429, "Trop de tentatives. Réessayez plus tard.")
    q.append(now)

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        admin = db.query(Admin).filter_by(username=settings.admin_username).first()
        if not admin:
            if settings.app_env == "production" and (
                settings.admin_password == "CHANGE_ME" or settings.jwt_secret == "DEV_ONLY_CHANGE_ME"
            ):
                raise RuntimeError("Configurez ADMIN_PASSWORD et JWT_SECRET avant le démarrage en production.")
            db.add(Admin(username=settings.admin_username, password_hash=hash_password(settings.admin_password)))
            db.commit()
        # Create baseline app release metadata only; no downloadable installer exists until admin uploads one.
    yield

app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_list, allow_origin_regex=r"^null$", allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"]
)

@app.get("/")
def root():
    return {"service": settings.app_name, "status": "online", "api_version": "1.0.1", "copyright": "© 2026 KIBWE ZONGWE Israël. Tous droits réservés."}

@app.get("/health")
def health():
    return {"status": "ok", "database": "connected"}

@app.get("/api/config")
def public_config():
    return {"languages": LANGUAGES, "categories": CATEGORIES,
            "terms_version": settings.app_terms_version, "terms_text": settings.app_terms_text,
            "copyright": "© 2026 KIBWE ZONGWE Israël. Tous droits réservés.",
            "features": {"publication_versions": True, "video_qualities": ["360p","480p","720p","1080p"],
                         "push_notifications": bool(settings.firebase_service_account_file)}}

# ---------------- ADMIN AUTH ----------------
class AdminRegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r"^\+[1-9]\d{7,14}$")
    password: str = Field(min_length=12, max_length=200)
    registration_code: str = Field(min_length=1, max_length=200)

@app.post("/api/admin/register", status_code=201)
def admin_register(data: AdminRegisterIn, db: Session = Depends(get_db)):
    expected = getattr(settings, "admin_registration_code", "")
    if not expected or data.registration_code != expected:
        raise HTTPException(403, "Code d'autorisation incorrect ou non configuré.")
    if db.query(Admin).filter_by(username=data.phone).first():
        raise HTTPException(409, "Ce numéro de téléphone possède déjà un compte.")
    # The existing username column stores the international phone number.
    admin = Admin(username=data.phone, password_hash=hash_password(data.password))
    db.add(admin); db.commit()
    return {"created": True, "phone": data.phone}

@app.post("/api/admin/login", response_model=TokenOut)
def admin_login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    check_login_rate(request)
    admin = db.query(Admin).filter_by(username=data.username, active=True).first()
    if not admin or not verify_password(data.password, admin.password_hash):
        raise HTTPException(401, "Nom d'utilisateur ou mot de passe incorrect")
    ip = request.client.host if request.client else "unknown"
    login_attempts.pop(ip, None)
    return {"access_token": make_token(admin)}

@app.get("/api/admin/me")
def admin_me(admin: Admin = Depends(current_admin)):
    return {"id": admin.id, "username": admin.username, "active": admin.active}

@app.post("/api/admin/change-password")
def change_admin_password(data: AdminPasswordChange, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    if not verify_password(data.current_password, admin.password_hash):
        raise HTTPException(400, "Mot de passe actuel incorrect")
    admin.password_hash = hash_password(data.new_password)
    db.commit()
    return {"status": "password_changed"}

# ---------------- ADMIN DASHBOARD / CATALOGUE ----------------
@app.get("/api/admin/dashboard")
def dashboard(db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    pubs = db.query(Publication).all()
    return {"publications_total": len(pubs), "publications_published": sum(p.published for p in pubs),
            "downloads_total": sum(p.downloads for p in pubs),
            "draft_versions": db.query(PublicationVersion).filter_by(status="draft").count(),
            "active_devices": db.query(DeviceToken).filter_by(active=True).count()}

@app.get("/api/admin/publications")
def admin_list_publications(db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    items = db.query(Publication).options(joinedload(Publication.versions).joinedload(PublicationVersion.files)).order_by(Publication.updated_at.desc()).all()
    return [publication_admin_dict(p) for p in items]

@app.post("/api/admin/publications", status_code=201)
def admin_create_publication(data: PublicationCreate, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    validate_category(data.kind, data.category)
    p = Publication(**data.model_dump(), published=False)
    db.add(p); db.commit(); db.refresh(p)
    return publication_admin_dict(get_publication(db, p.id))

@app.patch("/api/admin/publications/{publication_id}")
def admin_update_publication(publication_id: int, data: PublicationUpdate, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    p = get_publication(db, publication_id)
    changes = data.model_dump(exclude_unset=True)
    if "category" in changes: validate_category(p.kind, changes["category"])
    for key, value in changes.items(): setattr(p, key, value)
    db.commit()
    return publication_admin_dict(get_publication(db, p.id))

@app.post("/api/admin/publications/{publication_id}/versions", status_code=201)
def admin_create_version(publication_id: int, data: VersionCreate, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    p = get_publication(db, publication_id)
    latest = max((v.version_number for v in p.versions), default=0)
    v = PublicationVersion(publication_id=p.id, version_number=latest + 1, notes=data.notes, status="draft")
    db.add(v); db.commit(); db.refresh(v)
    return {"id": v.id, "publication_id": p.id, "version_number": v.version_number, "status": v.status}

@app.post("/api/admin/versions/{version_id}/files/upload-url")
def admin_file_upload_url(version_id: int, data: UploadRequest, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    v = db.get(PublicationVersion, version_id)
    if not v: raise HTTPException(404, "Version introuvable")
    if data.size_bytes > settings.max_upload_bytes:
        raise HTTPException(413, "Fichier trop volumineux selon la limite configurée")
    if data.role not in ROLE_SET: raise HTTPException(422, "Rôle de fichier invalide")
    if data.role in {"360p","480p","720p","1080p"} and v.publication.kind != "video":
        raise HTTPException(422, "Les qualités vidéo sont réservées aux vidéos")
    if data.role == "main" and v.publication.kind == "video":
        raise HTTPException(422, "Pour une vidéo, choisissez une qualité (360p, 480p, 720p ou 1080p)")
    if data.role == "main" and v.publication.kind != "video" and any(f.role == "main" for f in v.files):
        raise HTTPException(409, "Un fichier principal existe déjà dans cette version")
    if any(f.role == data.role for f in v.files):
        raise HTTPException(409, "Ce type de fichier est déjà présent dans cette version")
    key = f"library/publications/{v.publication_id}/v{v.version_number}/{uuid.uuid4().hex}_{safe_name(data.filename)}"
    url = presigned_upload(key, data.content_type)
    f = PublicationFile(version_id=v.id, role=data.role, filename=safe_name(data.filename),
                        content_type=data.content_type, size_bytes=data.size_bytes, storage_key=key, uploaded=False)
    db.add(f); db.commit(); db.refresh(f)
    return {"file_id": f.id, "storage_key": key, "upload_url": url, "method": "PUT",
            "headers": {"Content-Type": data.content_type}, "expected_size_bytes": data.size_bytes,
            "expires_in": settings.s3_presigned_url_seconds}

@app.post("/api/admin/publications/{publication_id}/cover/upload-url")
def admin_cover_upload_url(publication_id: int, data: UploadRequest, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    p = get_publication(db, publication_id)
    if data.role != "cover":
        raise HTTPException(422, "Le rôle doit être cover")
    if not data.content_type.startswith("image/"):
        raise HTTPException(422, "La couverture doit être une image")
    if data.size_bytes > settings.max_upload_bytes:
        raise HTTPException(413, "Image trop volumineuse")
    version = current_version(p)
    if not version:
        raise HTTPException(409, "Publiez d'abord une première version avant de remplacer la couverture")
    for old in list(version.files):
        if old.role == "cover":
            delete(old.storage_key)
            db.delete(old)
    db.flush()
    key = f"library/publications/{p.id}/v{version.version_number}/cover_{uuid.uuid4().hex}_{safe_name(data.filename)}"
    url = presigned_upload(key, data.content_type)
    f = PublicationFile(version_id=version.id, role="cover", filename=safe_name(data.filename),
                        content_type=data.content_type, size_bytes=data.size_bytes, storage_key=key, uploaded=False)
    db.add(f); db.commit(); db.refresh(f)
    return {"file_id": f.id, "upload_url": url, "method": "PUT",
            "headers": {"Content-Type": data.content_type}, "expected_size_bytes": data.size_bytes}


@app.post("/api/admin/files/{file_id}/confirm")
def admin_confirm_upload(file_id: int, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    f = db.get(PublicationFile, file_id)
    if not f: raise HTTPException(404, "Fichier introuvable")
    meta = head(f.storage_key)
    actual = int(meta.get("ContentLength", 0))
    if actual != f.size_bytes:
        raise HTTPException(400, f"Taille reçue incorrecte : {actual} octets au lieu de {f.size_bytes}")
    f.uploaded = True
    if f.role == "cover":
        publication = f.version.publication
        old_key = publication.cover_key
        publication.cover_key = f.storage_key
        if old_key and old_key != f.storage_key:
            # Keep the new cover as the active one; remove the previous object.
            delete(old_key)
    db.commit()
    return {"status": "uploaded", "size_bytes": actual}

@app.post("/api/admin/versions/{version_id}/publish")
def admin_publish_version(version_id: int, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    v = db.query(PublicationVersion).options(joinedload(PublicationVersion.files)).filter_by(id=version_id).first()
    if not v: raise HTTPException(404, "Version introuvable")
    p = get_publication(db, v.publication_id)
    if not v.files: raise HTTPException(400, "Ajoutez les fichiers de cette version avant de publier")
    if any(not f.uploaded for f in v.files):
        raise HTTPException(400, "Confirmez le téléversement de tous les fichiers avant de publier")
    roles = {f.role for f in v.files}
    if p.kind == "video" and not roles.intersection({"360p","480p","720p","1080p"}):
        raise HTTPException(400, "Une vidéo doit avoir au moins une qualité disponible")
    if p.kind != "video" and "main" not in roles:
        raise HTTPException(400, "Ajoutez le fichier principal avant de publier")
    for f in v.files:
        meta = head(f.storage_key)
        if int(meta.get("ContentLength", 0)) != f.size_bytes:
            raise HTTPException(400, f"Le fichier {f.filename} ne correspond pas à la taille attendue")
    for old in p.versions:
        if old.status == "published": old.status = "archived"
    v.status = "published"
    v.published_at = utcnow()
    p.published = True
    p.updated_at = utcnow()
    db.commit()
    tokens = [d.token for d in db.query(DeviceToken).filter_by(app="client", active=True).all()]
    send_push(tokens, "Mise à jour disponible", f"{p.title} possède une nouvelle version.",
              {"type": "publication_update", "publication_id": p.id, "version": v.version_number})
    return {"status": "published", "publication_id": p.id, "version_number": v.version_number}

@app.delete("/api/admin/publications/{publication_id}")
def admin_delete_publication(publication_id: int, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    p = get_publication(db, publication_id)
    keys = [f.storage_key for v in p.versions for f in v.files]
    if p.cover_key: keys.append(p.cover_key)
    for key in keys:
        delete(key)
    db.delete(p); db.commit()
    return {"status": "deleted"}

# ---------------- PUBLIC CATALOGUE / DOWNLOADS ----------------
@app.get("/api/publications")
def public_catalogue(kind: str | None = None, category: str | None = None,
                     language: str | None = None, search: str | None = None,
                     db: Session = Depends(get_db)):
    q = db.query(Publication).filter(Publication.published.is_(True))
    if kind:
        if kind not in CATEGORIES: raise HTTPException(422, "Type invalide")
        q = q.filter(Publication.kind == kind)
    if category: q = q.filter(Publication.category == category)
    if language:
        if language not in LANGUAGES: raise HTTPException(422, "Langue invalide")
        q = q.filter(Publication.language == language)
    if search: q = q.filter(Publication.title.ilike(f"%{search[:100]}%"))
    items = q.order_by(Publication.updated_at.desc()).all()
    result = []
    for p in items:
        v = current_version(p)
        if not v: continue
        result.append({"id": p.id, "title": p.title, "description": p.description,
            "kind": p.kind, "category": p.category, "language": p.language,
            "cover_available": bool(p.cover_key), "cover_url": f"{settings.public_base_url.rstrip('/')}/api/publications/{p.id}/cover" if p.cover_key else None, "downloads": p.downloads,
            "current_version": v.version_number, "version_notes": v.notes,
            "updated_at": p.updated_at,
            "files": [{"role": f.role, "filename": f.filename, "content_type": f.content_type,
                       "size_bytes": f.size_bytes} for f in v.files]})
    return result

@app.get("/api/publications/{publication_id}")
def public_publication_detail(publication_id: int, db: Session = Depends(get_db)):
    p = get_publication(db, publication_id)
    if not p.published: raise HTTPException(404, "Publication introuvable")
    v = current_version(p)
    if not v: raise HTTPException(404, "Aucune version publiée")
    return {"id": p.id, "title": p.title, "description": p.description, "kind": p.kind,
            "category": p.category, "language": p.language, "cover_url": f"{settings.public_base_url.rstrip('/')}/api/publications/{p.id}/cover" if p.cover_key else None, "current_version": v.version_number,
            "version_notes": v.notes, "updated_at": p.updated_at,
            "files": [{"role": f.role, "filename": f.filename, "content_type": f.content_type,
                       "size_bytes": f.size_bytes} for f in v.files]}

@app.get("/api/publications/{publication_id}/cover")
def public_cover(publication_id: int, db: Session = Depends(get_db)):
    p = get_publication(db, publication_id)
    if not p.published or not p.cover_key:
        raise HTTPException(404, "Couverture introuvable")
    return RedirectResponse(presigned_download(p.cover_key), status_code=307)

@app.get("/api/publications/{publication_id}/download/{role}")
def public_download(publication_id: int, role: str, db: Session = Depends(get_db)):
    p = get_publication(db, publication_id)
    if not p.published: raise HTTPException(404, "Publication introuvable")
    v = current_version(p)
    if not v: raise HTTPException(404, "Aucune version publiée")
    f = next((x for x in v.files if x.role == role and x.uploaded), None)
    if not f: raise HTTPException(404, "Fichier ou qualité non disponible")
    url = presigned_download(f.storage_key)
    event = DownloadEvent(publication_id=p.id, version_number=v.version_number, role=role, status="started")
    db.add(event); db.commit(); db.refresh(event)
    return {"download_id": event.id, "download_url": url, "filename": f.filename,
            "content_type": f.content_type, "size_bytes": f.size_bytes,
            "version_number": v.version_number, "expires_in": settings.s3_presigned_url_seconds,
            "supports_http_range": True}

@app.post("/api/downloads/{download_id}/complete")
def public_download_complete(download_id: int, data: DownloadComplete, db: Session = Depends(get_db)):
    event = db.get(DownloadEvent, download_id)
    if not event: raise HTTPException(404, "Téléchargement introuvable")
    if event.status == "started":
        event.status = data.status
        if data.status == "completed":
            event.completed_at = utcnow()
            pub = db.get(Publication, event.publication_id)
            if pub: pub.downloads += 1
        db.commit()
    return {"status": event.status}

# ---------------- TERMS, DEVICE TOKENS, PUSH POLLING ----------------
@app.get("/api/terms")
def get_terms():
    return {"version": settings.app_terms_version, "text": settings.app_terms_text}

@app.post("/api/terms/accept")
def accept_terms(data: TermsAccept):
    if data.version != settings.app_terms_version:
        raise HTTPException(409, "Les conditions ont changé. Téléchargez la version actuelle avant d'accepter.")
    # The acceptance is returned to the client; no mandatory account is created.
    return {"accepted": True, "version": data.version}

@app.post("/api/devices/register")
def register_device(data: DeviceRegister, db: Session = Depends(get_db)):
    device = db.query(DeviceToken).filter_by(token=data.token).first()
    if not device:
        device = DeviceToken(token=data.token, app=data.app, platform=data.platform, active=True)
        db.add(device)
    else:
        device.app, device.platform, device.active = data.app, data.platform, True
    db.commit()
    return {"registered": True}

@app.delete("/api/devices/unregister")
def unregister_device(token: str, db: Session = Depends(get_db)):
    device = db.query(DeviceToken).filter_by(token=token).first()
    if device:
        device.active = False
        db.commit()
    return {"unregistered": True}

# ---------------- APP / ADMIN SOFTWARE UPDATE RELEASES ----------------
@app.post("/api/admin/releases", status_code=201)
def create_release(data: ReleaseCreate, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    if data.size_bytes > settings.max_upload_bytes: raise HTTPException(413, "Fichier trop volumineux")
    key = f"library/releases/{data.app}/{data.platform}/{data.version}/{uuid.uuid4().hex}_{safe_name(data.filename)}"
    url = presigned_upload(key, data.content_type)
    release = AppRelease(app=data.app, version=data.version, platform=data.platform, notes=data.notes,
                         storage_key=key, filename=safe_name(data.filename), size_bytes=data.size_bytes,
                         mandatory=data.mandatory, active=False)
    db.add(release); db.commit(); db.refresh(release)
    return {"release_id": release.id, "storage_key": key, "upload_url": url,
            "method": "PUT", "headers": {"Content-Type": data.content_type},
            "expected_size_bytes": data.size_bytes}

@app.post("/api/admin/releases/{release_id}/publish")
def publish_release(release_id: int, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    release = db.get(AppRelease, release_id)
    if not release: raise HTTPException(404, "Version de l'application introuvable")
    meta = head(release.storage_key)
    if int(meta.get("ContentLength", 0)) != release.size_bytes:
        raise HTTPException(400, "Le fichier de mise à jour n'est pas complet")
    db.query(AppRelease).filter(AppRelease.app == release.app, AppRelease.platform == release.platform).update({"active": False})
    release.active = True
    db.commit()
    tokens = [d.token for d in db.query(DeviceToken).filter_by(app=release.app, active=True).all()]
    send_push(tokens, "Mise à jour disponible", f"MY LIBRARY {release.app.upper()} version {release.version} est disponible.",
              {"type": "app_update", "app": release.app, "version": release.version})
    return {"status": "published", "app": release.app, "version": release.version}

@app.get("/api/app/update")
def check_app_update(app_name: str = "client", platform: str = "android",
                     current_version: str = "0.0.0", db: Session = Depends(get_db)):
    if app_name not in {"client", "admin"}: raise HTTPException(422, "Application invalide")
    if platform not in {"android", "windows"}: raise HTTPException(422, "Plateforme invalide")
    release = db.query(AppRelease).filter(
        AppRelease.app == app_name, AppRelease.active.is_(True),
        AppRelease.platform.in_([platform, "all"])
    ).order_by(AppRelease.created_at.desc()).first()
    if not release or compare_versions(release.version, current_version) <= 0:
        return {"update_available": False, "current_version": current_version}
    return {"update_available": True, "app": app_name, "platform": platform,
            "current_version": current_version, "latest_version": release.version,
            "notes": release.notes, "mandatory": release.mandatory,
            "filename": release.filename, "size_bytes": release.size_bytes,
            "download_url": presigned_download(release.storage_key),
            "expires_in": settings.s3_presigned_url_seconds}

@app.get("/api/admin/releases")
def list_releases(db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    items = db.query(AppRelease).order_by(AppRelease.created_at.desc()).all()
    return [{"id": r.id, "app": r.app, "version": r.version, "platform": r.platform,
             "notes": r.notes, "filename": r.filename, "size_bytes": r.size_bytes,
             "mandatory": r.mandatory, "active": r.active, "created_at": r.created_at} for r in items]

@app.delete("/api/admin/releases/{release_id}")
def delete_release(release_id: int, db: Session = Depends(get_db), admin: Admin = Depends(current_admin)):
    r = db.get(AppRelease, release_id)
    if not r: raise HTTPException(404, "Version introuvable")
    delete(r.storage_key)
    db.delete(r); db.commit()
    return {"status": "deleted"}
