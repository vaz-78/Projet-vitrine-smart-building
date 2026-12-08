import aiomqtt
import os

def decouper_topic(topic):
    morceaux = topic.split("/")
    return {"building": morceaux[1], "space": morceaux[2], "capteur": morceaux[3]}

async def ecouter(queue):
    async with aiomqtt.Client(os.environ.get("MQTT_HOST", "localhost")) as client:
        await client.subscribe("bt/+/+/+")
        async for message in client.messages:
            mesure = decouper_topic(message.topic.value)
            mesure["valeur"] = message.payload.decode()
            if message.retain:
                continue
            elif mesure["capteur"] == 'status':
                continue
            await queue.put(mesure)