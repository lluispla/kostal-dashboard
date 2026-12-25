# Anàlisi hivern 2026/27

Sessió del 25/08/2026. Recull les decisions i, sobretot, **l'evidència en què es basen**, perquè
d'aquí a tres mesos les taules de `/pla-hivern` no s'han de mirar sense saber sobre què estan
construïdes.

---

## 1. El context: el xoc de gas

Les operacions dels EUA/Israel contra l'Iran van començar el **28/02/2026**, exactament on la nostra
sèrie d'OMIE fa un graó. L'Iran va atacar infraestructura de GNL de Qatar i va inutilitzar ~17% de
la capacitat d'exportació qatariana (reparacions estimades en fins a 5 anys). Ormuz no està tancat:
està **tarifat**, amb peatges de fins a 2 M$ per trànsit.

OMIE mensual (€/MWh), de la nostra pròpia base de dades:

| gen\* | feb | mar | abr | mai | jun | jul | ago |
|---|---|---|---|---|---|---|---|
| 21,1 | **16,4** | **41,8** | 42,4 | 54,2 | 69,6 | 104,7 | **120,1** |

\* la sèrie comença el 24/01/2026, o sigui que el "gener" és només l'última setmana. El mes sencer
publicat va ser 71,67 €/MWh. **No fer servir el nostre gener com a referència d'hivern.**

Els nostres valors de febrer (16,4) i juliol (104,7) coincideixen exactament amb els publicats: bona
validació del col·lector després del bug PT/ES.

**La corba també s'ha aplanat.** Pic de vespre respecte de la mitjana del dia: 3,94× al febrer,
1,49× a l'agost. Amb el gas marcant preu les 24 h desapareixen les nits barates — i això és el que
invalida l'arbitratge nocturn que es feia abans de tenir plaques.

Forward: **OMIP Q1-2027 a 57,20 €/MWh** (13/08/2026), menys de la meitat del spot d'agost.

---

## 2. Què fan les plaques (i què no poden fer a l'hivern)

Contrafactual calculat amb el motor de reconstrucció: mateix consum, mateixes hores, mateixa
fórmula, però importat tot de la xarxa.

| mes | import | consum | energia AMB | SENSE plaques | estalviat |
|---|---:|---:|---:|---:|---:|
| març | 5.805 | 9.961 | 776 € | 1.163 € | 387 € |
| abril | 4.212 | 9.437 | 445 € | 775 € | 329 € |
| maig | 4.875 | 10.860 | 517 € | 902 € | 385 € |
| juny | 4.014 | 11.462 | 481 € | 1.103 € | 622 € |
| juliol | 2.920 | 9.071 | 586 € | 1.474 € | 888 € |
| **total** | 21.826 | 50.791 | **2.805 €** | **5.417 €** | **2.612 €** |

**0,0552 €/kWh consumit en comptes de 0,1067.** I l'estalvi *creix* amb el preu (387 € al març,
888 € al juliol): la pujada augmenta el valor de la inversió, no el redueix.

Però al gener produiran ~2.300 kWh sobre un consum de 9.979 (23%, contra el 68% del juliol).
Import estimat de gener ~7.700 kWh, gairebé el triple dels 2.920 del juliol, i amb peatges de grup A.

---

## 3. Decisió A — potència contractada (la urgent)

**Mesurat**, no estimat: KSEM quart-horari jun–ago 2026, escalat al comptador oficial amb els
factors de calibració.

| quan | càrrega BRUTA | neta de xarxa | solar | període |
|---|---:|---:|---:|---|
| 17/06 11:45 | **68,2 kW** | 26,2 | 42,1 | P3 |
| 03/06 13:30 | 68,0 | 22,0 | 46,0 | P3 |
| 21/07 16:30 | 59,0 | 28,4 | 30,6 | P2 |

A l'estiu el sol tapa 40 kW d'aquestes puntes. **A l'hivern, amb el sol a zero, surten totes de la
xarxa.** Dimensionament si cauen en P1 (Te = 2,853164 €/kW, i la fórmula suma *tots* els quarts):

| Pc | quarts >Pc | excés/mes | terme potència/mes | total/mes |
|---:|---:|---:|---:|---:|
| 44 | 181 | 996 € | +13,6 € | 1.010 € |
| 48 | 93 | 462 € | +20,4 € | 482 € |
| 52 | 40 | 194 € | +27,2 € | 221 € |
| **60** | 9 | **44 €** | +40,8 € | **85 €** |

**Recomanació: 60 kW a P1, P2 i P3** (~75 €/mes de terme addicional sumant els tres). Entra dins dels
69 kW de drets: sense obra. Alternativa sense cost fix: **esglaonar l'arrencada** de les tres
impressores, que la punta és la fase d'escalfament.

P6 ja té 69 kW, o sigui que imprimir de nit no té risc d'excés — però l'energia hi és més cara amb
el gas marcant preu.

> **Anul·la** la recomanació antiga de baixar P1 a 30 kW, i també una xifra intermèdia de 48 kW
> d'aquesta mateixa sessió, que es basava en un model d'11 kW per impressora (el nominal del
> detector de consum). La realitat mesurada és molt més alta.

---

## 4. Decisió B — fixa vs indexada

Contracte **sense permanència** (venciment 26/02/2027): es pot canviar quan sigui.

Break-even, cost de l'energia per a un mes d'hivern a 5.806 kWh (proxy: març 2026 oficial):

| mes | grup | xoc persisteix | futurs OMIP | reversió pre-xoc |
|---|---|---|---|---|
| novembre | B | 0,2413 €/kWh | 0,1622 | 0,1055 |
| des/gen/feb | A | **0,2581** | 0,1789 | 0,1223 |

Payoff des–feb (~20.000 kWh): a una fixa de 0,20 €/kWh arrisques ~460 € per protegir-ne ~1.265,
aproximadament **1 a 3**. La reversió als 18 €/MWh del febrer no és realista mentre Ormuz estigui
tarifat — el propi forward diu 57.

**Llindars: ≤0,18 sí clar · fins a ~0,20 compensa · per sobre de ~0,22 no.**
Demanar-los per **octubre–març o desembre–febrer, no Cal-27**, i **amb preus per període, no plans**:
una fixa plana mata l'arbitratge horari, i el diferencial P1/P6 d'una fixa per períodes convertiria
l'estalvi horari en determinista.

El motiu més fort no és la geopolítica: el **gener de 2026 l'OMIE va fer 71,67 €/MWh i el febrer
16,41**, quatre vegades dins del mateix hivern i tots dos abans de la guerra. Una fixa compra la
sortida d'aquesta variància.

---

## 5. Decisió C — horari: no tocar res

L'operativa és **impressió de nit desatesa + post-procés de dia**. El model de consum dona el
repartiment: la **impressió és el 76,5%** de la càrrega (40.788 de 53.327 kWh, mar–ago) i la base no
impressora són només **~2,75 kW plans** tot el dia. Tres quartes parts de la factura es mouen amb un
temporitzador, sense tocar cap torn.

Gener, grup A, mateix consum diari en blocs de durada diferent (pitjor cas dels dos règims):

| bloc | punta kW | millor inici | €/dia |
|---|---:|---|---:|
| 8 h | 33,5 | 09h | 46,80 |
| **9 h** | 30,1 | **09h** | **47,95** |
| 12 h | 23,2 | 06h | 52,22 |
| 14 h | 20,3 | 04h | 53,44 |
| 14 h a les 09h *(l'anterior)* | 20,3 | — | 61,70 |

**Escurçar la construcció val gairebé el doble que reprogramar-la.** I amb blocs de 9 h les 09:00
tornen a ser l'òptim: el bloc acaba a les 18:00 i s'escapa senceres de les 19–21h, el tram més car
del dia en qualsevol règim. Amb **tres impressores simultànies** encara més clar: 57,29 €/dia a les
09h contra 71,13 a les 04h i 85,95 a les 22h.

La recomanació d'arrencar a les **04:00 només val si es torna a construccions de 14 h**. I tornar a
l'antic torn de 22:00 seria avui la *pitjor* opció de totes: l'arbitratge nocturn funcionava amb el
mercat d'abans, no amb aquest.

La rotació de períodes 3.0TD **no** és motiu per canviar horaris: mou el *nivell* de preu, no la
*forma* del dia. Juliol és grup A com desembre–febrer i tot i així el 09–19h ja hi era òptim.

---

## 6. Canvis de codi d'aquesta sessió

- **`other_costs` per (mes, període)** — deriva mes a mes (P6 0,0406 al març → 0,0222 al juny)
  perquè conté components d'ajust de mercat. `_resolve_cf_other(cf, period, when)` resol
  by_month → by_period (escalar o dict `{summer, winter}`) → escalar.
  Regenerar amb `tools/fit_other_costs_by_month.py` després de cada factura.
- **`contracted_power_kw_history`** — el contracte era 69 kW plans fins a l'11/03/2026. Reconstruir
  factures velles amb les potències d'avui infravalorava el terme de potència un 45%.
- **Parser d'Iberdrola reescrit** — no matxejava res i tots els JSON tenien 0 kWh. 11 mesos
  re-parsejats: baseline pre-plaques de ~93.500 kWh/any, 254 kWh/dia, amb **gener com a mes punta**
  (311,8 kWh/dia) i agost com a mínim (200,3).
- **`bono_social`** 0,019121 → 0,024688 €/dia.
- **Pàgina `/pla-hivern`** amb indicador de règim de mercat en viu.

Resultat: les **7 factures de Som reconstrueixen a −0,2% en total** (abans, fins a −12%).

| factura | energia | net |
|---|---:|---:|
| 26–28/02 | +9,7% | +5,9% |
| 01–11/03 | −1,0% | −0,8% |
| 12–31/03 | +0,2% | −0,2% |
| abril | −0,2% | −0,1% |
| maig | −0,8% | −1,0% |
| juny | +0,3% | +0,4% |
| juliol | −0,2% | −0,2% |

L'única que queda fora és la de 3 dies del febrer, que és la que **no té dada oficial** (només KSEM).

---

## 7. Convenció d'hores (qüestió tancada)

`official_meter`, `ksem` i `omie` indexen **tots** l'hora H com «l'hora que acaba a H». Provat contra
els comptadors KSEM crus: correlació **0,9930** a H−1 contra 0,8056 a H. Com que les tres sèries
coincideixen, **la facturació és internament coherent i quadra amb les factures — no s'ha de tocar
la ingesta ni desplaçar el KSEM.**

L'únic afectat són les vistes de rellotge: el gràfic OMIE i qualsevol perfil per hora van **una hora
tard**. L'OMIE real de juliol té el mínim a les 13h i el màxim a les 21h; llegit de la sèrie
agregada surten les 14h i les 22h.

---

## 8. Límits d'aquesta anàlisi

- Volum d'hivern estimat des del març 2026 oficial i del consum Iberdrola 2025. Solar de desembre
  modelada escalant la forma de l'1–28 de març (CET pur, sense el canvi d'hora) a ~62–77 kWh/dia.
- El règim «gas marginant» fa servir la corba d'agost 2026 **desplaçada una hora** per passar-la a
  horari d'hivern. És un escenari, no una previsió.
- Model de dies laborables amb un sol bloc per màquina. Encadenar dues construccions al dia torna al
  cas llarg i puja la punta.
- Els futurs OMIP són del 13/08/2026 i el panorama geopolític es movia ràpid. **Recomprovar abans de
  signar res.**

## 9. Pendents

- Demanar pressupostos de fixa per períodes i carregar-los a `offers.json` per passar-los pel
  comparador amb el consum d'hivern real.
- Falten els PDFs d'Iberdrola de feb-2025 (3 dies) i feb-2026 (l'última): els dos mesos que surten a
  0 kWh al gràfic de tendències.
- Al març de 2027, refer-ho tot amb un hivern sencer d'horàries reals i actualitzar les taules fixes
  de `/pla-hivern` a mà.
- Les alertes de Telegram continuen mortes (401) i el PIKO 15 fa des del 31/07 sense donar senyal.
