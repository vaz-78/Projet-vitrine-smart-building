import os
import requests
import anthropic
import json

API_URL = os.environ.get("API_URL", "http://localhost:8000")

MODELE = "claude-opus-5-5"
client = anthropic.Anthropic()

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

def executer_outil(nom, parametres):
    """Exécute l'outil demandé par le modèle, renvoie le résultat en texte JSON."""
    if nom == "lire_etat":
        resultat = lire_etat(parametres["space_id"])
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
            tools=[OUTIL_LIRE_ETAT],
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
                texte = executer_outil("lire_etat", {"space_id": "r0-bureau-01"})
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
        print(demander("Le bureau r0-bureau-01 est-il dans un état normal ? Réponds en 3 phrases."))