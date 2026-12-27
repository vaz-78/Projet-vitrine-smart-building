# Décisions d'architecture

Chaque décision garde le raisonnement : le contexte, le choix, pourquoi, ce qui a été écarté et ce que ça implique.

## 2026-10-28 : convention de topics MQTT

**Contexte** : ceux qui publient (ESP32) et ceux qui écoutent (ingest, Node-RED) doivent s'accorder sur les noms. Chacun doit pouvoir deviner où se trouve le CO2 de la chambre sans lire le code.

**Décision** : `bt/<bâtiment>/<pièce>/<point>`, par exemple `bt/home/r1-chambre-03/co2`. Le dernier niveau est le point mesuré (`co2`, `temperature`), pas le nom du capteur. Le payload est la valeur brute, sans JSON. Les diagnostics matériels (`wifi_signal`, `uptime`) vont sous `bt/home/node-01/...`.

**Pourquoi** : c'est lisible et prévisible. Le topic décrit ce qu'on mesure, pas le matériel : si je change de puce, le topic ne change pas.

**Écarté** :
- Payload JSON : l'horodatage est posé par l'ingest, et l'unité est une propriété du point, pas du message. Le JSON n'apportait rien de plus et compliquait l'ESP32 et Node-RED.
- Nom de pièce `chambre-V` : la majuscule casse la règle (les topics sont sensibles à la casse), et le nom dépend de l'occupant. Si je change de chambre, il faut tout renommer.
- `wifi_signal` rangé sous la pièce où se trouve la box : c'est une mesure du matériel, pas de la pièce.

**Conséquences** :
- L'ingest lit le bâtiment, la pièce et le point directement dans le topic (`split('/')`).
- Il est abonné à `bt/home/+/+` : les diagnostics, qui ont plus de niveaux, sont filtrés par la forme du topic.
- L'unité doit être connue ailleurs (`UNITES` dans l'ingest, plus tard une table des points).
- Projet école : `+` est un joker MQTT, interdit dans un topic publié. `R+1` devient donc `r1` (minuscules, `+` supprimé), par exemple `bt/ycampus/r1-salle-101/co2`.

## 2026-10-31 : notifications avec ntfy.sh

**Contexte** : recevoir sur mon téléphone une alerte quand le CO2 dépasse 1000 ppm, et un message « ok » quand il redescend sous 900 ppm.

**Décision** : ntfy.sh public. Node-RED envoie un POST HTTP, l'application ntfy du téléphone reçoit la notification.

**Pourquoi** : très simple à mettre en place. Pas de compte, pas de token, un seul POST.

**Écarté** :
- Telegram : manipulations en plus (créer un bot, gérer un token).
- ntfy hébergé chez moi : un service de plus à faire tourner, pas utile à ce stade.

**Conséquences** :
- Toute personne qui connaît le nom du topic peut lire mes notifications. Le topic est donc une suite aléatoire, gardée dans `.env` (variable `NTFY_TOPIC`) et jamais dans le dépôt.
- Si ntfy.sh ou ma connexion internet tombe, je ne reçois plus rien. Il n'y a pas de solution de secours.
- Les messages passent par un serveur tiers.

## 2026-11-01 : utilisateur Postgres en lecture seule pour Grafana

**Contexte** : Grafana se connectait à la base avec l'utilisateur créé par `POSTGRES_USER`, qui est un superutilisateur et peut tout faire, y compris `DELETE` ou `DROP TABLE`. Grafana n'a besoin que de lire.

**Décision** : un rôle `grafana_reader` avec `CONNECT` sur la base `building_twin`, `USAGE` sur le schéma `public` et `SELECT` sur la table `measurements`. Son mot de passe est dans `.env` (variable `POSTGRES_PASSWORD_GRAFANA`). Le mot de passe du superutilisateur n'est plus transmis au conteneur Grafana.

**Pourquoi** : principe du moindre privilège. Si Grafana est compromis, ou si une mauvaise requête est tapée dans un panneau, il ne doit pas devenir une porte d'entrée (backdoor) avec tous les droits sur TimescaleDB.

**Écarté** : garder le superutilisateur pour Grafana. C'est plus simple, mais tous les droits restent exposés.

**Conséquences** :
- 2026-11-03 : grafana_reader ne vit plus seulement dans le volume. Le script d'init sql/200_grafana_reader.sql le recrée au premier docker compose up après un clone ou un down -v, avec le mot de passe lu dans .env (POSTGRES_PASSWORD_GRAFANA, transmis au service timescaledb). Limite : le script ne tourne que sur un volume vide. Sur une base qui a déjà des données, il faut le lancer à la main (psql -f).
- Le `SELECT` ne porte que sur `measurements`. Si je crée une 2e table, Grafana ne pourra pas la lire tant que je ne lui aurai pas donné un nouveau `GRANT`.

## 2026-11-05 : esphome sans unless-stopped dans le compose

**Contexte** : le « unless-stopped » permet aux différents conteneurs des services d'être relancés automatiquement, peu importe le cas, sauf si c'est moi qui stoppe un ou tous les conteneurs volontairement.

**Décision** : le « unless-stopped » a été appliqué à chaque service, sauf ESPHome.

**Pourquoi** : il n'a pas d'intérêt à rester allumé tout le temps, du fait qu'il ne sert qu'à flasher de temps à autre l'ESP32.

**Écarté** : le mettre aussi en « unless-stopped ».

**Conséquences** : il ne sera jamais relancé automatiquement à chaque démarrage de Docker Desktop.

## 2026-11-05 : Node-RED reste seulement abonnée au topic home/ et pas +/

**Contexte** : à la suite de l'ajout du script python du batiment simuler, la question était de savoir si le flow NODE-RED allait maintenant s'abonner aux 2 batiment (monde réel + simulé).

**Décision** : Laisser le flow abonné seulement au topic home/

**Pourquoi** : Cela voudrait dire que je recevrais des alertes sur NTFY, qui ne sont pas réel par moment, ce qui me poursserait à ignorer NTFY complétement.

**Écarté** : le laissé s'aboner aussi à +/.

**Conséquences** : 

- Je ne recevrai pas de  notifs provenant du batiment simulé.
- le simulé ne permet pas de tester la chaîne d’alerte. Si tu veux un jour tester ntfy sans attendre un vrai pic, il faudra autre chose (un mosquitto_pub à la main sur un topic bt/home, par exemple).

## 2026-11-09 : distinguer deux sondes de la même grandeur par le nom du point

**Contexte** : le XY-MD02 (Modbus) arrive dans la chambre `r1-chambre-03`. Comme le BME280 du node-01, il mesure la température et l'humidité. S'ils publiaient tous les deux sur `bt/home/r1-chambre-03/temperature`, leurs valeurs se mélangeraient dans la même série, sans moyen de savoir laquelle vient de quelle sonde.

**Décision** : garder la convention à 4 niveaux `bt/<bâtiment>/<pièce>/<point>` et donner au XY-MD02 ses propres noms de point : `temperature-xymd02` et `humidity-xymd02`. La passerelle Modbus publie sur ces topics, et l'ingest les accepte grâce à deux entrées ajoutées dans `BORNES` et `UNITES`.

**Pourquoi** : c'est le changement le plus petit. Rien à modifier dans le topic du node-01 (pas de reflash de l'ESP32), ni dans le simulateur, l'abonnement de l'ingest, le `split` d'`ecoute.py` ou la table `measurements`.

**Écarté** : ajouter un niveau « équipement » dans le topic (`bt/home/r1-chambre-03/xymd02/temperature`). Plus lisible, mais l'ingest s'abonne à exactement 4 niveaux (`bt/+/+/+`), il aurait fallu migrer l'ESP32 et le simulateur, changer le `split`, et surtout ajouter une colonne à `measurements` : sans elle, le nom de l'équipement est perdu avant d'arriver en base.

**Conséquences** :

- L'équipement n'est pas une donnée à part : il est seulement écrit dans le nom du point, par convention. Pour retrouver « tous les points du XY-MD02 », il faut filtrer sur le texte du nom.
- Les panneaux Grafana filtrent sur `point = 'temperature'` : les mesures du XY-MD02 n'y apparaissent pas tant qu'on n'ajoute pas un panneau ou une requête pour elles.
- Chaque nouveau point doit être ajouté à la main dans `BORNES` et `UNITES`.
- À revoir avec le modèle de données (Brick) : c'est lui qui dira que `temperature-xymd02` est la sonde XY-MD02 de la chambre. Le niveau « équipement » dans le topic ne sera peut-être jamais nécessaire.

## 2026-11-14 : adresses Modbus du bus RS485 (XY-MD02 = 2, PZEM-016 = 1)

**Contexte** : le XY-MD02 (température/humidité) et le PZEM-016 (énergie) partagent le même bus RS485, derrière un seul adaptateur USB. Deux appareils à la même adresse répondent en même temps et brouillent le bus. Or les deux sortent d'usine à l'adresse 1.

**Décision** : le XY-MD02 passe à l'adresse **2**, le PZEM-016 garde l'adresse **1**. Bus à 9600 bauds, 8N1.

**Pourquoi** : on change l'adresse de l'appareil le plus simple à manipuler, en basse tension et sans danger. Le PZEM-016 n'est joignable que branché sur le 230 V : moins on le manipule, mieux c'est.

**Comment** : `write_register(0x0101, 2, device_id=1)` (holding register 0x0101 = adresse). Piège constaté : l'écriture est acceptée et mémorisée tout de suite (0x0101 relu à 2), mais le capteur continue de répondre à l'ancienne adresse tant qu'il n'a pas été **réellement privé de courant**. Un débranchement rapide ne suffisait pas (le PC en veille peut garder l'USB alimenté) ; c'est après un arrêt complet du PC qu'il a répondu au n° 2.

**Écarté** : changer l'adresse du PZEM-016 à la place (230 V à brancher pour chaque essai).

**Conséquences** :

- La passerelle lit le XY-MD02 avec `device_id=2`.
- Le PZEM-016 reste à 1 : rien à changer sur lui avant de l'ajouter au bus.
- Tout nouvel appareil Modbus doit recevoir une adresse libre **avant** d'être branché sur ce bus (1 et 2 sont prises).
- Après un changement d'adresse sur un XY-MD02, couper vraiment son alimentation et vérifier qu'il répond à la nouvelle adresse avant de passer à la suite.

## 2026-11-24 : automate BACnet de la pièce

**Contexte** : une GTB du marché (Desigo, EcoStruxure, Niagara) parle BACnet, pas MQTT. Pour que ma chambre soit lisible et pilotable comme un bâtiment tertiaire, ses mesures doivent être exposées en BACnet, avec leur nom, leur unité et leur description, sans doc à côté. Mes capteurs, eux, parlent MQTT (ESP32) et Modbus (XY-MD02, PZEM-016, déjà republiés en MQTT par la passerelle).

**Décision** : un script Python (`bacnet/appareil.py`, bibliothèque `bacpypes3`) joue le rôle d'automate de la pièce. Il s'abonne à `bt/home/r1-chambre-03/+` et recopie chaque valeur dans l'objet BACnet correspondant.
- Appareil : instance **103** (étage 1, pièce 03), fixe pour toujours.
- 12 `analog-input` (1 à 12), un par point de `BORNES` sauf `wifi_signal`, nommés `r1-chambre-03.<point>`, décrits dans une table `POINTS` (point, numéro, unité, description).
- Une consigne `analog-value,1` `r1-chambre-03.consigne-temperature`, **commandable** : tableau de 16 priorités, `relinquish-default` 19 °C.
- Un payload illisible est signalé et ignoré, l'automate reste en ligne.

**Pourquoi** :
- C'est l'architecture réelle d'un bâtiment : les sondes ne parlent pas BACnet, c'est l'automate (ou une passerelle) qui les expose à la GTB.
- S'abonner à MQTT plutôt que relire les capteurs : une seule source de vérité, l'automate ne touche ni au bus RS485 ni à l'ESP32.
- Les noms d'objets reprennent l'identifiant de pièce du topic : le même identifiant partout (MQTT, base, BACnet, puis modèle Brick).
- La consigne est commandable pour arbitrer entre plusieurs demandeurs (régulation en 16, opérateur en 8…) au lieu du « dernier qui écrit gagne ».

**Écarté** :
- Faire tourner l'automate dans WSL : Ubuntu est derrière le NAT de WSL2, les broadcasts BACnet (Who-Is / I-Am) ne le traversent pas, YABE ne le découvre pas.
- Le faire tourner sur le PC fixe côté Windows : YABE et Python ne peuvent pas ouvrir le même port UDP sur la même machine.
- `wifi_signal` en BACnet : c'est un diagnostic de l'ESP32, pas une mesure de la pièce.
- Le VPS : il est sur Internet, pas sur le réseau local, une GTB locale ne le verrait pas.

**Conséquences** :
- L'automate tourne pour l'instant sur le **portable** (`192.168.1.10`, port 47808), YABE sur le PC fixe. Il faut les deux machines allumées et Mosquitto démarré.
- Les valeurs démarrent à 0 jusqu'au premier message MQTT de chaque point.
- Les numéros d'objets et l'instance 103 ne doivent plus changer : une GTB les référence par numéro.
- Plus tard : l'automate ira dans Docker sur une machine Linux toujours allumée sur le réseau local (Raspberry Pi 1-2 Go ou vieux PC), et la consigne sera lue par une régulation (Node-RED ou GTB simulée).

## 2026-12-02 : l'API lit le modèle Brick, puis Timescale

**Contexte** : l'API (`api/`, FastAPI) doit répondre à « que se passe-t-il dans la pièce X ? ». Les mesures sont dans TimescaleDB (table `measurements`, une ligne par valeur, colonnes `building`, `space`, `point`). Mais la base ne sait rien du bâtiment : ni à quel étage est une pièce, ni quels équipements s'y trouvent, ni quels points ils mesurent. Ces informations viennent de la maquette Revit, exportée en IFC puis convertie en graphe Brick (`model/ifc_vers_brick.py` → `model/chambre.ttl`).

**Décision** : pour chaque requête, l'API interroge d'abord le graphe Brick, puis Timescale.
1. Une requête SPARQL sur `chambre.ttl` trouve la pièce, son étage, ses équipements (`brick:hasLocation`) et leurs points (`brick:hasPoint`).
2. Chaque point porte une fiche `ref:TimeseriesReference` dont le `ref:hasTimeseriesId` (`home/r1-chambre-03/co2`) donne exactement le bâtiment, la pièce et le point à chercher dans `measurements`.
3. L'API lit la dernière valeur de chaque point dans Timescale et indique son âge et si elle est périmée.

Le graphe est chargé en mémoire (`rdflib`) au démarrage de l'API.

**Pourquoi** :
- **La maquette est la seule source de vérité sur le bâtiment.** Si j'ajoute une pièce, un étage ou un capteur dans Revit, je relance `ifc_vers_brick.py` et l'API le voit : aucune requête, aucune ligne de code à changer.
- **Les relations sont dans le graphe** : l'API sait de quel étage vient une pièce, quel équipement porte quel point, quel objet BACnet lui correspond. Une requête SQL sur `measurements` seule ne connaît que des chaînes de caractères (`space = 'r1-chambre-03'`).
- **Le lien modèle ↔ mesures est explicite** (`ref:hasTimeseriesId`) au lieu d'être deviné à partir de la convention de nommage des topics.
- C'est le fonctionnement d'un jumeau numérique : un modèle sémantique qui décrit le bâtiment, des séries temporelles qui décrivent son état, et un service qui relie les deux.

**Écarté** :
- **Interroger directement Timescale** (`SELECT ... WHERE space = ...`) : plus simple, mais l'API ne connaîtrait ni les étages ni les équipements, et une pièce sans mesure récente n'existerait pas pour elle.
- **Recopier le modèle dans des tables Postgres** (pièces, équipements, points) : une seule requête SQL, mais deux copies du bâtiment à tenir synchronisées, et on perd le vocabulaire Brick que d'autres outils comprennent.
- **Un serveur de graphe dédié** (Apache Jena Fuseki, GraphDB) : utile pour un gros bâtiment ou un graphe modifié en continu, disproportionné pour un petit fichier `.ttl` qui change seulement quand la maquette change.

**Conséquences** :
- Après chaque régénération de `chambre.ttl`, il faut redémarrer l'API (`docker compose restart api`) : le graphe est lu une seule fois, au démarrage.
- L'API dépend de deux choses : le fichier `model/chambre.ttl` (monté par volume) et la base. Si la base est absente au démarrage, l'API s'arrête et `restart: unless-stopped` la relance.
- L'API se connecte avec son propre rôle Postgres `fastapi_reader` (`sql/300_fastapi_reader.sql`), en lecture seule sur `measurements`, avec son propre mot de passe (`POSTGRES_PASSWORD_FASTAPI`). Elle ne connaît pas le mot de passe administrateur. Même logique que `grafana_reader` (décision du 2026-11-01).
- Un identifiant de série (`ref:hasTimeseriesId`) ne doit plus changer une fois des mesures enregistrées sous ce nom.
- Le choix de l'ontologie (Brick plutôt que RealEstateCore) est une décision distincte : RealEstateCore aurait donné la même architecture (modèle d'abord, mesures ensuite).

## 2026-12-02 : le port de la base n'est ouvert qu'à la machine locale

**Contexte** : le compose publiait TimescaleDB en `"5432:5432"`, c'est-à-dire sur toutes les interfaces réseau du PC. Le portable sert aussi au travail et sur d'autres Wi-Fi : n'importe quelle machine de ces réseaux pouvait tenter de se connecter à la base.

**Décision** : `"127.0.0.1:5432:5432"`.

**Pourquoi** : les services du compose (ingest, Grafana, API) joignent la base par le réseau interne Docker (`POSTGRES_HOST: timescaledb`) et n'ont pas besoin du port publié. Seuls les scripts lancés depuis le PC (`model/interroger.py`) en ont besoin, et ils passent par `localhost`.

**Écarté** : supprimer complètement `ports:` dès maintenant, car `interroger.py` ne pourrait plus se connecter depuis le PC.

**Conséquences** :
- Aucune autre machine du réseau ne peut joindre la base.
- Sur le futur VPS : pas de section `ports:` du tout pour TimescaleDB et Mosquitto, l'accès extérieur passera par le reverse proxy (Coolify) pour l'API et Grafana uniquement.

## 2026-12-05 : GTB simulée, un bureau virtuel régulé par un automate BACnet

**Contexte** : le dernier jalon de la phase 1 est une GTB simulée pilotable en BACnet. Ma chambre n'a ni chauffage pilotable ni radar câblé pour l'instant. Il me faut une pièce qui réagit à une consigne, pour pratiquer ce que fait un exploitant : changer une consigne, forcer un équipement, relâcher le forçage, et voir l'effet sur la température.

**Décision** : trois programmes séparés, comme dans un vrai bâtiment.
- **Process (la pièce)** : `simulateur/batiment.py` simule le bureau `r0-bureau-01`. Il publie `temperature`, `presence` (1/0) et `chauffage` (état réel, 1/0) sous `bt/sim/r0-bureau-01/`, et obéit aux ordres reçus sur `bt/sim/r0-bureau-01/chauffage/set`. Température à chaque pas : `T + 0,3 × chauffage − (T − 5) × 0,01` (apport du chauffage moins pertes proportionnelles à l'écart avec l'extérieur). Un pas de 5 s représente une minute. Présence d'après le planning d'occupation, en heure de Paris.
- **Automate (le régulateur)** : `bacnet/automate_bureau.py`, appareil BACnet instance **1** (étage 0, pièce 01) :
  - `analog-input,1` `r0-bureau-01.temperature` ;
  - `binary-input,1` `r0-bureau-01.presence` ;
  - `analog-value,1` `r0-bureau-01.consigne-temperature`, commandable, 20 °C par défaut ;
  - `binary-output,1` chauffage, commandable, `inactive` par défaut.
  Toutes les 5 s : consigne effective = consigne, moins 4 °C si le bureau est vide (mode réduit). Hystérésis de ±0,5 °C (allumage sous consigne − 0,5, extinction au-dessus de consigne + 0,5, état conservé entre les deux). La régulation écrit le chauffage en **priorité 16**, puis publie la valeur **effective** de l'objet sur `chauffage/set`.
- **Supervision** : YABE pour lire et commander, Grafana pour l'historique.

**Pourquoi** :
- La GTB supervise, elle ne régule pas. Si la supervision s'arrête, l'automate continue de chauffer la pièce.
- La régulation en priorité 16 est la voix la plus faible. Un opérateur (priorité 8, *Manual Operator*) ou une sécurité peut la couvrir sans arrêter le programme. Au relâchement (NULL en 8), la régulation reprend aussitôt, puisqu'elle n'a jamais cessé d'écrire en 16.
- L'automate publie la valeur effective, pas sa décision : c'est le forçage qui part vers la pièce quand il existe.
- L'hystérésis évite que le relais claque en continu autour de la consigne.
- `chauffage/set` a cinq niveaux de topic : l'ingest (`bt/+/+/+`) l'ignore. Un ordre n'est pas une mesure. L'état réel du chauffage, lui, est enregistré.
- Le jour où le radar et le relais seront câblés dans ma chambre, la même régulation s'appliquera : seuls les topics changent.

**Écarté** :
- **Un seul script** pièce + régulation + BACnet : plus court, mais il mélange le bâtiment physique et son pilotage. On ne pourrait plus remplacer la pièce simulée par la vraie.
- **Une régulation PID** : utile pour une sortie progressive (vanne 0-100 %), pas pour un chauffage tout-ou-rien.
- **Les objets du bureau dans l'appareil 103** (comme un automate d'étage) : possible, mais un appareil par pièce garde la même logique que pour la chambre.

**Conséquences** :
- Chaque objet analogique doit avoir un `covIncrement` (0,1 °C ici). Sans lui, bacpypes3 plante dès que YABE s'abonne en COV (`Real - NoneType`). Corrigé aussi dans `bacnet/appareil.py`, avec un incrément par point.
- Le pas de 5 s et le retard d'un pas entre l'ordre et la pièce provoquent un dépassement (environ 20,7 °C pour une limite haute de 20,5).
- BACnet ne se lance jamais sur le réseau du travail (risque de conflit avec la vraie GTB du bâtiment). Là-bas, uniquement sur `127.0.0.1`.
- Le simulateur, Mosquitto, l'ingest et Grafana doivent tourner sur la même machine que l'automate. YABE tourne sur une autre machine (pas de port 47808 partagé).
- Dans YABE, `priority-array` est en lecture seule : on écrit dans `present-value` avec une priorité choisie dans les réglages. YABE n'envoie rien si la valeur saisie est identique à celle affichée.

## 2026-12-06 : présence et relais réels dans la chambre

**Contexte** : jusqu'ici, la chambre ne faisait que mesurer. Un radar LD2410C (présence) et un relais 5 V ont été ajoutés sur node-01 : pour la première fois, le système agit sur la pièce au lieu de la regarder. Il faut décider comment l'ordre et l'état circulent, ce que fait le relais au démarrage, et où vit la règle « pièce vide → on coupe ».

**Décision** :
- **Câblage** : radar en UART (TX radar → GPIO16, RX radar → GPIO17, 256 000 bauds), relais sur GPIO26, cavalier en déclenchement niveau haut. Radar et relais alimentés en 5 V par VIN, sur un rail séparé du 3,3 V des capteurs I2C.
- **Points** : `presence` (capteur `has_target` du radar, personne qui bouge ou immobile) et `relay`, publiés en `ON`/`OFF`.
- **État et ordre séparés** : node-01 publie l'état réel sur `bt/home/r1-chambre-03/relay`, et reçoit les ordres sur `bt/home/r1-chambre-03/relay/set`.
- **Au démarrage, relais coupé** : `restore_mode: ALWAYS_OFF`.
- **Ingest** : `ON`/`OFF` traduits en `1`/`0` avant le contrôle des bornes (dictionnaire `ETATS`). `relay` ajouté aux points connus.
- **Règle d'inoccupation dans Node-RED** : `presence` → nœud `trigger` (rien au départ, puis `OFF` après 1 min, annulé si `ON` arrive) → `relay/set` en QoS 1. En test seulement, un second `trigger` rallume le relais si la présence dure 30 s (annulé si `OFF` arrive).
- **Grafana** : panneau *State timeline* présence + relais.

**Pourquoi** :
- **État vs ordre** : ce qu'on demande n'est pas forcément ce qui se passe (ESP32 hors ligne, relais bloqué, ordre perdu). La supervision doit afficher la réalité, donc l'état publié par l'appareil, pas l'ordre envoyé. C'est la même idée qu'en BACnet, où l'on commande un objet avec une priorité et où l'on lit sa valeur effective. Deux topics évitent aussi qu'un appareil prenne son propre état pour un ordre. Avec cinq niveaux, `relay/set` est ignoré par l'ingest (`bt/+/+/+`) : un ordre n'est pas une mesure.
- **`ALWAYS_OFF`** : après une coupure de courant, le relais ne doit pas se réactiver tout seul. Selon l'objet branché dessus (lampe la nuit, chauffage), ce serait gênant ou dangereux. C'est la position de repli de l'actionneur.
- **Détection d'absence en version finale** (allumage manuel, extinction automatique) : rien de ce qui sera branché sur ce relais n'a vocation à s'allumer à mon arrivée. La détection de présence (allumage automatique) n'a été montée que pour l'essai.
- **Temporisations** : 1 min suffit à confirmer que je suis vraiment parti ; un aller-retour bref annule la coupure. 30 s de présence continue avant allumage filtrent un simple passage. Ces valeurs ont été choisies pour tester vite ; elles se règlent dans Node-RED sans toucher à l'ESP32.
- **QoS 1** : un ordre ne doit pas se perdre. Un doublon est sans effet (couper un relais déjà coupé ne change rien), donc le QoS 2 n'apporte rien.
- **Deux temporisations empilées** : celle du radar (quelques secondes) filtre le signal du capteur ; celle de Node-RED est une décision de gestion. Elles ne se remplacent pas.

**Écarté** :
- **Piloter le radiateur avec ce relais** : un radiateur tire plusieurs ampères pendant des heures. Ce module, posé à côté d'une breadboard, n'est pas fait pour ça (risque d'échauffement), et ce serait du 230 V à nu. Le radiateur sera piloté plus tard par son fil pilote, avec un module certifié.
- **Un seul topic pour l'ordre et l'état** : on ne distinguerait plus ce qui est demandé de ce qui est réellement fait.
- **`has_still_target` seul** : la pièce paraîtrait vide pendant que je marche. **`has_moving_target` seul** : elle paraîtrait vide dès que je m'assois.

**Conséquences** :
- Node-RED sert à prototyper vite. À terme, la règle ira dans l'automate BACnet de la chambre, comme pour le bureau simulé : présence en `binary-input`, relais en `binary-output` commandable avec son tableau de priorités. Une GTB pourra alors lire la règle, la forcer et la relâcher, ce qu'elle ne peut pas faire avec un flux Node-RED.
- Le radar est très sensible : il a pris les ventilateurs du PC pour une personne immobile (présence bloquée à `ON`). Il doit être placé loin du PC, et ses seuils et sa distance maximale seront réglés à sa place définitive.
- Présence et relais ne sont publiés qu'au changement d'état. Dans Grafana, une fenêtre courte peut être vide alors que l'état est connu, et il faut relier les valeurs nulles pour qu'un état tienne jusqu'au suivant.

## 2026-12-09 : viewer 3D de la chambre avec That Open Engine

**Contexte** : le jumeau avait ses deux moitiés (le modèle Brick issu de la maquette et les mesures dans TimescaleDB), reliées par l'API, mais rien ne les montrait ensemble. La roadmap prévoyait une visualisation 3D légère : la maquette dans le navigateur, avec les mesures affichées sur les espaces.

**Décision** :
- **Bibliothèque** : That Open Engine (`@thatopen/components` 3.6, `@thatopen/fragments`, `web-ifc`, `three`), dans un projet JavaScript séparé, `viewer/`, servi par Vite (`npm run dev`, port 5173), hors de Docker.
- **Chargement** : la maquette `chambre.ifc` est lue directement et convertie en Fragments (le format d'affichage de That Open) à chaque ouverture de la page. Les fichiers nécessaires (`web-ifc.wasm`, `worker.mjs`, la maquette) sont copiés dans `viewer/public/` et ne sont pas versionnés.
- **Lien 3D ↔ données par le nom de l'espace** : le viewer cherche dans la maquette les objets de catégorie `IFCSPACE`, garde celui dont l'attribut `Name` vaut `r1-chambre-03`, puis interroge `GET /spaces/r1-chambre-03`.
- **Rendu** : tous les objets passent à 15 % d'opacité sauf l'espace, coloré selon le CO2 : vert sous 1000 ppm, orange sous 1200 ppm, rouge au-delà, **blanc si la mesure est périmée**. Un panneau liste toutes les mesures (avec l'âge des valeurs périmées), une légende fixe rappelle les couleurs.
- **Rafraîchissement** : la page redemande les mesures toutes les 10 s (`setInterval`).
- **CORS** : l'API autorise l'origine `http://localhost:5173`, en lecture seule (`allow_methods=["GET"]`).

**Pourquoi** :
- **That Open Engine** : c'est la suite d'IFC.js, open source, faite pour l'IFC dans le navigateur (lecture des attributs, catégories, couleurs par objet). Une bibliothèque 3D générique comme three.js seule ne sait pas lire un IFC ; un logiciel BIM ne se branche pas sur une API.
- **Le nom de l'espace comme clé** : c'est déjà l'identifiant de la pièce dans les topics MQTT, dans Brick et dans l'API. Le reprendre dans la maquette fait de la 3D une vue de plus sur le même identifiant, sans table de correspondance à maintenir. Le numéro interne de l'objet (`localId`, ici 102) est écarté : c'est le numéro de ligne dans le fichier IFC, il peut changer à chaque export depuis Revit. Le GlobalId est stable lui aussi et figure déjà dans `chambre.ttl`, mais il n'est pas lisible par un humain.
- **Blanc pour « périmée »** : une ancienne valeur basse afficherait du vert, donc une pièce rassurante sur une donnée qui ne décrit plus rien. Pour un exploitant, « je ne sais pas » doit se voir.
- **Polling toutes les 10 s** : l'API ne sait que répondre à des requêtes, et le CO2 évolue en minutes. Le polling suffit et ne demande rien de plus côté serveur.
- **CORS limité** : le navigateur bloque une page qui lit une autre origine (autre port) si celle-ci ne l'autorise pas. On autorise exactement l'origine du viewer, et seulement la lecture, plutôt que `*`.
- **Fichiers copiés non versionnés** : la maquette a déjà sa source dans `model/`, le wasm et le worker viennent de `node_modules/`. Les versionner ferait des doublons de plusieurs Mo qui se désynchronisent.

**Écarté** :
- **WebSocket ou abonnement MQTT direct depuis le navigateur** : du temps réel à la seconde n'apporte rien pour du CO2, et brancher le navigateur sur le broker contournerait l'API, donc le modèle Brick.
- **Convertir une fois en `.frag` et charger ce fichier** (méthode recommandée par That Open pour la production) : la maquette fait 5 Mo et se convertit en quelques secondes. Ça vaudra le coup sur un vrai bâtiment.
- **Mettre le viewer dans Docker** : utile pour un déploiement, inutile en développement, où Vite recharge la page à chaque sauvegarde.

**Conséquences** :
- Le viewer ne connaît qu'une pièce, écrite en dur. Pour un bâtiment, il faudra partir de `GET /spaces` et colorer chaque `IfcSpace` dont le nom figure dans la liste. C'est possible sans changer l'API, à condition que chaque espace de la maquette soit nommé selon la convention.
- Le nom saisi dans Revit devient une donnée critique : une faute de frappe casse le lien sans erreur visible (`trouverEspace` renvoie `null`). Un contrôle « chaque `IfcSpace` existe dans Brick » aurait sa place dans `model/valider_ttl.py`.
- Après une modification de la maquette, il faut recopier `chambre.ifc` dans `viewer/public/` (en plus de régénérer `chambre.ttl`).
- Si le viewer change de port ou d'adresse, il faut ajouter la nouvelle origine dans `api/main.py` et reconstruire l'API.

## 2026-12-10 : la règle d'inoccupation passe de Node-RED à l'automate BACnet de la chambre

**Contexte** : depuis le 6 décembre, la règle « pièce vide depuis 1 min → relais coupé » vivait dans Node-RED (nœud `trigger` sur `presence`, ordre `OFF` sur `relay/set`). Une GTB ne voit pas un flux Node-RED : elle ne peut ni lire la règle, ni changer sa temporisation, ni la forcer. Et si deux programmes publient sur `relay/set`, ils se battent.

**Décision** : la règle est portée dans l'automate de la chambre (`bacnet/appareil.py`, instance 103), sans créer de second appareil (une pièce = un appareil).
- Trois objets ajoutés :
  - `binary-input,1` `r1-chambre-03.presence` : recopie du radar (`ON`/`OFF` en MQTT → `active`/`inactive` en BACnet) ;
  - `binary-output,1` `r1-chambre-03.relay` : l'ordre du relais, **commandable** (16 priorités), `relinquish-default` = `inactive` ;
  - `analog-value,2` `r1-chambre-03.delai-inoccupation` : la temporisation en secondes (60 par défaut), réglable depuis la GTB.
- Trois tâches lancées ensemble (`asyncio.gather`) :
  - `ecouter_mesures` : recopie les mesures MQTT dans les objets ;
  - `surveiller_absence` : un compteur de secondes de pièce vide, remis à zéro dès qu'il y a quelqu'un. Quand il atteint le délai, il écrit `inactive` dans le BO, en priorité 16, **une seule fois par absence** (drapeau `deja_eteint`) ;
  - `appliquer_ordre` : lit chaque seconde la valeur gagnante du BO et la publie sur `relay/set` (`ON`/`OFF`, QoS 1), **seulement quand elle change**.
- **Détection d'absence** : l'automate ne fait qu'éteindre. L'allumage est manuel.
- Qui écrit où : l'occupant qui allume en priorité **16** (même niveau que l'automate, le dernier qui écrit gagne) ; le forçage technicien en priorité **8**.
- L'adresse du broker se lit dans la variable d'environnement `MQTT_HOST` (défaut `localhost`). La boucle asyncio propre à Windows n'est appliquée que sous Windows (`sys.platform == "win32"`), pour que le même fichier tourne aussi sous Linux.
- Le flux d'inoccupation de Node-RED est désactivé.

**Pourquoi** :
- **Un seul maître sur `relay/set`** : le BO est la seule source de l'ordre, et une seule fonction le recopie vers le relais. L'automate et l'opérateur ne publient plus chacun de leur côté : ils écrivent dans le tableau de priorités, et BACnet tranche.
- **Publier au changement, pas en boucle** : l'automate du bureau republie son ordre toutes les 5 s. Ici, ça recouperait le relais dans la seconde si quelqu'un le rallumait. Le relais n'est commandé que quand l'ordre change.
- **La priorité 8 protège le forçage** : avant `appliquer_ordre`, `surveiller_absence` publiait `OFF` lui-même, sans regarder qui gagnait. Un forçage en 8 restait affiché dans la GTB, mais le relais s'éteignait quand même. Testé : forcé en 8, l'automate écrit en 16 et perd ; relâché, la valeur de la priorité 16 reprend la main et le relais s'éteint.
- **La temporisation en objet BACnet** : on la règle depuis la GTB sans redémarrer le programme. Testé à 20 s depuis YABE.
- **Une variable d'environnement pour le broker** : le même code tourne sur le portable, sur le PC fixe ou dans un conteneur, sans modifier le fichier.

**Écarté** :
- **Garder la règle dans Node-RED** : pratique pour prototyper, mais invisible et non forçable depuis une GTB.
- **Un second appareil BACnet pour la règle** : deux appareils pour une seule pièce, ce n'est pas comme ça qu'on structure une GTB.
- **Allumer à la présence** (détection de présence) : écarté le 6 décembre, le radar déclenche trop facilement (ventilateurs du PC, passage devant la porte).

**Conséquences** :
- **Un `ON` envoyé directement en MQTT contourne l'automate** : le BO reste `inactive`, l'absence suivante ne change rien à sa valeur, donc aucun `OFF` n'est publié et le relais reste allumé. Toute commande du relais doit passer par le BO. Plus tard, un retour d'état (lire `relay` et le comparer à l'ordre) pourra signaler l'écart.
- Le BO affiche l'**ordre**, pas l'**état** réel du relais. Si l'ESP32 est débranché, le BO peut dire `active` alors que rien ne bouge.
- Au démarrage, `appliquer_ordre` publie une fois la valeur du BO (`OFF`), puisqu'aucun ordre n'a encore été envoyé.
- Une variable `MQTT_HOST` oubliée ne provoque **aucune erreur** : le programme se connecte au broker local et publie dans le vide (vu le 10 décembre). Le broker utilisé doit être affiché au démarrage.
- Le radar perd une personne allongée et immobile. À venir : un mode nuit (de 22 h 30 à 7 h, la chambre est considérée comme occupée et la règle ne coupe pas).

## 2026-12-17 : mode nuit dans l'automate de la chambre

**Contexte** : le radar LD2410C perd une personne allongée et immobile. La nuit, la règle d'inoccupation (ADR du 10 décembre) croit donc la chambre vide pendant le sommeil, et elle coupe le relais au bout du délai.

**Décision** : de 22 h 30 à 7 h (heure de Paris), l'automate considère la chambre comme occupée.
- Deux constantes `DEBUT_NUIT = time(22, 30)` et `FIN_NUIT = time(7, 0)`, et une fonction `est_la_nuit(heure)` qui renvoie `heure >= DEBUT_NUIT or heure < FIN_NUIT`.
- Dans `surveiller_absence`, la condition qui remet le compteur d'absence à zéro devient « quelqu'un est là **ou** c'est la nuit ». Le reste de la règle ne change pas.
- L'heure se lit avec `datetime.now(ZoneInfo("Europe/Paris"))`, et `tzdata` est ajouté à `bacnet/requirements.txt` : Windows et l'image `python:3.14-slim` n'ont pas toujours la base des fuseaux horaires.
- Un `print("OFF décidé à", ...)` trace chaque coupure décidée par la règle.

**Pourquoi** :
- **`or` et pas `and`** : la plage traverse minuit. Aucune heure n'est à la fois après 22 h 30 et avant 7 h sur le même cadran : avec `and`, la fonction renverrait toujours `False`.
- **Bornes** : 22 h 30 pile, c'est la nuit (`>=`) ; 7 h pile, c'est le jour (`<`).
- **Réutiliser la remise à zéro existante** : la nuit se comporte exactement comme une présence. On élargit une condition au lieu d'écrire une seconde règle, et le drapeau `deja_eteint` est réarmé de la même façon.
- **Commencer tôt coûte peu** : tant que l'occupant est éveillé, il bouge et le radar le voit. Le mode nuit ne change le résultat que si la chambre est quittée après 22 h 30 sans retour : le relais reste alors allumé jusqu'au matin.

**Testé** le 17 décembre avec `mosquitto_pub` (Node-RED arrêté, BACnet en `127.0.0.1/8`, délai de 60 s) :
- A, jour : `OFF` décidé 60 s après la dernière présence ;
- B, nuit permanente (`DEBUT_NUIT = time(0, 0)`) : aucun `OFF` après plusieurs minutes ;
- C, fin de nuit déplacée à l'heure du test (`DEBUT_NUIT = time(23, 0)`) : `OFF` décidé 60 s après `FIN_NUIT`. Une pièce vide depuis 2 h du matin est donc coupée à 7 h 01.

**Écarté** :
- **Allumer le relais la nuit** : le mode nuit empêche la coupure, il ne commande rien. L'automate reste en détection d'absence.
- **Régler le radar pour voir le dormeur** : déjà tenté le 10 décembre (portes, seuils statiques), c'est une limite du capteur à cette distance.

**Conséquences** :
- **Ne jamais mettre `DEBUT_NUIT = time(0, 0)`** : toute heure est supérieure ou égale à minuit, la première moitié du `or` est toujours vraie, et la nuit ne finit plus. Pour un coucher vers minuit, utiliser 23 h 30 ou 23 h 45.
- Les horaires sont écrits en dur : les changer demande de redémarrer l'automate. Dans une vraie GTB, ce serait un objet BACnet `Schedule` réglable par l'exploitant (ou par l'agent de la phase 2). À faire quand l'agent devra modifier les horaires.
- Les données de présence des premières nuits serviront à ajuster les bornes. Ce sont des données personnelles : rien de brut en vidéo ni sur GitHub.

## 2026-12-17 : mode du radiateur (fil pilote) dans l'automate de la chambre

**Contexte** : le radiateur de la chambre (Sauter Orosi, 1 500 W, raccordé en fixe) sera commandé par un module NodOn SIN-4-FP-21 en fil pilote, via Zigbee2MQTT sur le mini PC. Le fil pilote ne transporte pas une température, mais un **mode**. La température de confort se règle sur le radiateur lui-même. Les autres modes en dépendent : éco ≈ confort − 3,5 °C, hors-gel ≈ 7 °C fixe, arrêt. Le livrable de la phase 2 est un agent qui choisit ce mode **en passant par la GTB**, jamais en publiant directement vers le module.

**Décision** : un objet BACnet commandable porte le mode, et une seule fonction le recopie vers Zigbee2MQTT. Préparé et testé en virtuel avant l'arrivée du matériel.
- `multi-state-output,1` `r1-chambre-03.mode-radiateur` : 4 états (`numberOfStates=4`, `stateText` = confort, eco, hors-gel, arret), 16 priorités, `presentValue` et `relinquishDefault` = **3 (hors-gel)**.
- `appliquer_mode(client, mode_radiateur)` : lit chaque seconde la valeur gagnante (`presentValue`) et, **seulement quand elle change**, publie `{"pilot_wire_mode": "<mode>"}` (texte JSON produit par `json.dumps`) sur `zigbee2mqtt/r1-chambre-03-radiateur/set`, en QoS 1. La correspondance numéro → mot passe par le dict `MODES_Z2M` : 1 `comfort`, 2 `eco`, 3 `frost_protection`, 4 `off`.
- Le nom `r1-chambre-03-radiateur` sera donné au NodOn lors de l'appairage dans Zigbee2MQTT.
- La fonction tourne avec les trois autres dans le `asyncio.gather` de `main()`.

**Pourquoi** :
- **Un seul maître**, comme pour le relais (ADR du 10 décembre) : l'agent, l'automate, l'occupant et le technicien écrivent dans le tableau de priorités, BACnet tranche, et une seule fonction parle au module.
- **Sortie multi-états** : c'est le type BACnet prévu pour un ordre à plusieurs valeurs nommées. Un `analog-value` laisserait écrire 2,7 ; un `binary-output` n'a que deux états.
- **Hors-gel par défaut** (choix de Valentin) : si plus personne ne commande (agent arrêté, forçage relâché, redémarrage), on protège le logement sans chauffer pour rien. Le prix : la chambre descend lentement vers 7 °C jusqu'à ce que quelqu'un s'en rende compte.
- **Publier au changement** : pas de flot de messages Zigbee toutes les secondes, et un ordre donné ailleurs n'est pas écrasé en boucle.

**Testé** le 17 décembre (portable, `appareil.py` en `127.0.0.1/8`, `mosquitto_sub` sur `zigbee2mqtt/#`) :
- au démarrage : `{"pilot_wire_mode": "frost_protection"}` ;
- forçage « éco » en priorité 8 avec la console bacpypes3 (`write 127.0.0.1 multi-state-output,1 present-value 2 8`) : `{"pilot_wire_mode": "eco"}` ;
- relâchement (`... present-value null 8`) : retour à `frost_protection`.

**Écarté** :
- **Publier directement vers Zigbee2MQTT depuis l'agent ou Node-RED** : plusieurs maîtres sur le même actionneur, invisible pour la GTB.
- **Une consigne en °C** : le fil pilote ne la transporte pas. La régulation reste celle du thermostat du radiateur.
- **Les modes confort −1 et confort −2** : gérés par le NodOn, mais pas utiles pour l'instant. On pourra passer à 6 états plus tard.

**Conséquences** :
- **Ordre ≠ état** : l'objet affiche le mode demandé, pas celui que le module applique. Zigbee2MQTT publie l'état réel sur `zigbee2mqtt/r1-chambre-03-radiateur` : à relire en retour une fois le module installé.
- **Rien ne choisit encore le mode tout seul** : pour l'instant, la commande est manuelle (BACnet). Le choix automatique (absence, nuit, météo) revient à l'automate ou à l'agent.
- Au démarrage, l'automate envoie une fois `frost_protection`. Un redémarrage remet donc le radiateur en hors-gel tant que personne ne réécrit le mode.
- Le montage (appairage, nom, disjoncteur consigné, VAT) reste à faire. Le doute sur le programmateur central du tableau (« Program... ») doit être levé avant, sinon deux ordres fil pilote se battraient.

## 2026-12-19 : agent d'exploitation du bureau simulé (lire, proposer, écrire en BACnet après validation)

**Contexte** : le livrable de la phase 2 est un agent qui aide à exploiter le bâtiment : il lit les mesures, repère ce qui cloche et agit sur la consigne, sans jamais court-circuiter la GTB. On le construit d'abord sur le bureau simulé `r0-bureau-01` (simulateur + `automate_bureau.py`), où une erreur ne coûte rien. Avant de commencer, l'API ne connaissait pas ce bureau, n'avait pas de route d'historique, et la consigne de l'automate (`analog-value,1`) n'était publiée nulle part.

**Décision** : un agent minimal écrit à la main (`agent/agent.py`), sur l'API Messages de Claude, avec une boucle d'outils que l'on contrôle entièrement.
- **Données** : `model/bureau.ttl` décrit le bureau en Brick (5 points, dont `consigne` en `Zone_Air_Temperature_Setpoint`). L'API charge les deux modèles et trouve une pièce par son `rdfs:label`. L'automate publie la **consigne effective** sur `bt/sim/r0-bureau-01/consigne`. Nouvelle route `GET /spaces/{id}/points/{point}/historique?heures=N` : moyenne, mini et maxi par quart d'heure (`time_bucket`), pour donner au modèle 24 lignes au lieu de 4 000 mesures.
- **Cinq outils** : `lire_etat`, `lire_historique`, `verifier_regles` (règles déterministes `hors_bande` et `chauffe_trop_chaud`, écart maximal 1 °C), `proposer_consigne`, `rendre_la_main`.
- **Écrire passe par un humain** : `proposer_consigne` affiche la proposition et sa raison. Tout ce qui n'est pas `o` vaut refus. Si l'exploitant accepte, la consigne est écrite dans l'automate en BACnet (`write_property` sur `analog-value,1`, **priorité 12**).
- **`rendre_la_main`** écrit `null` à la priorité 12 : l'automate reprend sa consigne normale (`relinquishDefault` 20 °C, moins 4 °C si la pièce est vide). Pas de validation humaine, parce que cette action ne fait que revenir au fonctionnement normal.
- **Garde-fous dans le code, pas seulement dans le texte** : bornes 17-22 °C vérifiées en Python (`valider_consigne`) avant toute écriture, `MAX_TOURS = 6` tours d'outils, un prompt système qui impose de lire avant de conclure et de citer les chiffres.
- **Journal** : chaque proposition, refus de bornes, écriture, échec, libération et dépassement de tours est ajouté à `agent/journal.jsonl` (une ligne JSON par événement, horodatée en UTC, non versionné).
- **Pannes** : une erreur BACnet (automate arrêté, objet inconnu) est traduite en `RuntimeError` dans `ecrire_bacnet`, attrapée par l'outil, renvoyée au modèle (`appliquee: false` + le message) et journalisée. L'agent ne plante pas et ne croit pas avoir agi.
- **Modèle** : `claude-opus-5-5` pendant l'apprentissage (choix de Valentin : Claude d'abord, un modèle local sera comparé en fin de phase). Haiku est envisagé pour un fonctionnement 24 h/24.

**Pourquoi** :
- **Une boucle écrite à la main** plutôt qu'un framework ou un agent hébergé : on voit chaque appel d'outil, on place la validation humaine et le journal exactement où on veut, et il n'y a rien de magique à expliquer à un jury.
- **« La description guide, le code garantit »** : le modèle lit les bornes dans la fiche de l'outil, mais c'est Python qui refuse 25 °C. Testé : appelé directement avec 25, l'outil renvoie l'erreur et journalise `refus_bornes`.
- **Priorité 12** : l'agent a sa propre case dans le tableau de priorités. L'automate garde sa valeur par défaut, un technicien en priorité 8 passe devant l'agent, et la case 12 se vide sans toucher aux autres (même logique d'un seul maître que dans l'ADR du 10 décembre).
- **Règles déterministes en outil** : une alerte est calculée de la même façon à chaque fois. Le modèle les combine, les explique et peut donner un avis à part, mais il ne les invente pas.

**Testé** les 17-19 décembre (portable, stack locale, automate en `127.0.0.1`) :
- premier diagnostic juste (bureau occupé à 5 °C, chauffage coupé, « je n'ai pas accès à la consigne », ce qui était vrai à ce moment-là) ;
- « j'ai froid » alors que la présence vaut 0 et que le CO2 est revenu au niveau extérieur : **l'agent refuse de proposer** et explique pourquoi ; « mets 18 °C » sans raison, bureau vide : même refus ;
- « j'arrive dans 15 min » : proposition de 20 °C justifiée par l'historique, refusée puis acceptée, 2 lignes au journal ;
- écriture acceptée de 18 °C → l'API affiche 14 °C (bureau vide, −4) ; automate arrêté → `appliquee: false`, `automate injoignable : no-response` au journal ; objet inexistant (`analog-value,9`) → `unknown-object`, même traitement ;
- `rendre_la_main` : 18 → 14 → 16 °C ; de bout en bout, « j'ai quitté le bureau » → l'agent vérifie la présence et les règles, puis rend la main avec une raison chiffrée.

**Écarté** :
- **Laisser l'agent écrire sans validation** : pas avant d'avoir des semaines de journal montrant qu'il propose juste.
- **Publier directement sur `chauffage/set` ou sur MQTT** : deux maîtres sur le même actionneur, invisible pour la GTB.
- **Les bornes seulement dans le prompt** : le modèle s'y tient en général, mais « en général » ne suffit pas pour un actionneur.
- **Tool Runner du SDK ou agent hébergé** : moins de code, mais la boucle, la validation et le journal sont justement ce qu'on veut apprendre et montrer.

**Conséquences** :
- **Pièges notés** : bacpypes3 **lève** les erreurs BACnet (`AbortPDU`, `ErrorPDU`) au lieu de les renvoyer, et elles héritent de `BaseException`, pas d'`Exception` : un `except Exception` ne les attrape pas. Redémarrer l'automate vide son tableau de priorités, qui n'existe qu'en mémoire : une consigne de l'agent disparaît sans laisser de trace au journal.
- **Un forçage oublié reste en place** : si personne ne demande à l'agent de rendre la main, la priorité 12 garde sa valeur. Prévu : une **dérogation temporisée** dans l'automate, qui tourne en permanence contrairement à l'agent.
- **Validation au terminal seulement** : `input()` suppose quelqu'un devant l'écran. Pour faire tourner l'agent en conteneur sur le VPS, il faudra un autre canal de validation.
- **Le BACnet de l'agent reste local** (`127.0.0.1`, port local 47809 pour ne pas gêner l'automate sur 47808). Sur le VPS, il passera par le réseau interne de Docker, sans port publié.
- Coût : quelques centimes par question avec Opus, à mesurer avant tout fonctionnement planifié.

## 2026-12-24 : la chambre tourne sur le mini PC edge-01

**Contexte** : jusqu'ici, la stack de la chambre tournait sur le PC fixe ou sur le portable, qui ne restent pas allumés en permanence (historique plein de trous, données éclatées entre deux machines). Le VPS porte le bureau simulé, mais il ne peut pas parler BACnet en broadcast avec la maison ni brancher une clé Zigbee ou RS485. Depuis le 20 décembre, un mini PC (HP t630, Debian 13) pilote le radiateur réel avec Zigbee2MQTT. Il restait à y mettre toute la chambre.

**Décision** : le mini PC **edge-01** devient la passerelle de terrain de la chambre, allumé 24 h/24.
- **Réseau** : clé Wi-Fi USB BrosTrend AX9L (puce MediaTek MT7921AU, pilote dans le noyau Linux, paquet `firmware-misc-nonfree`), adresse fixe `192.168.1.93` réservée dans la Freebox, administration par SSH depuis le portable, démarrage sans interface graphique (`multi-user.target`).
- **Un compose dans le dépôt** : `docker-compose.edge.yml` avec `mosquitto` (port 1883 publié pour node-01), `zigbee2mqtt` (clé Zigbee par son chemin `/dev/serial/by-id/usb-…`), `timescaledb`, `ingest`, `grafana` (3000), `api` (8000) et `automate-chambre`. Sur edge-01 : `git clone`, un `.env` écrit à la main, `docker compose -f docker-compose.edge.yml up -d --build`.
- **Les données de Zigbee2MQTT restent hors de Git** (`zigbee2mqtt/` dans `.gitignore`) : elles contiennent la clé du réseau Zigbee, et le dépôt est public. Elles ont été copiées depuis l'ancien dossier `~/edge`, ce qui a gardé l'appairage du radiateur.
- **`automate-chambre` en `network_mode: host`**, lancé avec `appareil.py --instance 103 --address 192.168.1.93/24` et `MQTT_HOST: localhost`.
- **Repli du mode radiateur en éco** (`presentValue` et `relinquishDefault` = 2) au lieu du hors-gel choisi le 17 décembre.
- **L'ordre au radiateur repart toutes les 60 s** : `appliquer_mode` publie `zigbee2mqtt/r1-chambre-03-radiateur/set` au changement **et** à chaque battement (`PERIODE_BATTEMENT = 60`), en même temps que la mesure `bt/home/r1-chambre-03/mode-radiateur`.
- **node-01** publie vers `192.168.1.93`.

**Pourquoi** :
- **Sur place plutôt que dans le cloud** : BACnet découvre les appareils par broadcast et n'a pas d'authentification, il reste donc sur le réseau local. Les clés USB (Zigbee, plus tard RS485) doivent être branchées physiquement. Et si internet tombe, la chambre doit continuer à être régulée.
- **Pas de Coolify sur edge-01** : il consomme 1 à 2 Go de mémoire (base, Redis, proxy) sur une petite machine, il occupe le port 8080 de Zigbee2MQTT, et il gère mal le passage des clés USB et `network_mode: host`. Une passerelle de terrain doit rester simple : `git pull` puis `docker compose up`. Coolify garde son intérêt sur le VPS, pour les domaines et le HTTPS.
- **`network_mode: host`** : dans le réseau « bridge » de Docker, le Who-Is de YABE (envoyé en broadcast) n'atteint pas le conteneur, et le conteneur répondrait avec une adresse interne en 172.x. C'est le même problème que le NAT de WSL sur le PC fixe. En mode `host`, l'automate utilise directement la carte réseau du mini PC. En contrepartie, il ne voit plus les noms de service Docker : le broker est sur `localhost`.
- **`--address …/24`** : sans masque, bacpypes3 n'écoute que sur `192.168.1.93`, et Linux ne lui remet pas les messages envoyés à `192.168.1.255`. Avec le `/24`, il ouvre aussi l'écoute du broadcast, et YABE le trouve.
- **Éco plutôt que hors-gel** : en tertiaire, la nuit et le week-end passent en réduit (éco) ; le hors-gel est réservé aux longues absences. Pour une chambre occupée tous les jours, un repli en hors-gel (≈ 7 °C) gèle l'occupant pour rien, alors que l'éco (≈ confort − 3,5 °C) protège sans gaspiller.
- **Renvoi périodique** : au premier lancement, l'automate a démarré avant que Zigbee2MQTT écoute. Son unique ordre est parti dans le vide, et le radiateur est resté en confort. Renvoyer le même mode toutes les minutes ne change rien pour le radiateur, mais couvre un redémarrage de Zigbee2MQTT, du mini PC ou une coupure du module.

**Testé** le 24 décembre :
- `mosquitto_sub` sur `…/set` : l'automate envoie `{"pilot_wire_mode": "eco"}`, le NodOn confirme `"pilot_wire_mode":"eco"` et sa puissance passe de **1 386 W à 0 W**. L'écran du radiateur affiche toujours sa consigne de confort, puisque le fil pilote n'y est pas affiché ;
- après le correctif, l'ordre repasse toutes les 60 s ;
- node-01 vers edge-01 : `temperature`, `humidity`, `pressure`, `co2`, `presence`, `relay` et `mode-radiateur` arrivent en base dans la minute ;
- `ss -ulpn` montre l'écoute sur `.93` puis aussi sur `.255` avec le `/24` ; YABE (depuis un PC de la maison) trouve l'appareil 103 avec tous ses objets.

**Écarté** :
- **Ethernet** : pas de prise réseau dans la chambre.
- **Clés Wi-Fi à puce Realtek ou inconnue** (TP-Link Archer TX20U Nano, UGREEN AX1800) : pilotes à installer à la main, qui cassent souvent après une mise à jour du noyau.
- **Garder le compose hors du dépôt** (dossier `~/edge`) : l'ingest et l'automate se construisent depuis le dépôt, et TimescaleDB a besoin des scripts `sql/`.
- **Attendre que Zigbee2MQTT annonce `online`** avant d'envoyer l'ordre : plus élégant, mais ne couvre pas une coupure du module ; le renvoi périodique couvre tous les cas avec trois lignes.

**Conséquences** :
- La chambre a un **historique continu depuis le 24 décembre** sur edge-01 (les anciennes données du fixe et du portable restent où elles sont).
- **Sécurité à reprendre** : mosquitto accepte les connexions anonymes et l'interface de Zigbee2MQTT (`:8080`) n'a pas de mot de passe. N'importe quel appareil du Wi-Fi peut publier un ordre ou appairer un module. C'est acceptable à la maison pour l'instant, à durcir (`allow_anonymous false`, `frontend: auth_token`).
- **Image `zigbee2mqtt` sans version** : un redémarrage peut télécharger une nouvelle version. À figer.
- **Mêmes noms de service** que la stack de dev du portable : lancer le compose edge sur le portable arrête ou mélange les conteneurs de dev. On ne le lance que sur edge-01.
- **Passerelle Modbus** (XY-MD02, PZEM-016) à ajouter sur edge-01 avec son propre chemin `/dev/serial/by-id/…`, jamais `/dev/ttyUSB0` (déjà pris dans le conteneur Zigbee2MQTT).
- Le Wi-Fi devient un point de faiblesse : si edge-01 perd le réseau, la régulation continue en local, mais plus personne ne le voit.

## 2026-12-24 : un seul agent pour tout le bâtiment, qui pilote le mode du radiateur réel

**Contexte** : l'agent du 19 décembre ne connaissait que le bureau simulé. Il écrivait une consigne en °C, à une adresse BACnet et sur un objet écrits en dur. La chambre est réelle et son radiateur a un fil pilote : il ne reçoit pas de température, mais un mode (confort, éco, hors-gel, arrêt), via l'objet `multi-state-output,1` de l'automate 103 sur edge-01. Le but de la phase 2 est que l'agent pilote ce vrai radiateur, toujours avec une validation humaine.

**Décision** : **un seul agent**, dont le code accepte n'importe quelle pièce, et dont le déploiement choisit les pièces qu'il gère.
- **Code multi-pièces** : les outils reçoivent `space_id`. `ecrire_bacnet(adresse, objet, valeur)` est générique. `COMMANDES_AGENT` associe chaque pièce à son automate et à son objet de commande, et `rendre_la_main` vaut pour toutes les pièces (`liberer(space_id)` écrit `Null` à la priorité 12).
- **Un outil par geste** : `proposer_consigne` (°C, 17 à 22, bureau) et `proposer_mode` (chambre) restent séparés. Le modèle envoie un **mot** (`"enum": ["confort", "eco", "hors-gel"]`), que `MODES_AGENT` traduit en numéro BACnet ; l'automate le retraduit pour Zigbee2MQTT (`MODES_Z2M`). **Jamais « arrêt »** pour l'agent : garde-fou en Python dans `valider_mode`.
- **Priorité 12**, comme pour le bureau. L'automate garde son repli en éco.
- **Dérogation temporisée dans l'automate de la chambre** (`surveiller_derogation`) : la case 12 du mode est vidée après 30 min d'absence, **sauf la nuit** (22 h 30 - 7 h).
- **L'agent voit la chambre** : l'automate publie le mode sur `bt/home/r1-chambre-03/mode-radiateur` (bornes de l'ingest `[1, 4]`), et `model/chambre-gtb.ttl` ajoute la présence (`Occupancy_Sensor`), le relais (`Relay_Command`) et le mode (`Mode_Command`) au modèle Brick. L'API charge ce fichier en plus de `chambre.ttl`.
- **Battement de cœur** : les points d'état (mode, présence, relais) sont republiés toutes les 60 s, en plus de chaque changement (automate pour le mode, `interval` + `mqtt.publish` dans ESPHome pour la présence et le relais).
- **Règles par type de pièce** : `hors_bande` et `chauffe_trop_chaud` seulement si la pièce a une consigne ; nouvelle règle `confort_piece_vide` (confort, personne, hors nuit) pour la chambre.
- **Pièces choisies au déploiement** : variable `PIECES` (sur edge-01, `r1-chambre-03`). `SYSTEME` est construit à partir de `DESCRIPTIONS_PIECES`, et `ROUTINE` liste les pièces de `PIECES`.
- **L'agent tourne sur edge-01**, service `agent` de `docker-compose.edge.yml` en `network_mode: host` : automate à `192.168.1.93:47808`, BACnet de l'agent sur `192.168.1.93/24:47809`, API sur `localhost:8000`, Haiku toutes les 30 min, validation sur le téléphone par ntfy.

**Pourquoi** :
- **Un agent central** : ajouter une pièce doit coûter une ligne dans `COMMANDES_AGENT` et un paragraphe dans `DESCRIPTIONS_PIECES`, pas une réécriture. C'est la logique du projet depuis la phase 0 (topics, ingest, Brick, API acceptent déjà d'autres pièces).
- **Le déploiement décide** : sur edge-01, l'agent ne peut pas joindre l'automate du bureau (son BACnet n'est pas exposé hors du VPS), et le faire tourner sur une pièce simulée coûte des tokens pour rien. Le bureau reste un banc d'essai, lancé sur le portable avec `PIECES=r0-bureau-01`.
- **Un mot plutôt qu'un code** : un modèle se trompe moins sur « confort » que sur « 1 », et l'`enum` l'empêche d'inventer un autre mot.
- **Pas d'arrêt** : en hiver, arrêter le chauffage d'une chambre est le seul ordre qui peut faire du tort. Le hors-gel suffit pour une longue absence.
- **Pas de dérogation la nuit** : le radar ne détecte pas une personne immobile au lit ; sans cette exception, l'automate couperait le confort en pleine nuit.
- **Battement de cœur** : l'API déclare un point périmé après 120 s sans valeur. Un état publié seulement aux changements paraîtrait périmé toute la journée, et l'agent refuserait de conclure. Avec un battement, le silence veut vraiment dire « panne ».
- **Bornes de l'ingest `[1, 4]`, pas `[1, 3]`** : les bornes rejettent les valeurs impossibles, pas les valeurs interdites à l'agent. Un vrai arrêt (posé à la main depuis YABE) doit être enregistré, sinon la base mentirait.
- **`chambre-gtb.ttl` à part** : `chambre.ttl` est généré depuis l'IFC par `ifc_vers_brick.py`, et une modification à la main disparaîtrait à la prochaine génération. RDF fusionne les deux fichiers dans le même graphe.
- **`network_mode: host` pour l'agent** : l'automate est déjà en réseau host, donc il n'a pas de nom de service Docker. Une écriture BACnet est confirmée : l'automate répond à l'adresse de l'agent, qui doit donc avoir sa propre adresse IP et son propre port sur la vraie carte réseau.

**Testé** :
- Au bureau, en `127.0.0.1` : `ecrire_mode("confort")` → `{"pilot_wire_mode": "comfort"}` ; `"arret"` → `ValueError`, rien publié ; `proposer_mode` refusé sur le téléphone → rien, accepté → `frost_protection`. Dérogation à 60 s : confort puis retour en éco. `rendre_la_main` : chambre libérée, pièce inconnue refusée proprement (`KeyError` attrapée et renvoyée au modèle).
- Le 24 décembre sur edge-01, avec le vrai radiateur : « Je rentre dans ma chambre dans 20 minutes et il fait froid » → l'agent lit l'état, l'historique et les règles, propose confort avec une raison chiffrée, validation sur le téléphone, ordre appliqué. La routine suivante conclut « tout est normal » et ne rend pas la main.

**Écarté** :
- **Un outil unique pour la consigne et le mode** : schéma ambigu (`2` = 2 °C ou éco ?) et un `if` de plus dans chaque garde-fou.
- **Importer `est_la_nuit` depuis `appareil.py`** : importer un fichier exécute tout son code, donc ça aurait démarré un second automate dans l'agent. La fonction est recopiée (trois lignes).
- **Laisser l'agent rendre la main lui-même** : il n'a aucune mémoire d'un appel à l'autre. L'automate, qui tourne en permanence, s'en charge.

**Conséquences** :
- **L'agent ne sait pas ce qu'il a fait lui-même** : à la routine qui suit sa proposition, il voit le confort sans savoir s'il vient de lui. Prochaine étape envisagée : un outil `lire_journal`.
- Deux validations peuvent arriver en même temps (routine + demande à la main) sur le même topic de réponse ntfy : lire le texte avant d'accepter.
- Le service `agent` du VPS doit recevoir `PIECES: r0-bureau-01` s'il est relancé (sinon il prendrait la chambre par défaut).
- Coût : Haiku, une routine toutes les 30 min, à mesurer sur quelques jours.

## 2026-12-24 : capteurs Modbus sur edge-01 et consommation réelle du radiateur

**Contexte** : la chambre tourne sur edge-01, mais les deux capteurs Modbus (XY-MD02 et PZEM-016) étaient encore reliés au PC fixe, qui n'est pas allumé en permanence. Et on commandait le radiateur sans savoir ce qu'il consommait, alors que le NodOn SIN-4-FP-21 mesure sa puissance (W) et son énergie (kWh) et les publie dans le JSON de `zigbee2mqtt/r1-chambre-03-radiateur`, que l'ingest n'écoute pas.

**Décision** :
- **Passerelle Modbus sur edge-01** : service `passerelle-modbus` dans `docker-compose.edge.yml`, même code que sur le PC fixe. Le port est donné par son chemin stable, `/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A5069RR4-if00-port0`.
- **Le PZEM-016 mesure maintenant la prise du bureau** (mini PC, portable, PC fixe, écran) au lieu d'une lampe de test. Ses points gardent leurs noms (`power`, `energy`…).
- **L'automate de la chambre traduit les mesures du NodOn** : `traduire_radiateur`, dans `bacnet/appareil.py`, republie `bt/home/r1-chambre-03/power-radiateur` (W) et `energy-radiateur` (Wh, kWh × 1000).
- **Les deux points existent partout** : bornes et unités de l'ingest, objets BACnet `analog-input,13` et `14`, modèle Brick (`Active_Power_Sensor` et `Electric_Energy_Sensor`, points de `radiateur-01` dans `chambre-gtb.ttl`), API et description donnée à l'agent.

**Pourquoi** :
- **Chemin `by-id`** : Linux numérote `ttyUSB0`, `ttyUSB1` dans l'ordre de détection. Après un redémarrage, la passerelle pourrait ouvrir la clé Zigbee. Le chemin `by-id` suit la clé elle-même.
- **L'automate comme traducteur** : il parle déjà au radiateur par Zigbee2MQTT. L'ingest garde une seule convention (`bt/<bâtiment>/<pièce>/<point>`, une valeur par topic) et n'a pas à connaître Zigbee. Comme l'automate est abonné à `bt/home/r1-chambre-03/+`, il reçoit ses propres publications : deux lignes dans `POINTS` suffisent pour remplir les objets BACnet.
- **Noms à part** (`-radiateur`) : `power` et `energy` appartiennent déjà au PZEM. Les partager mélangerait deux appareils dans la même série.
- **Énergie en Wh** : c'est déjà l'unité du point `energy` du PZEM.

**Testé** le 24 décembre :
- les 8 points Modbus arrivent sur le broker d'edge-01 ;
- le NodOn passe de 1 402 W à 0 W en 10 secondes en restant en confort ;
- l'API renvoie les 17 points de la chambre, tous à `perimee: false`.

**Écarté** :
- **`/dev/ttyUSB0`** : c'est aujourd'hui la clé Zigbee.
- **Abonner l'ingest à `zigbee2mqtt/#`** : il devrait comprendre le format de chaque appareil Zigbee.
- **Écrire les points du radiateur dans `chambre.ttl`** : ce fichier est généré depuis l'IFC, l'ajout disparaîtrait à la prochaine génération.

**Conséquences** :
- **Pour une consommation, utiliser le compteur, pas la puissance** : la puissance alterne entre 0 et environ 1 400 W, y compris en éco, et les messages n'arrivent pas à intervalle régulier. Une moyenne de `power-radiateur` serait donc trompeuse. La bonne méthode est `energy-radiateur` à la fin moins au début, avec une précision de 100 Wh (0,1 kWh, le pas du NodOn).
- **`perimee` est moins fiable pour ces deux points** : Zigbee2MQTT republie le dernier état connu du module, par exemple après l'ordre envoyé toutes les 60 s par l'automate. Une valeur fraîche ne prouve donc pas à elle seule que le NodOn vient de mesurer. À surveiller plus tard avec la fonction `availability` de Zigbee2MQTT.
- **L'historique de `power` et `energy` change de sens** : la lampe avant, le bureau depuis le 24 décembre. Le compteur `energy` du PZEM n'a pas été remis à zéro.
- **`temperature-xymd02` est mesurée à côté des PC**, node-01 est à l'autre bout de la pièce : 1,8 °C d'écart constaté. La référence de la pièce reste `temperature`.
- **`/dev` entier est monté dans la passerelle**, avec accès à tous les ports série USB (`c 188:* rmw`), donc aussi à la clé Zigbee. C'est le prix pour retrouver l'adaptateur s'il est débranché puis rebranché.

## 2026-12-27 : l'agent enquête, Python détecte et calcule

**Contexte** : l'agent relisait la chambre toutes les 30 minutes pour conclure presque toujours « tout est normal ». Une règle en Python fait ce travail mieux et gratuitement. L'agent n'est utile que pour ce que le code ne sait pas faire : chercher la **cause** d'un écart en croisant consommation, météo, présence, CO2, modes et historique des décisions. Objectif : économiser du chauffage sans perdre en confort.

**Décision** :
- **Trois rôles** : Python détecte et calcule, le modèle cherche la cause et propose, l'automate BACnet agit.
- **Le modèle n'est appelé que si besoin** : `un_tour` applique les règles toutes les 30 minutes et n'ouvre une enquête que pour une alerte **nouvelle**. Règle ajoutée : `capteur_muet` (aucune mesure depuis 15 minutes).
- **Questions depuis le téléphone** : l'agent lit le topic ntfy `<topic>-question` toutes les 10 secondes et répond dans le topic habituel. Un topic par sens de circulation.
- **Une mémoire** : le journal garde les propositions, les décisions (`acceptee`, `refusee`, ou `delai` sans réponse) et les notes de l'occupant. L'agent peut relire le journal ; **les notes, elles, sont jointes à chaque question**.
- **Bilan calculé par l'API** : `GET /spaces/{id}/bilan` renvoie pour une période la consommation, les heures par mode, la présence, la température et le CO2 au début et à la fin. L'agent y ajoute la météo extérieure (Open-Meteo). Outils `bilan_periode` et `comparer_conso`.
- **Modèle : Claude Haiku 5.5** en service. Le coût de chaque question s'affiche dans les logs.

**Pourquoi** :
- **Une meilleure donnée avant un modèle plus cher.** Trois fois, Haiku s'est trompé ou n'a pas vu la cause parce que l'information n'était pas sous ses yeux : la météo, le CO2, puis les notes. Chaque fois, la lui donner a suffi.
- **Un outil disponible n'est pas un outil utilisé** : Haiku a affirmé que le journal ne précisait rien, sans l'avoir ouvert. D'où les notes jointes d'office.

**Testé** du 25 au 27 décembre, sur des situations réelles à cause connue :

| Situation | Haiku 5.5 | Sonnet 5.6 | Opus 5.5 |
|---|---|---|---|
| node-01 débranché | trouvé | non testé | non testé |
| Fenêtre ouverte, sans le CO2 dans le bilan | raté (1 essai) | trouvé, confiance faible | raté |
| Fenêtre ouverte, avec le CO2 dans le bilan | trouvé (3 sur 3) | trouvé | trouvé |
| Question piège : expliquer une hausse qui n'existe pas | déjoué (3 sur 3) | déjoué | déjoué |
| Mode enregistré faux, sans les notes jointes | raté (2 essais) | non testé | non testé |
| Mode enregistré faux, avec les notes jointes | trouvé (3 sur 3) | non testé | non testé |
| Coût d'une enquête | 0,002 à 0,006 $ | 0,06 à 0,07 $ | 0,14 à 0,18 $ |

**Écarté** :
- **Appeler le modèle toutes les 30 minutes** : 48 appels par jour pour ne rien dire.
- **Un modèle plus cher par défaut** : environ 20 à 60 fois le prix, sans meilleur résultat une fois les données dans le bilan.
- **Laisser le modèle faire les calculs** : il soustrayait des moyennes de compteur et mélangeait UTC et heure de Paris.

**Conséquences** :
- **Le radiateur ignorait les ordres éco et confort jusqu'au 25 décembre à 23 h 16.** Il n'était pas en mode PROG avec pilotage externe et suivait son bouton. Les modes enregistrés avant cette date ne décrivent donc pas ce qu'il faisait, et les comparaisons éco / confort antérieures ne valent rien. Un ordre envoyé n'est pas un ordre exécuté : une règle « ordre non exécuté » reste à écrire.
- **Aucune économie n'est encore démontrée** : une nuit en éco consomme 0 Wh, mais la relance qui suit doit être comptée. Il faut comparer des journées entières à confort égal.
- **Les essais sont peu nombreux**, et les descriptions d'outils ont été améliorées après les échecs : ce tableau n'est pas une mesure indépendante.
- **Le CO2 prouve un renouvellement d'air, pas une fenêtre** : une porte ouverte ou un départ le font baisser aussi.
- **Une note fausse trompe l'agent à chaque question** : la plus récente l'emporte, il faut donc corriger par une nouvelle note.
- **ntfy.sh est un service public** : le nom du topic est la seule protection.

## 2026-12-27 : repérer un ordre non exécuté et un radar muet

**Contexte** : deux défauts passaient inaperçus. Jusqu'au 25 décembre, le radiateur ignorait l'ordre éco sans qu'aucune alerte ne le dise. Et si node-01 s'éteignait pendant une présence, l'automate de la chambre gardait « présent » indéfiniment : en journée, un ordre confort de l'agent n'aurait plus été levé.

**Décision** :
- **Règle `ordre_non_execute`** dans `verifier_regles` (agent) : alerte si le mode est éco, que `power-radiateur` dépasse 50 W et que `temperature` dépasse 18,5 °C.
- **Chien de garde du radar** dans `bacnet/appareil.py` (`surveiller_radar`) : sans message de présence pendant 300 s, l'automate passe `binary-input,1` à `inactive`. La levée de l'ordre de l'agent suit alors son délai habituel (30 minutes d'absence, hors nuit).

**Pourquoi** :
- **Mode, puissance et température ensemble** : un radiateur en éco a le droit de chauffer dans une pièce froide. Seule la combinaison des trois révèle l'anomalie.
- **18,5 °C et non 17,5** : node-01 semble lire environ 1,7 °C de plus que la sonde du radiateur (20,7 °C pour une consigne confort de 19). L'éco à 15,5 °C se stabilise donc vers 17,2 °C sur node-01. À 17,5, la règle aurait sonné sans défaut.
- **300 s** : node-01 répète la présence toutes les 60 s. Il faut environ 5 messages manqués pour conclure à une panne.
- **Pièce déclarée vide en cas de doute** : un occupant qui a froid le signale, une pièce vide chauffée ne se plaint pas.

**Testé** le 27 décembre sur edge-01 :
- radiateur sorti du mode PROG et réglé à 23 °C avec un ordre éco : règle muette sous 18,5 °C, alerte à 18,6 °C, cause trouvée par l'agent ;
- node-01 débranché : présence levée après 301 s, puis de nouveau `active` une fois rebranché, sans redémarrer l'automate (lecture BACnet).

**Conséquences** :
- **Le bouton du radiateur décale aussi l'éco** : l'éco vaut la consigne confort moins 3,5 °C. Le réglage n'est pas mesuré.
- **La règle lit une puissance instantanée** : comme le radiateur chauffe par impulsions, elle peut tomber sur une pause et n'alerter qu'à un passage suivant.
- **La nuit (22 h 30 à 7 h), le chien de garde ne change rien au chauffage** : la chambre est considérée occupée de toute façon.

## 2026-12-27 : prévoir avec la mémoire, détecter avec la baseline

**Contexte** : l'agent doit savoir ce qu'un bâtiment aurait dû consommer pour juger un écart. La chambre n'a un historique continu que depuis le 24 décembre. L'étude porte donc sur un immeuble de bureaux anglais du Building Data Genome 2 (`Robin_office_Sammie`), chauffé à l'électricité, avec 2016 pour apprendre et 2017 pour tester.

**Décision** :
- **Capteur figé** (`jours_figes`, `analyse/bdg2.py`) : un jour dont les 24 mesures horaires sont identiques est retiré des calculs. La règle remplace deux valeurs écrites en dur.
- **Deux modèles, deux rôles** : la baseline (degrés-jours et jour ouvré) sert à détecter une dérive. Le modèle avec mémoire (les mêmes indices, plus la veille et le même jour de la semaine précédente) sert à prévoir demain.
- **L'agent reçoit l'attendu et l'écart** (`analyse/enquete.py`), calculés par Python, en plus de la consommation brute.

**Pourquoi** : une prévision n'a de valeur que si elle bat une copie du passé. Erreur moyenne sur 2017, pour une consommation moyenne de 1 985 kWh par jour :

| Prévision | Erreur (kWh/jour) |
|---|---|
| Baseline (météo et type de jour) | 214,5 |
| Copie de la veille | 180,3 |
| Copie de la semaine précédente | 160,9 |
| **Modèle avec mémoire** | **130,9** |

Le modèle avec mémoire s'habitue à une dérive. En septembre 2017, Sammie passe à environ 500 kWh par jour sous l'attendu : son écart revient près de zéro en une dizaine de jours, alors que la baseline le signale encore. Prévoir et détecter demandent donc deux modèles.

**Test de l'agent** (Haiku 5.5, un essai par cas, période signalée sans la cause) :

| Période | Réponse |
|---|---|
| Mars-avril 2016, compteur figé | Panne de mesure, avec les bonnes dates. Il signale aussi un blocage en janvier. |
| Fin décembre 2016, fermeture de Noël | Exception, fermeture probable, retour le 3 janvier |
| Septembre 2017, sans l'attendu | Exception, mais retour à la normale daté à tort du 9 octobre |
| Septembre 2017, avec l'attendu | Exception, retour progressif jusqu'en décembre, cause inconnue |

En octobre, la consommation brute ressemblait à celle d'août alors qu'il faisait plus froid. Sans l'attendu, l'agent ne pouvait pas le voir.

**Écarté** :
- **Un seul modèle pour tout** : le plus précis est aussi celui qui cache les dérives.
- **Repérer les jours figés à l'œil** : 59 jours trouvés, contre 68 avec la règle.
- **Un réseau de neurones** : le modèle linéaire bat déjà la copie du passé.

**Conséquences** :
- **La règle raisonne par journée complète** : un blocage commencé à 13 h n'est pas vu ce jour-là. Pour la chambre, il faudra compter en heures.
- **La météo du lendemain est ici la météo mesurée.** En service, ce sera une prévision, donc l'erreur sera sans doute plus grande.
- **La baseline connaît déjà la fermeture de Noël** : le test de cette période a été fait sans l'attendu, pour ne pas donner la réponse à l'agent.
- **Un essai par cas ne mesure pas une fiabilité**, et la description de l'outil a été complétée après l'échec de septembre.
- **La cause de la baisse de septembre 2017 reste inconnue.**
