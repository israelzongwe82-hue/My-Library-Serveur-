PATCH SERVEUR MY LIBRARY - INSCRIPTION ADMIN ET CORS LOCAL
Remplacer app/main.py et app/config.py par les fichiers fournis.
Dans Render > Environment, ajouter ADMIN_REGISTRATION_CODE avec une valeur secrète longue et unique. Ne pas la mettre dans le HTML ni la communiquer publiquement.
Le navigateur qui ouvre un fichier local envoie généralement Origin: null. Le patch autorise cette origine pour les tests locaux. Pour un hébergement web, ajouter aussi le domaine exact dans CORS_ORIGINS (séparé par des virgules).
Le compte créé utilise le numéro international comme identifiant de connexion. Le mot de passe doit avoir au moins 12 caractères.
Ne modifiez pas DATABASE_URL et ne supprimez pas PostgreSQL.
NOTE : ce patch s'appuie sur le modèle Admin existant et stocke le numéro dans username. Le champ nom complet est reçu par l'API mais le modèle existant ne possède pas de colonne nom; il n'est donc pas conservé dans cette version.
