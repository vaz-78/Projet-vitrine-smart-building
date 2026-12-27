import asyncio
import aiomqtt
import sys
import os
import json
from bacpypes3.argparse import SimpleArgumentParser
from bacpypes3.app import Application
from bacpypes3.local.analog import AnalogInputObject
from bacpypes3.local.analog import AnalogValueObjectCmd
from bacpypes3.local.binary import BinaryInputObject, BinaryOutputObject
from bacpypes3.local.multistate import MultiStateOutputObject
from bacpypes3.basetypes import BinaryPV, PriorityValue
from datetime import datetime, time
from time import monotonic
from zoneinfo import ZoneInfo


TOPIC_RADIATEUR = "zigbee2mqtt/r1-chambre-03-radiateur/set"
TOPIC_ETAT_RADIATEUR = "zigbee2mqtt/r1-chambre-03-radiateur"
MODES_Z2M = {1: "comfort", 2: "eco", 3: "frost_protection", 4: "off"}
PERIODE_BATTEMENT = 60
DELAI_DEROGATION = 1800   # secondes d'absence avant de rendre la main (60 pour tester)
DELAI_RADAR = 300        # secondes sans nouvelles du radar avant de ne plus croire la présence

POINTS = [
    # (point MQTT, numéro, unité, description, covIncrement)
    ("temperature", 1, "degrees-celsius", "temperature de la chambre 03 au premier étage (BME280)", 0.1),
    ("humidity", 2, "percent-relative-humidity", "humidite de la chambre 03 au premier étage (BME280)", 1),
    ("pressure", 3, "hectopascals", "pression atmospherique de la chambre 03 au premier étage (BME280)", 0.5),
    ("co2", 4, "parts-per-million", "co2 de la chambre 03 au premier étage (SCD40)", 20),
    ("temperature-xymd02", 5, "degrees-celsius", "temperature de la chambre 03 au premier étage (XY-MD02, Modbus)", 0.1),
    ("humidity-xymd02", 6, "percent-relative-humidity", "humidite de la chambre 03 au premier étage (XY-MD02, Modbus)", 1),
    ("voltage", 7, "volts", "tension de la prise de mesure de la chambre 03 (PZEM-016)", 1),
    ("current", 8, "amperes", "courant de la prise de mesure de la chambre 03 (PZEM-016)", 0.05),
    ("power", 9, "watts", "puissance active de la prise de mesure de la chambre 03 (PZEM-016)", 5),
    ("energy", 10, "watt-hours", "energie cumulee de la prise de mesure de la chambre 03 (PZEM-016)", 10),
    ("frequency", 11, "hertz", "frequence du reseau sur la prise de mesure de la chambre 03 (PZEM-016)", 0.1),
    ("power-factor", 12, "power-factor", "facteur de puissance de la prise de mesure de la chambre 03 (PZEM-016)", 0.01),
    ("power-radiateur", 13, "watts", "puissance du radiateur de la chambre 03 (NodOn)", 5),
    ("energy-radiateur", 14, "watt-hours", "energie cumulee du radiateur de la chambre 03 (NodOn)", 100),
    ]


DEBUT_NUIT = time(22, 30)
FIN_NUIT = time(7, 0)

def est_la_nuit(heure):
    # heure : un objet time, par ex. time(23, 15)
    return heure >= DEBUT_NUIT or heure < FIN_NUIT

async def traduire_radiateur(client, payload):
    """Reçoit le JSON du NodOn, publie puissance et énergie sur bt/..., ne renvoie rien."""
    etat = json.loads(payload)          # l'inverse de json.dumps
    if "power" in etat:
        await client.publish("bt/home/r1-chambre-03/power-radiateur", etat["power"], qos=1)
    if "energy" in etat:
        energie_wh = round(etat["energy"] * 1000)
        await client.publish("bt/home/r1-chambre-03/energy-radiateur", energie_wh, qos=1)

async def surveiller_absence(client, presence_bi, relay_bo, delai_av):
    vide_depuis = 0        # secondes passées dans une pièce vide
    deja_eteint = False    # a-t-on déjà envoyé le OFF pour cette absence ?
    while True:
        await asyncio.sleep(1)
        maintenant = datetime.now(ZoneInfo("Europe/Paris")).time()
        if presence_bi.presentValue == BinaryPV.active or est_la_nuit(maintenant):
            vide_depuis = 0
            deja_eteint = False
            continue
        vide_depuis = vide_depuis + 1
        if vide_depuis >= delai_av.presentValue and not deja_eteint:
            relay_bo.presentValue = "inactive"
            deja_eteint = True
            print("OFF décidé à", maintenant)


async def appliquer_mode(client, mode_radiateur):
    dernier = None
    depuis_publication = 0
    while True:
        await asyncio.sleep(1)
        valeur = mode_radiateur.presentValue
        depuis_publication = depuis_publication + 1
        if valeur != dernier or depuis_publication >= PERIODE_BATTEMENT:
            message = json.dumps({"pilot_wire_mode": MODES_Z2M[valeur]})
            await client.publish(TOPIC_RADIATEUR, message, qos=1)
            await client.publish("bt/home/r1-chambre-03/mode-radiateur", valeur, qos=1)
            depuis_publication = 0
        dernier = valeur


async def surveiller_derogation(presence_bi, mode_radiateur):
    vide_depuis = 0
    while True:
        await asyncio.sleep(1)
        maintenant = datetime.now(ZoneInfo("Europe/Paris")).time()
        case = mode_radiateur.priorityArray[11]
        if case.null is not None or presence_bi.presentValue == BinaryPV.active or est_la_nuit(maintenant):
            vide_depuis = 0
            continue
        vide_depuis = vide_depuis + 1
        if vide_depuis >= DELAI_DEROGATION:
            mode_radiateur.priorityArray[11] = PriorityValue(null=())
            print("dérogation de l'agent levée après", vide_depuis, "s d'absence", flush=True)


async def surveiller_radar(presence_bi, vu):
    """Passe la présence à inactive si le radar n'a rien envoyé depuis DELAI_RADAR secondes."""
    while True:
        await asyncio.sleep(1)
        silence = monotonic() - vu["presence"]        # secondes depuis le dernier message
        if silence > DELAI_RADAR and presence_bi.presentValue == BinaryPV.active:
            presence_bi.presentValue = BinaryPV.inactive
            print("radar muet depuis", round(silence), "s : présence levée", flush=True)


async def ecouter_mesures(client, objets, presence_bi, vu):
    await client.subscribe("bt/home/r1-chambre-03/+")
    await client.subscribe(TOPIC_ETAT_RADIATEUR)
    async for message in client.messages:

        if message.topic.value == TOPIC_ETAT_RADIATEUR:
            await traduire_radiateur(client, message.payload)
            continue

        topic = message.topic.value.split("/")
        point = topic[3]
        if point == "presence":
            vu["presence"] = monotonic()          # ON ou OFF : le radar est vivant
            if message.payload.decode() == "ON":
                presence_bi.presentValue = "active"
            else:
                presence_bi.presentValue = "inactive"
            continue
        if point not in objets:
            continue
        try:
            valeur = float(message.payload)
            objets[point].presentValue = valeur

        except ValueError:
            print("Erreur message :", point, message.payload)
            continue


async def appliquer_ordre(client, relay_bo):
    dernier = None                    # dernière valeur envoyée au relais
    while True:
        await asyncio.sleep(1)
        valeur = relay_bo.presentValue          # la valeur gagnante
        if valeur == dernier:              # rien n'a changé : on ne republie pas
            continue
        if valeur == BinaryPV.active:
            ordre = "ON"
        else:
            ordre = "OFF"
        await client.publish("bt/home/r1-chambre-03/relay/set", ordre, qos=1)
        dernier = valeur

async def main():

    args = SimpleArgumentParser().parse_args()
    app = Application.from_args(args)

    objets = {}
    for point, numero, unite, description, increment in POINTS:
        objet = AnalogInputObject(
            objectIdentifier=f"analog-input,{numero}",  
            objectName=f"r1-chambre-03.{point}",        
            presentValue=0.0,
            units=unite,
            covIncrement=increment,
            description=description,
        )
        app.add_object(objet)
        objets[point] = objet

    consigne_temperature = AnalogValueObjectCmd(
        objectIdentifier="analog-value,1",
        objectName="r1-chambre-03.consigne-temperature",
        presentValue=19.0,
        relinquishDefault=19.0,
        units="degrees-celsius",
        covIncrement=0.1,
        description="consigne de la temperature de la chambre 03 au premier étage",
    )
    presence_bi = BinaryInputObject(
        objectIdentifier="binary-input,1",
        objectName="r1-chambre-03.presence",
        presentValue="inactive",
        description="présence dans la chambre 03 au premier étage",
    )
    relay_bo = BinaryOutputObject(
        objectIdentifier="binary-output,1",
        objectName="r1-chambre-03.relay",
        presentValue="inactive",
        relinquishDefault="inactive",   # que doit faire le relais quand plus personne ne commande ?
        description="commande du relais de la chambre 03 au premier étage",
    )

    mode_radiateur = MultiStateOutputObject(
        objectIdentifier="multi-state-output,1",
        objectName="r1-chambre-03.mode-radiateur",
        numberOfStates=4,
        stateText=["confort", "eco", "hors-gel", "arret"],
        presentValue=2,
        relinquishDefault=2,
        description="commande du mode du radiateur de la chambre 03 au premier étage",
    )

    delai_av = AnalogValueObjectCmd(
        objectIdentifier="analog-value,2",
        objectName="r1-chambre-03.delai-inoccupation",
        presentValue=60.0,
        relinquishDefault=60.0,
        units="seconds",
        covIncrement=1,
        description="consigne délai de temps avant extinction quand la pièce devient vide dans la chambre 03 au premier étage",
    )
    
    for objet in (consigne_temperature, presence_bi, relay_bo, delai_av, mode_radiateur):
        app.add_object(objet) 
    
    vu = {"presence": monotonic()}       # heure du dernier message du radar
    try:
        async with aiomqtt.Client(os.environ.get("MQTT_HOST", "localhost")) as client:
            await asyncio.gather(ecouter_mesures(client, objets, presence_bi, vu), surveiller_absence(client, presence_bi, relay_bo, delai_av), appliquer_mode(client, mode_radiateur),
            appliquer_ordre(client, relay_bo), surveiller_derogation(presence_bi, mode_radiateur),
            surveiller_radar(presence_bi, vu))    
    finally:
        app.close()

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

asyncio.run(main())
