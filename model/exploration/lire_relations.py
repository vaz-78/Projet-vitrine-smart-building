import ifcopenshell
import ifcopenshell.util.element as element

modele = ifcopenshell.open("chambre.ifc")

for capteur in modele.by_type("IfcSensor"):
    piece = element.get_container(capteur)
    type_capteur = element.get_type(capteur)
    psets = element.get_psets(capteur)
    print(capteur.Name, "| dans", piece.Name, "| genre", type_capteur.PredefinedType, capteur.ObjectType)
    print(psets["Données d'identification"]["Commentaires"])
    elements = element.get_decomposition(piece)


piece = modele.by_type("IfcSpace")[0]

for objet in element.get_decomposition(piece):
    if not objet.is_a("IfcElement"):
        continue
    print(objet.is_a(), "|", objet.Name)






