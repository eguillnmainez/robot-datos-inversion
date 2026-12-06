"""Prueba histórica de las reglas del sistema (2010-hoy, en euros). Escribe backtest.json.
Universo: grandes empresas de calidad de Europa y EE. UU. elegidas HOY (sesgo a favor: por eso la comparación
justa de las reglas es contra comprar y mantener ESE MISMO grupo, no solo contra el índice)."""
import json, math
import pandas as pd
import yfinance as yf

EUR = ["ITX.MC", "AI.PA", "ASML.AS", "IBE.MC", "MC.PA", "OR.PA", "SAP.DE", "SIE.DE", "RMS.PA", "SU.PA", "DG.PA",
       "EL.PA", "ALV.DE", "MUV2.DE", "ENEL.MI", "BBVA.MC", "SAN.MC", "AMS.MC", "DTE.DE", "BN.PA"]
DKK = ["NOVO-B.CO"]
USD = ["V", "MA", "MSFT", "AAPL", "GOOGL", "AMZN", "JNJ", "PG", "KO", "PEP", "COST", "UNH", "HD", "MCD", "ADP",
       "ACN", "SPGI", "MCO", "TMO", "LLY", "BRK-B", "JPM", "NKE", "LIN", "TXN", "ORCL", "ABT", "WMT"]
BENCH = "IWDA.AS"  # iShares MSCI World en euros (desde 2009)
INICIO = "2010-01-01"
COSTE = 0.005      # 0,5 % por operación: 1 € de comisión en compras de ~200 €


def bajar(ts):
    df = yf.download(ts, start="2008-06-01", auto_adjust=True, progress=False)["Close"]
    if isinstance(df, pd.Series):
        df = df.to_frame(ts[0])
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df


def stats(serie, bench=None):
    s = serie.dropna()
    anos = (s.index[-1] - s.index[0]).days / 365.25
    cagr = (s.iloc[-1] / s.iloc[0]) ** (1 / anos) - 1
    dd = (s / s.cummax() - 1).min()
    vol = s.pct_change().std() * math.sqrt(252)
    out = {"rentab_anual_pct": round(cagr * 100, 2), "caida_maxima_pct": round(dd * 100, 1),
           "volatilidad_pct": round(vol * 100, 1), "1000_eur_se_convierten_en": round(1000 * s.iloc[-1] / s.iloc[0])}
    r = s.pct_change().dropna(); neg = r[r < 0].std() * math.sqrt(252)
    out["sharpe"] = round((cagr - 0.02) / vol, 2) if vol else None
    out["sortino"] = round((cagr - 0.02) / neg, 2) if neg else None
    anual = s.resample("YE").last().pct_change().dropna()
    out["peor_ano_pct"] = round(anual.min() * 100, 1) if len(anual) else None
    if bench is not None:
        a = s.resample("ME").last(); b = bench.reindex(s.index).ffill().resample("ME").last()
        r12a, r12b = a.pct_change(12), b.pct_change(12)
        ok = (r12a - r12b).dropna()
        out["meses_ganando_al_indice_en_12m_pct"] = round(100 * (ok > 0).mean(), 1)
    return out


def estrategia(px, n, stop=None, filtro=True):
    dias = px.index
    fin_mes = set(px.resample("ME").last().index.map(lambda d: px.index[px.index <= d][-1]))
    m200 = px.rolling(200, min_periods=150).mean()
    valor, caja, pos, n_ops = 1.0, 1.0, {}, 0  # pos: ticker -> (acciones, precio_entrada)
    curva = []
    for i, d in enumerate(dias):
        p = px.loc[d]
        if stop:
            for t in list(pos):
                if pd.notna(p[t]) and p[t] <= pos[t][1] * (1 - stop):
                    caja += pos[t][0] * p[t] * (1 - COSTE); n_ops += 1; del pos[t]
        if d in fin_mes and i >= 260:
            hace12, hace1 = px.iloc[i - 252], px.iloc[i - 21]
            mom = (hace1 / hace12 - 1)
            ok = mom.dropna()
            if filtro:
                ok = ok[(p > m200.loc[d]).reindex(ok.index).fillna(False) & (ok > 0)]
            elegidos = list(ok.sort_values(ascending=False).index[:n])
            for t in list(pos):
                if t not in elegidos:
                    caja += pos[t][0] * p[t] * (1 - COSTE); n_ops += 1; del pos[t]
            total = caja + sum(a * p[t] for t, (a, _) in pos.items())
            nuevos = [t for t in elegidos if t not in pos]
            if nuevos:
                cada = min(caja, total / n * len(nuevos)) / len(nuevos)
                for t in nuevos:
                    caja -= cada; pos[t] = (cada * (1 - COSTE) / p[t], p[t]); n_ops += 1
        valor = caja + sum(a * (p[t] if pd.notna(p[t]) else e) for t, (a, e) in pos.items())
        curva.append(valor)
    return pd.Series(curva, index=dias), n_ops


def prueba_nota_tendencia(px, bench):
    """Cada fin de mes, puntos de tendencia (0-20, como fundamentales.py) y lo que hizo cada acción
    los 3 meses siguientes frente al índice. ¿Las notas altas ganan a las bajas?"""
    m50, m200 = px.rolling(50).mean(), px.rolling(200, min_periods=150).mean()
    fines = [px.index[px.index <= d][-1] for d in px.resample("ME").last().index]
    grupos = {"alta (16-20)": [], "media (8-15)": [], "baja (0-7)": []}
    for d in fines:
        i = px.index.get_loc(d)
        if i < 260 or i + 63 >= len(px) or d < pd.Timestamp(INICIO): continue
        p, p12, p3 = px.iloc[i], px.iloc[i - 252], px.iloc[i + 63]
        b12 = bench.iloc[i] / bench.iloc[i - 252]; b3 = bench.iloc[i + 63] / bench.iloc[i]
        for t in px.columns:
            if pd.isna(p[t]) or pd.isna(p12[t]) or pd.isna(p3[t]) or pd.isna(m200[t].iloc[i]): continue
            pts = 8 if p[t] > m200[t].iloc[i] else 0
            pts += 4 if m50[t].iloc[i] > m200[t].iloc[i] else 0
            rel = (p[t] / p12[t]) / b12 * 100 - 100
            pts += 8 if rel > 0 else 4 if rel > -10 else 0
            exceso = (p3[t] / p[t] - b3) * 100
            g = "alta (16-20)" if pts >= 16 else "media (8-15)" if pts >= 8 else "baja (0-7)"
            grupos[g].append(exceso)
    out = {}
    for g, v in grupos.items():
        if v:
            out[g] = {"casos": len(v), "exceso_medio_3m_vs_indice_pct": round(sum(v) / len(v), 2),
                      "ganan_al_indice_pct": round(100 * sum(x > 0 for x in v) / len(v), 1)}
    return out

def prueba_vix(bench):
    """Miedo del mercado: cada fin de mes, nivel del VIX y lo que hizo el índice mundial (en €)
    los 6 y 12 meses siguientes. ¿Comprar con miedo (VIX alto) fue mejor?"""
    vix = bajar(["^VIX"]).iloc[:, 0].dropna()
    b = bench.dropna()
    fines = [b.index[b.index <= d][-1] for d in b.resample("ME").last().index]
    tramos = {"VIX < 15 (calma)": [], "VIX 15-20": [], "VIX 20-30 (nervios)": [], "VIX > 30 (pánico)": []}
    for d in fines:
        if d < pd.Timestamp(INICIO): continue
        v = vix[vix.index <= d]
        if not len(v): continue
        v = v.iloc[-1]; i = b.index.get_loc(d)
        if i + 252 >= len(b): continue
        r6 = (b.iloc[i + 126] / b.iloc[i] - 1) * 100; r12 = (b.iloc[i + 252] / b.iloc[i] - 1) * 100
        k = "VIX < 15 (calma)" if v < 15 else "VIX 15-20" if v < 20 else "VIX 20-30 (nervios)" if v <= 30 else "VIX > 30 (pánico)"
        tramos[k].append((r6, r12))
    out = {}
    for k, xs in tramos.items():
        if xs:
            out[k] = {"meses": len(xs), "indice_6m_medio_pct": round(sum(x[0] for x in xs) / len(xs), 2),
                      "indice_12m_medio_pct": round(sum(x[1] for x in xs) / len(xs), 2),
                      "12m_positivo_pct": round(100 * sum(x[1] > 0 for x in xs) / len(xs), 1)}
    return out

def prueba_momentum(px, bench):
    """Nota v2: ¿el momentum 12-1 separa ganadoras de perdedoras? Cada fin de mes se ordenan las acciones por
    su subida de los últimos 12 meses sin el último, en tres grupos, y se mide lo que hicieron 3 y 12 meses después
    frente al índice. Incluye también los puntos de momentum de la nota v2 (0, 6, 9, 12 o 15)."""
    m200 = px.rolling(200, min_periods=150).mean()
    fines = [px.index[px.index <= d][-1] for d in px.resample("ME").last().index]
    terc = {"tercio alto": [], "tercio medio": [], "tercio bajo": []}
    pts = {}
    for d in fines:
        i = px.index.get_loc(d)
        if i < 260 or i + 252 >= len(px) or d < pd.Timestamp(INICIO): continue
        mom = (px.iloc[i - 21] / px.iloc[i - 252] - 1) * 100
        f3 = (px.iloc[i + 63] / px.iloc[i] - bench.iloc[i + 63] / bench.iloc[i]) * 100
        f12 = (px.iloc[i + 252] / px.iloc[i] - bench.iloc[i + 252] / bench.iloc[i]) * 100
        ok = mom.dropna().index.intersection(f3.dropna().index).intersection(f12.dropna().index)
        if len(ok) < 9: continue
        orden = mom[ok].sort_values(ascending=False)
        n = len(orden) // 3
        for nombre, grupo in (("tercio alto", orden.index[:n]), ("tercio medio", orden.index[n:2 * n]), ("tercio bajo", orden.index[2 * n:])):
            terc[nombre] += [(f3[t], f12[t]) for t in grupo]
        for t in ok:
            p = (9 if mom[t] > 10 else 6 if mom[t] > 0 else 0) + (6 if px.iloc[i][t] > m200.iloc[i][t] else 0)
            pts.setdefault(p, []).append((f3[t], f12[t]))
    def res(v):
        return {"casos": len(v), "exceso_3m_pct": round(sum(x[0] for x in v) / len(v), 2),
                "exceso_12m_pct": round(sum(x[1] for x in v) / len(v), 2),
                "ganan_12m_pct": round(100 * sum(x[1] > 0 for x in v) / len(v), 1)}
    return {"por_tercios": {k: res(v) for k, v in terc.items() if v},
            "por_puntos_nota_v2": {str(k): res(v) for k, v in sorted(pts.items()) if v}}

def main():
    fx = bajar(["EURUSD=X"]).iloc[:, 0]
    e = bajar(EUR); u = bajar(USD); k = bajar(DKK) / 7.46
    u = u.div(fx.reindex(u.index).ffill(), axis=0)
    px = pd.concat([e, u, k], axis=1).sort_index().ffill(limit=5)
    px = px[px.index >= "2009-01-01"]
    bench = bajar([BENCH]).iloc[:, 0].reindex(px.index).ffill()
    rango = px.index >= INICIO
    res = {"periodo": f"{px.index[rango][0].date()} a {px.index[-1].date()}", "universo": len(px.columns),
           "coste_por_operacion_pct": COSTE * 100, "stops_probados_pct": [12, 20, 25, 30],
           "aviso": "Universo elegido hoy entre empresas que han ido bien: favorece a todo lo que lo usa. La prueba justa de las reglas es compararlas con comprar y mantener ese mismo grupo.",
           "resultados": {}}
    res["resultados"]["Índice mundial MSCI World (comprar y mantener)"] = stats(bench[rango])
    igual = px[rango].pct_change().mean(axis=1).fillna(0).add(1).cumprod()
    res["resultados"]["Mismo grupo de empresas, comprar y mantener a partes iguales"] = stats(igual, bench[rango])
    for n in (2, 4):
        for stop in (0.12, 0.20, 0.25, 0.30, None):
            c, ops = estrategia(px, n, stop)
            c = c[rango] / c[rango].iloc[0]
            nombre = f"Reglas: {n} acciones con tendencia y momentum" + (f" + stop -{round(stop*100)} %" if stop else " sin stop")
            r = stats(c, bench[rango]); r["operaciones"] = ops
            res["resultados"][nombre] = r
            if n == 2 and stop == 0.12:
                mezcla = 0.7 * bench[rango] / bench[rango].iloc[0] + 0.3 * c
                res["resultados"]["Cartera tipo: 70 % índice + 30 % reglas (2 acciones + stop -12 %)"] = stats(mezcla, bench[rango])
            if n == 4 and stop == 0.25:
                mezcla = 0.7 * bench[rango] / bench[rango].iloc[0] + 0.3 * c
                res["resultados"]["Cartera tipo actual: 70 % índice + 30 % reglas (4 acciones + stop -25 %)"] = stats(mezcla, bench[rango])
    res["nota_tendencia"] = prueba_nota_tendencia(px[px.index >= "2009-01-01"], bench)
    res["miedo_vix"] = prueba_vix(bench)
    res["momentum_12_1"] = prueba_momentum(px[px.index >= "2009-01-01"], bench)
    # Suerte de elegir solo 2 empresas: 1000 parejas al azar del grupo, compradas en 2010 y mantenidas
    import random
    random.seed(1)
    base = px[rango]
    validos = [t for t in base.columns if pd.notna(base[t].iloc[0])]
    anos = (base.index[-1] - base.index[0]).days / 365.25
    b_cagr = (bench[rango].iloc[-1] / bench[rango].iloc[0]) ** (1 / anos) - 1
    cagrs = []
    for _ in range(1000):
        a, b2 = random.sample(validos, 2)
        fin = 0.5 * base[a].ffill().iloc[-1] / base[a].iloc[0] + 0.5 * base[b2].ffill().iloc[-1] / base[b2].iloc[0]
        cagrs.append(fin ** (1 / anos) - 1)
    cagrs.sort()
    res["dos_empresas_al_azar_comprar_y_mantener"] = {
        "parejas": 1000, "rentab_anual_mediana_pct": round(cagrs[500] * 100, 2),
        "peor_10pct_pct": round(cagrs[100] * 100, 2), "mejor_10pct_pct": round(cagrs[900] * 100, 2),
        "ganan_al_indice_pct": round(100 * sum(c > b_cagr for c in cagrs) / 1000, 1),
        "nota": "Mismo sesgo del grupo elegido hoy: la realidad sería peor."}
    json.dump(res, open("backtest.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
