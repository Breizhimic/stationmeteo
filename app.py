#!/usr/bin/env python3
"""
Meteo Display - Backend Flask
Récupère données ZigBee (SONOFF SNZB-02WD) via Zigbee2MQTT
et prévisions météo via Open-Meteo API.
"""

import json
import threading
import time
import logging
from datetime import datetime, timedelta
from flask import Flask, jsonify, render_template_string, send_from_directory, request
import paho.mqtt.client as mqtt
import requests
import os

# ─── Configuration ────────────────────────────────────────────────────────────

CONFIG = {
    # Coordonnées GPS
    "latitude": 48.8566,
    "longitude": 2.3522,

    # MQTT / Zigbee2MQTT
    "mqtt_host": "localhost",
    "mqtt_port": 1883,

    # Noms des capteurs (à adapter selon Zigbee2MQTT)
    # Vérifie dans l'interface Zigbee2MQTT le nom exact de tes capteurs
    "sensor_ext_name": "capteur_exterieur",   # ← Change ce nom
    "sensor_int_name": "capteur_interieur",   # ← Change ce nom

    # Rafraîchissement Open-Meteo (en secondes)
    "weather_refresh": 900,  # 15 minutes

    # Flask
    "flask_port": 8080,
}

# ─── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger(__name__)

# ─── État partagé ─────────────────────────────────────────────────────────────

state = {
    "sensors": {
        "ext": {
            "temperature": None,
            "humidity": None,
            "battery": None,
            "linkquality": None,
            "last_seen": None,
        },
        "int": {
            "temperature": None,
            "humidity": None,
            "battery": None,
            "linkquality": None,
            "last_seen": None,
        },
    },
    "weather": {
        "current": None,
        "hourly": [],
        "last_updated": None,
    },
    "last_error": None,
}

state_lock = threading.Lock()

# ─── MQTT / ZigBee2MQTT ───────────────────────────────────────────────────────

def on_connect(client, userdata, flags, reason_code, properties=None):
    if reason_code == 0:
        log.info("Connecté à MQTT broker")
        # S'abonner aux deux capteurs
        client.subscribe(f"zigbee2mqtt/{CONFIG['sensor_ext_name']}")
        client.subscribe(f"zigbee2mqtt/{CONFIG['sensor_int_name']}")
        log.info(f"Abonné à zigbee2mqtt/{CONFIG['sensor_ext_name']}")
        log.info(f"Abonné à zigbee2mqtt/{CONFIG['sensor_int_name']}")
    else:
        log.error(f"Échec connexion MQTT, code: {reason_code}")

def on_message(client, userdata, msg):
    try:
        topic = msg.topic
        payload = json.loads(msg.payload.decode())

        sensor_key = None
        if CONFIG["sensor_ext_name"] in topic:
            sensor_key = "ext"
        elif CONFIG["sensor_int_name"] in topic:
            sensor_key = "int"

        if sensor_key:
            with state_lock:
                s = state["sensors"][sensor_key]
                s["temperature"] = payload.get("temperature")
                s["humidity"] = payload.get("humidity")
                s["battery"] = payload.get("battery")
                s["linkquality"] = payload.get("linkquality")
                s["last_seen"] = datetime.now().strftime("%H:%M")
            log.info(f"Capteur {sensor_key}: {payload.get('temperature')}°C / {payload.get('humidity')}%")

    except Exception as e:
        log.error(f"Erreur parsing MQTT: {e}")

def fetch_sensor_from_zigbee2mqtt():
    """Récupère les dernières valeurs des capteurs via state.json de Zigbee2MQTT."""
    state_file = "/opt/zigbee2mqtt/data/state.json"
    devices_file = "/opt/zigbee2mqtt/data/database.db"
    try:
        # Lire state.json (valeurs indexées par adresse IEEE)
        with open(state_file) as f:
            z2m_state = json.load(f)
        # Lire database.db pour trouver l adresse IEEE de chaque capteur
        ieee_to_name = {}
        with open(devices_file) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    dev = json.loads(line)
                    ieee = dev.get("ieeeAddr")
                    name = dev.get("friendlyName") or dev.get("friendly_name")
                    if ieee and name:
                        ieee_to_name[ieee] = name
                except:
                    continue
        # Associer chaque capteur
        name_to_key = {
            CONFIG["sensor_ext_name"]: "ext",
            CONFIG["sensor_int_name"]: "int",
        }
        for ieee, data in z2m_state.items():
            name = ieee_to_name.get(ieee)
            sensor_key = name_to_key.get(name)
            if sensor_key and data.get("temperature") is not None:
                with state_lock:
                    s = state["sensors"][sensor_key]
                    s["temperature"] = data.get("temperature")
                    s["humidity"] = data.get("humidity")
                    s["battery"] = data.get("battery")
                    s["linkquality"] = data.get("linkquality")
                    s["last_seen"] = datetime.now().strftime("%H:%M")
                log.info(f"Init capteur {sensor_key} via state.json: {data.get('temperature')}°C / {data.get('humidity')}%")
    except Exception as e:
        log.warning(f"Init capteurs via state.json échouée: {e}")

def start_mqtt():
    while True:
        try:
            client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2,
                client_id="meteo-display",
                clean_session=True,
            )
            client.on_connect = on_connect
            client.on_message = on_message
            client.connect(CONFIG["mqtt_host"], CONFIG["mqtt_port"], 60)
            client.loop_forever()
            log.warning("MQTT loop_forever() terminé, reconnexion dans 5s...")
        except Exception as e:
            log.error(f"Erreur MQTT: {e}, reconnexion dans 5s...")
        time.sleep(5)

# ─── Open-Meteo ───────────────────────────────────────────────────────────────

WMO_CODES = {
    0: ("Ciel dégagé", "☀️"),
    1: ("Peu nuageux", "🌤️"),
    2: ("Partiellement nuageux", "⛅"),
    3: ("Couvert", "☁️"),
    45: ("Brouillard", "🌫️"),
    48: ("Brouillard givrant", "🌫️"),
    51: ("Bruine légère", "🌦️"),
    53: ("Bruine modérée", "🌦️"),
    55: ("Bruine dense", "🌧️"),
    61: ("Pluie légère", "🌧️"),
    63: ("Pluie modérée", "🌧️"),
    65: ("Pluie forte", "🌧️"),
    71: ("Neige légère", "🌨️"),
    73: ("Neige modérée", "❄️"),
    75: ("Neige forte", "❄️"),
    80: ("Averses légères", "🌦️"),
    81: ("Averses modérées", "🌧️"),
    82: ("Averses violentes", "⛈️"),
    95: ("Orage", "⛈️"),
    96: ("Orage avec grêle", "⛈️"),
    99: ("Orage fort avec grêle", "⛈️"),
}

def fetch_weather():
    """Récupère les données Open-Meteo."""
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": CONFIG["latitude"],
        "longitude": CONFIG["longitude"],
        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,apparent_temperature",
        "hourly": "temperature_2m,relative_humidity_2m,weather_code,precipitation_probability,wind_speed_10m",
        "daily": "sunrise,sunset,temperature_2m_max,temperature_2m_min",
        "timezone": "Europe/Paris",
        "forecast_days": 8,
    }

    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        current = data.get("current", {})
        hourly = data.get("hourly", {})
        daily = data.get("daily", {})

        wmo = current.get("weather_code", 0)
        emoji = WMO_CODES.get(wmo, ("Inconnu", "❓"))[1]
        label = WMO_CODES.get(wmo, ("Inconnu", "❓"))[0]

        # Heure actuelle pour +8h et +16h
        now = datetime.now()
        times = hourly.get("time", [])

        def find_hour_index(offset_hours):
            target = (now + timedelta(hours=offset_hours)).strftime("%Y-%m-%dT%H:00")
            for i, t in enumerate(times):
                if t == target:
                    return i
            # Fallback: prendre le plus proche
            for i, t in enumerate(times):
                if t >= target:
                    return i
            return 0

        def hourly_data(idx):
            wcode = hourly.get("weather_code", [])[idx] if idx < len(hourly.get("weather_code", [])) else 0
            # Heure de cette case → jour ou nuit
            hour = 12
            if idx < len(times):
                hour = int(times[idx][11:13])
            is_day = 7 <= hour < 21
            return {
                "temperature": round(hourly.get("temperature_2m", [])[idx], 1) if idx < len(hourly.get("temperature_2m", [])) else None,
                "humidity": hourly.get("relative_humidity_2m", [])[idx] if idx < len(hourly.get("relative_humidity_2m", [])) else None,
                "weather_code": wcode,
                "is_day": is_day,
                "hour": hour,
                "emoji": WMO_CODES.get(wcode, ("Inconnu", "❓"))[1],
                "label": WMO_CODES.get(wcode, ("Inconnu", "❓"))[0],
                "precipitation_probability": hourly.get("precipitation_probability", [])[idx] if idx < len(hourly.get("precipitation_probability", [])) else None,
                "wind_speed": round(hourly.get("wind_speed_10m", [])[idx], 1) if idx < len(hourly.get("wind_speed_10m", [])) else None,
            }

        # Données par tranche de 8h pour J+1, J+2, J+3
        def get_day_slices(day_offset):
            """Retourne les 3 tranches de 8h pour un jour donné."""
            target_date = (now + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            slices = {
                "matin": {"label": "Matin", "temps": []},
                "aprem": {"label": "Après-midi", "temps": []},
                "nuit":  {"label": "Nuit", "temps": []},
            }

            for i, t in enumerate(times):
                if not t.startswith(target_date):
                    continue
                hour = int(t[11:13])
                wcode = hourly.get("weather_code", [])[i] if i < len(hourly.get("weather_code", [])) else 0
                temp = hourly.get("temperature_2m", [])[i] if i < len(hourly.get("temperature_2m", [])) else None
                precip = hourly.get("precipitation_probability", [])[i] if i < len(hourly.get("precipitation_probability", [])) else 0
                wind = hourly.get("wind_speed_10m", [])[i] if i < len(hourly.get("wind_speed_10m", [])) else None

                entry = {
                    "weather_code": wcode,
                    "temperature": temp,
                    "precipitation_probability": precip,
                    "wind_speed": wind,
                }

                if 6 <= hour < 14:
                    slices["matin"]["temps"].append(entry)
                elif 14 <= hour < 22:
                    slices["aprem"]["temps"].append(entry)
                else:
                    slices["nuit"]["temps"].append(entry)

            # is_day par tranche : matin=jour, aprem=jour, nuit=nuit
            is_day_map = {"matin": True, "aprem": True, "nuit": False}

            # Synthèse par tranche: code dominant + temp min/max + précip max
            result = {}
            for key, s in slices.items():
                entries = s["temps"]
                if entries:
                    codes = [e["weather_code"] for e in entries]
                    temps = [e["temperature"] for e in entries if e["temperature"] is not None]
                    precips = [e["precipitation_probability"] for e in entries if e["precipitation_probability"] is not None]
                    winds = [e["wind_speed"] for e in entries if e["wind_speed"] is not None]
                    # Code dominant = le plus "sévère" (le code WMO le plus élevé est généralement le plus marquant)
                    dominant_code = max(set(codes), key=codes.count)
                    result[key] = {
                        "label": s["label"],
                        "weather_code": dominant_code,
                        "is_day": is_day_map[key],
                        "emoji": WMO_CODES.get(dominant_code, ("Inconnu", "❓"))[1],
                        "weather_label": WMO_CODES.get(dominant_code, ("Inconnu", "❓"))[0],
                        "temp_min": round(min(temps), 1) if temps else None,
                        "temp_max": round(max(temps), 1) if temps else None,
                        "precipitation_probability": max(precips) if precips else 0,
                        "wind_speed": round(max(winds), 1) if winds else None,
                    }
                else:
                    result[key] = {
                        "label": s["label"],
                        "weather_code": 0,
                        "is_day": is_day_map[key],
                        "emoji": "❓",
                        "weather_label": "—",
                        "temp_min": None,
                        "temp_max": None,
                        "precipitation_probability": 0,
                        "wind_speed": None,
                    }
            return result

        def get_hourly_day(day_offset):
            """Retourne toutes les données horaires d'un jour (0h-23h)."""
            target_date = (now + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            hours = []
            for i, t in enumerate(times):
                if not t.startswith(target_date):
                    continue
                hour = int(t[11:13])
                wcode = hourly.get("weather_code", [])[i] if i < len(hourly.get("weather_code", [])) else 0
                hours.append({
                    "hour": hour,
                    "time": f"{hour:02d}h",
                    "temperature": round(hourly.get("temperature_2m", [])[i], 1) if i < len(hourly.get("temperature_2m", [])) else None,
                    "humidity": hourly.get("relative_humidity_2m", [])[i] if i < len(hourly.get("relative_humidity_2m", [])) else None,
                    "weather_code": wcode,
                    "weather_label": WMO_CODES.get(wcode, ("Inconnu", "❓"))[0],
                    "is_day": 7 <= hour < 21,
                    "precipitation_probability": hourly.get("precipitation_probability", [])[i] if i < len(hourly.get("precipitation_probability", [])) else 0,
                    "wind_speed": round(hourly.get("wind_speed_10m", [])[i], 1) if i < len(hourly.get("wind_speed_10m", [])) else None,
                })
            return hours

        def get_sun(day_offset):
            """Retourne sunrise/sunset pour un jour donné."""
            try:
                sr = daily.get("sunrise", [])[day_offset]
                ss = daily.get("sunset", [])[day_offset]
                return {"sunrise": sr[11:16] if sr else None, "sunset": ss[11:16] if ss else None}
            except:
                return {"sunrise": None, "sunset": None}

        # Prévisions par période de la journée (Matin / Après-midi / Soir),
        # roulantes : "Maintenant" = période courante, puis les 2 périodes à venir.
        # (heure_début, heure_représentative) ; Soir couvre la soirée + la nuit.
        PERIOD_DEFS = [("Matin", 6, 9), ("Après-midi", 12, 15), ("Soir", 18, 21)]
        PERIOD_DAY = {"Matin": True, "Après-midi": True, "Soir": False}

        # On génère les débuts de période sur plusieurs jours (datetime absolus),
        # ce qui gère correctement le passage de minuit.
        period_cands = []
        for d_off in (-1, 0, 1, 2):
            base = now + timedelta(days=d_off)
            for pname, start_h, rep_h in PERIOD_DEFS:
                start = base.replace(hour=start_h, minute=0, second=0, microsecond=0)
                rep = base.replace(hour=rep_h, minute=0, second=0, microsecond=0)
                period_cands.append((start, pname, rep))
        period_cands.sort(key=lambda c: c[0])
        # période courante = dernière dont le début <= maintenant
        cur_i = 0
        for i, c in enumerate(period_cands):
            if c[0] <= now:
                cur_i = i

        def period_payload(k):
            start, pname, rep = period_cands[cur_i + k]
            target = rep.strftime("%Y-%m-%dT%H:00")
            idx = 0
            for i, t in enumerate(times):
                if t == target:
                    idx = i
                    break
            else:
                for i, t in enumerate(times):
                    if t >= target:
                        idx = i
                        break
            d = hourly_data(idx)
            d["label_period"] = pname
            d["is_day"] = PERIOD_DAY[pname]
            return d

        weather_data = {
            "current": {
                "temperature": round(current.get("temperature_2m", 0), 1),
                "humidity": current.get("relative_humidity_2m"),
                "weather_code": wmo,
                "is_day": 7 <= now.hour < 21,
                "emoji": emoji,
                "label": label,
                "wind_speed": round(current.get("wind_speed_10m", 0), 1),
                "apparent_temperature": round(current.get("apparent_temperature", 0), 1),
            },
            "period1": period_payload(1),
            "period2": period_payload(2),
            "j1": get_day_slices(1),
            "j2": get_day_slices(2),
            "j3": get_day_slices(3),
            "j4": get_day_slices(4),
            "j5": get_day_slices(5),
            "j6": get_day_slices(6),
            "j7": get_day_slices(7),
            "today_hours": get_hourly_day(0),
            "j1_hours": get_hourly_day(1),
            "j2_hours": get_hourly_day(2),
            "j3_hours": get_hourly_day(3),
            "j4_hours": get_hourly_day(4),
            "j5_hours": get_hourly_day(5),
            "j6_hours": get_hourly_day(6),
            "j7_hours": get_hourly_day(7),
            "sun": {
                "today": get_sun(0),
                "j1": get_sun(1),
                "j2": get_sun(2),
                "j3": get_sun(3),
                "j4": get_sun(4),
                "j5": get_sun(5),
                "j6": get_sun(6),
                "j7": get_sun(7),
            },
            "last_updated": datetime.now().strftime("%H:%M"),
        }

        with state_lock:
            state["weather"] = weather_data
            state["last_error"] = None

        log.info(f"Météo mise à jour: {weather_data['current']['temperature']}°C {emoji}")

    except Exception as e:
        log.error(f"Erreur Open-Meteo: {e}")
        with state_lock:
            state["last_error"] = str(e)

def weather_loop():
    """Boucle de récupération météo toutes les 15 min."""
    while True:
        fetch_weather()
        time.sleep(CONFIG["weather_refresh"])

# ─── Flask App ─────────────────────────────────────────────────────────────────

app = Flask(__name__, static_folder="static")

@app.before_request
def actions_locales_seulement():
    # Le reseau local peut consulter ; reglages, redemarrage et arret ne viennent que de l'ecran du Pi.
    if request.method != "GET" and request.remote_addr not in ("127.0.0.1", "::1"):
        return jsonify({"ok": False, "error": "action reservee a l'ecran de la station"}), 403

@app.route("/")
def index():
    return send_from_directory(".", "index.html")

@app.route("/fonts/<path:fname>")
def fonts(fname):
    return send_from_directory("fonts", fname)

@app.route("/touch-test")
def touch_test():
    return send_from_directory(".", "touch-test.html")

@app.route("/api/data")
def api_data():
    with state_lock:
        return jsonify({
            "sensors": state["sensors"],
            "weather": state["weather"],
            "server_time": datetime.now().strftime("%H:%M"),
            "server_date": datetime.now().strftime("%A %d %B %Y"),
        })

@app.route("/api/status")
def api_status():
    with state_lock:
        return jsonify({
            "last_error": state["last_error"],
            "weather_updated": state["weather"].get("last_updated"),
            "sensor_ext_seen": state["sensors"]["ext"]["last_seen"],
            "sensor_int_seen": state["sensors"]["int"]["last_seen"],
        })

@app.route("/api/system")
def api_system():
    import socket, psutil
    try:
        cpu = psutil.cpu_percent(interval=0.5)
        ram = psutil.virtual_memory()
        uptime_s = int(time.time() - psutil.boot_time())
        h, m = divmod(uptime_s // 60, 60)
        d, h = divmod(h, 24)
        uptime = f"{d}j {h}h {m}m" if d > 0 else f"{h}h {m}m"
        try: ip = socket.gethostbyname(socket.gethostname())
        except: ip = "—"
        try:
            cpu_temp = round(int(open("/sys/class/thermal/thermal_zone0/temp").read().strip()) / 1000, 1)
        except: cpu_temp = None
        return jsonify({"cpu": cpu, "ram_used": round(ram.used/1024/1024),
            "ram_total": round(ram.total/1024/1024), "ram_pct": ram.percent,
            "uptime": uptime, "ip": ip, "cpu_temp": cpu_temp})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/api/brightness", methods=["POST"])
def api_brightness():
    import subprocess
    data = request.get_json()
    level = max(10, min(100, int(data.get("level", 80))))
    try:
        subprocess.run(["xrandr","--output","HDMI-1","--brightness",str(level/100)],
            env={**os.environ,"DISPLAY":":0"}, capture_output=True)
        return jsonify({"ok": True, "level": level})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    threading.Thread(target=fetch_weather, daemon=True).start()
    return jsonify({"ok": True})

@app.route("/api/config", methods=["GET","POST"])
def api_config():
    config_path = os.path.join(os.path.dirname(__file__), "config.json")
    defaults = {"weather_refresh":900,"rolling_interval":300,"brightness":80,
        "theme":"dark","text_size":"normal","sleep_enabled":False,
        "sleep_start":"22:00","sleep_end":"07:00","sleep_dim":True}
    if request.method == "POST":
        try:
            new_cfg = request.get_json()
            with open(config_path,"w") as f: json.dump(new_cfg,f,indent=2)
            if "weather_refresh" in new_cfg:
                CONFIG["weather_refresh"] = int(new_cfg["weather_refresh"])
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)})
    else:
        try:
            with open(config_path) as f: return jsonify(json.load(f))
        except: return jsonify(defaults)

@app.route("/api/reboot", methods=["POST"])
def api_reboot():
    import subprocess
    threading.Thread(target=lambda: __import__('time').sleep(2) or subprocess.run(["sudo","reboot"]), daemon=True).start()
    return jsonify({"ok": True})

@app.route("/api/shutdown", methods=["POST"])
def api_shutdown():
    import subprocess
    threading.Thread(target=lambda: __import__('time').sleep(2) or subprocess.run(["sudo","shutdown","now"]), daemon=True).start()
    return jsonify({"ok": True})

# ─── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    log.info("🚀 Démarrage Meteo Display")

    # Thread MQTT
    mqtt_thread = threading.Thread(target=start_mqtt, daemon=True)
    mqtt_thread.start()
    log.info("Thread MQTT démarré")

    # Récupération immédiate via API Zigbee2MQTT (sans attendre MQTT)
    def init_sensors():
        time.sleep(5)  # laisser Zigbee2MQTT démarrer
        fetch_sensor_from_zigbee2mqtt()
    threading.Thread(target=init_sensors, daemon=True).start()

    # Premier fetch météo immédiat
    weather_thread_init = threading.Thread(target=fetch_weather, daemon=True)
    weather_thread_init.start()

    # Boucle météo
    weather_thread = threading.Thread(target=weather_loop, daemon=True)
    weather_thread.start()
    log.info("Thread météo démarré")

    # Flask
    log.info(f"Flask sur http://localhost:{CONFIG['flask_port']}")
    app.run(
        host="0.0.0.0",
        port=CONFIG["flask_port"],
        debug=False,
        use_reloader=False,
    )
