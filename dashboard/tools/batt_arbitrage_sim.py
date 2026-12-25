"""Battery grid-arbitrage simulation on real hourly import + full Som formula.

Why: the OMIE-only first pass ignored tolls/charges, real load and the
contracted-power ceiling. This replays every hour since the indexed contract
started and finds the cost-optimal charge/discharge with dynamic programming.
Read-only: queries Influx, writes nothing.
"""
import sys, json, math
from collections import defaultdict
sys.path.insert(0, "/app")
import data as D
from data import _hourly_records, _get_period, _resolve_cf_other, _load_indexed_tariff, _load_pricing
from config import INFLUXDB_BUCKET as B

START = "2026-03-12T00:00:00Z"   # current contracted powers apply from 12/03
def q(meas, field, fn):
    recs = _hourly_records(f'''from(bucket: "{B}") |> range(start: {START})
      |> filter(fn: (r) => r._measurement == "{meas}" and r._field == "{field}")
      |> aggregateWindow(every: 1h, fn: {fn}, createEmpty: false)''')
    return {t.replace(minute=0, second=0, microsecond=0): v for t, v in recs}
omie = q("omie_prices", "price_eur_kwh", "mean")
off = q("official_meter", "import_kwh", "sum")
ks = q("ksem", "energy_import_total", "spread")
# KSEM over/under-reads vs the distributor meter; scale it by the ratio measured
# on the hours where both exist, and use it only where the official CSV is missing.
both = [h for h in off if h in ks and ks[h] > 0]
fac = sum(off[h] for h in both) / sum(ks[h] for h in both)
imp = {h: off[h] if h in off else ks[h] * fac for h in set(off) | set(ks)}
hours = sorted(h for h in omie if h in imp and 0 <= imp[h] < 150)
print(f"hours={len(hours)} {hours[0]} -> {hours[-1]} | official {sum(1 for h in hours if h in off)} h, ksem x{fac:.3f} for the rest")

t = _load_indexed_tariff(); cf = t["contract_formula"]; pr = _load_pricing()
cp = pr["contracted_power_kw"]; iee = 1 + pr["taxes"]["electricity_tax_pct"] / 100.0
def rate(h):
    p = _get_period(h)
    inner = (omie[h] + _resolve_cf_other(cf, p, h)) * (1 + cf.get("loss_coefficient", 0)) + cf.get("efficiency_fund_eur_kwh", 0) + t["margin"]
    return (cf.get("adjustment_multiplier", 1) * inner + t["peajes"][p] + t["cargos"][p]) * iee, p
R = [rate(h) for h in hours]
base = sum(imp[h] * r for h, (r, _) in zip(hours, R))
tot = sum(imp[h] for h in hours)
days = len(hours) / 24
print(f"baseline: {tot:.0f} kWh, {base:.0f} EUR ex-IVA (IEE incl.), avg {base/tot:.4f} EUR/kWh, {days:.0f} days")

ETA = math.sqrt(0.90)   # one-way efficiency, 90 % round trip
N = 30                  # SoC grid steps
def sim(cap, daily_reset):
    usable = cap * 0.9          # 90 % depth of discharge
    pw = cap * 0.5              # 0.5C inverter
    step = usable / N
    INF = 1e18
    V = [0.0] * (N + 1)         # cost-to-go after the last hour
    choice = []
    for i in range(len(hours) - 1, -1, -1):
        h = hours[i]; r, p = R[i]; load = imp[h]
        # Charging must not push grid draw over contracted power (excess-power fees)
        max_ch = max(0.0, min(pw, cp[p] - load))     # kWh from grid this hour
        max_dis = min(pw, load)                      # no export allowed: only offset own import
        up = int(max_ch * ETA / step + 1e-9); dn = int(max_dis / ETA / step + 1e-9)
        nV = [INF] * (N + 1); ch = [0] * (N + 1)
        for s in range(N + 1):
            best = INF; bk = 0
            for k in range(-min(dn, s), min(up, N - s) + 1):
                c = (k * step / ETA * r) if k > 0 else (k * step * ETA * r)
                v = c + V[s + k]
                if v < best: best = v; bk = k
            nV[s] = best; ch[s] = bk
        if daily_reset and h.hour == 0:
            # Conservative variant: battery must start each day empty, i.e. it
            # never relies on knowing prices beyond the published day-ahead.
            nV = [nV[0]] + [INF] * N
        V = nV; choice.append(ch)
    choice.reverse()
    s = 0; save = 0.0; thr = 0.0; bym = defaultdict(float)
    for i, h in enumerate(hours):
        k = choice[i][s]; r, _ = R[i]
        c = (k * step / ETA * r) if k > 0 else (k * step * ETA * r)
        save -= c; bym[h.strftime("%Y-%m")] -= c
        if k < 0: thr += -k * step
        s += k
    return save, thr / usable, bym
print("cap_kWh mode   save_EUR  EUR/yr  EUR/kWh/yr  cycles/yr  payback@300  @400")
res = {}
for cap in (20, 30, 50, 100):
    for mode in (True, False):
        sv, cyc, bym = sim(cap, mode)
        yr = sv / days * 365
        print(f"{cap:6d} {'daily' if mode else 'fores'} {sv:9.0f} {yr:7.0f} {yr/cap:10.1f} {cyc/days*365:9.0f} {300*cap/yr:10.1f} {400*cap/yr:6.1f}")
        if mode: res[cap] = bym
print("monthly savings EUR (daily mode):")
for m in sorted(res[50]): print(m, " ".join(f"{cap}kWh:{res[cap][m]:6.0f}" for cap in res))
