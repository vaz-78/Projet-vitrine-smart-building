"""Faux XY-MD02 : un esclave Modbus simule, en attendant le vrai capteur.

Role : se comporter comme la sonde temperature/humidite XY-MD02
(meme adresse d'esclave, memes registres, memes echelles), mais en
Modbus TCP sur le PC au lieu de RS485. Le jour ou le vrai capteur
arrive, seul le client change de "tuyau" (TCP -> serie).

Carte des registres (comme la doc du XY-MD02) :
  Input registers (lecture seule, code fonction 04)
    1 : temperature x 10  (235 = 23.5 degC)
    2 : humidite x 10     (481 = 48.1 %HR)
  Holding registers (lecture/ecriture, codes 03 / 06)
    0x0101 : adresse d'esclave (1 par defaut)
    0x0102 : vitesse du bus (0=9600, 1=14400, 2=19200)
    0x0103 : correction temperature x 10 (signee)
    0x0104 : correction humidite x 10 (signee)

Installer :  pip install pymodbus==3.16.2
Lancer    :  python faux_xymd02.py   (Ctrl+C pour arreter)
Ce fichier est fourni : pas besoin de le comprendre ligne a ligne.
"""

import asyncio
import logging
import random

from pymodbus.server import StartAsyncTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

PORT = 5020          # 502 est le port officiel, mais il demande les droits admin
ADRESSE_ESCLAVE = 1  # adresse d'usine du XY-MD02 (et du PZEM-016)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logging.getLogger("pymodbus").setLevel(logging.CRITICAL)
log = logging.getLogger("faux_xymd02")

chambre = {"temperature": 21.0, "humidite": 50.0, "correction_t": 0, "correction_h": 0}


def signe(valeur_16_bits):
    """Un registre ne contient que 0..65535 : au-dela de 32767, c'est un negatif."""
    return valeur_16_bits - 65536 if valeur_16_bits > 32767 else valeur_16_bits


async def quand_on_me_lit(function_code, start_address, address, count,
                          current_registers, set_values):
    """Appele a chaque requete : remplit les registres comme le ferait la sonde."""
    if function_code == 4:  # lecture des input registers
        chambre["temperature"] += random.uniform(-0.2, 0.2)
        chambre["humidite"] += random.uniform(-0.5, 0.5)
        brut_t = round(chambre["temperature"] * 10) + chambre["correction_t"]
        brut_h = round(chambre["humidite"] * 10) + chambre["correction_h"]
        current_registers[0] = brut_t & 0xFFFF   # un negatif devient 65xxx
        current_registers[1] = brut_h & 0xFFFF
        log.info("lu : input registers %s (x%s)", address, count)
    elif set_values is not None:
        log.info("ecrit : holding register %s = %s", address, set_values)
        if address == 0x0103:
            chambre["correction_t"] = signe(set_values[0])
        elif address == 0x0104:
            chambre["correction_h"] = signe(set_values[0])



device = SimDevice(
    id=ADRESSE_ESCLAVE,
    simdata=(
        [SimData(0, values=False, datatype=DataType.BITS)],                # coils (inutilises)
        [SimData(0, values=False, datatype=DataType.BITS)],                # discrete inputs (inutilises)
        [SimData(0x0101, values=[ADRESSE_ESCLAVE, 0, 0, 0],
                 datatype=DataType.REGISTERS)],                            # holding registers
        [SimData(1, values=[210, 500], datatype=DataType.REGISTERS)],      # input registers
    ),
    action=quand_on_me_lit,
)


async def main():
    log.info("Faux XY-MD02 pret : localhost:%s, esclave %s", PORT, ADRESSE_ESCLAVE)
    await StartAsyncTcpServer(context=device, address=("0.0.0.0", PORT))


if __name__ == "__main__":
    asyncio.run(main())
