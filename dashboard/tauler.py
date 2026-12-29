"""Pantalla de la paret del taller (/tauler): només el que s'hi veu.

La pantalla és a la vista de qui entri al taller, clients inclosos. Per això
aquest mòdul no retorna cap cost de factura ni cap import en euros que no
sigui el preu horari del kWh.

Tot el que és horari va segellat per l'INICI de l'hora: la barra de les 17 h
és el tram 17:00–18:00. Les sèries horàries de data.py (aggregateWindow sense
timeSrc) van segellades pel final i no s'han de fer servir aquí.
"""

import os
import time
from datetime import timedelta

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
    _get_period,
    _hourly_records,
    _load_indexed_tariff,
    _q,
    _resolve_cf_other,
    get_all_dashboard_data,
)
from scheduler import _hourly_solar_kw

# Hores que es dibuixen: la jornada i el vespre.
HOURS = list(range(8, 23))

_WEEKDAYS = ["dilluns", "dimarts", "dimecres", "dijous", "divendres", "dissabte", "diumenge"]
_MONTHS = ["de gener", "de febrer", "de març", "d'abril", "de maig", "de juny", "de juliol",
           "d'agost", "de setembre", "d'octubre", "de novembre", "de desembre"]

_CACHE_TTL = 30.0
_cache = {"ts": 0.0, "value": None}


def hourly_indexed_rates(start, stop):
    """Preu indexat (€/kWh, sense IEE ni IVA) de cada hora entre start i stop.

    Retorna {inici de l'hora (CET): preu}. Només hi ha les hores amb OMIE
    publicat. És la fórmula del contracte (clàusula 2b), la mateixa de
    data._compute_weighted_costs, amb el període tarifari de l'hora d'inici:

        PH = mult × [(OMIE + altres) × (1 + pèrdues) + FE + marge] + peatges + càrrecs
    """
    records = _hourly_records(f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range(start: {start.isoformat()}, stop: {stop.isoformat()})
          |> filter(fn: (r) => r._measurement == "omie_prices")
          |> filter(fn: (r) => r._field == "price_eur_kwh")
          |> aggregateWindow(every: 1h, fn: mean, createEmpty: false, timeSrc: "_start")
    ''')
    tariff = _load_indexed_tariff()
    cf = tariff.get("contract_formula", {}) or {}
    mult = cf.get("adjustment_multiplier", 1.0)
    losses = cf.get("loss_coefficient", 0.0)
    fe = cf.get("efficiency_fund_eur_kwh", 0.0)
    out = {}
    for t, omie in records:
        hour = t.replace(minute=0, second=0, microsecond=0)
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

    hours, prices i sun_kw són llistes paral·leles. Retorna None si el vespre
    no és car (a l'estiu, o un dia de vent) o si falten preus.
    """
    start = None
    for h, p, s in zip(hours, prices, sun_kw):
        if h < 12:
            continue
        if p is not None and price_level(p) == "dear" and (s or 0.0) < 1.0:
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
        if h is not None and (s or 0.0) >= TAULER_STRONG_SUN_KW:
            if run_start is None:
                run_start = h
            run_end = h + 1
        elif run_start is not None:
            if best is None or run_end - run_start > best[1] - best[0]:
                best = (run_start, run_end)
            run_start = None
    return best


def _day_label(d):
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


def _inverters(inversors):
    out = []
    for tag in ("piko_ci_50", "piko_15"):
        inv = inversors.get(tag) or {}
        strings = inv.get("strings") or []
        ok = sum(1 for s in strings if s.get("state") == "ok")
        bad = [s for s in strings if s.get("state") not in ("ok", None)]
        out.append({
            "name": _INVERTER_LABEL.get(tag, tag),
            "text": "Sense connexió" if inv.get("offline") else inv.get("text"),
            "ok": inv.get("state_class") == "status-ok" and not inv.get("offline"),
            "offline": bool(inv.get("offline")),
            "power_kw": None if inv.get("offline") else (inv.get("power_w") or 0.0) / 1000.0,
            "strings_ok": ok,
            "strings_total": len(strings),
            # Una string que no produeix de nit és normal; només és notícia la
            # que el tauler ja marca com a desconnectada o amb avaria.
            "strings_note": (bad[0].get("state_label") if bad else None),
            "strings_bad": len(bad),
        })
    return out


def _build():
    now = _cet_now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day1 = day0 + timedelta(days=1)
    day2 = day0 + timedelta(days=2)
    this_hour = now.replace(minute=0, second=0, microsecond=0)

    d = get_all_dashboard_data()
    energia = d.get("energia") or {}
    forecast = d.get("forecast") or {}

    rates = hourly_indexed_rates(day0, day2)
    generation = _hourly_generation_kw(day0, now)
    fc = _hourly_solar_kw(forecast)

    def at(day, h):
        return day + timedelta(hours=h)

    prices_today = [rates.get(at(day0, h)) for h in HOURS]
    # Sol de cada hora d'avui: el mesurat per a les hores acabades, la previsió per a la resta.
    sun_today = []
    for h in HOURS:
        t = at(day0, h)
        sun_today.append(generation.get(t) if t < this_hour else fc.get(t, 0.0))

    prices_tomorrow = [rates.get(at(day1, h)) for h in HOURS]
    known_tomorrow = [p for p in prices_tomorrow if p is not None]
    sun_hours = [h for h in HOURS if h <= 17]
    sun_tomorrow = [fc.get(at(day1, h), 0.0) for h in sun_hours]
    strong = strong_sun_window(sun_hours, sun_tomorrow)

    age = _last_reading_age_min(now)
    grid_w = energia.get("grid_flow_w")
    use_w = energia.get("consumption_w")

    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "build": _asset_build(),
        "date_label": _day_label(now.date()),
        "now_hour": now.hour + now.minute / 60.0,
        "age_min": None if age is None else round(age, 1),
        "stale": age is None or age > TAULER_STALE_AFTER_MIN,
        "hours": HOURS,
        "today": {
            "price": [None if p is None else round(p, 4) for p in prices_today],
            "level": [price_level(p) for p in prices_today],
            "sun_real": [[h + 0.5, round(generation[at(day0, h)], 2)] for h in HOURS
                         if at(day0, h) < this_hour and at(day0, h) in generation],
            "sun_forecast": [[h + 0.5, round(fc.get(at(day0, h), 0.0), 2)] for h in HOURS
                             if at(day0, h) > this_hour and h <= 18],
            "dear_from": dear_from_hour(HOURS, prices_today, sun_today),
            "sun_kwh": energia.get("yield_today_kwh"),
            "sun_share_pct": energia.get("from_pv_pct"),
            "sun_forecast_kwh": forecast.get("total_today_kwh"),
        },
        "now": {
            "sun_kw": None if energia.get("plant_power_w") is None else energia["plant_power_w"] / 1000.0,
            "use_kw": None if use_w is None else use_w / 1000.0,
            # positiu = comprem a la xarxa; negatiu = en sobra
            "grid_kw": None if grid_w is None else grid_w / 1000.0,
        },
        "tomorrow": {
            "label": f"{_WEEKDAYS[day1.weekday()]} {day1.day}",
            "sun_kwh": forecast.get("total_tomorrow_kwh"),
            "sun_hours": sun_hours,
            "sun_kw": [round(v, 1) for v in sun_tomorrow],
            "strong_from": strong[0] if strong else None,
            "strong_to": strong[1] if strong else None,
            # L'OMIE de demà surt cap a les 13 h; abans no se'n diu cap preu.
            "price_published": len(known_tomorrow) == len(HOURS),
            "price_min": round(min(known_tomorrow), 2) if known_tomorrow else None,
            "price_max": round(max(known_tomorrow), 2) if known_tomorrow else None,
            "price_level": price_level(min(known_tomorrow)) if known_tomorrow else None,
        },
        "inverters": _inverters(d.get("inversors") or {}),
    }


def _asset_build():
    """Canvia quan canvia el codi de la pantalla; la pàgina es recarrega sola."""
    here = os.path.dirname(os.path.abspath(__file__))
    stamps = []
    for rel in ("static/js/tauler.js", "static/css/tauler.css", "templates/tauler.html"):
        try:
            stamps.append(int(os.path.getmtime(os.path.join(here, rel))))
        except OSError:
            stamps.append(0)
    return "-".join(str(s) for s in stamps)


def get_tauler_data():
    """Dades de la pantalla de la paret, amb 30 s de memòria cau."""
    now_mono = time.monotonic()
    if _cache["value"] is not None and now_mono - _cache["ts"] < _CACHE_TTL:
        return _cache["value"]
    value = _build()
    _cache["value"], _cache["ts"] = value, now_mono
    return value
