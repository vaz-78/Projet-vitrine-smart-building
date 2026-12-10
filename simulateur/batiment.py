import asyncio
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import random

import aiomqtt

TOPIC_CO2 = "bt/sim/r0-bureau-01/co2"
TOPIC_TEMPERATURE = "bt/sim/r0-bureau-01/temperature"
TOPIC_PRESENCE = "bt/sim/r0-bureau-01/presence"
TOPIC_CHAUFFAGE = "bt/sim/r0-bureau-01/chauffage"           # état réel, publié
TOPIC_CHAUFFAGE_SET = "bt/sim/r0-bureau-01/chauffage/set"       # ordre, écouté

T_EXT = 5                # °C
PERTE = 0.01             # par minute
APPORT_CHAUFFAGE = 0.3   # °C par minute quand le chauffage est allumé
PAS = 5                  # secondes réelles par minute simulée

CO2_EXTERIEUR = 420        # ppm
APPORT_PAR_PERSONNE = 10   # ppm par minute
VOLUME_BUREAU = 12 * 2.5 # m³
OCCUPANTS_PREVUS = 2
DEBIT_AIR_NEUF = OCCUPANTS_PREVUS * 25 # m³/h
RENOUVELLEMENT = DEBIT_AIR_NEUF / VOLUME_BUREAU / 60    # RSDT

etat = {"chauffage": 0}

def prochaine_temperature(temperature, chauffage):
    apport = chauffage * APPORT_CHAUFFAGE
    perte = PERTE
    return temperature + apport - ((temperature - T_EXT) * perte)

def prochain_co2(co2, occupants):
    apport = occupants * APPORT_PAR_PERSONNE
    ecart = co2 - CO2_EXTERIEUR
    evacuation = ecart * RENOUVELLEMENT
    return co2 + apport - evacuation


async def ecouter_ordres(client):
    await client.subscribe(TOPIC_CHAUFFAGE_SET)
    async for message in client.messages:
        ordre = message.payload.decode()
        if ordre in ("0", "1"):
            etat["chauffage"] = int(ordre)
        else:
            print("Ordre ignoré :", ordre)


def occupants_bureau(heure):
    if heure < 8:
        return 0
    elif heure < 12:
        return 2
    elif heure < 14:
        return 0
    elif heure < 18:
        return 2
    else:
        return 0

async def boucle(client):
    co2 = CO2_EXTERIEUR
    temperature = 19
    while True:
        heure = datetime.now(ZoneInfo("Europe/Paris")).hour
        occupants = occupants_bureau(heure)
        co2 = prochain_co2(co2, occupants)
        temperature = prochaine_temperature(temperature, etat["chauffage"])
        presence = int(occupants > 0)
        mesure_co2 = co2 + random.gauss(0, 10)
        await client.publish(TOPIC_CO2, str((round(mesure_co2))))
        await client.publish(TOPIC_TEMPERATURE, str((round(temperature, 2))))
        await client.publish(TOPIC_PRESENCE, presence)
        await client.publish(TOPIC_CHAUFFAGE, etat["chauffage"])
        await asyncio.sleep(PAS)

async def simuler():
    async with aiomqtt.Client(os.environ.get("MQTT_HOST", "localhost")) as client:
        await asyncio.gather(boucle(client), ecouter_ordres(client))


if __name__ == "__main__":
    asyncio.run(simuler())