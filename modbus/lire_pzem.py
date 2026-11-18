import asyncio
from pymodbus.client import AsyncModbusSerialClient

async def main():
    client = AsyncModbusSerialClient(port="/dev/ttyUSB0", baudrate=9600, bytesize=8, parity="N", stopbits=1)
    await client.connect()
    reponse = await client.read_input_registers(0, count=10, device_id=1)
    tension = reponse.registers[0]*0.1
    courant = (reponse.registers[1] + reponse.registers[2]*65536)*0.001
    puissance = (reponse.registers[3] + reponse.registers[4]*65536)*0.1
    energie = reponse.registers[5] + reponse.registers[6]*65536
    fréquence = reponse.registers[7]*0.1
    facteur_de_puissance = reponse.registers[8]*0.01
    print(tension, courant, puissance, round(energie, 2), fréquence, facteur_de_puissance)
    client.close()

asyncio.run(main())