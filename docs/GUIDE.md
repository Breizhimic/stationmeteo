# Meteo Display

Affichage météo temps réel sur Raspberry Pi 4 + Waveshare 8" HDMI.
Données locales via SONOFF SNZB-02WD (ZigBee) + prévisions Open-Meteo.

---

## Matériel requis

| Article | Rôle |
|---------|------|
| Raspberry Pi 4 Model B 4GB | Cerveau du projet |
| Waveshare 8" HDMI Capacitive | Écran tactile |
| SONOFF ZigBee 3.0 USB Dongle Plus | Récepteur ZigBee |
| SONOFF SNZB-02WD × 2 | Capteurs temp/hygro |
| Carte Micro SD 32GB | OS + fichiers |

---

## Installation

### Étape 1 — Préparer la carte SD

1. Télécharge **Raspberry Pi Imager** : https://www.raspberrypi.com/software/
2. Choisis **Raspberry Pi OS (64-bit)** avec bureau
3. Dans les paramètres avancés () :
   -  Active SSH
   -  Configure le WiFi (SSID + mot de passe)
   -  Configure le nom d'hôte : `meteo`
   -  Configure l'utilisateur : `pi` + ton mot de passe
4. Flash la carte SD
5. Insère dans le Raspberry Pi

### Étape 2 — Premier démarrage

Branche l'écran (HDMI + USB touch) et l'alimentation.
Attends 1-2 minutes que le Pi démarre.

Depuis ton PC, connecte-toi en SSH :
```bash
ssh pi@meteo.local
# ou si ça ne marche pas :
ssh pi@[IP_DU_PI]
```

### Étape 3 — Copier les fichiers

Depuis ton PC, copie le dossier du projet :
```bash
scp -r ./meteo-display pi@meteo.local:/home/pi/
```

### Étape 4 — Lancer l'installation

```bash
ssh pi@meteo.local
cd /home/pi/meteo-display
chmod +x setup.sh
./setup.sh
```

 L'installation prend environ 5-10 minutes.

### Étape 5 — Associer les capteurs ZigBee

1. Démarre Zigbee2MQTT manuellement pour tester :
```bash
sudo systemctl start zigbee2mqtt
```

2. Ouvre dans un navigateur :
```
http://meteo.local:8081
```

3. Clique sur **"Permit join (All)"**

4. Pour chaque capteur SNZB-02WD :
   - Ouvre le compartiment batterie avec l'épingle
   - Appuie **5 secondes** sur le bouton jusqu'à ce que l'écran clignote
   - Attends 10-20 secondes que le capteur apparaisse dans Zigbee2MQTT
   - Note le nom automatiquement donné (ex: `0x00158d0001234567`)

5. Tu peux renommer les capteurs dans l'interface Zigbee2MQTT :
   - Clique sur le capteur → "Rename"
   - Donne-lui un nom simple : `capteur_exterieur` et `capteur_interieur`

### Étape 6 — Configurer les noms des capteurs

```bash
nano /home/pi/meteo-display/app.py
```

Cherche cette section et modifie les noms :
```python
"sensor_ext_name": "capteur_exterieur",   # ← Ton nom exact
"sensor_int_name": "capteur_interieur",   # ← Ton nom exact
```

Sauvegarde : `Ctrl+X` → `Y` → `Entrée`

### Étape 7 — Redémarrer

```bash
sudo reboot
```

Au redémarrage :
1. Le Pi démarre
2. Mosquitto (MQTT) démarre automatiquement
3. Zigbee2MQTT démarre automatiquement
4. Flask (app.py) démarre automatiquement
5. Chromium s'ouvre en fullscreen sur http://localhost:8080

---

## Commandes utiles

### Voir les logs

```bash
# Logs de l'app Flask
sudo journalctl -u meteo-display -f

# Logs Zigbee2MQTT
sudo journalctl -u zigbee2mqtt -f

# Logs Mosquitto
sudo journalctl -u mosquitto -f
```

### Redémarrer un service

```bash
sudo systemctl restart meteo-display
sudo systemctl restart zigbee2mqtt
sudo systemctl restart mosquitto
```

### Modifier les fichiers depuis VS Code (Remote SSH)

1. Installe l'extension **Remote - SSH** dans VS Code
2. Ctrl+Shift+P → "Remote-SSH: Connect to Host"
3. Entre : `pi@meteo.local`
4. Ouvre le dossier `/home/pi/meteo-display`
5. Modifie `index.html`, `app.py`, etc. directement
6. Rafraîchis le navigateur sur l'écran → changements visibles immédiatement

### Vérifier les données des capteurs

```bash
# Écouter tous les messages MQTT en temps réel
mosquitto_sub -t "zigbee2mqtt/#" -v

# Écouter un capteur spécifique
mosquitto_sub -t "zigbee2mqtt/capteur_exterieur" -v
```

### API disponibles

```bash
# Toutes les données
curl http://localhost:8080/api/data | python3 -m json.tool

# Status du système
curl http://localhost:8080/api/status | python3 -m json.tool
```

---

## Architecture du projet

```
meteo-display/
├── app.py          ← Backend Python (Flask + MQTT + Open-Meteo)
├── index.html      ← Interface web (affiché dans Chromium)
├── setup.sh        ← Installation automatique
└── README.md       ← Ce fichier

Services système :
├── mosquitto       ← MQTT broker (intermédiaire ZigBee)
├── zigbee2mqtt     ← Traduit ZigBee → MQTT
└── meteo-display   ← Flask app (données + interface)
```

---

## Données affichées

| Donnée | Source | Rafraîchissement |
|--------|--------|-----------------|
| Temp. + Hygro extérieur | SNZB-02WD | En temps réel (ZigBee) |
| Temp. + Hygro intérieur | SNZB-02WD | En temps réel (ZigBee) |
| Batterie + Signal capteurs | SNZB-02WD | En temps réel |
| Météo actuelle + 2 périodes à venir (Matin / Après-midi / Soir, roulantes selon l'heure) | Open-Meteo | Toutes les 15 min |
| Prévisions J+1 à J+7 (tranches matin/après-midi/nuit) | Open-Meteo | Toutes les 15 min |
| Détail horaire d'un jour (courbe température + précipitations) | Open-Meteo | Au clic sur une carte |

---

## Interface

- **Page principale** : capteurs intérieur/extérieur, météo actuelle + les 2 prochaines périodes (Matin / Après-midi / Soir, qui défilent au fil de l'heure), horloge, prévisions J+1 à J+3.
- **2ᵉ page** (balayage horizontal) : prévisions J+4 à J+7.
- **Détail d'un jour** (clic sur une carte) : graphe horaire avec deux échelles — température (axe gauche, °C) et précipitations (axe droit, 0–100 %, pleine hauteur).
- **Paramètres** (roue en bas à gauche) : luminosité, thème (sombre / clair / auto), taille des textes, rafraîchissement météo, défilement des tranches, veille programmée, infos système, redémarrage / extinction. Les réglages enregistrés sont appliqués dès le démarrage.

---

## Coordonnées GPS configurées

```
Latitude  : 48.8566
Longitude : 2.3522
```

Pour modifier → `app.py` section `CONFIG`.

---

## Dépannage

**L'écran reste noir au démarrage**
→ Vérifie la config HDMI dans `/boot/firmware/config.txt`
→ La ligne `hdmi_cvt=1280 800 60 6 0 0 0` doit être présente

**Les capteurs ne remontent pas de données**
→ Ouvre `http://meteo.local:8081` et vérifie que les capteurs sont visibles
→ Vérifie les noms dans `app.py`
→ `mosquitto_sub -t "zigbee2mqtt/#" -v` pour voir les messages en direct

**Chromium ne s'ouvre pas en fullscreen**
→ Vérifie le fichier autostart : `cat ~/.config/autostart/meteo-kiosk.desktop`
→ Lance manuellement : `chromium-browser --kiosk http://localhost:8080`

**Les données météo ne s'affichent pas**
→ Vérifie la connexion Internet : `ping api.open-meteo.com`
→ `curl http://localhost:8080/api/data` pour vérifier les données

---

## Configuration rapide (`app.py`)

```python
CONFIG = {
    "latitude": 48.8566,          # ← Tes coordonnées GPS
    "longitude": 2.3522,          # ← Tes coordonnées GPS
    "mqtt_host": "localhost",        # ← Adresse MQTT (ne pas changer)
    "mqtt_port": 1883,               # ← Port MQTT (ne pas changer)
    "sensor_ext_name": "capteur_exterieur",  # ← Nom de ton capteur ext
    "sensor_int_name": "capteur_interieur",  # ← Nom de ton capteur int
    "weather_refresh": 900,          # ← 900 = toutes les 15 min
    "flask_port": 8080,              # ← Port de l'interface web
}
```
