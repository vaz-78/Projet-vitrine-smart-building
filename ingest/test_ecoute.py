from ecoute import decouper_topic
import pytest
import aiomqtt


def test_decouper_topic_chambre():
    resultat = decouper_topic("bt/home/r1-chambre-03/co2")
    assert resultat == {"building": "home", "space": "r1-chambre-03", "capteur": "co2"}

def test_decouper_topic_bureau():
    resultat = decouper_topic("bt/sim/r0-bureau-01/temperature")
    assert resultat == {"building": "sim", "space": "r0-bureau-01", "capteur": "temperature"}