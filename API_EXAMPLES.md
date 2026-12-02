# Exemples rapides

Toutes les requêtes JSON utilisent `Content-Type: application/json`.

## Connexion Admin
POST `/api/admin/login`
```json
{"username":"admin","password":"YOUR_PASSWORD"}
```

## Créer une publication
POST `/api/admin/publications`
```json
{"title":"Titre du livre","description":"Description","kind":"book","category":"Documents","language":"fr"}
```

## Créer une version
POST `/api/admin/publications/1/versions`
```json
{"notes":"Première publication"}
```

## Demander une URL d'envoi
POST `/api/admin/versions/1/files/upload-url`
```json
{"filename":"livre.pdf","content_type":"application/pdf","role":"main","size_bytes":123456}
```

## Vérifier une mise à jour de l'application
GET `/api/app/update?app_name=client&platform=android&current_version=1.0.0`

## Filtrer le catalogue
GET `/api/publications?kind=book&category=Documents&language=fr`
