"""Fit other_costs per (month, period) from every invoice with official data."""
import sys, collections, json
sys.path.insert(0,'/app')
from datetime import datetime, timedelta
from data import _hourly_records, _get_period, _CET, _load_indexed_tariff
from config import INFLUXDB_BUCKET as B, PRICING_PATH
from invoice import list_invoices

tar=_load_indexed_tariff(); cf=tar["contract_formula"]
pe=tar["peajes"]; ca=tar["cargos"]; mult=cf["adjustment_multiplier"]; loss=cf["loss_coefficient"]
fe=cf["efficiency_fund_eur_kwh"]; mg=tar["margin"]

pool=collections.defaultdict(lambda: {"num":0.0,"den":0.0})   # (month_key, period)
for inv in list_invoices():
    if inv.get("supplier")!="som_energia" or not inv.get("rates"): continue
    d1=datetime.strptime(inv["billing_start"],"%d/%m/%Y").replace(tzinfo=_CET)
    d2=datetime.strptime(inv["billing_end"],"%d/%m/%Y").replace(tzinfo=_CET)+timedelta(days=1)
    off=_hourly_records(f'from(bucket:"{B}") |> range(start:{d1.isoformat()},stop:{d2.isoformat()}) '
                        f'|> filter(fn:(r)=>r._measurement=="official_meter" and r._field=="import_kwh")')
    if not off: continue
    om={t.replace(minute=0,second=0,microsecond=0):v for t,v in _hourly_records(
        f'from(bucket:"{B}") |> range(start:{d1.isoformat()},stop:{d2.isoformat()}) '
        f'|> filter(fn:(r)=>r._measurement=="omie_prices" and r._field=="price_eur_kwh") '
        f'|> aggregateWindow(every:1h,fn:mean,createEmpty:false)')}
    acc=collections.defaultdict(lambda:{"k":0.0,"ko":0.0})
    for t,k in off:
        th=t.replace(minute=0,second=0,microsecond=0)
        if k<=0 or th not in om: continue
        acc[_get_period(th)]["k"]+=k; acc[_get_period(th)]["ko"]+=k*om[th]
    mk=f"{d1.year:04d}-{d1.month:02d}"
    for p,a in acc.items():
        ir=inv["rates"].get(p,0)
        if ir<=0 or a["k"]<1: continue
        x=((ir-pe[p]-ca[p])/mult-fe-mg)/(1+loss)-a["ko"]/a["k"]
        pool[(mk,p)]["num"]+=x*a["k"]; pool[(mk,p)]["den"]+=a["k"]

by_month=collections.defaultdict(dict)
for (mk,p),a in sorted(pool.items()):
    by_month[mk][p]=round(a["num"]/a["den"],6)
print(json.dumps(by_month, indent=2, sort_keys=True))

d=json.load(open(PRICING_PATH))
for block in (d["energy"]["contract_formula"],
              d["scenarios"]["som_indexada"]["contract_formula"]):
    bm=dict(block.get("other_costs_eur_kwh_by_month") or {})
    for k,v in by_month.items():
        bm.setdefault(k,{}).update(v)
    block["other_costs_eur_kwh_by_month"]=bm
d["energy"]["contract_formula"]["_other_costs_by_month_note"]=(
    "Per-(month, period) other_costs back-fitted from each invoice's own per-period rate against the "
    "full-month official hourly meter curve. These drift month to month (P6: 0.0428 Mar -> 0.0223 Jun) "
    "because 'other costs' carries market adjustment components, so no scalar reproduces the whole "
    "series. by_month wins for months that have an invoice; other_costs_eur_kwh_by_period is the "
    "fallback for months that do not (predictions). Regenerate with tools/fit_other_costs_by_month.py "
    "after storing a new invoice."
)
json.dump(d, open(PRICING_PATH,'w'), indent=2, ensure_ascii=False)
print("\nwritten to", PRICING_PATH)
