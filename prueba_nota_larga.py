"""Prueba larga de la nota (pedida el 11-dic-2026: 2023-2025 es poco).
Parte A, solo precios (63 empresas, desde 2000 o lo más antiguo de Yahoo, en euros): cada fin de mes se ordena el grupo
por momentum 12-1 y por tendencia (precio frente a su media de 200 sesiones) y se mira la rentabilidad de los 12 meses
siguientes frente a la media del grupo ese mes.
Parte B, cuentas oficiales de la SEC (empresas de EE. UU. del buscador, 10-K desde 2009): calidad (ROE, margen,
deuda, F-Score, rentabilidad bruta) y valoración (beneficio/capitalización, EBIT/valor empresa) con las cuentas que se
conocían el día que se publicaron (fecha de presentación del 10-K), y la rentabilidad de los 12 meses siguientes.
Límites: el grupo está elegido hoy (empresas que han ido bien: sesgo de supervivencia), así que lo que se mide es si la
nota ordena bien DENTRO del grupo, no si el grupo bate al índice. Escribe prueba_nota_larga.json."""
import json, time, datetime as dt, urllib.request
import pandas as pd
import yfinance as yf
from buscador import UNIVERSO, fx

UA = {"User-Agent": "robot-datos-inversion research-bot@example.com"}
INICIO_PRECIOS = "1999-01-01"
EEUU = [t for t in UNIVERSO if "." not in t or t == "BRK-B"]


# ---------- utilidades ----------
def _pct(s):
    return s.rank(pct=True)


def evaluar(df, col, grupo, alto_bueno=True):
    """Tercio mejor menos tercio peor (exceso a 12 meses frente a la media de su grupo), media y por año."""
    d = df.dropna(subset=[col, "exceso"]).copy()
    if len(d) < 40:
        return None
    d["r"] = d.groupby(grupo)[col].transform(_pct)
    if not alto_bueno:
        d["r"] = 1 - d["r"]
    d["tercio"] = pd.cut(d["r"], [0, 1 / 3, 2 / 3, 1.0001], labels=["peor", "medio", "mejor"], include_lowest=True)
    por = d.groupby(["ano", "tercio"], observed=True)["exceso"].mean().unstack()
    if "mejor" not in por or "peor" not in por:
        return None
    dif = (por["mejor"] - por["peor"]).dropna()
    alto, bajo = d[d["tercio"] == "mejor"], d[d["tercio"] == "peor"]
    return {"casos": int(len(d)), "desde": int(d["ano"].min()), "hasta": int(d["ano"].max()),
            "tercio_mejor_pct": round(alto["exceso"].mean() * 100, 1), "tercio_peor_pct": round(bajo["exceso"].mean() * 100, 1),
            "diferencia_pct": round(dif.mean() * 100, 1), "anos_a_favor": f"{int((dif > 0).sum())} de {len(dif)}",
            "por_ano": {str(int(k)): round(v * 100, 1) for k, v in dif.items()}}


# ---------- parte A: precios desde 2000 ----------
def parte_precios():
    filas = []
    for tk in UNIVERSO:
        try:
            t = yf.Ticker(tk)
            h = t.history(start=INICIO_PRECIOS, auto_adjust=True)
            px = h["Close"].dropna()
            px.index = pd.to_datetime(px.index).tz_localize(None).normalize()
            try:
                moneda = t.fast_info.currency
            except Exception:
                moneda = (t.info or {}).get("currency")
            f = fx(moneda, px.index)
            if f is not None:
                px = px / f
        except Exception as e:
            print("sin precios", tk, e)
            continue
        if len(px) < 300:
            continue
        ma200 = px.rolling(200).mean()
        mes = px.resample("ME").last()
        for i in range(12, len(mes) - 12):
            m = mes.index[i]
            p, p1, p12, pf = mes.iloc[i], mes.iloc[i - 1], mes.iloc[i - 12], mes.iloc[i + 12]
            mm = ma200.asof(m)
            filas.append({"ticker": tk, "mes": m.strftime("%Y-%m"), "ano": m.year,
                          "momentum": p1 / p12 - 1 if p12 else None,
                          "tendencia": p / mm - 1 if mm and mm == mm else None,
                          "ret": pf / p - 1 if p else None})
        time.sleep(0.3)
    df = pd.DataFrame(filas).dropna(subset=["ret"])
    df["exceso"] = df["ret"] - df.groupby("mes")["ret"].transform("mean")
    res = {}
    for col, txt in [("momentum", "Momentum 12-1 (Jegadeesh y Titman)"), ("tendencia", "Tendencia: precio frente a su media de 200 sesiones")]:
        r = evaluar(df, col, "mes")
        if r:
            r["que_es"] = txt
            res[col] = r
    # el filtro que usamos: ¿qué pasa al comprar por debajo de la media de 200?
    d = df.dropna(subset=["tendencia"])
    filtro = {"sobre_media200": {"casos": int((d["tendencia"] > 0).sum()), "exceso_12m_pct": round(d[d["tendencia"] > 0]["exceso"].mean() * 100, 2)},
              "bajo_media200": {"casos": int((d["tendencia"] <= 0).sum()), "exceso_12m_pct": round(d[d["tendencia"] <= 0]["exceso"].mean() * 100, 2)}}
    return res, filtro, int(df["ticker"].nunique()), int(len(df))


# ---------- parte B: cuentas de la SEC ----------
def _get(url):
    req = urllib.request.Request(url, headers=UA)
    return json.loads(urllib.request.urlopen(req, timeout=40).read().decode("utf-8"))


def _anuales(facts, nombres, duracion):
    """{fin de ejercicio: (valor, fecha de presentación)} con la primera vez que se publicó en un 10-K."""
    for ns in ("us-gaap", "dei"):
        for n in nombres:
            u = facts.get(ns, {}).get(n)
            if not u:
                continue
            out = {}
            for unidad, filas in u["units"].items():
                for x in filas:
                    if x.get("form") not in ("10-K", "10-K/A") or x.get("val") is None:
                        continue
                    if duracion:
                        if not x.get("start"):
                            continue
                        dias = (pd.Timestamp(x["end"]) - pd.Timestamp(x["start"])).days
                        if not 340 <= dias <= 380:
                            continue
                    fin = x["end"]
                    if fin not in out or x["filed"] < out[fin][1]:
                        out[fin] = (float(x["val"]), x["filed"])
            if out:
                return out
    return {}


def _acciones(facts):
    """Acciones en circulación de la portada de cada 10-K (suma de clases), por fecha de presentación."""
    u = facts.get("dei", {}).get("EntityCommonStockSharesOutstanding")
    out = {}
    if not u:
        return out
    for x in u["units"].get("shares", []):
        if x.get("form") in ("10-K", "10-K/A"):
            out.setdefault(x["filed"], {}).setdefault(x["end"], 0.0)
            out[x["filed"]][x["end"]] += float(x["val"])
    return {f: max(v.values()) for f, v in out.items()}


C = {
    "ni": (["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"], True),
    "rev": (["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "RevenuesNetOfInterestExpense"], True),
    "ebit": (["OperatingIncomeLoss"], True),
    "gp": (["GrossProfit"], True),
    "cogs": (["CostOfGoodsAndServicesSold", "CostOfRevenue", "CostOfGoodsSold"], True),
    "cfo": (["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"], True),
    "ta": (["Assets"], False),
    "ca": (["AssetsCurrent"], False),
    "cl": (["LiabilitiesCurrent"], False),
    "ltd": (["LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"], False),
    "eq": (["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"], False),
    "cash": (["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"], False),
}


def _precio_sin_ajustar(t):
    """Precio tal como cotizaba ese día (sin ajustar splits) y precio con dividendos para la rentabilidad."""
    h = t.history(start="2008-01-01", auto_adjust=False)
    h.index = pd.to_datetime(h.index).tz_localize(None).normalize()
    close = h["Close"].dropna()
    adj = (h["Adj Close"] if "Adj Close" in h else h["Close"]).dropna()
    raw = close.copy()
    sp = t.splits
    if sp is not None and len(sp):
        sp.index = pd.to_datetime(sp.index).tz_localize(None).normalize()
        for fecha, ratio in sp.items():
            if ratio and ratio > 0:
                raw.loc[raw.index < fecha] = raw.loc[raw.index < fecha] * ratio
    return raw, adj


def parte_sec():
    try:
        mapa = _get("https://www.sec.gov/files/company_tickers.json")
        cik = {v["ticker"].upper(): int(v["cik_str"]) for v in mapa.values()}
    except Exception as e:
        return None, f"sin lista de la SEC: {e}"
    filas = []
    for tk in EEUU:
        c = cik.get(tk.upper()) or cik.get(tk.upper().replace("-", "."))
        if not c:
            continue
        try:
            facts = _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json")["facts"]
            t = yf.Ticker(tk)
            raw, adj = _precio_sin_ajustar(t)
            sector = ((t.info or {}).get("sector") or "").lower()
        except Exception as e:
            print("sin datos SEC", tk, e)
            continue
        time.sleep(0.2)  # la SEC pide no pasar de 10 peticiones por segundo
        v = {k: _anuales(facts, n, dur) for k, (n, dur) in C.items()}
        acc = _acciones(facts)
        financiera = "financial" in sector
        fines = sorted(v["ni"])
        for i, fin in enumerate(fines):
            if i == 0:
                continue
            ant = fines[i - 1]
            if (pd.Timestamp(fin) - pd.Timestamp(ant)).days > 400:
                continue
            g = lambda k, f=fin: (v[k].get(f) or (None, None))[0]
            publicado = v["ni"][fin][1]
            dia = pd.Timestamp(publicado) + pd.Timedelta(days=1)
            fin_r = dia + pd.Timedelta(days=365)
            if fin_r > adj.index[-1] or dia < adj.index[0]:
                continue
            ni, ni0, ta, ta0 = g("ni"), g("ni", ant), g("ta"), g("ta", ant)
            rev, rev0, eq, cfo = g("rev"), g("rev", ant), g("eq"), g("cfo")
            ebit, ltd, ltd0 = g("ebit"), g("ltd"), g("ltd", ant)
            ca, cl, ca0, cl0 = g("ca"), g("cl"), g("ca", ant), g("cl", ant)
            gp = g("gp") if g("gp") is not None else (rev - g("cogs") if rev is not None and g("cogs") is not None else None)
            gp0 = g("gp", ant) if g("gp", ant) is not None else (rev0 - g("cogs", ant) if rev0 is not None and g("cogs", ant) is not None else None)
            # F-Score de Piotroski con lo que haya (se escala a 9 si hay al menos 6 pruebas)
            pr = []
            roa, roa0 = (ni / ta if ni is not None and ta else None), (ni0 / ta0 if ni0 is not None and ta0 else None)
            pr.append(None if roa is None else roa > 0)
            pr.append(None if cfo is None else cfo > 0)
            pr.append(None if roa is None or roa0 is None else roa > roa0)
            pr.append(None if cfo is None or ni is None else cfo > ni)
            pr.append(None if None in (ltd, ltd0, ta, ta0) else ltd / ta <= ltd0 / ta0)
            pr.append(None if None in (ca, cl, ca0, cl0) or not cl or not cl0 else ca / cl >= ca0 / cl0)
            filed0 = v["ni"][ant][1]
            s, s0 = acc.get(publicado), acc.get(filed0)
            pr.append(None if not s or not s0 else s <= s0 * 1.005)
            pr.append(None if None in (gp, gp0, rev, rev0) or not rev or not rev0 else gp / rev >= gp0 / rev0)
            pr.append(None if None in (rev, rev0, ta, ta0) or not ta or not ta0 else rev / ta >= rev0 / ta0)
            hechas = [x for x in pr if x is not None]
            fscore = round(sum(hechas) * 9 / len(hechas)) if len(hechas) >= 6 else None
            p_raw, a0, a1 = raw.asof(dia), adj.asof(dia), adj.asof(fin_r)
            mcap = p_raw * s if p_raw and s else None
            o = {"ticker": tk, "ano": dia.year, "cohorte": dia.year, "fin_ejercicio": fin, "publicado": publicado,
                 "roe": ni / eq if ni is not None and eq and eq > 0 else None,
                 "margen": ebit / rev if ebit is not None and rev else None,
                 "deuda_capital": ltd / eq if ltd is not None and eq and eq > 0 else None,
                 "fscore": fscore, "rent_bruta": gp / ta if gp is not None and ta else None,
                 "rent_beneficio": ni / mcap if ni is not None and mcap else None,
                 "ebit_ve": ebit / (mcap + (ltd or 0) - (g("cash") or 0)) if ebit is not None and mcap and not financiera and mcap + (ltd or 0) - (g("cash") or 0) > 0 else None,
                 "ret": a1 / a0 - 1 if a0 and a1 else None}
            # datos imposibles (clases de acciones raras, cambios de moneda): fuera
            if o["rent_beneficio"] is not None and abs(o["rent_beneficio"]) > 0.5:
                o["rent_beneficio"] = o["ebit_ve"] = None
            filas.append(o)
    df = pd.DataFrame(filas).dropna(subset=["ret"])
    if df.empty:
        return None, "sin casos"
    df["exceso"] = df["ret"] - df.groupby("cohorte")["ret"].transform("mean")
    for col, alto in [("roe", True), ("margen", True), ("deuda_capital", False), ("fscore", True), ("rent_bruta", True),
                      ("rent_beneficio", True), ("ebit_ve", True)]:
        r = df.groupby("cohorte")[col].transform(_pct)
        df["p_" + col] = r if alto else 1 - r
    df["calidad"] = df[["p_roe", "p_margen", "p_deuda_capital", "p_fscore", "p_rent_bruta"]].mean(axis=1, skipna=True)
    df["valoracion"] = df[["p_rent_beneficio", "p_ebit_ve"]].mean(axis=1, skipna=True)
    df["nota_parcial"] = (30 * df["calidad"] + 20 * df["valoracion"].fillna(0.5)) / 50
    res = {}
    for col, alto, txt in [("nota_parcial", True, "Nota parcial con cuentas oficiales (calidad 30 + valoración 20)"),
                           ("calidad", True, "Bloque de calidad"), ("valoracion", True, "Bloque de valoración"),
                           ("fscore", True, "F-Score de Piotroski"), ("rent_bruta", True, "Rentabilidad bruta sobre activos"),
                           ("roe", True, "ROE"), ("margen", True, "Margen operativo"), ("rent_beneficio", True, "Beneficio / capitalización"),
                           ("ebit_ve", True, "EBIT / valor empresa"), ("deuda_capital", False, "Poca deuda")]:
        r = evaluar(df, col, "cohorte", alto)
        if r:
            r["que_es"] = txt
            res[col] = r
    f = df.dropna(subset=["fscore"])
    fs = {}
    for nombre, m in [("fscore_3_o_menos", f["fscore"] <= 3), ("fscore_4_a_6", f["fscore"].between(4, 6)), ("fscore_7_o_mas", f["fscore"] >= 7)]:
        g_ = f[m]
        if len(g_):
            fs[nombre] = {"casos": int(len(g_)), "exceso_medio_12m_pct": round(g_["exceso"].mean() * 100, 1),
                          "baten_al_grupo_pct": round((g_["exceso"] > 0).mean() * 100)}
    return {"resultados": res, "fscore_y_venta": fs, "casos": int(len(df)), "empresas": int(df["ticker"].nunique()),
            "desde": int(df["ano"].min()), "hasta": int(df["ano"].max())}, None


ESTUDIOS = [
    {"estudio": "Jegadeesh y Titman (1993), Journal of Finance", "periodo": "EE. UU. 1965-1989",
     "dice": "Comprar las ganadoras de 3-12 meses y vender las perdedoras rindió alrededor de un 1 % al mes; el efecto se repite en casi todos los mercados y décadas posteriores."},
    {"estudio": "Fama y French (1993 y 2015)", "periodo": "EE. UU. 1963-2013",
     "dice": "Las empresas baratas (valor) y las más rentables (factor RMW) rinden más a largo plazo; la rentabilidad se suma al valor en su modelo de 5 factores."},
    {"estudio": "Novy-Marx (2013), Journal of Financial Economics", "periodo": "EE. UU. 1963-2010",
     "dice": "La rentabilidad bruta sobre activos predice rentabilidades tanto como el valor, y combinada con él funciona mejor."},
    {"estudio": "Asness, Frazzini y Pedersen, «Quality minus junk» (2019)", "periodo": "24 países, 1957-2016",
     "dice": "Las empresas de calidad (rentables, que crecen, seguras y que reparten) baten a las de baja calidad con una prima positiva y significativa en casi todos los países."},
    {"estudio": "Piotroski (2000), Journal of Accounting Research", "periodo": "EE. UU. 1976-1996",
     "dice": "Entre empresas baratas, las de F-Score alto batieron a las de F-Score bajo en torno a un 23 % al año; Walkshäusl (2020) lo encuentra también fuera de EE. UU. y en grandes empresas."},
]


def main():
    out = {"generado_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "metodo": __doc__.strip(),
           "estudios": ESTUDIOS}
    try:
        res, filtro, n_emp, n = parte_precios()
        out["precios"] = {"resultados": res, "filtro_media200": filtro, "empresas": n_emp, "casos": n}
    except Exception as e:
        out["precios"] = {"error": str(e)[:200]}
    try:
        sec, err = parte_sec()
        out["cuentas_sec"] = sec if sec else {"error": err}
    except Exception as e:
        out["cuentas_sec"] = {"error": str(e)[:200]}
    json.dump(out, open("prueba_nota_larga.json", "w"), ensure_ascii=False, indent=1, default=str)
    p = out["precios"].get("resultados", {})
    s = (out["cuentas_sec"] or {}).get("resultados", {})
    print({k: (v["diferencia_pct"], v["anos_a_favor"]) for k, v in {**p, **s}.items()})


if __name__ == "__main__":
    main()
