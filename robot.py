"""Robot de datos de mercado: baja precios gratis (Yahoo Finance y FRED),
calcula indicadores y escribe ultimo.json. Lo ejecuta GitHub Actions cada día laborable."""
import json, math, datetime as dt, io, urllib.request
import pandas as pd
import yfinance as yf
from alertas import semaforo, alertas
from sentimiento import sentimiento
from fundamentales import datos_empresa, nota

CFG = json.load(open("config.json"))
AHORA = dt.datetime.now(dt.timezone.utc)

def r(x, n=2):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), n)

def historial(tick, periodo="2y"):
    try:
        h = yf.Ticker(tick).history(period=periodo, auto_adjust=True)
        if not len(h): return None
        if h.index.tz is not None: h.index = h.index.tz_localize(None)
        h.index = h.index.normalize()
        return h[~h.index.duplicated(keep="last")]
    except Exception as e:
        print("fallo", tick, e); return None

def rsi(c, n=14):
    d = c.diff(); up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)

def ret(c, dias):
    return r((c.iloc[-1] / c.iloc[-1 - dias] - 1) * 100) if len(c) > dias else None

def metricas(h, fx=None, bench=None):
    c = h["Close"].dropna()
    if fx is not None:  # pasar a euros con el EUR/USD del mismo día
        f = fx.reindex(c.index, method="ffill"); c = c / f
    m50, m200 = c.rolling(50).mean(), c.rolling(200).mean()
    max52, min52 = c[-252:].max(), c[-252:].min()
    vol = c.pct_change().dropna()
    out = {
        "precio_eur": r(c.iloc[-1]), "fecha": str(c.index[-1].date()),
        "var_1d": ret(c, 1), "var_1s": ret(c, 5), "var_1m": ret(c, 21), "var_3m": ret(c, 63),
        "var_12m": ret(c, 252), "var_ytd": r((c.iloc[-1] / c[c.index.year == c.index[-1].year].iloc[0] - 1) * 100),
        "media50": r(m50.iloc[-1]), "media200": r(m200.iloc[-1]),
        "sobre_media200_pct": r((c.iloc[-1] / m200.iloc[-1] - 1) * 100) if not math.isnan(m200.iloc[-1]) else None,
        "cruce_50_200": None if math.isnan(m200.iloc[-1]) else ("dorado" if m50.iloc[-1] > m200.iloc[-1] else "muerte"),
        "media10meses": r(c.resample("ME").last().rolling(10).mean().iloc[-1]),
        "max52": r(max52), "min52": r(min52), "dist_max52_pct": r((c.iloc[-1] / max52 - 1) * 100),
        "rsi14": r(rsi(c).iloc[-1], 1),
        "volatilidad_anual_pct": r(vol[-252:].std() * math.sqrt(252) * 100, 1),
        "momentum_12_1": r((c.iloc[-22] / c.iloc[-253] - 1) * 100) if len(c) > 253 else None,
        "caida_max_1a_pct": r(((c[-252:] / c[-252:].cummax()) - 1).min() * 100),
        "cierres_60": [r(x) for x in c[-60:].tolist()],
    }
    if "Volume" in h and h["Volume"][-50:].mean() > 0:
        out["volumen_vs_media50"] = r(h["Volume"].iloc[-1] / h["Volume"][-50:].mean())
    if bench is not None:
        b = bench.reindex(c.index, method="ffill")
        if len(c) > 63: out["fuerza_vs_allworld_3m"] = r((c.iloc[-1]/c.iloc[-64]) / (b.iloc[-1]/b.iloc[-64]) * 100 - 100)
        if len(c) > 252: out["fuerza_vs_allworld_12m"] = r((c.iloc[-1]/c.iloc[-253]) / (b.iloc[-1]/b.iloc[-253]) * 100 - 100)
    return out

def fred(serie):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}"
    try:
        df = pd.read_csv(io.BytesIO(urllib.request.urlopen(url, timeout=30).read()))
        df = df[pd.to_numeric(df.iloc[:, 1], errors="coerce").notna()]
        v = df.iloc[:, 1].astype(float)
        fechas = pd.to_datetime(df.iloc[:, 0])
        antes = v[fechas <= fechas.iloc[-1] - pd.Timedelta(days=91)]
        hace3m = antes.iloc[-1] if len(antes) else None
        return {"valor": r(v.iloc[-1], 3), "fecha": df.iloc[-1, 0], "hace_3m": r(hace3m, 3)}
    except Exception as e:
        return {"error": str(e)}

def main():
    fxh = historial("EURUSD=X"); fx = fxh["Close"] if fxh is not None else None
    bh = historial(CFG["benchmark"]); bench = bh["Close"] if bh is not None else None
    res = {"generado_utc": AHORA.isoformat(timespec="minutes"), "fuente": "Yahoo Finance (retraso ~15 min) y FRED",
           "eurusd": r(fx.iloc[-1], 4) if fx is not None else None, "valores": {}, "mercado": [], "macro": {}}
    for v in CFG["valores"]:
        h = historial(v["yahoo"])
        if h is None: res["valores"][v["id"]] = {"nombre": v["nombre"], "error": "sin datos"}; continue
        try:
            moneda = yf.Ticker(v["yahoo"]).fast_info["currency"] or "EUR"
        except Exception:
            moneda = "USD" if "." not in v["yahoo"] else "EUR"
        conv = None
        if moneda == "USD": conv = fx
        elif moneda == "DKK": conv = pd.Series(7.46, index=h.index)  # corona danesa ligada al euro
        m = metricas(h, conv, bench)
        fila = {"nombre": v["nombre"], "isin": v["isin"], "grupo": v["grupo"], "moneda_original": moneda, **m}
        if v["grupo"] != "fondos":
            try:
                f = datos_empresa(v["yahoo"])
                fila["puntuacion"], fila["puntuacion_bloques"] = nota(f, m)
                if v.get("dinero_13f") is not None:  # 13F trimestral revisado a mano (manda sobre Yahoo)
                    bl = fila["puntuacion_bloques"]["dinero_inteligente"]
                    fila["puntuacion"] = round(fila["puntuacion"] - bl["puntos"] + v["dinero_13f"])
                    bl["puntos"] = v["dinero_13f"]; bl["motivo"] = v.get("dinero_13f_motivo", "13F revisado")
                fila["empresa"] = f
            except Exception as e:
                fila["puntuacion_error"] = str(e)
        res["valores"][v["id"]] = fila
    for x in CFG["mercado"]:
        h = historial(x["yahoo"], "2y")
        if h is None: continue
        c = h["Close"].dropna() * x.get("escala", 1)
        m200 = c.rolling(200).mean().iloc[-1]
        res["mercado"].append({"nombre": x["nombre"], "valor": r(c.iloc[-1], 4), "fecha": str(c.index[-1].date()),
            "var_1d": ret(c, 1), "var_1m": ret(c, 21), "var_ytd": r((c.iloc[-1] / c[c.index.year == c.index[-1].year].iloc[0] - 1) * 100),
            "sobre_media200": None if math.isnan(m200) else bool(c.iloc[-1] > m200),
            "sobre_media10meses": bool(c.iloc[-1] > c.resample("ME").last().rolling(10).mean().iloc[-1])})
    sobre = []
    for t in CFG["amplitud"]:
        h = historial(t, "2y")
        if h is not None and len(h) > 200:
            c = h["Close"]; sobre.append(c.iloc[-1] > c.rolling(200).mean().iloc[-1])
    res["amplitud_sectores_sobre_media200_pct"] = r(100 * sum(sobre) / len(sobre)) if sobre else None
    for nombre, serie in CFG["fred"].items():
        res["macro"][nombre] = fred(serie)
    try:
        res["sentimiento"] = sentimiento(res)
        res["semaforo"] = semaforo(res)
        res["alertas"] = alertas(res, CFG)
    except Exception as e:
        res["alertas_error"] = str(e)
    json.dump(res, open("ultimo.json", "w"), ensure_ascii=False, indent=1)
    print("ok", len(res["valores"]), "valores")

if __name__ == "__main__":
    main()
