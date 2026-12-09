
from ingest import valider
import pytest
import math


def test_valeur_normale():
    resultat = valider("co2", "850")
    assert resultat == 850.0

def test_etat_on():
    resultat = valider("relay", "ON")
    assert resultat == 1.0

def test_texte_invalide():
    with pytest.raises(ValueError):
        valider("co2", "abc")

def test_capteur_invalide():
    with pytest.raises(ValueError):
        valider("test", "20")

def test_bornes_invalide():
    with pytest.raises(ValueError):
        valider("co2", "8000")

def test_nan_refuse():
    with pytest.raises(ValueError):
        valider("co2", "nan")document.querySelector('#app').innerHTML = `