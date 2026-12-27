import pandas as pd

import anthropic

from bdg2 import (charger_csv, temperature_jour, par_jour, ajouter_type_jour,
                  ajouter_degres_jours, jours_figes, nettoyer, entrainer)

client = anthropic.Anthropic()
MODELE = "claude-haiku-5-5"
MAX_TOURS = 6
SAMMIE = charger_csv("donnees/electricity_cleaned.csv")["Robin_office_Sammie"]
TEMP = temperature_jour(charger_csv("donnees/weather.csv"), "Robin")

SYSTEME = (
    "Tu analyses la consommation électrique d'un immeuble de bureaux en Angleterre, chauffé à l'électricité. "
    "On te signale une période inhabituelle. Lis les données, y compris avant et après la période, puis classe-la : "
    "panne de mesure, exception (le bâtiment revient ensuite à la normale) ou changement durable. "
    "Cite les chiffres qui le montrent et donne ta confiance (faible, moyenne, forte). "
    "Distingue ce que les données montrent de ce que tu supposes. Si la cause reste inconnue, dis-le. "
    "Réponds en français, en 8 lignes maximum."
)

OUTIL_JOURS = {
    "name": "lire_jours",
    "description": (
        "Donne un résumé par jour entre deux dates : conso (kWh du jour), mini_heure et maxi_heure "
        "(plus petite et plus grande consommation horaire du jour, en kWh), temp_ext (°C, moyenne du jour) "
        "et jour de la semaine. Données disponibles de 2016-01-01 à 2017-12-31. Demande 90 jours maximum à la fois."
        "attendu (kWh prévus pour ce jour selon la météo et le type de jour) et ecart (conso moins attendu, erreur habituelle : environ 180 kWh). "
        "Pour juger un retour à la normale, regarde ecart et pas conso. "
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "debut": {"type": "string", "description": "Premier jour, format 2016-03-01."},
            "fin": {"type": "string", "description": "Dernier jour, même format."},
        },
        "required": ["debut", "fin"],
    },
}

def calculer_attendu(serie, temp):
    jours = pd.DataFrame({"conso": par_jour(serie), "temp": temp})
    jours = ajouter_type_jour(jours)
    jours = ajouter_degres_jours(jours, 15.5)
    propre = nettoyer(jours, jours_figes(serie))
    modele = entrainer(propre.loc["2016"], ["dju", "ouvre"])
    return pd.Series(modele.predict(jours[["dju", "ouvre"]]), index=jours.index)

def resume_jours(serie, temp, attendu, debut, fin):
    jours = serie.resample("D")
    tableau = pd.DataFrame({
        "conso": jours.sum(),
        "mini_heure": jours.min(),
        "maxi_heure": jours.max(),
        "temp_ext": temp,
        "attendu": attendu,
    })
    tableau["jour"] = tableau.index.day_name()
    tableau["ecart"] = tableau["conso"] - tableau["attendu"]
    return tableau.loc[debut:fin].round(1)      # seulement de debut à fin


def demander(question):
    messages = [{"role": "user", "content": question}]
    for tour in range(MAX_TOURS):
        reponse = client.messages.create(
            system=SYSTEME, model=MODELE, max_tokens=4000,
            tools=[OUTIL_JOURS], messages=messages,
        )
        if reponse.stop_reason != "tool_use":
            break
        messages.append({"role": "assistant", "content": reponse.content})
        resultats = []
        for bloc in reponse.content:
            if bloc.type == "tool_use":
                print("outil demandé :", bloc.name, bloc.input)
                tableau = resume_jours(SAMMIE, TEMP, ATTENDU, bloc.input["debut"], bloc.input["fin"])
                resultats.append({"type": "tool_result", "tool_use_id": bloc.id,
                                  "content": tableau.to_csv()})
        messages.append({"role": "user", "content": resultats})
    for bloc in reponse.content:
        if bloc.type == "text":
            return bloc.text


ATTENDU = calculer_attendu(SAMMIE, TEMP)

if __name__ == "__main__":
    periodes = [
        ("2017-09-11", "2017-10-06"),
    ]
    for debut, fin in periodes:
        print("=====", debut, fin)
        print(demander(f"La consommation entre le {debut} et le {fin} est signalée comme inhabituelle."))