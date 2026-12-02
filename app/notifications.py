from app.config import settings

_firebase_app = None

def send_push(tokens: list[str], title: str, body: str, data: dict | None = None) -> dict:
    global _firebase_app
    if not tokens or not settings.firebase_service_account_file:
        return {"sent": 0, "configured": bool(settings.firebase_service_account_file)}
    try:
        import firebase_admin
        from firebase_admin import credentials, messaging
        if _firebase_app is None:
            cred = credentials.Certificate(settings.firebase_service_account_file)
            _firebase_app = firebase_admin.initialize_app(cred)
        message = messaging.MulticastMessage(
            notification=messaging.Notification(title=title, body=body),
            data={str(k): str(v) for k, v in (data or {}).items()},
            tokens=tokens[:500],
        )
        response = messaging.send_each_for_multicast(message, app=_firebase_app)
        return {"sent": response.success_count, "failed": response.failure_count, "configured": True}
    except Exception as exc:
        # Push failure must not cancel a publication; clients still poll the update endpoint.
        return {"sent": 0, "failed": len(tokens), "configured": True, "error": str(exc)[:250]}
