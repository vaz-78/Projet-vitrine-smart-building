# Démarrage de building-twin à l'ouverture de session Windows

# 1. Attendre que Docker réponde (ça démarre Ubuntu au passage)
do {
    Start-Sleep -Seconds 5
    wsl -d Ubuntu -e docker info *> $null
} until ($LASTEXITCODE -eq 0)

# 2. Relancer les conteneurs maintenant que le dossier du projet est accessible
wsl -d Ubuntu --cd "/mnt/c/Users/valen/Documents/Projet - Road to smart building/10-projet-vitrine/building-twin" -e docker compose restart

# 3. Rattacher la clé RS485 à WSL, et la re-rattacher si elle est débranchée
usbipd attach --wsl --busid 1-8 --auto-attach