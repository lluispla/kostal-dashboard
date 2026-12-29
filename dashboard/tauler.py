"""Pantalla de la paret del taller (/tauler): només el que s'hi veu.

La pantalla és a la vista de qui entri al taller, clients inclosos. Per això
aquest mòdul no retorna cap cost de factura ni cap import en euros que no
sigui el preu horari del kWh.

Tot el que és horari va segellat per l'INICI de l'hora: la barra de les 17 h
és el tram 17:00–18:00. Les sèries horàries de data.py (aggregateWindow sense
timeSrc) van segellades pel final i no s'han de fer servir aquí.

El que no se sap es retorna com a None i la pantalla hi posa «—». Un 0 vol
dir sempre un zero mesurat o previst: les consultes de data.py tornen 0.0
quan l'InfluxDB no respon, i aquí això no s'ha de confondre amb «no fa sol».
"""

import logging
import os
import time
from datetime import timedelta

import requests

from config import (
    INFLUXDB_BUCKET,
    TAULER_PRICE_CHEAP_BELOW,
    TAULER_PRICE_DEAR_FROM,
    TAULER_STALE_AFTER_MIN,
    TAULER_STRONG_SUN_KW,
)
from data import (
    _INVERTER_LABEL,
    _cet_now,
    _client,
    _get_period,
    _hourly_records,
    _load_indexed_tariff,
    _load_solar_config,
    _q,
    _resolve_cf_other,
    _strings_summary,
    get_energia,
    get_inversors,
    get_solar_forecast,
)
from scheduler import _hourly_solar_kw, _query_omie_hourly

_log = logging.getLogger(__name__)

# Hores que es dibuixen: la jornada i el vespre.
HOURS = list(range(8, 23))

_WEEKDAYS = ["dilluns", "dimarts", "dimecres", "dijous", "divendres", "dissabte", "diumenge"]
_MONTHS = ["de gener", "de febrer", "de març", "d'abril", "de maig", "de juny", "de juliol",
           "d'agost", "de setembre", "d'octubre", "de novembre", "de desembre"]


def hourly_indexed_rates(start, stop):
    """Preu indexat (€/kWh, sense IEE ni IVA) de cada hora entre start i stop.

    Retorna {inici de l'hora (CET): preu}. Només hi ha les hores amb OMIE
    publicat. És la fórmula del contracte (clàusula 2b) que també fa servir
    data._compute_weighted_costs, però aquí l'hora i el seu període tarifari
    són els de l'INICI del tram; allà les hores arriben segellades pel final.

        PH = mult × [(OMIE + altres) × (1 + pèrdues) + FE + marge] + peatges + càrrecs
    """
    tariff = _load_indexed_tariff()
    cf = tariff.get("contract_formula", {}) or {}
    mult = cf.get("adjustment_multiplier", 1.0)
    losses = cf.get("loss_coefficient", 0.0)
    fe = cf.get("efficiency_fund_eur_kwh", 0.0)
    out = {}
    for hour, omie in _query_omie_hourly(start.isoformat(), stop.isoformat()).items():
        period = _get_period(hour)
        inner = (omie + _resolve_cf_other(cf, period, hour)) * (1 + losses) + fe + tariff["margin"]
        out[hour] = mult * inner + tariff["peajes"][period] + tariff["cargos"][period]
    return out


def _hourly_generation_kw(start, stop):
    """Producció mitjana (kW) de cada hora, sumant els inversors. {inici de l'hora: kW}."""
    records = _hourly_records(f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range(start: {start.isoformat()}, stop: {stop.isoformat()})
          |> filter(fn: (r) => r._measurement == "piko")
          |> filter(fn: (r) => exists r.inverter)
          |> filter(fn: (r) => r._field == "ac_power_total")
          |> aggregateWindow(every: 1h, fn: mean, createEmpty: false, timeSrc: "_start")
          |> group(columns: ["_time"])
          |> sum()
          |> group()
    ''')
    return {t.replace(minute=0, second=0, microsecond=0): v / 1000.0 for t, v in records}


def _last_reading_age_min(now):
    """Minuts des de l'última lectura del comptador, o None si no n'hi ha cap en 24 h."""
    last = None
    for table in _q(f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range(start: -24h)
          |> filter(fn: (r) => r._measurement == "ksem")
          |> filter(fn: (r) => r._field == "energy_import_total")
          |> last()
    '''):
        for rec in table.records:
            t = rec.get_time()
            if t is not None and (last is None or t > last):
                last = t
    if last is None:
        return None
    return max(0.0, (now - last).total_seconds() / 60.0)


def _db_ok():
    """True si l'InfluxDB respon. Sense això, un 0.0 de data.py no vol dir res."""
    try:
        return bool(_client.ping())
    except Exception:
        return False


def price_level(price):
    """'cheap', 'mid' o 'dear' segons els llindars de config.py; None sense preu."""
    if price is None:
        return None
    if price < TAULER_PRICE_CHEAP_BELOW:
        return "cheap"
    if price < TAULER_PRICE_DEAR_FROM:
        return "mid"
    return "dear"


def dear_from_hour(hours, prices, sun_kw):
    """Primera hora de la tarda a partir de la qual TOT el que queda és car i sense sol.

    hours, prices i sun_kw són llistes paral·leles; un None vol dir que no se
    sap. Retorna None si el vespre no és car (a l'estiu, o un dia de vent), o
    si de les 12 h en endavant falta algun preu o alguna dada de sol: la
    franja només es pinta quan se sap de tot el tram.
    """
    start = None
    for h, p, s in zip(hours, prices, sun_kw):
        if h < 12:
            continue
        if p is None or s is None:
            return None
        if price_level(p) == "dear" and s < 1.0:
            if start is None:
                start = h
        else:
            start = None
    return start


def strong_sun_window(hours, sun_kw):
    """(primera hora, hora en què s'acaba) del tram seguit més llarg de sol fort, o None."""
    best = None
    run_start = None
    for h, s in list(zip(hours, sun_kw)) + [(None, 0.0)]:
        if h is not None and s >= TAULER_STRONG_SUN_KW:
            if run_start is None:
                run_start = h
            run_end = h + 1
        elif run_start is not None:
            if best is None or run_end - run_start > best[1] - best[0]:
                best = (run_start, run_end)
            run_start = None
    return best


def _day_forecast(fc, day):
    """Previsió de sol (kW) d'un dia per hores, o None si no n'hi ha cap punt.

    La previsió només porta les hores de llum. Si el dia en té algun punt, una
    hora que no hi surt és de nit (0 kW); si no en té cap, Open-Meteo no ha
    respost i el dia sencer és desconegut.
    """
    points = {t.hour: kw for t, kw in fc.items() if t.date() == day.date()}
    if not points:
        return None
    return {h: points.get(h, 0.0) for h in range(24)}


# Codi de temps de l'OMM -> (icona de la pantalla, text). Open-Meteo en dona un per dia.
_SKY = [
    ((0,), "sun", "Sol"),
    ((1, 2), "partly", "Sol i núvols"),
    ((3,), "cloud", "Núvol"),
    ((45, 48), "fog", "Boira"),
    ((71, 73, 75, 77, 85, 86), "snow", "Neu"),
    ((95, 96, 99), "storm", "Tempesta"),
    (tuple(range(51, 68)) + (80, 81, 82), "rain", "Pluja"),
]
_COMPASS = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
_WEATHER_TTL_S = 3600
_WEATHER_BACKOFF_S = 600   # després d'una fallada, no insistir a Open-Meteo a cada refresc
_weather_cache = {"ts": 0.0, "day": None, "data": None, "fail_ts": 0.0}


def weather_tomorrow(day):
    """Temps previst per a `day` a la planta, o None si Open-Meteo no respon.

    Una crida per hora com a molt. La irradiació arriba en MJ/m² i es passa a
    kWh/m². El vent és la velocitat màxima del dia a 10 m (no la ratxa) i la
    direcció és d'on ve.
    """
    key = day.date().isoformat()
    now_s = time.monotonic()
    c = _weather_cache
    if c["data"] is not None and c["day"] == key and now_s - c["ts"] < _WEATHER_TTL_S:
        return c["data"]
    if c["fail_ts"] and now_s - c["fail_ts"] < _WEATHER_BACKOFF_S:
        return c["data"] if c["day"] == key else None
    try:
        cfg = _load_solar_config()
        resp = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": cfg["lat"],
                "longitude": cfg["lon"],
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                         "wind_speed_10m_max,wind_direction_10m_dominant,"
                         "shortwave_radiation_sum,relative_humidity_2m_mean",
                "wind_speed_unit": "kmh",
                "timezone": "Europe/Madrid",
                "start_date": key,
                "end_date": key,
            },
            timeout=15,
        )
        resp.raise_for_status()
        daily = resp.json()["daily"]

        def first(name):
            values = daily.get(name) or [None]
            return values[0]

        code = first("weather_code")
        sky, sky_text = next(((icon, text) for codes, icon, text in _SKY if code in codes), (None, None))
        direction = first("wind_direction_10m_dominant")
        radiation = first("shortwave_radiation_sum")
        data = {
            "sky": sky,
            "sky_text": sky_text,
            "temp_min": first("temperature_2m_min"),
            "temp_max": first("temperature_2m_max"),
            "wind_kmh": first("wind_speed_10m_max"),
            "wind_from_deg": direction,
            "wind_from": None if direction is None else _COMPASS[int((direction + 22.5) // 45) % 8],
            "humidity_pct": first("relative_humidity_2m_mean"),
            "radiation_kwh_m2": None if radiation is None else round(radiation / 3.6, 1),
        }
    except Exception:
        _log.exception("tauler: no s'ha pogut llegir el temps de demà")
        c["fail_ts"] = now_s
        return c["data"] if c["day"] == key else None
    c.update(ts=now_s, day=key, data=data, fail_ts=0.0)
    return data


def _day_label(d):
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


def _inverters(inversors, sun_expected):
    """Una fila per inversor.

    'level' diu com s'ha de pintar: 'ok' (produint), 'off' (parat, res a dir)
    o 'warn'. Els inversors deixen de respondre quan no hi ha sol, i això no és
    cap avaria: un inversor callat només és 'warn' si ara hi hauria d'haver sol.
    Les strings les classifica data._strings_summary, que només compta les
    cròniques ('fault', 'unconnected') i no la 'idle' de cada nit.
    """
    out = []
    for tag in ("piko_ci_50", "piko_15"):
        inv = inversors.get(tag) or {}
        offline = bool(inv.get("offline"))
        strings = _strings_summary([inv])
        error = inv.get("state_class") == "status-error"
        if offline:
            text = "Sense connexió" if sun_expected else "Sense senyal (normal sense sol)"
            level = "warn" if sun_expected else "off"
        else:
            text = inv.get("text")
            if error or strings["has_problems"]:
                level = "warn"
            else:
                # El CI 50 es queda en «Producció» fins que s'adorm, encara que ja
                # no doni res: el punt verd és per a qui produeix de debò.
                producing = (inv.get("power_w") or 0.0) >= 50
                level = "ok" if inv.get("state_class") == "status-ok" and producing else "off"
        out.append({
            "name": _INVERTER_LABEL.get(tag, tag),
            "text": text,
            "level": level,
            "power_kw": None if offline or not inv else (inv.get("power_w") or 0.0) / 1000.0,
            # «3 strings desconnectades», o '' si no n'hi ha cap de crònica
            "strings_problem": strings["label"].lstrip("⚠ "),
        })
    return out


def get_tauler_data():
    """Dades de la pantalla de la paret."""
    now = _cet_now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day1 = day0 + timedelta(days=1)
    day2 = day0 + timedelta(days=2)
    this_hour = now.replace(minute=0, second=0, microsecond=0)

    db_ok = _db_ok()
    age = _last_reading_age_min(now) if db_ok else None
    stale = age is None or age > TAULER_STALE_AFTER_MIN

    # Només les tres seccions que la pantalla ensenya. get_all_dashboard_data()
    # les porta totes (bateria, maxímetre, factura…) i a Addwerk27 triga uns
    # 20 s; la pantalla el demana cada minut.
    energia = get_energia() or {}
    forecast = get_solar_forecast() or {}
    inversors = get_inversors() or {}

    rates = hourly_indexed_rates(day0, day2)
    generation = _hourly_generation_kw(day0, now)
    fc = _hourly_solar_kw(forecast)
    fc_today = _day_forecast(fc, day0)
    fc_tomorrow = _day_forecast(fc, day1)

    def at(day, h):
        return day + timedelta(hours=h)

    prices_today = [rates.get(at(day0, h)) for h in HOURS]
    # Sol de cada hora d'avui: el mesurat per a les hores acabades, la previsió
    # per a la resta; None on no hi ha ni l'un ni l'altra.
    sun_today = []
    for h in HOURS:
        t = at(day0, h)
        if t < this_hour:
            sun_today.append(generation.get(t))
        else:
            sun_today.append(None if fc_today is None else fc_today[h])

    prices_tomorrow = [rates.get(at(day1, h)) for h in HOURS]
    known_tomorrow = [p for p in prices_tomorrow if p is not None]
    sun_hours = [h for h in HOURS if h <= 17]
    sun_tomorrow = None if fc_tomorrow is None else [fc_tomorrow[h] for h in sun_hours]
    strong = strong_sun_window(sun_hours, sun_tomorrow) if sun_tomorrow else None

    # Lectures «d'ara»: només valen si el comptador és viu. Amb l'InfluxDB
    # caigut o el comptador callat, data.py hi posa 0.0 i aquí han de ser None.
    live = db_ok and not stale
    offline_now = [tag for tag in ("piko_ci_50", "piko_15") if (inversors.get(tag) or {}).get("offline")]
    # Hi hauria d'haver sol ara? Segons la previsió, o si un inversor ja produeix.
    producing = (energia.get("plant_power_w") or 0.0) > 500
    sun_expected = producing or (fc_today is not None and fc_today[now.hour] >= 1.0)
    use_w = energia.get("consumption_w")

    def kw(key):
        v = energia.get(key)
        return None if not live or v is None else v / 1000.0

    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "build": _asset_build(),
        "date_label": _day_label(now.date()),
        "now_hour": now.hour + now.minute / 60.0,
        "db_ok": db_ok,
        "age_min": None if age is None else round(age, 1),
        "stale": stale,
        "hours": HOURS,
        "today": {
            "price": [None if p is None else round(p, 4) for p in prices_today],
            "level": [price_level(p) for p in prices_today],
            "sun_real": [[h + 0.5, round(generation[at(day0, h)], 2)] for h in HOURS
                         if at(day0, h) < this_hour and at(day0, h) in generation],
            "sun_forecast": [] if fc_today is None else [
                [h + 0.5, round(fc_today[h], 2)] for h in HOURS
                if at(day0, h) > this_hour and h <= 18],
            "dear_from": dear_from_hour(HOURS, prices_today, sun_today),
            "sun_kwh": energia.get("yield_today_kwh") if db_ok else None,
            "sun_share_pct": energia.get("from_pv_pct") if db_ok else None,
            "sun_forecast_kwh": None if fc_today is None else forecast.get("total_today_kwh"),
        },
        "now": {
            "sun_kw": kw("plant_power_w"),
            # Amb un inversor callat en hores de sol, la producció és només la de l'altre.
            "sun_partial": bool(offline_now) and sun_expected,
            "use_kw": None if not live or use_w is None else use_w / 1000.0,
            "use_estimated": bool(energia.get("consumption_estimated")),
            # positiu = comprem a la xarxa; negatiu = en sobra
            "grid_kw": kw("grid_flow_w"),
        },
        "tomorrow": {
            "label": f"{_WEEKDAYS[day1.weekday()]} {day1.day}",
            "sun_kwh": None if fc_tomorrow is None else forecast.get("total_tomorrow_kwh"),
            "sun_hours": sun_hours,
            "sun_kw": None if sun_tomorrow is None else [round(v, 1) for v in sun_tomorrow],
            "strong_from": strong[0] if strong else None,
            "strong_to": strong[1] if strong else None,
            # L'OMIE de demà surt cap a les 13 h; no se'n diu cap preu fins que hi són totes les hores.
            "price_published": len(known_tomorrow) == len(HOURS),
            "price_min": round(min(known_tomorrow), 2) if known_tomorrow else None,
            "price_max": round(max(known_tomorrow), 2) if known_tomorrow else None,
        },
        "inverters": _inverters(inversors, sun_expected) if db_ok else [],
        "weather": weather_tomorrow(day1),
    }


def _asset_build():
    """Segell dels tres fitxers que el navegador té carregats.

    Quan canvia, la pàgina es recarrega sola. Un canvi només en aquest mòdul no
    el mou, i no cal: les dades noves arriben igualment a la crida següent.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    stamps = []
    for rel in ("static/js/tauler.js", "static/css/tauler.css", "templates/tauler.html"):
        try:
            stamps.append(int(os.path.getmtime(os.path.join(here, rel))))
        except OSError:
            stamps.append(0)
    return "-".join(str(s) for s in stamps)
