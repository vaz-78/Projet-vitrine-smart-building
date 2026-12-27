import pandas as pd
import matplotlib.pyplot as plt
from sklearn.linear_model import LinearRegression

FERMETURES = pd.date_range("2016-12-24", "2017-01-02").append(pd.date_range("2017-12-24", "2017-12-31"))


def charger_csv(chemin):
    return pd.read_csv(chemin, index_col="timestamp", parse_dates=True)


def taux_manquant(df):
    return df.isna().sum() / len(df)


def par_jour(serie):
    return serie.resample("D").sum()


def temperature_jour(meteo, site):
    du_site = meteo[meteo["site_id"] == site]
    return du_site["airTemperature"].resample("D").mean()



def decouper(df, annee_apprentissage, annee_test):
    return df.loc[annee_apprentissage], df.loc[annee_test]


def erreur_moyenne(reel, prevu):
    return (reel - prevu).abs().mean()



def ajouter_residus(df, modele):
    df["attendu"] = modele.predict(df[["dju", "ouvre"]])
    df["residu"] = df["conso"] - df["attendu"]
    return df


def ajouter_type_jour(df):
    semaine = df.index.day_of_week < 5
    ferie = df.index.isin(FERMETURES)
    df["ouvre"] = semaine & ~ferie
    return df


def ajouter_degres_jours(df, base):
    df["dju"] = (base - df["temp"]).clip(lower=0)
    return df

def alertes(df, seuil, nb_jours):
    hors_seuil = df["residu"].abs() > seuil
    return df[hors_seuil.rolling(nb_jours).sum() == nb_jours]

def jours_figes(serie):
    nb_valeurs = serie.resample("D").nunique()
    return nb_valeurs == 1     # True si le jour est figé


def nettoyer(df, figes):
    return df[~figes]      # garder les jours non figés

def ajouter_passe(df, nb_jours):
    df[f"j{nb_jours}"] = df["conso"].shift(nb_jours, freq="D")
    return df

def entrainer(df, colonnes):
    modele = LinearRegression()
    modele.fit(df[colonnes], df["conso"])
    return modele


if __name__ == "__main__":
    # Données : conso électrique et météo du Building Data Genome 2
    elec = charger_csv("donnees/electricity_cleaned.csv")
    meteo = charger_csv("donnees/weather.csv")

    # Bâtiment étudié : un bureau de Londres chauffé à l'électricité
    bureaux = elec.filter(like="_office_")
    sammie = bureaux["Robin_office_Sammie"]
    sammie_jour = par_jour(sammie)
    temp_jour = temperature_jour(meteo, "Robin")
    jour = pd.DataFrame({"conso": sammie_jour, "temp": temp_jour})

    # Préparation : jours figés retirés, jours ouvrés, degrés-jours
    figes = jours_figes(sammie)
    #print(figes.sum())
    #print(figes[figes].index)
    propre = nettoyer(jour, figes)
    propre = ajouter_type_jour(propre)
    propre = ajouter_degres_jours(propre, 15.5)
    propre = ajouter_passe(propre, 1)     # la veille
    propre = ajouter_passe(propre, 7)     # le même jour, la semaine d'avant
    apprend, teste = decouper(propre, "2016", "2017")

    # Baseline : prévision naïve puis régression
    prevu_naif = apprend["conso"].mean()
    modele = entrainer(apprend, ["dju", "ouvre"])
    prevu = modele.predict(teste[["dju", "ouvre"]])
    print("baseline", erreur_moyenne(teste["conso"], prevu))
    print("veille", erreur_moyenne(teste["conso"], teste["j1"]))
    print("semaine", erreur_moyenne(teste["conso"], teste["j7"]))
    INDICES = ["dju", "ouvre", "j1", "j7"]
    complet = apprend.dropna()
    modele_memoire = entrainer(complet, INDICES)
    prevu_memoire = modele_memoire.predict(teste[INDICES])
    print("memoire", erreur_moyenne(teste["conso"], prevu_memoire))
    print(modele_memoire.coef_)
    #print(modele.coef_, modele.intercept_)
    #print(erreur_moyenne(teste["conso"], prevu_naif), erreur_moyenne(teste["conso"], prevu))

    # Anomalies : résidus de 2017 au-delà de 2 fois l'erreur normale de 2016
    apprend = ajouter_residus(apprend, modele)
    teste = ajouter_residus(teste, modele)
    seuil = 2 * apprend["residu"].abs().mean()
    anomalies = teste[teste["residu"].abs() > seuil]
    #print(seuil, len(anomalies))
    teste["residu"].plot()
    plt.axhline(0, color="black")
    plt.axhline(-seuil, color="red")
    plt.axhline(seuil, color="green")
    #plt.show()

    # Alerte : si la valeur dépasse la conso sur 3j consécutif -> Alertes
    alerte = alertes(teste, seuil, 3)
    #print(len(alerte))
    #print(alerte.index.min(), alerte.index.max())
    #print(alerte.index)
