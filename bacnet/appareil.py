import asyncio
import aiomqtt
from bacpypes3.argparse import SimpleArgumentParser
from bacpypes3.app import Application
from bacpypes3.local.analog import AnalogInputObject
from bacpypes3.local.analog import AnalogValueObjectCmd

POINTS = [
    # (point MQTT, numéro, unité, description)
    ("temperature", 1, "degrees-celsius", "temperature de la chambre 03 au premier étage (BME280)"),
    ("humidity", 2, "percent-relative-humidity", "humidite de la chambre 03 au premier étage (BME280)"),
    ("pressure", 3, "hectopascals", "pression atmospherique de la chambre 03 au premier étage (BME280)"),
    ("co2", 4, "parts-per-million", "co2 de la chambre 03 au premier étage (SCD40)"),
    ("temperature-xymd02", 5, "degrees-celsius", "temperature de la chambre 03 au premier étage (XY-MD02, Modbus)"),
    ("humidity-xymd02", 6, "percent-relative-humidity", "humidite de la chambre 03 au premier étage (XY-MD02, Modbus)"),
    ("voltage", 7, "volts", "tension de la prise de mesure de la chambre 03 (PZEM-016)"),
    ("current", 8, "amperes", "courant de la prise de mesure de la chambre 03 (PZEM-016)"),
    ("power", 9, "watts", "puissance active de la prise de mesure de la chambre 03 (PZEM-016)"),
    ("energy", 10, "watt-hours", "energie cumulee de la prise de mesure de la chambre 03 (PZEM-016)"),
    ("frequency", 11, "hertz", "frequence du reseau sur la prise de mesure de la chambre 03 (PZEM-016)"),
    ("power-factor", 12, "power-factor", "facteur de puissance de la prise de mesure de la chambre 03 (PZEM-016)"),
    ]

async def main():
    args = SimpleArgumentParser().parse_args()
    app = Application.from_args(args)

    objets = {}
    for point, numero, unite, description in POINTS:
        objet = AnalogInputObject(
            objectIdentifier=f"analog-input,{numero}",  
            objectName=f"r1-chambre-03.{point}",        
            presentValue=0.0,
            units=unite,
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
                description="consigne de la temperature de la chambre 03 au premier étage",
            )
    
    app.add_object(consigne_temperature)       
    
    try:
        async with aiomqtt.Client("192.168.1.74") as client:
            await client.subscribe("bt/home/r1-chambre-03/+")
            async for message in client.messages:
                topic = message.topic.value.split("/")
                point = topic[3]
                if point not in objets:
                    continue
                try:
                    valeur = float(message.payload)
                    objets[point].presentValue = valeur

                except ValueError:
                    print("Erreur message :", point, message.payload)
                    continue
         
    finally:
        app.close()

asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

asyncio.run(main())