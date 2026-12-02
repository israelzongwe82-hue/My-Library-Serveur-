from pydantic import BaseModel, Field
from typing import Literal

Kind = Literal["video", "audio", "book"]
Language = Literal["fr", "en", "sw", "cib"]
Role = Literal["main", "360p", "480p", "720p", "1080p", "cover"]
AppName = Literal["client", "admin"]
Platform = Literal["android", "windows", "all"]

class LoginIn(BaseModel):
    username: str
    password: str

class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"

class PublicationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    description: str = ""
    kind: Kind
    category: str = Field(min_length=1, max_length=80)
    language: Language

class PublicationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = None
    category: str | None = Field(default=None, max_length=80)
    language: Language | None = None

class VersionCreate(BaseModel):
    notes: str = ""

class UploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = "application/octet-stream"
    role: Role
    size_bytes: int = Field(gt=0)

class ReleaseCreate(BaseModel):
    app: AppName
    version: str = Field(min_length=1, max_length=40)
    platform: Platform = "all"
    notes: str = ""
    filename: str
    content_type: str = "application/octet-stream"
    size_bytes: int = Field(gt=0)
    mandatory: bool = False

class ReleaseUploadConfirm(BaseModel):
    storage_key: str

class DeviceRegister(BaseModel):
    token: str = Field(min_length=10, max_length=600)
    app: AppName = "client"
    platform: Platform = "android"

class DownloadComplete(BaseModel):
    status: Literal["completed", "cancelled", "failed"]

class TermsAccept(BaseModel):
    version: str = Field(min_length=1, max_length=40)

class AdminPasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=200)
