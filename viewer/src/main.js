import './style.css'

import * as THREE from "three";
import * as OBC from "@thatopen/components";

// La boîte à outils
const components = new OBC.Components();

// Le monde : scène + rendu + caméra
const world = components.get(OBC.Worlds).create();
world.scene = new OBC.SimpleScene(components);
world.scene.setup();
world.renderer = new OBC.SimpleRenderer(components, document.querySelector('#app'));   // A : la boîte "app"
world.camera = new OBC.SimpleCamera(components);
components.init();

const fragments = components.get(OBC.FragmentsManager);
fragments.init("/worker.mjs");
world.camera.controls.addEventListener("update", () => fragments.core.update());
fragments.list.onItemSet.add(({ value: model }) => {
  model.useCamera(world.camera.three);
  world.scene.three.add(model.object);
  fragments.core.update(true);
});

const ifcLoader = components.get(OBC.IfcLoader);
await ifcLoader.setup({ autoSetWasm: false, wasm: { path: "/", absolute: true } });

async function chargerIfc(chemin) {
  const reponse = await fetch(chemin);              // 1
  const donnees = await reponse.arrayBuffer();    // des octets, pas du texte
  const octets = new Uint8Array(donnees);
  const modele = await ifcLoader.load(octets, false, "chambre");
  return modele;                                    // 2
}

const chambre = await chargerIfc("/chambre.ifc");         // 3 : l'adresse du fichier dans public/
await world.camera.controls.fitToSphere(chambre.object, true);

async function trouverEspace(modele, nom) {
  const categories = await modele.getItemsOfCategories([/IFCSPACE/]);                   // regarde dans F12 à quoi ça ressemble
  const ids = categories.IFCSPACE;                // A : la clé que tu vois dans F12
  const items = await modele.getItemsData(ids, { attributesDefault: true });
  for (const item of items) {
    if (item.Name.value === nom) {           // B
      return item._localId.value;
    }
  }
  return null;
}

const idChambre = await trouverEspace(chambre, "r1-chambre-03");   // C
console.log("id de l'espace :", idChambre);


const tous = await chambre.getItemsIdsWithGeometry();     // les ids de tous les objets visibles
await chambre.setOpacity(tous, 0.15);                     // tout devient transparent
await chambre.resetOpacity([idChambre]);                       // A : sauf l'espace  // B et C


async function lireMesures(idEspace) {
  const reponse = await fetch(`http://localhost:8000/spaces/${idEspace}`);   // A
  const donnees = await reponse.json();                                  // B
  return donnees.points;                                                   // C : la liste des mesures
}


function afficherMesures(liste) {
  const panneau = document.querySelector("#panneau");
  let texte = "<b>r1-chambre-03</b><br>";
  for (const m of liste) {
    let ligne = `${m.point} : ${m.valeur} ${m.unite}`;
    if (m.perimee) {                                   // A : le champ de l'API qui dit « trop vieille »
      ligne += ` (périmée, ${m.age_s} s)`;           // B : le champ qui donne l'âge en secondes
    }
    texte += ligne + "<br>";
}
  panneau.innerHTML = texte;
}

function couleurCo2(mesure) {
  if (mesure.perimee) {
    return "white";               // A : la couleur « je ne sais pas »
  }
  if (mesure.valeur < 1000) {    // B : le seuil du « bon air »
    return "green";
  }
  if (mesure.valeur < 1200) {
    return "orange";
  }
  return "red";                 // C
}

async function mettreAJour() {
const mesures = await lireMesures("r1-chambre-03");
const co2 = mesures.find((m) => m.point === "co2");
await afficherMesures(mesures)
await chambre.setColor([idChambre], new THREE.Color(couleurCo2(co2)));
await fragments.core.update(true);
}

mettreAJour();
setInterval(mettreAJour, 10000);
