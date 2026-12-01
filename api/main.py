from fastapi import FastAPI, HTTPException

app = FastAPI()

PIECES = {
    "r1-chambre-03": {"nom": "Chambre", "etage": "R+1"},
}

@app.get("/health")
async def sante():
    return {"status": "ok"}

@app.get("/spaces/{space_id}")
async def lire_piece(space_id: str):
    if space_id not in PIECES:
        raise HTTPException(status_code=404, detail="Pièce inconnue")
    return PIECES[space_id]