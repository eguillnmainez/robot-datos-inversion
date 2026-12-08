"""Prueba histórica de la nota (la parte que se puede reconstruir con datos gratis).
Yahoo da 4-5 años de cuentas anuales: para cada empresa del buscador y cada ejercicio se calculan, con las cuentas
publicadas (se suponen conocidas 90 días después del cierre), la calidad (ROE, margen, deuda, F-Score, rentabilidad bruta),
la valoración (beneficio/capitalización y EBIT/valor empresa con el precio de ese día) y el momentum 12-1, y se mira
qué pasó en los 12 meses siguientes, en euros, frente a la media del grupo ese mismo año.
Límites: no hay revisiones de analistas ni 13F históricos (35 de los 100 puntos), pocas cohortes (2021-2025) y el grupo
está elegido hoy (sesgo de supervivencia). Escribe prueba_nota.json."""
import json, datetime as dt
import pandas as pd
import yfinance as yf
from buscador import UNIVERSO, fx
from verificacion import estados, _fila

RETRASO = 90  # días entre el cierre del ejercicio y que las cuentas son públicas


class _Cuentas:
    def __init__(self, inc, bal, cf):
        self.financials, self.balance_sheet, self.cashflow = inc, bal, cf


def _pct(s):
    return s.rank(pct=True)


def observaciones():
    obs = []
    hoy = pd.Timestamp.today().normalize()
    for tk, nombre in UNIVERSO.items():
        try:
            t = yf.Ticker(tk)
            inc, bal, cf = t.financials, t.balance_sheet, t.cashflow
            info = t.info or {}
            px = yf.download(tk, start="2017-01-01", auto_adjust=True, progress=False)["Close"]
            if isinstance(px, pd.DataFrame):
                px = px.iloc[:, 0]
            px.index = pd.to_datetime(px.index).tz_localize(None).normalize()
            px = px.dropna()
            moneda, moneda_cuentas = info.get("currency"), info.get("financialCurrency")
            f = fx(moneda, px.index)
            px_eur = px / f if f is not None else px
            sector = (info.get("sector") or "").lower()
            financiera = "financial" in sector or "bank" in (info.get("industry") or "").lower()
        except Exception as e:
            print("sin datos", tk, e)
            continue
        if inc is None or bal is None or inc.shape[1] < 2:
            continue
        for k in range(inc.shape[1] - 1):
            cierre = pd.Timestamp(inc.columns[k]).normalize()
            dia = cierre + pd.Timedelta(days=RETRASO)
            fin = dia + pd.Timedelta(days=365)
            if fin > hoy or dia < px.index[0] + pd.Timedelta(days=380):
                continue
            e = estados(_Cuentas(inc.iloc[:, k:], bal.iloc[:, k:] if bal.shape[1] > k else None,
                                 cf.iloc[:, k:] if cf is not None and cf.shape[1] > k else None),
                        {"sector": info.get("sector"), "industry": info.get("industry")})
            g = lambda df, n: _fila(df, n, k)
            ni = g(inc, ["Net Income", "Net Income Common Stockholders"])
            rev = g(inc, ["Total Revenue", "Operating Revenue"])
            ebit = g(inc, ["EBIT", "Operating Income"])
            eq = g(bal, ["Stockholders Equity", "Common Stock Equity"])
            deuda = g(bal, ["Total Debt"])
            caja = g(bal, ["Cash And Cash Equivalents"])
            acciones = g(bal, ["Ordinary Shares Number", "Share Issued"])
            p0, p_fin = px.asof(dia), px.asof(fin)
            e0, e_fin = px_eur.asof(dia), px_eur.asof(fin)
            p_12, p_1 = px_eur.asof(dia - pd.Timedelta(days=365)), px_eur.asof(dia - pd.Timedelta(days=30))
            o = {"ticker": tk, "nombre": nombre, "ejercicio": cierre.year, "dia": dia.strftime("%Y-%m-%d"),
                 "cohorte": dia.year, "financiera": financiera,
                 "roe": ni / eq if ni is not None and eq and eq > 0 else None,
                 "margen": ebit / rev if ebit is not None and rev else None,
                 "deuda_capital": deuda / eq if deuda is not None and eq and eq > 0 else None,
                 "fscore": e.get("fscore"), "rent_bruta": e.get("rent_bruta_activos"),
                 "momentum": p_1 / p_12 - 1 if p_12 and p_1 else None,
                 "ret_12m_eur": e_fin / e0 - 1 if e0 and e_fin else None}
            # valoración con el precio de ese día (solo si cotización y cuentas van en la misma moneda)
            factor = 0.01 if moneda in ("GBp", "GBX") else 1.0
            misma = moneda_cuentas is None or moneda_cuentas == moneda or (moneda in ("GBp", "GBX") and moneda_cuentas == "GBP")
            if misma and acciones and p0:
                mcap = p0 * factor * acciones
                o["rent_beneficio"] = ni / mcap if ni is not None else None
                ev = mcap + (deuda or 0) - (caja or 0)
                o["ebit_ve"] = ebit / ev if ebit is not None and ev > 0 and not financiera else None
            if o["ret_12m_eur"] is not None:
                obs.append(o)
    return obs


def evaluar(df, col, alto_bueno=True):
    """Diferencia de rentabilidad a 12 meses (frente a la media del grupo de su año) entre el tercio mejor y el peor."""
    d = df.dropna(subset=[col]).copy()
    if len(d) < 30:
        return None
    d["r"] = d.groupby("cohorte")[col].transform(_pct)
    if not alto_bueno:
        d["r"] = 1 - d["r"]
    alto, bajo = d[d["r"] > 2 / 3], d[d["r"] <= 1 / 3]
    por_ano = {}
    for c, g in d.groupby("cohorte"):
        a, b = g[g["r"] > 2 / 3]["exceso"].mean(), g[g["r"] <= 1 / 3]["exceso"].mean()
        if pd.notna(a) and pd.notna(b):
            por_ano[str(c)] = round((a - b) * 100, 1)
    return {"casos": int(len(d)), "tercio_mejor_pct": round(alto["exceso"].mean() * 100, 1),
            "tercio_peor_pct": round(bajo["exceso"].mean() * 100, 1),
            "diferencia_pct": round((alto["exceso"].mean() - bajo["exceso"].mean()) * 100, 1),
            "mejor_bate_al_grupo_pct": round((alto["exceso"] > 0).mean() * 100),
            "anos_a_favor": f"{sum(1 for v in por_ano.values() if v > 0)} de {len(por_ano)}", "por_ano": por_ano}


def main():
    df = pd.DataFrame(observaciones())
    df["exceso"] = df["ret_12m_eur"] - df.groupby("cohorte")["ret_12m_eur"].transform("mean")
    # bloques como en la nota v3 (calidad 30, valoración 20, momentum 10), por posición dentro de su año
    for c, alto in [("roe", True), ("margen", True), ("deuda_capital", False), ("fscore", True), ("rent_bruta", True),
                    ("rent_beneficio", True), ("ebit_ve", True), ("momentum", True)]:
        r = df.groupby("cohorte")[c].transform(_pct)
        df["p_" + c] = r if alto else 1 - r
    df["calidad"] = df[["p_roe", "p_margen", "p_deuda_capital", "p_fscore", "p_rent_bruta"]].mean(axis=1, skipna=True)
    df["valoracion"] = df[["p_rent_beneficio", "p_ebit_ve"]].mean(axis=1, skipna=True)
    df["nota_parcial"] = (30 * df["calidad"] + 20 * df["valoracion"].fillna(0.5) + 10 * df["p_momentum"].fillna(0.5)) / 60
    res = {}
    for col, alto, txt in [("nota_parcial", True, "Nota parcial (calidad 30 + valoración 20 + momentum 10)"),
                           ("calidad", True, "Bloque de calidad"), ("valoracion", True, "Bloque de valoración"),
                           ("momentum", True, "Momentum 12-1"), ("fscore", True, "F-Score de Piotroski"),
                           ("rent_bruta", True, "Rentabilidad bruta sobre activos"), ("roe", True, "ROE"),
                           ("ebit_ve", True, "EBIT / valor empresa"), ("rent_beneficio", True, "Beneficio / capitalización"),
                           ("deuda_capital", False, "Poca deuda")]:
        r = evaluar(df, col, alto)
        if r:
            r["que_es"] = txt
            res[col] = r
    # reglas de venta aprobadas: ¿qué pasó después con F-Score <= 3?
    f = df.dropna(subset=["fscore"])
    reglas = {}
    for nombre, m in [("fscore_3_o_menos", f["fscore"] <= 3), ("fscore_4_a_6", (f["fscore"] >= 4) & (f["fscore"] <= 6)),
                      ("fscore_7_o_mas", f["fscore"] >= 7)]:
        g = f[m]
        if len(g):
            reglas[nombre] = {"casos": int(len(g)), "exceso_medio_12m_pct": round(g["exceso"].mean() * 100, 1),
                              "baten_al_grupo_pct": round((g["exceso"] > 0).mean() * 100)}
    out = {"generado_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
           "observaciones": int(len(df)), "empresas": int(df["ticker"].nunique()),
           "cohortes": sorted(int(x) for x in df["cohorte"].unique()),
           "metodo": __doc__.strip(), "resultados": res, "fscore_y_venta": reglas}
    json.dump(out, open("prueba_nota.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: (v["diferencia_pct"], v["anos_a_favor"]) for k, v in res.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
