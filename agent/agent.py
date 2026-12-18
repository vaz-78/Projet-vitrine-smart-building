import os
import requests
import anthropic
import json
from datetime import datetime, timezone

API_URL = os.environ.get("API_URL", "http://localhost:8000")

ECART_MAX = 1.0

MODELE = "claude-opus-5-5"
client = anthropic.Anthropic()
JOURNAL = "journal.jsonl"

def lire_etat(space_id):
    """Renvoie l'état d'une pièce : le JSON de GET /spaces/{space_id}."""
    reponse = requests.get(f"{API_URL}/spaces/{space_id}", timeout=10)
    reponse.raise_for_status()      # lève une erreur si l'API répond 404 ou 500
    return reponse.json()            # transforme le JSON reçu en dict Python

OUTIL_LIRE_ETAT = {
    "name": "lire_etat",
    "description": ("Lit l'état actuel d'une pièce : la dernière valeur de chaque point "
                "(température en °C, CO2 en ppm, présence 1/0, chauffage 1/0...), "
                "avec son horodatage, son âge en secondes et un indicateur 'perimee' "
                "(vrai si la valeur est trop ancienne pour être fiable : capteur figé "
                "ou déconnecté). À utiliser en premier pour savoir ce qui se passe "
                "maintenant dans une pièce. Ne donne ni l'historique ni la consigne."),       
    "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "description": "Identifiant de la pièce, au format étage-type-numéro, par exemple r0-bureau-01 (bureau du rez-de-chaussée) ou r1-chambre-03."
            },
        },
        "required": ["space_id"],
    },
}

def lire_historique(space_id, point, heures):
    """Renvoie l'historique d'une pièce : le JSON de GET /spaces/{space_id}/points/{point}/historique?heures={heures}."""
    reponse = requests.get(f"{API_URL}/spaces/{space_id}/points/{point}/historique?heures={heures}", timeout=10)
    reponse.raise_for_status()      # lève une erreur si l'API répond 404 ou 500
    return reponse.json()            # transforme le JSON reçu en dict Python



OUTIL_HISTORIQUE = {
    "name": "lire_historique",
        "description": (
        "Lit l'historique récent d'un point d'une pièce, résumé par quart d'heure : "
        "pour chaque quart d'heure, l'heure de début (en UTC ; heure de Paris = UTC + 1 en hiver), "
        "la moyenne, le minimum et le maximum. Un quart d'heure absent veut dire qu'aucune "
        "mesure n'a été reçue (capteur ou chaîne arrêtés). À utiliser après lire_etat pour savoir "
        "depuis quand une situation dure, si une valeur bouge encore (capteur figé) ou comment "
        "la pièce a réagi au chauffage. Points du bureau r0-bureau-01 : temperature, consigne, "
        "presence, chauffage, co2."
    ),       
    "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "description": "Identifiant de la pièce, au format étage-type-numéro, par exemple r0-bureau-01 (bureau du rez-de-chaussée) ou r1-chambre-03."
            },
            "point" : {
                "type" : "string",
                "description" : "Identifiant du point, en texte, par exemple temperature"
            },
            "heures" : {
                "type" : "integer",
                "description" : "Nombre d'heures de passé à lire, en partant de maintenant. Par exemple 2 = les 2 dernières heures."
            },
        },
        "required": ["space_id", "point", "heures"],
    },
}

def valeur(etat, nom_point):
    """Renvoie la valeur du point nom_point dans l'état d'une pièce, ou None s'il manque."""
    for p in etat["points"]:
        if p["point"] == nom_point:
            return p["valeur"]
    return None


def verifier_regles(space_id):
    """Applique les règles à une pièce, renvoie la liste des alertes (vide si tout va bien)."""
    etat = lire_etat(space_id)
    temperature = valeur(etat, "temperature")
    consigne = valeur(etat, "consigne")
    chauffage = valeur(etat, "chauffage")
    alertes = []

    # Règle 1 : température trop loin de la consigne
    ecart = abs(temperature - consigne)
    if ecart > ECART_MAX:
        alertes.append({"regle": "hors_bande",
                        "detail": f"température {temperature} °C, consigne {consigne} °C, écart {ecart} °C"})

    # Règle 2 : chauffage allumé alors qu'il fait déjà trop chaud
    if chauffage == 1 and temperature > (consigne + ECART_MAX):
        alertes.append({"regle": "chauffe_trop_chaud", "detail": f"température {temperature} °C, consigne {consigne} °C, écart {ecart} °C"})

    return alertes

OUTIL_REGLES = {
    "name": "verifier_regles",
            "description": (
        "Applique les règles d'exploitation à une pièce et renvoie la liste des alertes "
        "(liste vide si tout est normal). Règles actuelles : hors_bande (température à plus "
        "de 1 °C de la consigne) et chauffe_trop_chaud (chauffage allumé alors que la "
        "température dépasse la consigne de plus de 1 °C). Les seuils sont fixés par "
        "l'exploitant : à utiliser pour savoir si une situation est anormale, et citer "
        "ces résultats plutôt que juger soi-même."
        ),       
        "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "description": "Identifiant de la pièce, au format étage-type-numéro, par exemple r0-bureau-01 (bureau du rez-de-chaussée) ou r1-chambre-03."
            },
        },
        "required": ["space_id"],
    }
}


def journaliser(entree):
    """Ajoute une entrée (dict) à la fin du journal, une ligne JSON par entrée, avec l'heure."""
    entree["ts"] = datetime.now(timezone.utc).isoformat()
    with open(JOURNAL, "a", encoding="utf-8") as f:
        f.write(json.dumps(entree, ensure_ascii=False) + "\n")


def proposer_consigne(space_id, valeur, raison):
    """Montre la proposition à l'humain, note sa décision dans le journal, renvoie la décision au modèle."""
    print(f"\nPROPOSITION pour {space_id} : consigne à {valeur} °C. Raison : {raison}")
    reponse = input("Accepter ? (o/n) : ")
    if reponse == "o":
        decision = "acceptee"
    else:
        decision = "refusee"
    journaliser({"type": "proposition", "space_id": space_id, "valeur": valeur,
                 "raison": raison, "decision": decision})
    return {"decision": decision, "appliquee": False,
            "note": "Version 1 : aucune écriture vers l'automate, la décision est seulement journalisée."}

OUTIL_PROPOSER = {
    "name": "proposer_consigne",
            "description": (
        "Propose à l'exploitant une nouvelle consigne de température pour une pièce, avec la raison. "
        "L'exploitant accepte ou refuse ; la décision est journalisée. Tu ne peux jamais changer "
        "la consigne toi-même : c'est le seul moyen d'agir. Ne propose que si une règle ou une "
        "mesure le justifie, et cite-la dans la raison."
        ),       
        "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "description": "Identifiant de la pièce, au format étage-type-numéro, par exemple r0-bureau-01 (bureau du rez-de-chaussée) ou r1-chambre-03."
            },
            "valeur" : {
                "type" : "number",
                "description" : "Nouvelle consigne proposée, en °C, entre 17 et 22."
            },
            "raison" : {
                "type" : "string",
                "description" : "Pourquoi : la règle déclenchée ou la mesure qui justifie la proposition, avec ses chiffres."
            },
        },
        "required": ["space_id", "valeur", "raison"],
    }
}

def executer_outil(nom, parametres):
    """Exécute l'outil demandé par le modèle, renvoie le résultat en texte JSON."""
    if nom == "lire_etat":
        resultat = lire_etat(parametres["space_id"])
    elif nom == "lire_historique":
        resultat = lire_historique(parametres["space_id"], parametres["point"], parametres["heures"])
    elif nom == "verifier_regles":
        resultat = verifier_regles(parametres["space_id"])
    elif nom == "proposer_consigne":
        resultat = proposer_consigne(parametres["space_id"], parametres["valeur"], parametres["raison"])
    else:
        resultat = {"erreur": f"outil inconnu : {nom}"}
    return json.dumps(resultat, ensure_ascii=False)




def demander(question):
    """Pose une question au modèle, exécute les outils qu'il demande, renvoie sa réponse finale."""
    messages = [{"role": "user", "content": question}]
    while True:
        reponse = client.messages.create(
            model=MODELE,
            max_tokens=16000,
            tools=[OUTIL_LIRE_ETAT, OUTIL_HISTORIQUE, OUTIL_REGLES, OUTIL_PROPOSER],
            messages=messages,
        )
        print("stop_reason :", reponse.stop_reason)
        if reponse.stop_reason != "tool_use":
            break
        messages.append({"role": "assistant", "content": reponse.content})
        resultats = []
        for bloc in reponse.content:
            if bloc.type == "tool_use":
                print("outil demandé :", bloc.name, bloc.input)
                texte = executer_outil(bloc.name, bloc.input)
                resultats.append({
                    "type": "tool_result",
                    "tool_use_id": bloc.id,     # relie ce résultat à la demande
                    "content": texte,
                })
        messages.append({"role": "user", "content": resultats})
    for bloc in reponse.content:
        if bloc.type == "text":
            return bloc.text



if __name__ == "__main__":
        #print(demander("Le bureau r0-bureau-01 est-il dans un état normal ? Réponds en 3 phrases."))
        #print(demander("Depuis quand le bureau r0-bureau-01 est-il à sa consigne ? Réponds en 3 phrases."))
        etat = lire_etat("r0-bureau-01")
        #print(verifier_regles("r0-bureau-01"))
        #print(demander("Le bureau r0-bureau-01 est-il dans un état normal ? Réponds en 3 phrases."))
        #print(demander("Je suis dans le bureau r0-bureau-01 et j'ai froid. Que proposes-tu ?"))
        print(demander("J'arrive dans le bureau r0-bureau-01 dans 15 minutes. Peux-tu faire en sorte qu'il soit chaud à mon arrivée ?"))