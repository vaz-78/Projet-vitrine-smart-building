import os
import pandas as pd
from sqlalchemy import create_engine

MDP = os.environ["POSTGRES_PASSWORD_FASTAPI"]
URL = f"postgresql+psycopg://fastapi_reader:{MDP}@localhost:5432/building_twin"
moteur = create_engine(URL)

def charger(space, point):
    sql = (
        "SELECT ts, value FROM measurements "
        "WHERE space = %(space)s AND point = %(point)s "
        "ORDER BY ts"
    )
    df = pd.read_sql(sql, moteur,
                     params={"space": space, "point": point},
                     index_col="ts")
    return df

def trous(df, seuil):
    ecarts = df.index.to_series().diff()
    return ecarts[ecarts > pd.Timedelta(seuil)]

def regulariser(df, pas):
    return df.resample(pas).mean()

def lisser(df, fenetre):
    return df.rolling(fenetre).mean()

if __name__ == "__main__":
    co2 = charger("r0-bureau-01", "co2")
    troue = trous(co2, "2min")
    regulearise = regulariser(co2, "5min")
    lisse = lisser(co2, "30min")
    #print(co2.head())
    #print(len(co2))
    print(troue)
    #print(regulearise.head())
    #print(regulearise.tail())
    print(len(regulearise))
    print(regulearise["value"].isna().sum())
    print(co2.tail())
    print(lisse.tail()())

