import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException
from app.config import settings

def configured() -> bool:
    return all([settings.s3_bucket, settings.s3_access_key_id, settings.s3_secret_access_key])

def client():
    if not configured():
        raise HTTPException(503, "Le stockage cloud S3 n'est pas configuré sur le serveur")
    return boto3.client(
        "s3", endpoint_url=settings.s3_endpoint_url or None,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=settings.s3_secret_access_key,
    )

def presigned_upload(key: str, content_type: str):
    try:
        return client().generate_presigned_url(
            "put_object",
            Params={"Bucket": settings.s3_bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=settings.s3_presigned_url_seconds,
        )
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(502, "Impossible de créer le lien d'envoi") from exc

def presigned_download(key: str):
    try:
        return client().generate_presigned_url(
            "get_object", Params={"Bucket": settings.s3_bucket, "Key": key},
            ExpiresIn=settings.s3_presigned_url_seconds,
        )
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(502, "Impossible de créer le lien de téléchargement") from exc

def head(key: str):
    try:
        return client().head_object(Bucket=settings.s3_bucket, Key=key)
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(400, "Fichier absent du stockage ou inaccessible") from exc

def delete(key: str):
    try:
        client().delete_object(Bucket=settings.s3_bucket, Key=key)
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(502, "Impossible de supprimer le fichier cloud") from exc
