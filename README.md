# Station météo

Écran météo permanent sur Raspberry Pi : températures intérieure et extérieure
mesurées par des capteurs Zigbee, et prévisions sur sept jours. L'affichage
tourne en kiosque sur un écran tactile de 8 pouces.

![Écran de la station](docs/apercu.png)

## Fonctionnalités

- Température, humidité, batterie et signal de deux capteurs Zigbee, en temps réel.
- Météo actuelle et deux périodes à venir, qui défilent selon l'heure.
- Prévisions de J+1 à J+7 par tranche (matin, après-midi, nuit).
- Détail horaire d'un jour au toucher : courbe de température et probabilité de pluie.
- Réglages à l'écran : luminosité, thème, taille du texte, veille programmée,
  redémarrage.
- Depuis le réseau local, l'interface se consulte seulement : réglages,
  redémarrage et arrêt ne sont acceptés que depuis l'écran de la station.

## Matériel

| Élément | Rôle |
|---|---|
| Raspberry Pi 4 | serveur et affichage |
| Écran Waveshare 8" HDMI tactile | affichage en kiosque |
| Clé Zigbee USB | réception des capteurs |
| 2 capteurs SONOFF SNZB-02WD | température et humidité |

## Architecture

```
capteurs Zigbee ─► Zigbee2MQTT ─► Mosquitto (MQTT) ─┐
                                                     ├─► app.py (Flask) ─► index.html (Chromium kiosque)
API Open-Meteo (toutes les 15 min) ─────────────────┘
```

## Stack

Python, Flask, paho-mqtt, Zigbee2MQTT, Mosquitto, HTML/CSS/JS sans framework.

## Installation

Sur un Raspberry Pi OS à jour :

```bash
scp -r ./stationmeteo pi@meteo.local:/home/pi/
ssh pi@meteo.local
cd /home/pi/stationmeteo
chmod +x setup.sh && ./setup.sh
```

`setup.sh` installe Mosquitto, Zigbee2MQTT, l'application et le démarrage en
kiosque. Les coordonnées GPS et les noms des capteurs se règlent dans la
section `CONFIG` de `app.py`.

## Documentation

[docs/GUIDE.md](docs/GUIDE.md) : appairage des capteurs, commandes utiles, API,
dépannage.
