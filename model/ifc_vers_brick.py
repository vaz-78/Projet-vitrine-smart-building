import ifcopenshell
import ifcopenshell.util.element as element
from rdflib import Graph, Namespace, RDF, RDFS, Literal

REF = Namespace("https://brickschema.org/schema/Brick/ref#")
STOCKAGE = "postgresql://timescaledb:5432/building_twin/measurements"
BACNET = Namespace("http://data.ashrae.org/bacnet/2020#")
BRICK = Namespace("https://brickschema.org/schema/Brick#")
HOME = Namespace("urn:bt:home#")
BATIMENT = "home"

NUMEROS_BACNET = {
    "temperature": 1,
    "humidity": 2,
    "pressure": 3,
    "co2": 4,
    "temperature-xymd02": 5,
    "humidity-xymd02": 6,
    "voltage": 7,
    "current": 8,
    "power": 9,
    "energy": 10,
    "frequency": 11,
    "power-factor": 12,
}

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
graphe.add((HOME[id_piece], RDFS.label, Literal(piece.LongName)))
graphe.add((HOME[id_etage], RDFS.label, Literal(etage.LongName)))

for objet in element.get_decomposition(piece):
    classe_ifc = objet.is_a()
    if classe_ifc not in CLASSES:
        continue
    psets = element.get_psets(objet)
    id_equipement = psets["Données d'identification"]["Commentaires"]
    classe_brick = CLASSES[classe_ifc]                    
    graphe.add((HOME[id_equipement], RDF.type, BRICK[classe_brick]))
    graphe.add((HOME[id_equipement], BRICK.hasLocation, HOME[id_piece]))
    graphe.add((HOME[id_equipement], RDFS.label, Literal(objet.Name.split(":")[0])))
    points = POINTS.get(id_equipement, {})
    

    for point, classe_point in points.items():
        id_point = f"{id_piece}.{point}"                     
        graphe.add((HOME[id_equipement], BRICK.hasPoint, HOME[id_point]))
        graphe.add((HOME[id_point], RDF.type, BRICK[classe_point]))

        fiche = HOME[f"{id_point}.timeseries"]
        graphe.add((HOME[id_point], REF.hasExternalReference, fiche))
        graphe.add((fiche, RDF.type, REF.TimeseriesReference))
        graphe.add((fiche, REF.hasTimeseriesId, Literal(f"{BATIMENT}/{id_piece}/{point}")))
        graphe.add((fiche, REF.storedAt, Literal(STOCKAGE)))

        automate = HOME["automate-103"]
        graphe.add((automate, RDF.type, BACNET.BACnetDevice ))
        graphe.add((automate, BACNET["object-identifier"], Literal("device,103")))

        fiche_bacnet = HOME[f"{id_point}.bacnet"]
        graphe.add((HOME[id_point], REF.hasExternalReference, fiche_bacnet))
        graphe.add((fiche_bacnet, RDF.type, REF.BACnetReference))
        graphe.add((fiche_bacnet, BACNET["object-identifier"], Literal(f"analog-input,{NUMEROS_BACNET[point]}")))
        graphe.add((fiche_bacnet, BACNET.objectOf, automate))

id_consigne = f"{id_piece}.consigne-temperature"

graphe.add((HOME[id_consigne], RDF.type, BRICK.Zone_Air_Temperature_Setpoint))
graphe.add((HOME[id_piece], BRICK.hasPoint, HOME[id_consigne]))

fiche_consigne = HOME[f"{id_consigne}.bacnet"]
graphe.add((HOME[id_consigne], REF.hasExternalReference, fiche_consigne))
graphe.add((fiche_consigne, RDF.type, REF.BACnetReference))
graphe.add((fiche_consigne, BACNET["object-identifier"], Literal("analog-value,1")))
graphe.add((fiche_consigne, BACNET.objectOf, automate))

fiche_ifc = HOME[f"{id_piece}.ifc"]
graphe.add((HOME[id_piece], REF.hasExternalReference, fiche_ifc))
graphe.add((fiche_ifc, RDF.type, REF.IFCReference))
graphe.add((fiche_ifc, REF.ifcGlobalID, Literal(piece.GlobalId)))
graphe.add((fiche_ifc, REF.ifcName, Literal(piece.Name)))


graphe.serialize(destination="chambre.ttl", format="turtle")