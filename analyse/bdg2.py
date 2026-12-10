import pandas as pd
import matplotlib.pyplot as plt

def charger_csv(chemin):
    return pd.read_csv(chemin, index_col="timestamp", parse_dates=True)


def taux_manquant(df):
    return df.isna().sum() / len(df)

def par_jour(serie):
    return serie.resample("D").sum()

def temperature_jour(meteo, site):
    du_site = meteo[meteo["site_id"] == site]
    return du_site["airTemperature"].resample("D").mean()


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
    for valeur in [2108.7792, 1714.6296]:
        figes = jour[jour["conso"] == valeur]
        print(valeur, figes.index.min(), figes.index.max())
    