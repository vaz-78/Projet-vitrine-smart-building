from pathlib import Path
from fastapi import FastAPI, HTTPException
from rdflib import Graph, Literal
import os
import asyncpg 
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi.middleware.cors import CORSMiddleware

SEUIL_DEFAULT = 120  # secondes

SEUILS_PERIME = {
    "node-01": 120,
    "xymd02": 20,
    "pzem016": 20,
}


graphe = Graph()
graphe.parse(Path(__file__).parent.parent / "model" / "chambre.ttl")
graphe.parse(Path(__file__).parent.parent / "model" / "chambre-gtb.ttl")
graphe.parse(Path(__file__).parent.parent / "model" / "bureau.ttl")



REQUETE_PIECE = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
PREFIX rdfs:  <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?piece ?etage WHERE {
    ?piece a brick:Room ;
           rdfs:label ?space_id  .
    ?etage brick:hasPart ?piece .
}
"""

REQUETE_POINTS = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
PREFIX ref:   <https://brickschema.org/schema/Brick/ref#>
SELECT ?id ?equipement WHERE {
    ?equipement brick:hasLocation ?piece .
    ?equipement brick:hasPoint ?point .
    ?point ref:hasExternalReference ?fiche .
    ?fiche a ref:TimeseriesReference ;
           ref:hasTimeseriesId ?id .
}
"""

SQL_DERNIERE = (
    "SELECT value, unit, ts FROM measurements "
    "WHERE building = $1 AND space = $2 AND point = $3 "
    "ORDER BY ts DESC LIMIT 1"
)

REQUETE_PIECES = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
SELECT ?piece ?etage WHERE {
    ?etage brick:hasPart ?piece .
    ?piece a brick:Room .
}
"""

SQL_HISTORIQUE = (
    "SELECT time_bucket('15 minutes', ts) AS debut, "
    "avg(value) AS moyenne, min(value) AS mini, max(value) AS maxi "
    "FROM measurements "
    "WHERE space = $1 AND point = $2 AND ts > now() - make_interval(hours => $3) "
    "GROUP BY debut ORDER BY debut"
)

SQL_CONSO = (
    "SELECT max(value) - min(value) AS conso_wh, min(ts) AS premiere, max(ts) AS derniere "
    "FROM measurements "
    "WHERE space = $1 AND point = 'energy-radiateur' AND ts >= $2 AND ts < $3"
)

SQL_MINUTES = (
    "SELECT value, count(DISTINCT time_bucket('1 minute', ts)) AS minutes "
    "FROM measurements "
    "WHERE space = $1 AND point = $2 AND ts >= $3 AND ts < $4 "
    "GROUP BY value"
)
SQL_TEMPERATURE = (
    "SELECT avg(value) AS moyenne, min(value) AS mini, max(value) AS maxi "
    "FROM measurements "
    "WHERE space = $1 AND point = 'temperature' AND ts >= $2 AND ts < $3"
)

SQL_CO2 = (
    "SELECT first(value, ts) AS debut, last(value, ts) AS fin "
    "FROM measurements "
    "WHERE space = $1 AND point = 'co2' AND ts >= $2 AND ts < $3"
)

@asynccontextmanager
async def lifespan(app):
    app.state.pool = await asyncpg.create_pool(
        host=os.environ.get("POSTGRES_HOST", "localhost"), port=5432,
        user="fastapi_reader", password=os.environ["POSTGRES_PASSWORD_FASTAPI"],
        database="building_twin",
    )
    yield
    await app.state.pool.close()

app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  
    allow_methods=["GET"],
)


@app.get("/health")
async def sante():
    return {"status": "ok"}

@app.get("/spaces")
async def lister_pieces():
    pieces = []
    for ligne in graphe.query(REQUETE_PIECES):
        pieces.append({
        "id": str(ligne.piece).split("#")[-1],
        "etage": str(ligne.etage).split("#")[-1],
    })
    return {"liste_pieces": pieces}

@app.get("/spaces/{space_id}")
async def lire_piece(space_id: str):
    lignes = list(graphe.query(REQUETE_PIECE, initBindings={"space_id": Literal(space_id)}))
    if not lignes:
        raise HTTPException(status_code=404, detail="Pièce inconnue")
    piece = lignes[0].piece
    etage = str(lignes[0].etage).split("#")[-1]


    points = []
    async with app.state.pool.acquire() as conn:
        for ligne in graphe.query(REQUETE_POINTS, initBindings={"piece": piece}):
            batiment, nom_piece, point = str(ligne.id).split("/")
            resultat = await conn.fetchrow(SQL_DERNIERE, batiment, nom_piece, point)
            if resultat is None:
                continue
            age = datetime.now(timezone.utc) - resultat["ts"]
            age_s = round(age.total_seconds())
            equipement = str(ligne.equipement).split("#")[-1]
            seuil = SEUILS_PERIME.get(equipement, SEUIL_DEFAULT)
            points.append({
                "point": point,
                "valeur": resultat["value"],
                "unite": resultat["unit"],
                "ts": resultat["ts"],
                "age_s": age_s,
                "perimee": age_s > seuil,
            })
    return {"id": space_id, "etage": etage, "points": points}


@app.get("/spaces/{space_id}/points/{point}/historique")
async def lire_historique(space_id: str, point: str, heures: int = 6):
    async with app.state.pool.acquire() as conn:
        lignes = await conn.fetch(SQL_HISTORIQUE, space_id, point, heures)
    if not lignes:
        raise HTTPException(status_code=404, detail="Historique inaccessible")
    mesures = []
    for ligne in lignes:
        mesures.append({
            "debut": ligne["debut"],
            "moyenne": ligne["moyenne"],
            "mini": ligne["mini"],
            "maxi": ligne["maxi"],
        })
    return {"space_id": space_id, "point": point, "heures": heures, "mesures": mesures}


async def heures_par_valeur(conn, space_id, point, debut, fin):
    """Renvoie un dict {valeur: heures}, par exemple {2: 6.0} si 6 h en éco."""
    lignes = await conn.fetch(SQL_MINUTES, space_id, point, debut, fin)
    heures = {}
    for ligne in lignes:
        heures[int(ligne["value"])] = ligne["minutes"] / 60
    return heures

@app.get("/spaces/{space_id}/bilan")
async def lire_bilan(space_id: str, debut: datetime, fin: datetime):
    """Renvoie la consommation du radiateur entre debut et fin."""
    async with app.state.pool.acquire() as conn:
        modes = await heures_par_valeur(conn, space_id, "mode-radiateur", debut, fin)
        presence = await heures_par_valeur(conn, space_id, "presence", debut, fin)                          # la même chose, pour la présence
        temp = await conn.fetchrow(SQL_TEMPERATURE, space_id, debut, fin)
        ligne = await conn.fetchrow(SQL_CONSO, space_id, debut, fin)
        co2 = await conn.fetchrow(SQL_CO2, space_id, debut, fin)
    duree_h = (fin - debut).total_seconds() / 3600
    conso = ligne["conso_wh"]
    if conso is None:            
        par_heure = None
    else:
        par_heure = conso / duree_h        
    return {
        "space_id": space_id,
        "duree_h": duree_h,
        "conso_wh": conso,
        "conso_wh_par_heure": par_heure,
        "premiere": ligne["premiere"],
        "derniere": ligne["derniere"],
        "heures_confort": modes.get(1, 0),
        "heures_eco": modes.get(2, 0),
        "heures_hors_gel": modes.get(3, 0),
        "heures_mode_connu": sum(modes.values()),
        "heures_presence": presence.get(1, 0),
        "temperature_moyenne": temp["moyenne"],
        "temperature_mini": temp["mini"],
        "temperature_maxi": temp["maxi"],
        "part_presence": presence.get(1, 0) / duree_h,
        "co2_debut": co2["debut"],
        "co2_fin": co2["fin"],
    }


