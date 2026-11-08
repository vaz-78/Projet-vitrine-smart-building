import asyncio
from pymodbus.client import AsyncModbusTcpClient

async def main():
    client = AsyncModbusTcpClient("localhost", port=5020)
    await client.connect()
    await client.write_register(0x0103, 0, device_id=1)
    reponse = await client.read_input_registers(1, count=2, device_id=1)
    temperature = reponse.registers[0] / 10
    humidite = reponse.registers[1] / 10
    print("Température :", temperature, "°C", "et", "Humidité : ", humidite, "%")
    await client.write_register(0x0103, 65521, device_id=1)
    reponse = await client.read_input_registers(1, count=2, device_id=1)
    temperature = reponse.registers[0] / 10
    humidite = reponse.registers[1] / 10
    print("Température :", temperature, "°C", "et", "Humidité : ", humidite, "%")
    client.close()

asyncio.run(main())