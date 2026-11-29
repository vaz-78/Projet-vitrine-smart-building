import ifcopenshell

modele = ifcopenshell.open("chambre.ifc")
print("Schéma :", modele.schema)

#for etage in modele.by_type("IfcBuildingStorey"):
    #print("Étage :", etage.Name, "altitude", round(etage.Elevation, 2))

#for espace in modele.by_type("IfcSpace"):
    #print("Pièce :", espace.Name, "/", espace.LongName, "/", espace.GlobalId)

#capteurs = modele.by_type("IfcSensor")
#print("Nombre de capteurs :", len(capteurs))