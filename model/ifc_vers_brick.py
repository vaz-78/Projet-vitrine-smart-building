import ifcopenshell
import ifcopenshell.util.element as element
from rdflib import Graph, Namespace, RDF

BRICK = Namespace("https://brickschema.org/schema/Brick#")
HOME = Namespace("urn:bt:home#")
BATIMENT = "home"

CLASSES = {
    "IfcSensor": "Sensor_Equipment",
    "IfcFlowMeter": "Electrical_Meter",
    "IfcSpaceHeater": "Electric_Radiator",
}

POINTS = {
    "node-01": {
        "temperature": "Air_Temperature_Sensor",
        "humidity": "Relative_Humidity_Sensor",
        "pressure": "Air_Pressure_Sensor",
        "co2": "CO2_Sensor",
    },
    "xymd02": {"temperature-xymd02": "Air_Temperature_Sensor",
               "humidity-xymd02": "Relative_Humidity_Sensor"},
    "pzem016": {"voltage": "Voltage_Sensor",
        "current": "Current_Sensor",
        "power": "Active_Power_Sensor",
        "energy": "Electric_Energy_Sensor",
        "frequency": "Frequency_Sensor",
        "power-factor": "Power_Factor_Sensor",},
}

modele = ifcopenshell.open("chambre.ifc")
piece = modele.by_type("IfcSpace")[0]
etage = element.get_aggregate(piece)   # l'élément qui « regroupe » la pièce

graphe = Graph()
graphe.bind("brick", BRICK)
graphe.bind("home", HOME)

id_piece = piece.Name                          
id_etage = etage.Name.lower().replace("+", "")                         

graphe.add((HOME[BATIMENT], RDF.type, BRICK.Building))
graphe.add((HOME[id_etage], RDF.type, BRICK.Floor))
graphe.add((HOME[BATIMENT], BRICK.hasPart, HOME[id_etage]))
graphe.add((HOME[id_piece], RDF.type, BRICK.Room))
graphe.add((HOME[id_etage], BRICK.hasPart, HOME[id_piece]))

for objet in element.get_decomposition(piece):
    classe_ifc = objet.is_a()
    if classe_ifc not in CLASSES:
        continue
    psets = element.get_psets(objet)
    id_equipement = psets["Données d'identification"]["Commentaires"]
    classe_brick = CLASSES[classe_ifc]                    
    graphe.add((HOME[id_equipement], RDF.type, BRICK[classe_brick]))
    graphe.add((HOME[id_equipement], BRICK.hasLocation, HOME[id_piece]))
    points = POINTS.get(id_equipement, {})
    for point, classe_point in points.items():
        id_point = f"{id_piece}.{point}"                     
        graphe.add((HOME[id_equipement], BRICK.hasPoint, HOME[id_point]))
        graphe.add((HOME[id_point], RDF.type, BRICK[classe_point]))

id_consigne = f"{id_piece}.consigne-temperature"

graphe.add((HOME[id_consigne], RDF.type, BRICK.Zone_Air_Temperature_Setpoint))
graphe.add((HOME[id_piece], BRICK.hasPoint, HOME[id_consigne]))


graphe.serialize(destination="chambre.ttl", format="turtle")