from rdflib import Graph
import asyncio
import os
import asyncpg

graphe = Graph()
graphe.parse("chambre.ttl")

requete = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
PREFIX ref:   <https://brickschema.org/schema/Brick/ref#>
PREFIX home:  <urn:bt:home#>
SELECT ?point ?id ?base WHERE {
    home:home brick:hasPart ?etage .
    ?etage brick:hasPart ?piece .
    ?equipement brick:hasLocation ?piece .
    ?equipement brick:hasPoint ?point .
    ?point a brick:CO2_Sensor .
    ?point ref:hasExternalReference ?fiche .
    ?fiche a ref:TimeseriesReference  ;
           ref:hasTimeseriesId ?id ;
           ref:storedAt ?base
}
"""
for ligne in graphe.query(requete):
    print(ligne.point, ligne.id)


async def main():
    conn = await asyncpg.connect(
        host="localhost", port=5432, user="valfld",
        password=os.environ["POSTGRES_PASSWORD"], database="building_twin",
    )
    try:
        for ligne in graphe.query(requete):
            batiment, piece, point = str(ligne.id).split("/")
            resultat = await conn.fetchrow(
                "SELECT value, ts FROM measurements "
                "WHERE building = $1 AND space = $2 AND point = $3 "
                "ORDER BY ts DESC LIMIT 1",
                batiment, piece, point,
            )
            print(ligne.point, "→", resultat["value"], "à", resultat["ts"])
    finally:
        await conn.close()

asyncio.run(main())