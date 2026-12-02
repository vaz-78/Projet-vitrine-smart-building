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
