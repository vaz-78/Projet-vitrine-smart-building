import asyncio
import os

import aiomqtt
from pymodbus.client import AsyncModbusSerialClient
from pymodbus.exceptions import ConnectionException, ModbusIOException

PERIODE = 5
BATIMENT = "home"          # "sim" tant que c'est le faux capteur, "home" ensuite
PIECE = "r1-chambre-03"
TOPIC_TEMPERATURE = f"bt/{BATIMENT}/{PIECE}/temperature-xymd02"  # construit à partir de BATIMENT et PIECE
TOPIC_HUMIDITE = f"bt/{BATIMENT}/{PIECE}/humidity-xymd02"

TOPIC_TENSION = f"bt/{BATIMENT}/{PIECE}/voltage"
TOPIC_COURANT = f"bt/{BATIMENT}/{PIECE}/current"
TOPIC_PUISSANCE = f"bt/{BATIMENT}/{PIECE}/power"
TOPIC_ENERGIE = f"bt/{BATIMENT}/{PIECE}/energy"
TOPIC_FREQUENCE = f"bt/{BATIMENT}/{PIECE}/frequency"
TOPIC_FACTEUR_PUISSANCE = f"bt/{BATIMENT}/{PIECE}/power-factor"


MODBUS_PORT = os.environ.get("MODBUS_PORT", "/dev/ttyUSB0")

async def main():
    modbus = AsyncModbusSerialClient(port=MODBUS_PORT, baudrate=9600, bytesize=8, parity="N", stopbits=1, reconnect_delay_max=60)
    await modbus.connect()
    async with aiomqtt.Client(os.environ.get("MQTT_HOST", "localhost")) as mqtt:
        while True:
            if not modbus.connected:
                await modbus.connect()
            try:
                reponse = await modbus.read_input_registers(1, count=2, device_id=2)
                temperature = reponse.registers[0] / 10
                humidite = reponse.registers[1] / 10
                await mqtt.publish(TOPIC_TEMPERATURE, str(temperature))
                await mqtt.publish(TOPIC_HUMIDITE, str(humidite))
            except (ConnectionException, ModbusIOException):
                print("XY-MD02 injoignable")
            try:
                reponse = await modbus.read_input_registers(0, count=10, device_id=1)
                voltage = round(reponse.registers[0]*0.1, 1)
                current = round((reponse.registers[1] + reponse.registers[2]*65536)*0.001, 3)
                power = round((reponse.registers[3] + reponse.registers[4]*65536)*0.1, 1)
                energy = reponse.registers[5] + reponse.registers[6]*65536
                frequency = round(reponse.registers[7]*0.1, 1)
                power_factor = round(reponse.registers[8]*0.01, 2)
                await mqtt.publish(TOPIC_TENSION, str(voltage))
                await mqtt.publish(TOPIC_COURANT, str(current))
                await mqtt.publish(TOPIC_PUISSANCE, str(power))
                await mqtt.publish(TOPIC_ENERGIE, str(energy))
                await mqtt.publish(TOPIC_FREQUENCE, str(frequency))
                await mqtt.publish(TOPIC_FACTEUR_PUISSANCE, str(power_factor))
            except (ConnectionException, ModbusIOException):
                print("PZEM injoignable")
            await asyncio.sleep(PERIODE)


asyncio.run(main())