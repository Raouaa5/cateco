# 🚀 Cateco — Guide de Déploiement VPS (Hetzner)

Ce guide suppose un serveur Ubuntu 22.04 vierge avec Docker Engine et Git installés.

---

## Étape 1 — Préparer le serveur Ubuntu

Se connecter au serveur en SSH :
```bash
ssh root@<VPS_IP>
```

Installer Docker :
```bash
curl -fsSL https://get.docker.com | sh
apt install -y docker-compose-plugin git
```

---

## Étape 2 — Cloner le projet

```bash
git clone -b vps-deployment <URL_DE_VOTRE_DEPOT> cateco
cd cateco
```

---

## Étape 3 — Configurer les variables d'environnement

```bash
cp .env.example .env
nano .env
```



Sauvegarder : `Ctrl+X` → `Y` → `Entrée`

---

## Étape 4 — Transférer les fichiers via SFTP (depuis votre PC Windows)

Depuis **FileZilla** ou **WinSCP**, connectez-vous au VPS et transférez :

| Source sur votre PC Windows         | Destination sur le VPS           |
|--------------------------------------|-----------------------------------|
| `D:\DEPLOYMENT_PACKAGE\images\`      | `/root/cateco/public/media/image/`|

> 💡 Le dump SQL est déjà intégré dans le projet à `docker/mysql/init/sylius_dump.sql`.
> MySQL l'importera **automatiquement** lors du premier démarrage.

> 💡 Le fichier `ml/interactions_hybrid.csv` est déjà dans le dépôt Git, pas besoin de le transférer.

---

## Étape 5 — Démarrer le projet

```bash
docker compose up -d --build
```

Attendre ~2-3 minutes que MySQL termine l'importation automatique de la base de données.

Vérifier que tous les conteneurs tournent :
```bash
docker compose ps
```

---

## Étape 6 — Initialiser le cache Symfony

```bash
docker compose exec php php bin/console cache:warmup --env=prod
```

---

## URLs du projet en production

| Service          | URL                                |
|------------------|------------------------------------|
| Boutique Cateco  | `http://<VPS_IP>/`                 |
| Admin Sylius     | `http://<VPS_IP>/admin`            |
| Odoo ERP         | `http://<VPS_IP>:8069/`            |
| API Recommender  | `http://<VPS_IP>:8000/docs`        |

---

## Conteneurs attendus

```
catecov_vps-php-1         ✅ Running
catecov_vps-nginx-1       ✅ Running
catecov_vps-mysql-1       ✅ Running (healthy)
catecov_vps-recommender-1 ✅ Running
catecov_vps-ml-cron-1     ✅ Running
catecov_vps-odoo-1        ✅ Running
catecov_vps-db-odoo-1     ✅ Running
```

---

## Volumes persistants (ne jamais supprimer)

```
catecov_vps_db_data     → Base de données MySQL (produits, commandes, clients)
catecov_vps_odoo_db     → Base de données Odoo (PostgreSQL)
catecov_vps_odoo_data   → Données fichiers Odoo
```

---

## RAM estimée sur Hetzner CX33 (8 GB)

| Service       | RAM estimée |
|---------------|-------------|
| PHP-FPM       | ~300 MB     |
| Nginx         | ~30 MB      |
| MySQL         | ~400 MB     |
| Recommender   | ~500 MB     |
| Odoo          | ~500 MB     |
| PostgreSQL    | ~200 MB     |
| **Total**     | **~2.0 GB** |
| Marge libre   | ~6 GB ✅    |
