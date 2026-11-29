from rdflib import Graph

graphe = Graph()
graphe.parse("chambre_genere.ttl")
print(len(graphe), "triplets")

for sujet, predicat, objet in graphe:
    print(sujet, predicat, objet)


requete = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
PREFIX home:  <urn:bt:home#>
SELECT ?piece ?equipement ?point WHERE {
    home:r1 brick:hasPart ?piece .
    ?equipement brick:hasLocation ?piece .
    ?equipement brick:hasPoint ?point .
    ?point a brick:Air_Temperature_Sensor .
}
"""

for ligne in graphe.query(requete):
    print(ligne.piece, ligne.equipement, ligne.point)

requete = """
PREFIX brick: <https://brickschema.org/schema/Brick#>
PREFIX home:  <urn:bt:home#>
SELECT ?piece ?equipement ?point WHERE {
    home:home brick:hasPart ?floor .
    ?floor brick:hasPart ?piece .
    ?equipement brick:hasLocation ?piece .
    ?equipement brick:hasPoint ?point .
    ?point a brick:CO2_Sensor .
}
"""

for ligne in graphe.query(requete):
    print(ligne.point)