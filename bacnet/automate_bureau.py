import asyncio
import os
import sys
import aiomqtt
from bacpypes3.app import Application
from bacpypes3.argparse import SimpleArgumentParser
from bacpypes3.local.analog import AnalogInputObject, AnalogValueObjectCmd
from bacpypes3.local.binary import BinaryInputObject, BinaryOutputObject
from bacpypes3.basetypes import BinaryPV, PriorityValue

PIECE = "r0-bureau-01"
TOPIC = f"bt/sim/{PIECE}/"
BANDE = 0.5      # °C de part et d'autre de la consigne
REDUIT = 4       # °C retirés à la consigne quand le bureau est vide
PERIODE = 5      # secondes entre deux décisions
DELAI_DEROGATION = 1800   # secondes d'absence avant de rendre la main (60 pour tester)


def decider(temperature, consigne, allume):
    """Renvoie True si le chauffage doit être allumé."""
    if temperature < consigne - BANDE:
        return True
    if temperature > consigne + BANDE:
        return False
    return allume                     # dans la bande : on garde l'état actuel


async def ecouter_mesures(client, temperature_ai, presence_bi):
    await client.subscribe(TOPIC + "+")    # un seul abonnement pour tous les points du bureau
    async for message in client.messages:
        point = message.topic.value.split("/")[3]
        if point == "temperature":
            temperature_ai.presentValue = float(message.payload)
        elif point == "presence":
            if message.payload.decode() == "1":
                presence_bi.presentValue = "active"
            else:
                presence_bi.presentValue = "inactive"


async def reguler(client, temperature_ai, presence_bi, consigne_av, chauffage_bo):
    while True:
        consigne = consigne_av.presentValue
        if presence_bi.presentValue != BinaryPV.active:
            consigne = consigne - REDUIT
        await client.publish(TOPIC + "consigne", str(consigne))
        allume = chauffage_bo.presentValue == BinaryPV.active
        if decider(temperature_ai.presentValue, consigne, allume):
            chauffage_bo.presentValue = "active"
        else:
            chauffage_bo.presentValue = "inactive"
        if chauffage_bo.presentValue == BinaryPV.active:
            ordre = "1"
        else:
            ordre = "0"
        await client.publish(TOPIC + "chauffage/set", ordre)
        await asyncio.sleep(PERIODE)

async def surveiller_derogation(presence_bi, consigne_av):
    vide_depuis = 0
    while True:
        await asyncio.sleep(1)
        case = consigne_av.priorityArray[11]
        if case.null is not None or presence_bi.presentValue == BinaryPV.active:
            vide_depuis = 0
            continue
        vide_depuis = vide_depuis + 1
        if vide_depuis >= DELAI_DEROGATION:
            consigne_av.priorityArray[11] = PriorityValue(null=())
            print("dérogation de l'agent levée après", vide_depuis, "s d'absence", flush=True)


async def main():
    args = SimpleArgumentParser().parse_args()
    app = Application.from_args(args)

    temperature_ai = AnalogInputObject(
        objectIdentifier="analog-input,1",
        objectName=f"{PIECE}.temperature",
        presentValue=0.0,
        units="degrees-celsius",
        covIncrement=0.1,
        description="temperature du bureau 01 au rez-de-chaussee (simulee)",
    )
    presence_bi = BinaryInputObject(
        objectIdentifier="binary-input,1",
        objectName=f"{PIECE}.presence",
        presentValue="inactive",
        description="présence dans le bureau 01 au rez-de-chaussee (simulee)",
    )
    consigne_av = AnalogValueObjectCmd(
            objectIdentifier="analog-value,1",
            objectName=f"{PIECE}.consigne-temperature",
            presentValue=20.0,
            relinquishDefault=20.0,
            units="degrees-celsius",
            covIncrement=0.1,
            description="consigne de la temperature du bureau 01 au rez-de-chaussee (simulee)",
            )

    chauffage_bo = BinaryOutputObject(
        objectIdentifier="binary-output,1",
        objectName=f"{PIECE}.chauffage",
        presentValue="inactive",
        relinquishDefault="inactive",
        description="commande du chauffage du bureau 01 au rez-de-chaussee (simulee)",
    )
    for objet in (temperature_ai, presence_bi, consigne_av, chauffage_bo):
        app.add_object(objet)

    try:
        async with aiomqtt.Client(os.environ.get("MQTT_HOST", "localhost")) as client:
            await asyncio.gather(ecouter_mesures(client, temperature_ai, presence_bi), reguler(client, temperature_ai, presence_bi, consigne_av, chauffage_bo),
            surveiller_derogation(presence_bi, consigne_av))
    finally:
        app.close()


if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

asyncio.run(main())