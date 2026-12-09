# building-twin

Ce projet est le jumeau numérique d'une pièce de ma maison (ma chambre). Un ESP32 relié en I2C à des capteurs (BME280 : température, humidité, pression ; SCD40 : CO2) publie ses mesures en MQTT vers un broker. Un service Python d'ingestion les enregistre dans une base de données temporelle (TimescaleDB), Grafana les affiche et Node-RED envoie une alerte quand le CO2 dépasse 1000 ppm.

Un bâtiment simulé (un bureau de 2 personnes) tourne en parallèle : on peut donc lancer le projet et voir des courbes **sans aucun matériel**.

## Architecture

```
ESP32 node-01 (BME280, SCD40) ──┐
                                ├─ MQTT ─> Mosquitto ─┬─> ingest (Python) ─> TimescaleDB ─┬─> Grafana
simulateur (bureau virtuel) ────┘                     └─> Node-RED ─> ntfy (alerte CO2)   │
                                                                                          ├─> API du jumeau (FastAPI)
maquette Revit ─> IFC ─> model/ifc_vers_brick.py ─> model/chambre.ttl (Brick) ────────────┘
                                                                                          │
maquette IFC ─> viewer 3D (navigateur, That Open Engine) <── GET /spaces/{id} ────────────┘
```

- Topics MQTT : `bt/<bâtiment>/<pièce>/<point>`, valeur brute (ex. `bt/home/r1-chambre-03/co2` → `1133`). Le simulateur publie sous `bt/sim/r0-bureau-01/co2`.
- L'horodatage est posé par l'ingest à la réception.
- Les choix techniques sont expliqués dans [docs/decisions.md](docs/decisions.md).

## Prérequis

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (ou Docker Engine + le plugin Compose) lancé.
- Git.

Tout le reste (Python, bibliothèques, base de données) tourne dans les conteneurs : rien d'autre à installer.

## Lancer

```bash
git clone https://github.com/vaz-78/Projet-vitrine-smart-building.git
cd Projet-vitrine-smart-building
cp .env.example .env
```

Ouvrir `.env` et remplacer chaque valeur par la vôtre :

| Variable | Rôle |
|---|---|
| `POSTGRES_PASSWORD` | mot de passe de l'administrateur de la base |
| `POSTGRES_PASSWORD_GRAFANA` | mot de passe de l'utilisateur lecture seule utilisé par Grafana |
| `POSTGRES_PASSWORD_FASTAPI` | mot de passe de l'utilisateur lecture seule utilisé par l'API |
| `GRAFANA_PASSWORD` | mot de passe de connexion à Grafana (utilisateur `valfld`) |
| `NTFY_TOPIC` | nom du topic ntfy.sh qui reçoit les alertes (choisir une suite aléatoire, lettres et chiffres) |

Puis :

```bash
docker compose up -d --build
```

Au premier lancement, la base est créée automatiquement (table `measurements` et utilisateurs lecture seule pour Grafana et l'API, scripts dans `sql/`).

## Où regarder

| Interface | Adresse | Rôle |
|---|---|---|
| Grafana | http://localhost:3000 | tableau de bord (choisir la pièce dans le menu `piece`) |
| Node-RED | http://localhost:1880 | règle d'alerte CO2 |
| ESPHome | http://localhost:6052 | configuration et flash de l'ESP32 |
| Mosquitto | `localhost:1883` | broker MQTT (pas d'interface web) |
| API du jumeau | http://localhost:8000/docs | documentation interactive de l'API (tester les routes dans le navigateur) |
| Viewer 3D | http://localhost:5173 | la chambre en 3D, colorée selon son CO2 (à lancer à part, voir plus bas) |
| TimescaleDB | `127.0.0.1:5432` | base PostgreSQL (accessible depuis ce PC uniquement) |

Suivre l'ingestion en direct : `docker compose logs -f ingest`

## Sans matériel

Rien à faire : le service `simulateur` démarre avec le reste et publie une mesure de CO2 par minute pour la pièce `r0-bureau-01`. Le bureau est occupé par 2 personnes de 8 h à 12 h et de 14 h à 18 h, avec une ventilation au débit réglementaire (25 m³/h par occupant) : le CO2 monte jusqu'à environ 1140 ppm puis se stabilise.

Dans Grafana, choisir `r0-bureau-01` dans le menu `piece`. En dehors des heures de bureau, la courbe reste à 420 ppm (air extérieur).

## L'API du jumeau

L'API relie les deux moitiés du jumeau : **le modèle du bâtiment** (pièces, étages, équipements, points, issus de la maquette Revit et décrits en [Brick](https://brickschema.org)) et **les mesures** (TimescaleDB). Pour une pièce, elle cherche d'abord dans le modèle quels capteurs s'y trouvent et ce qu'ils mesurent, puis va chercher leur dernière valeur dans la base. Le choix est expliqué dans [docs/decisions.md](docs/decisions.md).

| Route | Réponse |
|---|---|
| `GET /health` | `{"status": "ok"}` si l'API tourne |
| `GET /spaces` | la liste des pièces du modèle et leur étage |
| `GET /spaces/{id}` | une pièce : son étage et la dernière valeur de chacun de ses points |

Exemple, `GET /spaces/r1-chambre-03` :

```json
{
  "id": "r1-chambre-03",
  "etage": "r1",
  "points": [
    {"point": "co2", "valeur": 1150.0, "unite": "ppm",
     "ts": "2026-12-02T14:19:48+00:00", "age_s": 1270, "perimee": true}
  ]
}
```

- `age_s` : âge de la mesure en secondes.
- `perimee` : `true` si l'équipement n'a rien envoyé depuis trop longtemps (120 s pour l'ESP32, 20 s pour les appareils Modbus). Une valeur périmée n'est pas fausse, mais elle ne décrit plus l'état actuel de la pièce.
- Une pièce inconnue du modèle renvoie une erreur 404.

L'API se connecte à la base avec son propre utilisateur, en lecture seule (`sql/300_fastapi_reader.sql`).

**Base créée avant l'ajout de l'API ?** Les scripts de `sql/` ne s'exécutent qu'à la création de la base. Pour créer l'utilisateur de l'API sur une base existante, sans perdre les données :

```bash
docker compose up -d timescaledb api
docker compose exec timescaledb psql -U valfld -d building_twin -f /docker-entrypoint-initdb.d/300_fastapi_reader.sql
docker compose restart api
```

## Le viewer 3D

Le viewer affiche la maquette IFC de la chambre dans le navigateur et la colore selon son CO2 en direct. C'est la vitrine du lien entre le modèle et les données : la 3D vient de l'IFC, les valeurs viennent de l'API.

![viewer](docs/viewer.png)

| Couleur | Signification |
|---|---|
| vert | CO2 sous 1000 ppm |
| orange | entre 1000 et 1200 ppm |
| rouge | 1200 ppm ou plus |
| blanc | mesure périmée : on ne sait pas |

Un panneau liste toutes les mesures de la pièce (avec l'âge des valeurs périmées) et une légende rappelle les couleurs. La page interroge l'API toutes les 10 secondes.

**Comment la pièce 3D retrouve ses mesures** : l'espace de la maquette (`IfcSpace`) s'appelle `r1-chambre-03`. C'est aussi son identifiant dans le modèle Brick et dans l'API. Le viewer cherche dans la maquette l'espace qui porte ce nom, puis demande `GET /spaces/r1-chambre-03`.

**Lancer** (en plus de la stack Docker, qui doit tourner pour l'API). Il faut [Node.js](https://nodejs.org) en version LTS :

```bash
cd viewer
npm install
```

Le viewer a besoin de trois fichiers dans `viewer/public/`, qui ne sont pas dans le dépôt parce que ce sont des copies (la maquette existe déjà dans `model/`, les deux autres viennent des bibliothèques installées par `npm install`) :

```bash
# Windows (PowerShell)
Copy-Item node_modules\web-ifc\web-ifc.wasm, node_modules\web-ifc\web-ifc-mt.wasm public\
Copy-Item node_modules\@thatopen\fragments\dist\Worker\worker.mjs public\
Copy-Item ..\model\chambre.ifc public\

# Linux / macOS
cp node_modules/web-ifc/web-ifc.wasm node_modules/web-ifc/web-ifc-mt.wasm public/
cp node_modules/@thatopen/fragments/dist/Worker/worker.mjs public/
cp ../model/chambre.ifc public/
```

- `web-ifc.wasm` : le lecteur d'IFC, compilé pour le navigateur.
- `worker.mjs` : convertit l'IFC en arrière-plan sans figer la page.

À refaire après une mise à jour des bibliothèques ou une modification de la maquette. Puis :

```bash
npm run dev
```

et ouvrir http://localhost:5173.

**Tester sans capteur** : publier une fausse mesure, qui traverse toute la chaîne comme une vraie (MQTT, ingest, base, API) :

```bash
docker compose exec mosquitto mosquitto_pub -t bt/home/r1-chambre-03/co2 -m 1500
```

La pièce passe au rouge en 10 secondes au plus, puis au blanc après 2 minutes sans nouvelle mesure.

**Page blanche ou erreur `Access-Control-Allow-Origin` dans la console (F12)** : le navigateur bloque la page (port 5173) quand elle lit l'API (port 8000), sauf si l'API autorise cette origine. L'API n'autorise que `http://localhost:5173` (`CORSMiddleware` dans `api/main.py`). Si Vite a pris un autre port, ou si l'API n'a pas été reconstruite (`docker compose up -d --build api`), l'appel est bloqué.

## Régénérer le modèle Brick

Le fichier `model/chambre.ttl` est déjà dans le dépôt. À refaire seulement après une modification de la maquette (`model/chambre.ifc`). Il faut Python 3 sur le PC :

```bash
cd model
python -m venv .venv
# Windows : .venv\Scripts\Activate.ps1   |   Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
python ifc_vers_brick.py
cd ..
docker compose restart api
```

Le redémarrage est nécessaire : l'API lit le modèle une seule fois, à son démarrage.

## Arrêter

```bash
docker compose down      # arrête les conteneurs, garde les données
docker compose down -v   # supprime aussi les données (volumes)
```
