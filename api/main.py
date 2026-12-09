from pathlib import Path
from fastapi import FastAPI, HTTPException
from rdflib import Graph, Namespace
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

HOME = Namespace("urn:bt:home#")

graphe = Graph()
graphe.parse(Path(__file__).parent.parent / "model" / "chambre.ttl")

REQUETE_PIECE = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
SELECT ?etage WHERE {
    ?etage brick:hasPart ?piece .
    ?piece a brick:Room .
}
"""

REQUETE_PIECES = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
SELECT ?piece ?etage WHERE {
    ?etage brick:hasPart ?piece .
    ?piece a brick:Room .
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
    piece = HOME[space_id]
    lignes = list(graphe.query(REQUETE_PIECE, initBindings={"piece": piece}))
    if not lignes:
        raise HTTPException(status_code=404, detail="Pièce inconnue")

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