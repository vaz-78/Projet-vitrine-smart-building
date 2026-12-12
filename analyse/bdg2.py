import pandas as pd
import matplotlib.pyplot as plt
from sklearn.linear_model import LinearRegression

def charger_csv(chemin):
    return pd.read_csv(chemin, index_col="timestamp", parse_dates=True)


def taux_manquant(df):
    return df.isna().sum() / len(df)

def par_jour(serie):
    return serie.resample("D").sum()

def temperature_jour(meteo, site):
    du_site = meteo[meteo["site_id"] == site]
    return du_site["airTemperature"].resample("D").mean()

def nettoyer(df, valeurs_figees):
    return df[~df["conso"].isin(valeurs_figees)]

def ajouter_type_jour(df):
    df["ouvre"] = df.index.dayofweek < 5
    return df

def decouper(df, annee_apprentissage, annee_test):
    return df.loc[annee_apprentissage], df.loc[annee_test]


def erreur_moyenne(reel, prevu):
    return (reel - prevu).abs().mean()


def entrainer(df):
    modele = LinearRegression()
    modele.fit(df[["temp", "ouvre"]], df["conso"])
    return modele


if __name__ == "__main__":
    elec = charger_csv("donnees/electricity_cleaned.csv")
    meteo = charger_csv("donnees/weather.csv")
    #print(elec.shape)
    #print(elec.iloc[:3, :3])
    bureaux = elec.filter(like="_office_")
    #print(bureaux.shape)
    #print(taux_manquant(bureaux).sort_values().head(10))
    sammie = bureaux["Robin_office_Sammie"]
    sammie_jour = par_jour(sammie)
    temp_jour = temperature_jour(meteo, "Robin")
    #print(sammie_jour)
    #print(sammie_jour.head())
    jour = pd.DataFrame({"conso": sammie_jour, "temp": temp_jour})
    #print(jour)
    #jour.plot.scatter(x="temp", y="conso")
    #plt.show()
    #print(jour["conso"].value_counts().head())
    #for valeur in [2108.7792, 1714.6296]:
        #figes = jour[jour["conso"] == valeur]
        #print(valeur, figes.index.min(), figes.index.max())
    propre = nettoyer(jour, [2108.7792, 1714.6296])
    #print(len(propre))
    propre = ajouter_type_jour(propre)
    #print(propre.head(7))
    apprend, teste = decouper(propre, "2016", "2017")
    #print(len(apprend), len(teste))
    prevu_naif = apprend["conso"].mean()
    #print(prevu_naif)
    #print(erreur_moyenne(teste["conso"], prevu_naif))
    modele = entrainer(apprend)
    #print(modele.coef_, modele.intercept_)
    prevu = modele.predict(teste[["temp", "ouvre"]])
    #print(erreur_moyenne(teste["conso"], prevu))
    for pente in [-40, -30, -27, -20, -10]:
        prevu_essai = 1891 + 550 * apprend["ouvre"] + pente * apprend["temp"]
        print(pente, erreur_moyenne(apprend["conso"], prevu_essai))



    