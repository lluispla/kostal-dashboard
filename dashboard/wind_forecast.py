"""Wind-driven cheap-day outlook (7 days).

Why this exists: on the indexed tariff the day-ahead price is only known ~12 h
ahead, but the thing that collapses it in winter is peninsular wind, and wind is
forecastable several days out. This module turns an Open-Meteo wind forecast
into a national "wind index" and a rough OMIE estimate, so shiftable loads
(production batches, EV charging) can be planned 3-4 days ahead.

Validated 19/12/2026 on 92 days: index vs REE daily wind generation r = 0.93;
index vs daily OMIE r = -0.75. Days with index >= 0.35 averaged ~half the
trailing price. Caveat: that validation used Open-Meteo's past analysis, not
archived D+3 forecasts, so real skill at 3-4 days is somewhat lower.
"""

import logging
import math
import time
from datetime import timedelta

import requests

from config import INFLUXDB_BUCKET
from data import _cet_now, _hourly_records

_log = logging.getLogger(__name__)

# Representative points for the main wind regions, weighted by approximate
# installed GW. Precision of the weights matters little: the index is
# recalibrated against real OMIE prices on every refresh.
_POINTS = [
    ("Castella i Lleó", 41.8, -4.5, 6.6),
    ("Aragó", 41.5, -0.9, 5.3),
    ("Castella-la Manxa", 38.9, -1.9, 4.9),
    ("Galícia", 43.0, -7.9, 3.9),
    ("Andalusia (Cadis)", 36.4, -5.9, 3.6),
    ("Navarra", 42.6, -1.7, 1.5),
    ("Catalunya (Ebre)", 41.1, 0.5, 1.4),
    ("País Valencià int.", 39.9, -0.6, 1.3),
    ("Astúries", 43.3, -6.5, 0.8),
]
_W_TOTAL = sum(p[3] for p in _POINTS)

# Index -> REE wind GWh/day, least-squares fit on 18/09-18/12/2026 (MAE 30 GWh).
_GWH_SLOPE, _GWH_INTERCEPT = 581.0, 45.0

_HISTORY_DAYS = 92          # Open-Meteo's maximum past_days on the forecast API
_FORECAST_DAYS = 7
_CACHE_TTL_S = 3 * 3600     # weather models update every ~6 h; no need to poll more
_FAIL_BACKOFF_S = 600       # don't hammer Open-Meteo after a 429 / outage

_cache = {"ts": 0.0, "data": None, "fail_ts": 0.0}


def _capacity_factor(v_ms):
    """Generic turbine power curve: cut-in 3, rated 12, cut-out 25 m/s."""
    if v_ms is None or v_ms < 3 or v_ms > 25:
        return 0.0
    if v_ms >= 12:
        return 1.0
    return (v_ms ** 3 - 27.0) / (12.0 ** 3 - 27.0)


def _fetch_daily_index():
    """Return {date_str: index 0..1} for the past 92 days and next 7."""
    resp = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": ",".join(str(p[1]) for p in _POINTS),
            "longitude": ",".join(str(p[2]) for p in _POINTS),
            "hourly": "wind_speed_100m",
            "wind_speed_unit": "ms",
            "past_days": _HISTORY_DAYS,
            "forecast_days": _FORECAST_DAYS,
            "timezone": "Europe/Madrid",
        },
        timeout=40,
    )
    resp.raise_for_status()
    locs = resp.json()
    times = locs[0]["hourly"]["time"]
    by_day = {}
    for i, t in enumerate(times):
        speeds = [loc["hourly"]["wind_speed_100m"][i] for loc in locs]
        if any(s is None for s in speeds):
            continue
        idx = sum(_capacity_factor(s) * p[3] for s, p in zip(speeds, _POINTS)) / _W_TOTAL
        by_day.setdefault(t[:10], []).append(idx)
    # Only whole days: a partial day would bias the mean towards its sampled hours.
    return {d: sum(v) / len(v) for d, v in by_day.items() if len(v) >= 23}


def _omie_daily_means():
    """Return {date_str (Madrid): (mean EUR/MWh, hours_with_data)}."""
    recs = _hourly_records(f'''
        from(bucket: "{INFLUXDB_BUCKET}")
          |> range(start: -{_HISTORY_DAYS + 1}d, stop: 3d)
          |> filter(fn: (r) => r._measurement == "omie_prices")
          |> filter(fn: (r) => r._field == "price_eur_mwh")
          |> aggregateWindow(every: 1h, fn: mean, createEmpty: false, timeSrc: "_start")
    ''')
    by_day = {}
    for t, v in recs:
        by_day.setdefault(t.date().isoformat(), []).append(v)
    return {d: (sum(v) / len(v), len(v)) for d, v in by_day.items()}


def _fit(xs, ys):
    """Least-squares line; returns (slope, intercept, r, residual_std)."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0 or syy == 0:
        return 0.0, my, 0.0, 0.0
    slope = sxy / sxx
    intercept = my - slope * mx
    resid = [y - (slope * x + intercept) for x, y in zip(xs, ys)]
    return slope, intercept, sxy / math.sqrt(sxx * syy), math.sqrt(sum(e * e for e in resid) / n)


def _level(idx):
    """Thresholds from the 92-day validation: >=0.35 is where price roughly halves."""
    if idx >= 0.50:
        return "molt_barat", "Molt ventós — preu molt baix probable"
    if idx >= 0.35:
        return "barat", "Ventós — preu baix probable"
    if idx >= 0.15:
        return "normal", "Vent mitjà — preu normal"
    return "car", "Calma — el gas marca preu"


def get_wind_outlook():
    """7-day wind index + estimated OMIE per day. Cached 3 h."""
    now = time.time()
    if _cache["data"] and now - _cache["ts"] < _CACHE_TTL_S:
        return _cache["data"]
    if now - _cache["fail_ts"] < _FAIL_BACKOFF_S:
        return _cache["data"] or {"error": "Open-Meteo no disponible, es reintentarà"}

    try:
        index = _fetch_daily_index()
    except Exception as e:  # network, 429, malformed payload: degrade, don't crash the page
        _log.warning("wind outlook: Open-Meteo fetch failed: %s", e)
        _cache["fail_ts"] = now
        return _cache["data"] or {"error": "Open-Meteo no disponible, es reintentarà"}

    omie = _omie_daily_means()
    today = _cet_now().date()
    today_s = today.isoformat()

    # Calibrate on the last 45 complete days only: the gas price level drifts, so
    # older days would anchor the estimate to a market that no longer exists.
    cal_from = (today - timedelta(days=45)).isoformat()
    pairs = [(index[d], omie[d][0]) for d in index
             if cal_from <= d < today_s and d in omie and omie[d][1] >= 23]
    if len(pairs) >= 15:
        slope, intercept, r, resid = _fit([p[0] for p in pairs], [p[1] for p in pairs])
    else:
        slope = intercept = r = resid = None

    days = []
    for offset in range(_FORECAST_DAYS):
        d = today + timedelta(days=offset)
        ds = d.isoformat()
        if ds not in index:
            continue
        idx = index[ds]
        key, label = _level(idx)
        published = omie.get(ds)
        has_real = bool(published and published[1] >= 23)
        est = max(0.0, slope * idx + intercept) if slope is not None else None
        days.append({
            "date": ds,
            "weekday": d.weekday(),
            "offset": offset,
            "index": round(idx, 3),
            "wind_gwh": round(_GWH_SLOPE * idx + _GWH_INTERCEPT),
            "level": key,
            "label": label,
            "omie_real": round(published[0], 1) if has_real else None,
            "omie_est": round(est, 0) if est is not None else None,
            # Beyond D+4 synoptic wind forecasts lose most of their skill.
            "orientatiu": offset >= 5,
        })

    cheap = [x for x in days if x["level"] in ("barat", "molt_barat") and x["offset"] >= 1]
    data = {
        "days": days,
        "cheap_days": [x["date"] for x in cheap],
        "fit": {
            "n": len(pairs),
            "r": round(r, 2) if r is not None else None,
            "resid_eur_mwh": round(resid) if resid is not None else None,
        },
        "updated": _cet_now().strftime("%d/%m %H:%M"),
    }
    _cache.update(ts=now, data=data)
    return data
