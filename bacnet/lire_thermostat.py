import asyncio
from bacpypes3.argparse import SimpleArgumentParser
from bacpypes3.app import Application

SIMULATEUR = "192.168.1.74:53133"

async def main():
    args = SimpleArgumentParser().parse_args()
    app = Application.from_args(args)
    try:
        temperature = await app.read_property(SIMULATEUR, "analog-input, 0", "present-value")
        unite_temperature = await app.read_property(SIMULATEUR, "analog-input, 0", "units")
        print("Température intérieure :", round(temperature, 1), unite_temperature)
        consigne = await app.read_property(SIMULATEUR, "analog-value, 0", "present-value")
        unite_consigne = await app.read_property(SIMULATEUR, "analog-value, 0", "units")
        print ("Consigne temperature :", consigne, unite_consigne)
        # lis aussi l'unité, puis affiche une seule ligne
    finally:
        app.close()

asyncio.run(main())