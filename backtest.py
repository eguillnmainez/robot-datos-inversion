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
STOP = 0.12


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
    if bench is not None:
        a = s.resample("ME").last(); b = bench.reindex(s.index).ffill().resample("ME").last()
        r12a, r12b = a.pct_change(12), b.pct_change(12)
        ok = (r12a - r12b).dropna()
        out["meses_ganando_al_indice_en_12m_pct"] = round(100 * (ok > 0).mean(), 1)
    return out


def estrategia(px, n, usar_stop, filtro=True):
    dias = px.index
    fin_mes = set(px.resample("ME").last().index.map(lambda d: px.index[px.index <= d][-1]))
    m200 = px.rolling(200, min_periods=150).mean()
    valor, caja, pos, n_ops = 1.0, 1.0, {}, 0  # pos: ticker -> (acciones, precio_entrada)
    curva = []
    for i, d in enumerate(dias):
        p = px.loc[d]
        if usar_stop:
            for t in list(pos):
                if pd.notna(p[t]) and p[t] <= pos[t][1] * (1 - STOP):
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


def main():
    fx = bajar(["EURUSD=X"]).iloc[:, 0]
    e = bajar(EUR); u = bajar(USD); k = bajar(DKK) / 7.46
    u = u.div(fx.reindex(u.index).ffill(), axis=0)
    px = pd.concat([e, u, k], axis=1).sort_index().ffill(limit=5)
    px = px[px.index >= "2009-01-01"]
    bench = bajar([BENCH]).iloc[:, 0].reindex(px.index).ffill()
    rango = px.index >= INICIO
    res = {"periodo": f"{px.index[rango][0].date()} a {px.index[-1].date()}", "universo": len(px.columns),
           "coste_por_operacion_pct": COSTE * 100, "stop_pct": STOP * 100,
           "aviso": "Universo elegido hoy entre empresas que han ido bien: favorece a todo lo que lo usa. La prueba justa de las reglas es compararlas con comprar y mantener ese mismo grupo.",
           "resultados": {}}
    res["resultados"]["Índice mundial MSCI World (comprar y mantener)"] = stats(bench[rango])
    igual = px[rango].pct_change().mean(axis=1).fillna(0).add(1).cumprod()
    res["resultados"]["Mismo grupo de empresas, comprar y mantener a partes iguales"] = stats(igual, bench[rango])
    for n in (2, 4):
        for stop in (True, False):
            c, ops = estrategia(px, n, stop)
            c = c[rango] / c[rango].iloc[0]
            nombre = f"Reglas: {n} acciones con tendencia y momentum{' + stop -12 %' if stop else ' sin stop'}"
            r = stats(c, bench[rango]); r["operaciones"] = ops
            res["resultados"][nombre] = r
            if n == 2 and stop:
                mezcla = 0.7 * bench[rango] / bench[rango].iloc[0] + 0.3 * c
                res["resultados"]["Cartera tipo: 70 % índice + 30 % reglas (2 acciones + stop)"] = stats(mezcla, bench[rango])
    json.dump(res, open("backtest.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
