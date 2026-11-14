import asyncio
import os

import aiomqtt
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ConnectionException

PERIODE = 5
BATIMENT = "sim"          # "sim" tant que c'est le faux capteur, "home" ensuite
PIECE = "r0-bureau-01"
TOPIC_TEMPERATURE = f"bt/{BATIMENT}/{PIECE}/temperature-xymd02"  # construit à partir de BATIMENT et PIECE
TOPIC_HUMIDITE = f"bt/{BATIMENT}/{PIECE}/humidity-xymd02"

MODBUS_HOST = os.environ.get("MODBUS_HOST", "localhost")

async def main():
    modbus = AsyncModbusTcpClient(MODBUS_HOST, port=5020)
    await modbus.connect()
    async with aiomqtt.Client(os.environ.get("MQTT_HOST", )) as mqtt:
        while True:
            try:
                reponse = await modbus.read_input_registers(1, count=2, device_id=1)
                temperature = reponse.registers[0] / 10
                humidite = reponse.registers[1] / 10
                await mqtt.publish(TOPIC_TEMPERATURE, str(temperature))
                await mqtt.publish(TOPIC_HUMIDITE, str(humidite))
            except ConnectionException:
                print("capteur injoignable")
            await asyncio.sleep(PERIODE)


asyncio.run(main())