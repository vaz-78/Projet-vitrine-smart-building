PERIODE = 5


import asyncio
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ConnectionException


async def main():
    client = AsyncModbusTcpClient("localhost", port=5020)
    await client.connect()
    while True:
        try:
            reponse = await client.read_input_registers(1, count=2, device_id=1)
            temperature = reponse.registers[0] / 10
            humidite = reponse.registers[1] / 10
            print("Température :", temperature, "°C", "et", "Humidité : ", humidite, "%")
        except ConnectionException:
            print("capteur injoignable")
        await asyncio.sleep(PERIODE)

asyncio.run(main())