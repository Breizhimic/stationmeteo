#!/bin/bash
# ═══════════════════════════════════════════════════════════════
# Meteo Display - Script d'installation automatique
# Raspberry Pi 4 + Waveshare 8" HDMI + SONOFF ZigBee
# ═══════════════════════════════════════════════════════════════

set -e
USER=$(whoami)
INSTALL_DIR="$(cd "$(dirname "$0")" && pwd)"   # dossier ou setup.sh a ete copie

echo ""
echo "╔══════════════════════════════════════╗"
echo "║     Meteo Display — Installation     ║"
echo "╚══════════════════════════════════════╝"
echo ""

# ─── 1. Mise à jour système ───────────────────────────────────
echo "📦 [1/7] Mise à jour du système..."
sudo apt-get update -y
sudo apt-get upgrade -y

# ─── 2. Dépendances Python ───────────────────────────────────
echo "🐍 [2/7] Installation des dépendances Python..."
sudo apt-get install -y \
    python3 \
    python3-pip \
    python3-venv \
    python3-flask \
    mosquitto \
    mosquitto-clients

# Environnement virtuel Python
cd "$INSTALL_DIR"
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install flask requests "paho-mqtt>=2" psutil

echo "✅ Dépendances Python installées"

# ─── 3. Installation Zigbee2MQTT ─────────────────────────────
echo "📡 [3/7] Installation de Zigbee2MQTT..."

# Node.js (requis pour Zigbee2MQTT)
if ! command -v node &> /dev/null; then
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs
fi

# Zigbee2MQTT
sudo mkdir -p /opt/zigbee2mqtt
sudo chown -R $USER:$USER /opt/zigbee2mqtt
git clone --depth 1 https://github.com/Koenkk/zigbee2mqtt.git /opt/zigbee2mqtt
cd /opt/zigbee2mqtt
npm ci

echo "✅ Zigbee2MQTT installé"

# ─── 4. Configuration Zigbee2MQTT ────────────────────────────
echo "⚙️  [4/7] Configuration Zigbee2MQTT..."

# Trouver le dongle SONOFF automatiquement
DONGLE_PATH=$(ls /dev/serial/by-id/*sonoff* 2>/dev/null | head -n1 || ls /dev/ttyUSB0 2>/dev/null || echo "/dev/ttyUSB0")
echo "   Dongle détecté: $DONGLE_PATH"

cat > /opt/zigbee2mqtt/data/configuration.yaml << EOF
# Zigbee2MQTT Configuration
homeassistant: false
permit_join: true
mqtt:
  base_topic: zigbee2mqtt
  server: mqtt://localhost
serial:
  port: $DONGLE_PATH
frontend:
  port: 8081
advanced:
  log_level: warn
  pan_id: GENERATE
  network_key: GENERATE
EOF

echo "✅ Zigbee2MQTT configuré (dongle: $DONGLE_PATH)"

# ─── 5. Services systemd ─────────────────────────────────────
echo "🔧 [5/7] Configuration des services systemd..."

# Service Mosquitto (MQTT broker)
sudo systemctl enable mosquitto
sudo systemctl start mosquitto

# Service Zigbee2MQTT
sudo tee /etc/systemd/system/zigbee2mqtt.service > /dev/null << EOF
[Unit]
Description=Zigbee2MQTT
After=network.target mosquitto.service
Requires=mosquitto.service

[Service]
Environment=NODE_ENV=production
ExecStart=/usr/bin/node /opt/zigbee2mqtt/index.js
WorkingDirectory=/opt/zigbee2mqtt
StandardOutput=journal
StandardError=journal
Restart=on-failure
RestartSec=10
User=$USER

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable zigbee2mqtt

# Service Flask (app Python)
sudo tee /etc/systemd/system/meteo-display.service > /dev/null << EOF
[Unit]
Description=Meteo Display Flask App
After=network.target zigbee2mqtt.service mosquitto.service
Requires=mosquitto.service

[Service]
ExecStart=$INSTALL_DIR/venv/bin/python $INSTALL_DIR/app.py
WorkingDirectory=$INSTALL_DIR
StandardOutput=journal
StandardError=journal
Restart=on-failure
RestartSec=5
User=$USER

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable meteo-display

echo "✅ Services systemd configurés"

# ─── 6. Chromium kiosk autostart ─────────────────────────────
echo "🖥️  [6/7] Configuration de l'autostart Chromium..."

# Désactiver le screensaver et l'économiseur d'écran
sudo apt-get install -y xdotool unclutter

mkdir -p /home/$USER/.config/autostart

cat > /home/$USER/.config/autostart/meteo-kiosk.desktop << EOF
[Desktop Entry]
Type=Application
Name=Meteo Display Kiosk
Exec=/bin/bash -c "sleep 10 && chromium-browser --noerrdialogs --disable-infobars --no-first-run --kiosk --autoplay-policy=no-user-gesture-required --disable-session-crashed-bubble --disable-restore-session-state http://localhost:8080"
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
EOF

# Désactiver le screensaver
cat > /home/$USER/.config/autostart/disable-screensaver.desktop << EOF
[Desktop Entry]
Type=Application
Name=Disable Screensaver
Exec=/bin/bash -c "xset s off && xset -dpms && xset s noblank"
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
EOF

# Masquer le curseur après 1 seconde
cat > /home/$USER/.config/autostart/unclutter.desktop << EOF
[Desktop Entry]
Type=Application
Name=Unclutter
Exec=unclutter -idle 1 -root
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
EOF

echo "✅ Chromium kiosk configuré"

# ─── 7. Configuration HDMI pour Waveshare 8" ─────────────────
echo "📺 [7/7] Configuration HDMI pour Waveshare 8\"..."

CONFIG_FILE="/boot/firmware/config.txt"
if [ ! -f "$CONFIG_FILE" ]; then
    CONFIG_FILE="/boot/config.txt"
fi

# Vérifier si déjà configuré
if ! grep -q "hdmi_cvt 1280 800" "$CONFIG_FILE" 2>/dev/null; then
    sudo tee -a "$CONFIG_FILE" > /dev/null << EOF

# ── Waveshare 8" HDMI 1280x800 ──
hdmi_group=2
hdmi_mode=87
hdmi_cvt=1280 800 60 6 0 0 0
hdmi_drive=2
hdmi_force_hotplug=1
disable_overscan=1
EOF
    echo "✅ Config HDMI ajoutée"
else
    echo "✅ Config HDMI déjà présente"
fi

# ─── Résumé ──────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║              Installation terminée ! ✅              ║"
echo "╠══════════════════════════════════════════════════════╣"
echo "║                                                      ║"
echo "║  ⚠️  ÉTAPES MANUELLES REQUISES :                      ║"
echo "║                                                      ║"
echo "║  1. Associer tes capteurs SNZB-02WD :                ║"
echo "║     - Ouvre http://[IP_DU_PI]:8081 dans un navigateur║"
echo "║     - Active 'Permit Join'                           ║"
echo "║     - Appuie 5s sur le bouton de chaque capteur      ║"
echo "║     - Note les noms détectés                         ║"
echo "║                                                      ║"
echo "║  2. Mettre à jour app.py avec les vrais noms :       ║"
echo "║     - 'sensor_ext_name': 'NOM_CAPTEUR_EXTERIEUR'     ║"
echo "║     - 'sensor_int_name': 'NOM_CAPTEUR_INTERIEUR'     ║"
echo "║                                                      ║"
echo "║  3. Redémarrer :  sudo reboot                        ║"
echo "║                                                      ║"
echo "║  4. Accès web (depuis un PC) :                       ║"
echo "║     http://[IP_DU_PI]:8080                           ║"
echo "║                                                      ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""

cd "$INSTALL_DIR"
