from pathlib import Path
from fastapi import FastAPI, HTTPException
from rdflib import Graph, Namespace
import os
import asyncpg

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

REQUETE_POINTS = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
PREFIX ref:   <https://brickschema.org/schema/Brick/ref#>
SELECT ?id WHERE {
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


app = FastAPI()


@app.get("/health")
async def sante():
    return {"status": "ok"}

@app.get("/spaces/{space_id}")
async def lire_piece(space_id: str):
    piece = HOME[space_id]
    lignes = list(graphe.query(REQUETE_PIECE, initBindings={"piece": piece}))
    if not lignes:
        raise HTTPException(status_code=404, detail="Pièce inconnue")

    etage = str(lignes[0].etage).split("#")[-1]

    conn = await asyncpg.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"), port=5432,
        user="valfld", password=os.environ["POSTGRES_PASSWORD"],
        database="building_twin",
    )
    points = []
    try:
        for ligne in graphe.query(REQUETE_POINTS, initBindings={"piece": piece}):
            batiment, nom_piece, point = str(ligne.id).split("/")
            resultat = await conn.fetchrow(SQL_DERNIERE, batiment, nom_piece, point)
            if resultat is None:
                continue
            points.append({
                "point": point,
                "valeur": resultat["value"],
                "unite": resultat["unit"],
                "ts": resultat["ts"],
            })
    finally:
        await conn.close()
    return {"id": space_id, "etage": etage, "points": points}