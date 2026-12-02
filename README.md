# MY LIBRARY SERVER — serveur API complet (socle de production)

Ce dossier contient le backend commun à MY LIBRARY et MY LIBRARY ADMIN.

## Fonctions préparées

- Authentification administrateur par JWT, mot de passe haché Argon2, limitation basique des tentatives de connexion.
- Gestion du catalogue : vidéos, audios, livres, catégories et langues (Français, English, Kiswahili, Cibemba).
- Contrôle des catégories selon le type de publication.
- Publication, modification et suppression de publications.
- Versions successives des publications, notes de version et archivage automatique de la version précédente.
- Couvertures et fichiers envoyés vers un stockage objet S3-compatible par URL signée.
- Variantes vidéo 360p, 480p, 720p et 1080p, avec taille réelle vérifiée après téléversement.
- Catalogue public avec recherche et filtres.
- Liens de téléchargement signés, taille exacte, support des requêtes HTTP Range côté stockage, suivi de fin de téléchargement.
- Conditions d'utilisation versionnées, sans compte utilisateur obligatoire.
- Enregistrement des appareils et notifications push FCM facultatives.
- Versions séparées des applications MY LIBRARY et MY LIBRARY ADMIN, avec vérification des mises à jour, notes, taille et lien de téléchargement.
- Tableau de bord administrateur et changement de mot de passe.
- Dockerfile et modèle de déploiement Render.

## Démarrage local

1. Python 3.11+.
2. Copier `.env.example` vers `.env`.
3. En développement, remplacer `DATABASE_URL` par `sqlite:///./my_library.db`.
4. Modifier `JWT_SECRET` et `ADMIN_PASSWORD`.
5. Installer : `pip install -r requirements.txt`.
6. Démarrer : `uvicorn app.main:app --reload`.
7. API interactive : `http://127.0.0.1:8000/docs`.

Le compte administrateur initial est créé au premier démarrage avec `ADMIN_USERNAME` et `ADMIN_PASSWORD`. Changez immédiatement le mot de passe via `POST /api/admin/change-password`.

## Stockage cloud indispensable

Le serveur ne doit pas conserver les gros médias sur le disque Render. Configurez un bucket S3-compatible (par exemple Cloudflare R2 ou AWS S3), puis renseignez les variables `S3_*`. Les fichiers sont envoyés directement du panneau Admin vers le stockage objet grâce à des URL signées. Les clés secrètes restent uniquement dans les variables d'environnement du serveur.

Le bucket doit autoriser les opérations nécessaires depuis les URL signées. Pour l'envoi depuis un navigateur, configurez sa règle CORS afin d'autoriser `PUT` depuis le domaine de MY LIBRARY ADMIN et les en-têtes `Content-Type`. Les téléchargements utilisent des URL signées ; le stockage doit permettre les requêtes Range pour la reprise/lecture vidéo.

## Notifications

Les notifications push nécessitent Firebase Cloud Messaging. Créez un projet Firebase pour les applications, téléchargez le compte de service côté serveur (jamais dans l'application cliente), puis configurez `FIREBASE_SERVICE_ACCOUNT_FILE` avec son chemin sécurisé. Les appareils doivent envoyer leur jeton FCM à `POST /api/devices/register`.

Même sans Firebase, l'application peut afficher une notification en interrogeant périodiquement `GET /api/app/update` et en comparant les versions des publications via le catalogue/détail. Le serveur n'envoie pas de notification magique sans configuration FCM et sans jeton d'appareil valide.

## Flux de publication d'un média

1. `POST /api/admin/login` avec JSON `{"username":"admin","password":"..."}`.
2. Ajouter `Authorization: Bearer <access_token>` aux routes Admin.
3. Créer : `POST /api/admin/publications`.
4. Créer version : `POST /api/admin/publications/{id}/versions`.
5. Demander URL : `POST /api/admin/versions/{version_id}/files/upload-url`.
6. Envoyer le fichier en HTTP PUT vers `upload_url`, avec le `Content-Type` fourni.
7. Confirmer : `POST /api/admin/files/{file_id}/confirm`.
8. Publier : `POST /api/admin/versions/{version_id}/publish`.

Pour une mise à jour d'une publication existante, créez simplement une nouvelle version. L'ancienne reste archivée dans l'historique et la nouvelle devient celle visible par les utilisateurs après publication.

## Flux de publication d'une mise à jour de l'application

1. `POST /api/admin/releases` pour créer un brouillon et obtenir l'URL d'envoi.
2. Envoyer l'installateur avec PUT.
3. `POST /api/admin/releases/{release_id}/publish`.
4. L'application vérifie `GET /api/app/update?app_name=client&platform=android&current_version=1.0.0`.
5. Si disponible, l'API retourne les notes, la taille, le caractère obligatoire et un lien signé.

Android et Windows ont des règles d'installation différentes. Android peut nécessiter l'autorisation d'installation provenant de cette source et une confirmation système. Windows peut demander confirmation de l'utilisateur. Le serveur ne peut pas installer silencieusement une mise à jour.

## Routes principales

### Publiques
- `GET /`, `GET /health`, `GET /api/config`
- `GET /api/terms`, `POST /api/terms/accept`
- `GET /api/publications`, `GET /api/publications/{id}`
- `GET /api/publications/{id}/download/{role}`
- `POST /api/downloads/{download_id}/complete`
- `POST /api/devices/register`, `DELETE /api/devices/unregister`
- `GET /api/app/update`

### Administration (Bearer JWT)
- `POST /api/admin/login`, `GET /api/admin/me`, `POST /api/admin/change-password`
- `GET /api/admin/dashboard`
- `GET/POST /api/admin/publications`, `PATCH/DELETE /api/admin/publications/{id}`
- `POST /api/admin/publications/{id}/versions`
- `POST /api/admin/versions/{id}/files/upload-url`
- `POST /api/admin/files/{id}/confirm`
- `POST /api/admin/versions/{id}/publish`
- `POST /api/admin/releases`, `GET /api/admin/releases`
- `POST /api/admin/releases/{id}/publish`, `DELETE /api/admin/releases/{id}`

## Points à terminer avant ouverture publique

Le code est un serveur complet de démarrage et non une garantie d'hébergement déjà opérationnel. Il faut encore créer/configurer le compte de stockage et Firebase, définir les secrets dans Render, utiliser PostgreSQL avec sauvegardes, configurer les CORS précis du bucket et des applications, tester le déploiement, ajouter des migrations Alembic pour les futures évolutions et effectuer un audit de sécurité/charge. Les notifications push sont facultatives et ne fonctionnent qu'après configuration Firebase. Les applications Android/Windows devront intégrer les appels API et leur propre écran de notification/mise à jour.
