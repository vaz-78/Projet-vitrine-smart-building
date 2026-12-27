import os
import time
import requests
import anthropic
import json
import asyncio
from bacpypes3.app import Application
from bacpypes3.argparse import SimpleArgumentParser
from bacpypes3.apdu import ErrorRejectAbortNack
from bacpypes3.primitivedata import Null
from datetime import datetime, timedelta, timezone, time as horaire
from zoneinfo import ZoneInfo

MODELE = os.environ.get("MODELE", "claude-sonnet-5-5")
PRIX = {                              # dollars par million de tokens : (entrée, sortie)
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2, 10),
    "claude-sonnet-5-6": (2, 10),
    "claude-opus-5-5": (4, 20),
}
AUTOMATE_BUREAU = os.environ.get("AUTOMATE_BUREAU", "127.0.0.1:47808")
BACNET_LOCAL = os.environ.get("BACNET_LOCAL", "127.0.0.1/8:47809")
JOURNAL = os.environ.get("JOURNAL", "journal.jsonl")
PERIODE_AGENT = int(os.environ.get("PERIODE_AGENT", "1800"))
AUTOMATE_CHAMBRE = os.environ.get("AUTOMATE_CHAMBRE", "127.0.0.1:47808")
COMMANDES_AGENT = {
    "r0-bureau-01": (AUTOMATE_BUREAU, "analog-value,1"),
    "r1-chambre-03": (AUTOMATE_CHAMBRE, "multi-state-output,1"),
}



NTFY = "https://ntfy.sh"
TOPIC_PROPOSITION = os.environ["NTFY_TOPIC_AGENT"]          # nom long et aléatoire : quiconque le connaît peut répondre
TOPIC_REPONSE = TOPIC_PROPOSITION + "-reponse"
TOPIC_QUESTION = TOPIC_PROPOSITION + "-question"
DELAI_REPONSE = 300                                   # secondes ; sans réponse = refus

API_URL = os.environ.get("API_URL", "http://localhost:8000")
ECART_MAX = 1.0
AGE_MAX = 900      # secondes (15 min) sans mesure avant de dire qu'un capteur est muet
client = anthropic.Anthropic()
PUISSANCE_MIN = 50       # W : au-dessus, le radiateur chauffe vraiment
TEMP_ECO_MAX = 18.5      # °C sur node-01, qui lit environ 1,7 °C de plus que le radiateur : éco 15,5 + 1,7 + marge
MAX_TOURS = 6

CONSIGNE_MIN = 17
CONSIGNE_MAX = 22
MODES_AGENT = {"confort": 1, "eco": 2, "hors-gel": 3}
PRIORITE_AGENT = 12

DEBUT_NUIT = horaire(22, 30)
FIN_NUIT = horaire(7, 0)

PIECES = os.environ.get("PIECES", "r1-chambre-03").split(",")

DESCRIPTIONS_PIECES = {
    "r0-bureau-01": (
        "Le bureau r0-bureau-01 est simulé : son radiateur suit une consigne en °C, que tu changes "
        "avec proposer_consigne (17 à 22 °C). L'automate retire 4 °C quand le bureau est vide, et la "
        "consigne que tu lis est déjà la consigne effective. Le bureau n'a pas de mode nuit. "
        "Ce que tu fais appliquer est levé par l'automate après 30 minutes d'absence."
    ),
    "r1-chambre-03": (
        "La chambre r1-chambre-03 est réelle : son radiateur a un fil pilote, il ne reçoit pas de "
        "température mais un mode, que tu changes avec proposer_mode (confort, eco ou hors-gel ; "
        "jamais arrêt). En confort, le radiateur suit son propre thermostat. Le point mode-radiateur "
        "vaut 1 confort, 2 éco, 3 hors-gel, 4 arrêt. Sans ordre de ta part, l'automate laisse la "
        "chambre en éco. De 22 h 30 à 7 h, la chambre est considérée occupée, car le radar ne détecte "
        "pas une personne immobile au lit. Ce que tu fais appliquer est levé par l'automate après "
        "30 minutes d'absence hors de la nuit. Le point relay commande une charge USB de test sur "
        "node-01 : il n'a rien à voir avec le radiateur. power-radiateur (W) et energy-radiateur (Wh, "
        "compteur cumulé) mesurent le radiateur : il chauffe par impulsions, donc une puissance à 0 à un "
        "instant ne veut pas dire qu'il est éteint ; pour sa consommation sur une période, fais la "
        "différence d'energy-radiateur (précision 100 Wh). power et energy mesurent la prise du bureau "
        "(PC, écran, mini PC), pas le radiateur. temperature-xymd02 est mesurée à côté des PC : la "
        "référence de la pièce est temperature."
    ),
}

textes = []
for piece in PIECES:
    textes.append(DESCRIPTIONS_PIECES[piece])

SYSTEME = (
    "Tu es l'assistant d'exploitation d'un bâtiment. Tu gères uniquement les pièces décrites ici. "
    + " ".join(textes) + " " 
    "Tu peux rendre la main avec rendre_la_main quand ton ordre ne sert plus. "
    "Avant de conclure, lis l'état, l'historique utile et les règles. "
    "Les heures des outils sont en UTC : donne-les en heure de Paris "
    "(UTC+1 en hiver) et précise toujours le fuseau. Réponds en français, brièvement, avec les "
    "chiffres qui justifient ta conclusion. Si une donnée manque ou est périmée, dis-le au lieu de supposer. "
    "Ne promets jamais d'action future : tu ne fais rien entre deux appels. Ta seule mémoire est le "
    "journal : lis-le avant de proposer, et ne repropose pas ce qui a été refusé sans élément nouveau, que tu cites."
)

def est_la_nuit(heure):
    # heure : un objet time, par ex. time(23, 15)
    return heure >= DEBUT_NUIT or heure < FIN_NUIT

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
                "enum": PIECES,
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
        "presence, chauffage, co2. Points de la chambre r1-chambre-03 : temperature, co2, humidity, "
        "presence, relay, mode-radiateur, power-radiateur, energy-radiateur, temperature-xymd02, "
        "humidity-xymd02, power, energy."
    ),       
    "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "enum": PIECES,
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

def heure_paris(texte):
    """Reçoit '2026-12-24T18:00' (heure de Paris), renvoie la même heure avec son fuseau."""
    moment = datetime.fromisoformat(texte)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo("Europe/Paris"))
    return moment.isoformat()

def lire_bilan(space_id, debut, fin):
    """Renvoie le bilan d'une période : le JSON de GET /spaces/{space_id}/bilan."""
    reponse = requests.get(f"{API_URL}/spaces/{space_id}/bilan",
        params={"debut": heure_paris(debut), "fin": heure_paris(fin)}, timeout=10)
    reponse.raise_for_status()
    return reponse.json()

def temperature_exterieure(debut, fin):
    """Renvoie la température extérieure moyenne, mini et maxi entre debut et fin (heure de Paris)."""
    reponse = requests.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": os.environ["METEO_LAT"],
        "longitude": os.environ["METEO_LON"],
        "hourly": "temperature_2m",
        "start_hour": debut[:13] + ":00",      # garde '2026-12-24T18', à l'heure pile
        "end_hour": fin[:13] + ":00",
        "timezone": "Europe/Paris",
    }, timeout=10)
    reponse.raise_for_status()
    donnees = reponse.json()
    valeurs = donnees["hourly"]["temperature_2m"]
    return {
        "moyenne": sum(valeurs) / len(valeurs),
        "mini": min(valeurs),
        "maxi": max(valeurs),
    }

def ajouter_meteo(bilan, debut, fin):
    """Ajoute au bilan la température extérieure et l'écart dedans / dehors. Ne renvoie rien."""
    try:
        dehors = temperature_exterieure(debut, fin)
    except requests.RequestException:            # internet coupé, site en panne...
        bilan["temperature_exterieure"] = None
        bilan["ecart_dedans_dehors"] = None
        return
    bilan["temperature_exterieure"] = dehors["moyenne"]
    if bilan["temperature_moyenne"] is None:
        bilan["ecart_dedans_dehors"] = None
    else:
        bilan["ecart_dedans_dehors"] = bilan["temperature_moyenne"] - dehors["moyenne"]


def bilan_periode(space_id, debut, fin):
    """Renvoie le bilan d'une seule période, météo comprise."""
    bilan = lire_bilan(space_id, debut, fin)
    ajouter_meteo(bilan, debut, fin)
    return bilan

OUTIL_BILAN = {
    "name": "bilan_periode",
    "description": (
        "Donne la consommation du radiateur sur UNE période (conso_wh), avec les heures par mode, la présence, "
        "la température intérieure et extérieure, et le CO2 au début et à la fin (co2_debut, co2_fin). À utiliser pour « combien a consommé le radiateur depuis... », "
        "jamais lire_historique, dont les moyennes par quart d'heure faussent le compteur. "
        "Pour comparer deux périodes, utilise comparer_conso. Précision du compteur : 100 Wh. "
        "Uniquement pour la chambre r1-chambre-03."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {"type": "string", "enum": PIECES, "description": "Identifiant de la pièce, par exemple r1-chambre-03."},
            "debut": {"type": "string", "description": "Début, heure de Paris, format 2026-12-24T18:00."},
            "fin": {"type": "string", "description": "Fin, même format. Pour « jusqu'à maintenant », l'heure actuelle."},
        },
        "required": ["space_id", "debut", "fin"],
    },
}

def comparer_conso(space_id, debut_a, fin_a, debut_b, fin_b):
    """Renvoie les bilans des deux périodes et l'écart de conso par heure (A moins B)."""
    a = lire_bilan(space_id, debut_a, fin_a)
    b = lire_bilan(space_id, debut_b, fin_b)
    ajouter_meteo(a, debut_a, fin_a)
    ajouter_meteo(b, debut_b, fin_b)
    if a["conso_wh_par_heure"] is None or b["conso_wh_par_heure"] is None:
        ecart = None
    else:
        ecart = a["conso_wh_par_heure"] - b["conso_wh_par_heure"]
    return {"periode_a": a, "periode_b": b, "ecart_wh_par_heure": ecart}

OUTIL_COMPARER = {
    "name": "comparer_conso",
    "description": (
        "Compare la consommation du radiateur entre deux périodes, avec ce qui peut expliquer l'écart : "
        "Wh, Wh par heure, heures par mode, heures de présence, température intérieure. Tout est déjà "
        "calculé : cite ces chiffres, ne les recalcule pas. Si les durées diffèrent, compare les Wh par heure. "
        "Précision du compteur : 100 Wh. Pour comparer la présence, utilise part_presence (0.41 = 41 % du temps), jamais heures_presence si les "
        "durées diffèrent ; elle vient du radar, qui ne voit pas une personne endormie. "
        "Si heures_mode_connu est nettement inférieur à duree_h, il manque des mesures : dis-le. "
        "temperature_exterieure et ecart_dedans_dehors viennent d'une météo par internet, à environ 10 km près : plus l'écart est grand, "
        "plus la pièce perd de chaleur, et la conso attendue varie à peu près dans la même proportion. "
        "co2_debut et co2_fin (ppm) sont la première et la dernière mesure de CO2 de la période : occupée et fermée, "
        "une pièce voit son CO2 monter ou se stabiliser ; s'il baisse nettement alors que la présence reste élevée, "
        "de l'air a été renouvelé (fenêtre ou porte, les capteurs ne permettent pas de les distinguer). "
        "Le réglage du bouton du radiateur n'est pas mesuré. "
        "Uniquement pour la chambre r1-chambre-03."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {"type": "string", "enum": PIECES, "description": "Identifiant de la pièce, par exemple r1-chambre-03."},
            "debut_a": {"type": "string", "description": "Début de la période A, heure de Paris, format 2026-12-24T18:00."},
            "fin_a": {"type": "string", "description": "Fin de la période A, même format."},
            "debut_b": {"type": "string", "description": "Début de la période B, même format."},
            "fin_b": {"type": "string", "description": "Fin de la période B, même format."},
        },
        "required": ["space_id", "debut_a", "fin_a", "debut_b", "fin_b"],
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

    if consigne is not None:
        ecart = abs(temperature - consigne)
        if ecart > ECART_MAX:
            alertes.append({"regle": "hors_bande",
                            "detail": f"température {temperature} °C, consigne {consigne} °C, écart {ecart} °C"})

        if chauffage == 1 and temperature > (consigne + ECART_MAX):
            alertes.append({"regle": "chauffe_trop_chaud", "detail": f"température {temperature} °C, consigne {consigne} °C, écart {ecart} °C"})

    mode = valeur(etat, "mode-radiateur")
    presence = valeur(etat, "presence")
    maintenant = datetime.now(ZoneInfo("Europe/Paris")).time()
    # Règle 3 : radiateur en confort alors que la pièce est vide (hors nuit)
    if mode == 1 and presence == 0 and not est_la_nuit(maintenant):
        alertes.append({"regle": "confort_piece_vide", "detail": f"mode {mode} (confort), présence {presence}, à {maintenant:%H:%M} heure de Paris"})

    # Règle 4 : un ou plusieurs capteurs n'envoient plus rien
    muets = []
    for p in etat["points"]:
        if p["age_s"] > AGE_MAX:                            
            muets.append(p["point"])           
    if muets:
        alertes.append({"regle": "capteur_muet",
                        "detail": f"aucune mesure depuis plus de {AGE_MAX // 60} min : {', '.join(muets)}"})

    # Règle 5 : le radiateur chauffe alors qu'il a reçu l'ordre éco et que la pièce est chaude
    puissance = valeur(etat, "power-radiateur")
    if mode == 2 and puissance is not None and puissance > PUISSANCE_MIN and temperature > TEMP_ECO_MAX:
        alertes.append({"regle": "ordre_non_execute",
                        "detail": f"mode éco, mais {puissance} W à {temperature} °C"})   
    return alertes

OUTIL_REGLES = {
    "name": "verifier_regles",
            "description": (
        "Applique les règles d'exploitation à une pièce et renvoie la liste des alertes "
        "(liste vide si tout est normal). Règles actuelles : hors_bande (température à plus "
        "de 1 °C de la consigne) et chauffe_trop_chaud (chauffage allumé alors que la "
        "température dépasse la consigne de plus de 1 °C), pour les pièces qui ont une consigne ; "
        "confort_piece_vide (radiateur en confort alors que la pièce est vide, hors nuit 22 h 30 - 7 h), "
        "pour les pièces à fil pilote ; capteur_muet (un ou plusieurs points sans mesure depuis plus de 15 minutes) ; "
        "ordre_non_execute (le radiateur consomme alors qu'il a l'ordre éco et que la pièce est au-dessus de 18,5 °C : "
        "il n'obéit peut-être plus au fil pilote, par exemple s'il a quitté le mode PROG, à vérifier sur son écran). "
        "Les seuils sont fixés par "
        "l'exploitant : à utiliser pour savoir si une situation est anormale, et citer "
        "ces résultats plutôt que juger soi-même."
        ),       
        "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "enum": PIECES,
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

def valider_consigne(valeur):
    """Lève une erreur si la consigne sort des bornes autorisées, sinon la renvoie."""
    if valeur < CONSIGNE_MIN or valeur > CONSIGNE_MAX:
        raise ValueError(f"consigne {valeur} °C hors bornes [{CONSIGNE_MIN}, {CONSIGNE_MAX}]")
    return valeur

def valider_mode(mode):
    """Lève une erreur si le mode n'est pas autorisé à l'agent, sinon le renvoie."""
    if mode not in MODES_AGENT:
        raise ValueError(f"mode {mode} interdit à l'agent (autorisés : {MODES_AGENT})")
    return MODES_AGENT[mode]

def ecrire_mode(mode):
    """Dernier garde-fou puis écriture du mode dans l'automate de la chambre."""
    numero = valider_mode(mode)
    asyncio.run(ecrire_bacnet(AUTOMATE_CHAMBRE, "multi-state-output,1", numero))


def proposer_consigne(space_id, valeur, raison):
    """Montre la proposition à l'humain, note sa décision dans le journal, renvoie la décision au modèle."""
    try:
        valider_consigne(valeur)
    except ValueError as e:
        journaliser({"type": "refus_bornes", "space_id": space_id, "valeur": valeur, "raison": raison})
        return {"erreur": str(e)}
    print(f"\nPROPOSITION pour {space_id} : consigne à {valeur} °C. Raison : {raison}")
    reponse = demander_validation(f"{space_id} : consigne à {valeur} °C. Raison : {raison}")
    appliquee = False
    erreur = None
    if reponse == "o":
        decision = "acceptee"
        try:
            ecrire_consigne(valeur)
            appliquee = True
        except Exception as e:
            erreur = str(e)
    elif reponse == "n":
        decision = "refusee"
    else:
        decision = "delai"
    journaliser({"type": "proposition", "appliquee": appliquee, "erreur": erreur, "space_id": space_id, "valeur": valeur,
                 "raison": raison, "decision": decision})
    return {"decision": decision, "appliquee": appliquee, "erreur" : erreur}

def proposer_mode(space_id, mode, raison):
    """Montre la proposition à l'humain, note sa décision dans le journal, renvoie la décision au modèle."""
    try:
        valider_mode(mode)
    except ValueError as e:
        journaliser({"type": "refus_mode", "space_id": space_id, "mode": mode, "raison": raison})
        return {"erreur": str(e)}
    print(f"\nPROPOSITION pour {space_id} : mode {mode}. Raison : {raison}")
    reponse = demander_validation(f"{space_id} : mode {mode}. Raison : {raison}")
    appliquee = False
    erreur = None
    if reponse == "o":
        decision = "acceptee"
        try:
            ecrire_mode(mode)
            appliquee = True
        except Exception as e:
            erreur = str(e)
    elif reponse == "n":
        decision = "refusee"
    else:
        decision = "delai"
    journaliser({"type": "proposition", "appliquee": appliquee, "erreur": erreur, "space_id": space_id, "mode": mode,
                 "raison": raison, "decision": decision})
    return {"decision": decision, "appliquee": appliquee, "erreur" : erreur}

OUTIL_PROPOSER_MODE = {
    "name": "proposer_mode",
            "description": (
        "Propose à l'exploitant un nouveau mode pour le radiateur d'une pièce équipée d'un fil pilote "
        "(chambre r1-chambre-03), avec la raison. confort : le radiateur chauffe jusqu'à la température "
        "réglée sur son propre thermostat ; eco : quelques degrés en dessous du confort ; hors-gel : "
        "chauffe seulement pour éviter le gel (pièce inoccupée longtemps). L'exploitant accepte ou refuse ; "
        "s'il accepte, le mode est écrit dans l'automate (priorité 12) ; la décision est journalisée. "
        "Tu ne peux jamais changer le mode toi-même : c'est le seul moyen d'agir sur ce radiateur. "
        "Ne propose que si une règle, une mesure ou une demande de l'occupant le justifie, et cite-la dans la raison."
        ),       
        "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "enum": PIECES,
                "description": "Identifiant de la pièce, au format étage-type-numéro, par exemple r0-bureau-01 (bureau du rez-de-chaussée) ou r1-chambre-03."
            },
            "mode" : {
                "type" : "string",
                "enum": ["confort", "eco", "hors-gel"],
                "description" : "Nouvelle consigne proposée, en texte, entre hors-gel, eco et confort ."
            },
            "raison" : {
                "type" : "string",
                "description" : "Pourquoi : la règle déclenchée ou la mesure qui justifie la proposition, avec ses chiffres."
            },
        },
        "required": ["space_id", "mode", "raison"],
    }
}

OUTIL_PROPOSER_VALEUR = {
    "name": "proposer_consigne",
            "description": (
        "Propose à l'exploitant une nouvelle consigne de température pour une pièce, avec la raison. "
        "L'exploitant accepte ou refuse ; si l'exploitant accepte, la consigne est écrite dans l'automate (priorité 12) ; la décision est journalisée. Tu ne peux jamais changer "
        "la consigne toi-même : c'est le seul moyen d'agir. Ne propose que si une règle ou une "
        "mesure le justifie, et cite-la dans la raison. Uniquement pour le bureau r0-bureau-01 ; "
        "pour la chambre, utilise proposer_mode."
        ),       
        "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {
                "type": "string",
                "enum": PIECES,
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


async def ecrire_bacnet(adresse, objet, valeur):
    """Écrit valeur dans present-value de objet, sur l'automate à adresse, à la priorité de l'agent."""
    args = SimpleArgumentParser().parse_args(["--address", BACNET_LOCAL])
    app = Application.from_args(args)
    try:
        resultat = await app.write_property(adresse, objet, "present-value", valeur, priority=PRIORITE_AGENT)
        if resultat is not None:
            raise RuntimeError(f"écriture BACnet refusée : {resultat}")
    except ErrorRejectAbortNack as e:
        raise RuntimeError(f"écriture BACnet échouée : {e}")
    finally:
        app.close()

def ecrire_consigne(valeur):
    """Dernier garde-fou puis écriture : ne renvoie rien, lève une erreur si refus."""
    valider_consigne(valeur)
    asyncio.run(ecrire_bacnet(AUTOMATE_BUREAU, "analog-value,1", valeur))


def rendre_la_main(space_id, raison):
    """Libère la commande de l'agent dans la pièce, journalise, renvoie le résultat au modèle."""
    try:
        liberer(space_id)
        appliquee = True
        erreur = None
    except Exception as e:
        appliquee = False
        erreur = str(e)
    journaliser({"type": "rendre_la_main", "space_id": space_id, "raison": raison, "appliquee": appliquee, "erreur": erreur})
    return {"appliquee" : appliquee, "erreur" : erreur}

def liberer(space_id):
    """Vide la case de priorité de l'agent sur la commande de la pièce : l'automate reprend la main."""
    adresse, objet = COMMANDES_AGENT[space_id]
    asyncio.run(ecrire_bacnet(adresse, objet, Null(())))

OUTIL_RENDRE = {
    "name": "rendre_la_main",
    "description": (
        "Annule l'ordre que tu as fait appliquer dans une pièce (consigne du bureau ou mode de la "
        "chambre) et rend la main à l'automate, qui reprend son fonctionnement normal. À utiliser "
        "quand ton ordre n'a plus de raison d'être, par exemple quand la personne est partie. "
        "Sans effet si aucun ordre de l'agent n'est actif. L'action est journalisée."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "space_id": {"type": "string", "enum": PIECES, "description": "Identifiant de la pièce, par exemple r0-bureau-01."},
            "raison": {"type": "string", "description": "Pourquoi tu rends la main, avec les mesures qui le justifient."},
        },
        "required": ["space_id", "raison"],
    },
}

def demander_validation(texte):
    """Envoie la proposition au téléphone, attend Accepter/Refuser, renvoie 'o', 'n' ou 'delai' (pas de réponse)."""
    depuis = int(time.time())
    actions = (f"http, Accepter, {NTFY}/{TOPIC_REPONSE}, body=o, clear=true; "
               f"http, Refuser, {NTFY}/{TOPIC_REPONSE}, body=n, clear=true")
    requests.post(f"{NTFY}/{TOPIC_PROPOSITION}", data=texte.encode("utf-8"),
                  headers={"Title": "Proposition de l'agent", "Actions": actions}, timeout=10)
    while time.time() - depuis < DELAI_REPONSE:
        time.sleep(6)          # ntfy limite à environ une requête toutes les 5 s
        reponse = requests.get(f"{NTFY}/{TOPIC_REPONSE}/json?poll=1&since={depuis}", timeout=10)
        for ligne in reponse.text.splitlines():       # une ligne JSON par message reçu
            message = json.loads(ligne)
            if message["event"] == "message":
                return message["message"]                   # le texte du message : "o" ou "n"
    return "delai"


def lire_journal(jours):
    """Renvoie la liste des entrées du journal des derniers jours (vide si pas de journal)."""
    limite = datetime.now(timezone.utc) - timedelta(days=jours)
    entrees = []
    try:
        with open(JOURNAL, "r", encoding="utf-8") as f:
            for ligne in f:
                entree = json.loads(ligne)
                quand = datetime.fromisoformat(entree["ts"])
                if quand >= limite:
                    entrees.append(entree)      # la boîte (avec s), pas le ticket
    except FileNotFoundError:
        return []                               # rien ne s'est passé : liste vide
    return entrees

def lire_notes():
    """Renvoie les notes de l'occupant des 30 derniers jours, une par ligne."""
    notes = []
    for entree in lire_journal(30):
        if entree["type"] == "note":
            notes.append(entree["ts"][:10] + " : " + entree["texte"])
    return "\n".join(notes)

OUTIL_JOURNAL = {
    "name": "lire_journal",
    "description": (
        "Lit ton journal des derniers jours : tes propositions avec leur raison et la décision de "
        "l'exploitant (acceptee, refusee, ou delai : pas de réponse à temps, ce n'est pas un refus), si l'ordre a été appliqué, et les fois où tu as rendu la main. "
        "À lire avant de proposer quoi que ce soit, ou pour expliquer une action passée. Heures en UTC. "
        "Liste vide = rien n'a été noté. Le journal ne dit pas quand l'automate lève ton ordre : "
        "vérifie le mode actuel avec lire_etat."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "jours": {"type": "integer", "description": "Nombre de jours à relire, par exemple 2."},
        },
        "required": ["jours"],
    },
}

def ajouter_note(texte):
    """Note dans le journal une information donnée par l'occupant."""
    journaliser({"type": "note", "texte": texte})
    return {"notee": True}

OUTIL_NOTE = {
    "name": "ajouter_note",
    "description": (
        "Note dans le journal une information donnée par l'occupant, qu'aucun capteur ne peut connaître "
        "et qui peut expliquer une mesure plus tard : aération, invité, absence, travaux, nouvel appareil. "
        "Garde ses mots et précise la date et l'heure du fait si elles sont connues. "
        "N'y mets jamais tes propres conclusions."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "texte": {"type": "string", "description": "L'information, en une phrase."},
        },
        "required": ["texte"],
    },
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
    elif nom == "proposer_mode":
        resultat = proposer_mode(parametres["space_id"], parametres["mode"], parametres["raison"])
    elif nom == "rendre_la_main":
        resultat = rendre_la_main(parametres["space_id"], parametres["raison"])
    elif nom == "lire_journal":
        resultat = lire_journal(parametres["jours"])
    elif nom == "ajouter_note":
        resultat = ajouter_note(parametres["texte"])
    elif nom == "bilan_periode":
        resultat = bilan_periode(parametres["space_id"], parametres["debut"], parametres["fin"])
    elif nom == "comparer_conso":
        resultat = comparer_conso(parametres["space_id"], parametres["debut_a"], parametres["fin_a"],
                                  parametres["debut_b"], parametres["fin_b"])
    else:
        resultat = {"erreur": f"outil inconnu : {nom}"}
    return json.dumps(resultat, ensure_ascii=False)


def cout(usage):
    """Renvoie le prix en dollars d'un appel au modèle."""
    prix_entree, prix_sortie = PRIX[MODELE]
    return (usage.input_tokens * prix_entree + usage.output_tokens * prix_sortie) / 1_000_000

def demander(question):
    """Pose une question au modèle, exécute les outils qu'il demande, renvoie sa réponse finale."""
    maintenant = datetime.now(ZoneInfo("Europe/Paris"))
    notes = lire_notes() or "aucune"
    messages = [{"role": "user", "content": (
        f"[{maintenant:%A %d/%m/%Y %H:%M}, heure de Paris] {question}\n\n"
        "Notes de l'occupant (date de la note, puis son texte). Elles disent ce que les capteurs ne voient pas : "
        "tiens-en compte, et si deux notes se contredisent, la plus récente l'emporte.\n" + notes
    )}]
    
    total = 0                                       # le ticket est vide
    for tour in range(MAX_TOURS):
        reponse = client.messages.create(
            system=SYSTEME,
            model=MODELE,
            max_tokens=16000,
            tools=[OUTIL_LIRE_ETAT, OUTIL_HISTORIQUE, OUTIL_REGLES, OUTIL_PROPOSER_VALEUR, 
            OUTIL_RENDRE, OUTIL_PROPOSER_MODE, OUTIL_JOURNAL, OUTIL_NOTE, OUTIL_COMPARER, OUTIL_BILAN],
            messages=messages,
        )
        total = total + cout(reponse.usage)         # on ajoute le prix de cet appel
        print("stop_reason :", reponse.stop_reason)
        if reponse.stop_reason != "tool_use":
            break
        messages.append({"role": "assistant", "content": reponse.content})
        resultats = []
        for bloc in reponse.content:
            if bloc.type == "tool_use":
                print("outil demandé :", bloc.name, bloc.input)
                try:
                    texte = executer_outil(bloc.name, bloc.input)
                except Exception as e:
                    print("erreur de l'outil :", bloc.name, repr(e))
                    texte = json.dumps({"erreur": str(e)}, ensure_ascii=False)
                resultats.append({
                    "type": "tool_result",
                    "tool_use_id": bloc.id,     
                    "content": texte,
                })
        messages.append({"role": "user", "content": resultats})
    print("coût :", MODELE, round(total, 5), "$", flush=True)
    if reponse.stop_reason == "tool_use":
        journaliser({"type": "limite_tours", "question": question})
        return "Limite de tours atteinte : je m'arrête sans conclure."
    for bloc in reponse.content:
        if bloc.type == "text":
            return bloc.text


def envoyer(titre, texte):
    """Envoie un message sur le téléphone. Titre sans accent."""
    reponse = requests.post(f"{NTFY}/{TOPIC_PROPOSITION}", data=texte[:1500].encode("utf-8"),
                            headers={"Title": titre}, timeout=10)
    reponse.raise_for_status()          # sinon un envoi refusé passerait inaperçu

def enqueter(piece, alerte):
    """Demande au modèle la cause d'une alerte et envoie sa réponse sur le téléphone."""
    reponse = demander(f"Alerte {alerte['regle']} dans {piece} : {alerte['detail']}. "
                       "Cherche la cause probable, dis ce que tu as écarté et ce que tu ne peux pas savoir, "
                       "puis ce que l'occupant doit faire. 5 lignes maximum, sans tableau.")
    print(reponse, flush=True)
    envoyer(f"Alerte {alerte['regle']}", reponse)

def un_tour(connues):
    """Vérifie les règles, enquête sur les nouvelles alertes, renvoie les alertes en cours."""
    en_cours = []
    for piece in PIECES:
        for alerte in verifier_regles(piece):
            cle = (piece, alerte["regle"])
            en_cours.append(cle)
            if cle not in connues:                # nouvelle alerte
                enqueter(piece, alerte)
    return en_cours

def lire_questions(depuis):
    """Renvoie les questions arrivées après depuis, et le nouveau repère pour la prochaine lecture."""
    reponse = requests.get(f"{NTFY}/{TOPIC_QUESTION}/json?poll=1&since={depuis}", timeout=10)
    reponse.raise_for_status()
    questions = []
    for ligne in reponse.text.splitlines():
        message = json.loads(ligne)
        if message["event"] == "message":
            questions.append(message["message"])            # le texte du message
            depuis = message["id"]           # on repartira après celui-ci
    return questions, depuis

def tourner():
    """Répond aux questions toutes les 10 s, vérifie les règles toutes les PERIODE_AGENT s."""
    connues = []
    depuis = int(time.time())
    prochain_tour = 0
    while True:
        try:
            questions, depuis = lire_questions(depuis)
            for question in questions:
                print("question :", question, flush=True)
                texte = demander(question) or "Je n'ai pas réussi à formuler une réponse."
                print("réponse :", texte, flush=True)
                envoyer("Reponse de l'agent", texte)
            if time.time() >= prochain_tour:
                prochain_tour = time.time() + PERIODE_AGENT
                connues = un_tour(connues)
                print("alertes en cours :", connues, flush=True)
        except (requests.RequestException, anthropic.APIError) as e:
            print("tour impossible :", e, flush=True)
        time.sleep(10)

if __name__ == "__main__":
    tourner()
