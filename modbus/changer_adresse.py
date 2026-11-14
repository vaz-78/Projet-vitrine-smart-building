import asyncio
from pymodbus.client import AsyncModbusSerialClient

async def main():
    client = AsyncModbusSerialClient(port="COM8", baudrate=9600, bytesize=8, parity="N", stopbits=1)
    await client.connect()
    #avant = await client.read_holding_registers(0x0101, count=1, device_id=1)
    #print("Adresse actuelle :", avant.registers)
    #await client.write_register(0x0101, 1, device_id=1)
    reponse = await client.read_input_registers(1, count=2, device_id=1)
    temperature = reponse.registers[0] / 10
    humidite = reponse.registers[1] / 10
    print("Température :", temperature, "°C", "et", "Humidité : ", humidite, "%")
    client.close()

asyncio.run(main())