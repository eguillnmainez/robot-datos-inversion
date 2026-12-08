"""Rebajas en los indices: caida de cada indice desde su maximo de 52 semanas (en euros, con fondos cotizados en euros)
y prueba historica 2010-hoy de comprar un extra en escalones de caida, frente a solo el plan semanal y frente a la regla del VIX.
Escribe rebajas.json. Sin importes personales: la reserva es un ejemplo de 500 euros."""
import json, datetime as dt
import pandas as pd
import yfinance as yf

INDICES = [  # nombre, ticker del fondo en euros
    ("Tu All-World (VWCE)", "VWCE.DE"),
    ("Tu Fidelity MSCI World (medido con IWDA)", "IWDA.AS"),
    ("Tu iShares EM IMI (EMIM, IE00BKM4GZ66)", "IS3N.DE"),
    ("Tu EQQQ Nasdaq-100", "EQQB.DE"),
    ("Ibex 35", "^IBEX"),
]
ESCALERAS = {
    "normal": [(-10, 100), (-15, 150), (-20, 250)],
    "rapida": [(-7, 100), (-12, 150), (-18, 250)],
}
PRUEBA = "IWDA.AS"   # MSCI World en euros desde 2009: sustituto del All-World para la prueba larga
INICIO = "2010-01-01"
SEMANAL = 50.0       # plan semanal de ejemplo
RESERVA = 500.0
REARME = -3.0        # la escalera se vuelve a armar cuando la caida vuelve a ser menor del 3 %


def bajar(t, desde="2008-06-01"):
    s = yf.download(t, start=desde, auto_adjust=True, progress=False)["Close"]
    if isinstance(s, pd.DataFrame):
        s = s.iloc[:, 0]
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s.dropna()


def caida(s):
    m = s.rolling(252, min_periods=120).max()
    return (s / m - 1) * 100, m


def escalon(dd, escalera):
    n = 0
    for i, (umbral, _) in enumerate(escalera):
        if dd <= umbral:
            n = i + 1
    return n


def tir(flujos, final, fecha_final):
    """Rentabilidad anual (TIR) de una lista [(fecha, importe)] con valor final."""
    if not flujos:
        return None
    def vpn(r):
        return final - sum(a * (1 + r) ** ((fecha_final - f).days / 365.25) for f, a in flujos)
    lo, hi = -0.9, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if vpn(mid) > 0:
            lo = mid
        else:
            hi = mid
    return round(mid * 100, 2)


def simular_escalera(px, escalera):
    dd, _ = caida(px)
    px, dd = px[INICIO:], dd[INICIO:]
    usados, compras, unidades = set(), [], 0.0
    for f, p in px.items():
        d = dd.get(f)
        if pd.isna(d):
            continue
        if d > REARME:
            usados = set()
        for i, (umbral, importe) in enumerate(escalera):
            if d <= umbral and i not in usados:
                usados.add(i)
                compras.append((f, importe, round(float(d), 1)))
                unidades += importe / p
    return compras, unidades


def simular_vix(px, vix):
    px = px[INICIO:]
    v = vix.reindex(px.index).ffill()
    compras, unidades, ultima = [], 0.0, None
    for f, p in px.items():
        if v.get(f, 0) > 30 and (ultima is None or (f - ultima).days >= 30):
            compras.append((f, RESERVA / 2, round(float(v[f]), 1)))
            unidades += (RESERVA / 2) / p
            ultima = f
    return compras, unidades


def plan_semanal(px):
    px = px[INICIO:]
    semanas = px.resample("W-MON").first().dropna()
    flujos = [(f, SEMANAL) for f in semanas.index]
    unidades = sum(SEMANAL / p for p in semanas.values)
    return flujos, unidades


def tras_12m(px, fechas):
    out = []
    for f in fechas:
        fut = px[f + pd.Timedelta(days=365):]
        if len(fut):
            out.append((fut.iloc[0] / px[f] - 1) * 100)
    return round(sum(out) / len(out), 1) if out else None


def main():
    ahora = dt.datetime.now(dt.timezone.utc)
    indices = []
    for nombre, t in INDICES:
        try:
            s = bajar(t, (ahora - dt.timedelta(days=420)).strftime("%Y-%m-%d"))
            ult = s.iloc[-1]
            ventana = s[s.index >= s.index[-1] - pd.Timedelta(days=365)]
            mx, fmx = ventana.max(), ventana.idxmax()
            dd = (ult / mx - 1) * 100
            indices.append({"nombre": nombre, "ticker": t, "precio_eur": round(float(ult), 2), "fecha": s.index[-1].strftime("%Y-%m-%d"),
                            "maximo_eur": round(float(mx), 2), "fecha_maximo": fmx.strftime("%Y-%m-%d"),
                            "caida_pct": round(float(dd), 1),
                            "escalon_actual": escalon(dd, ESCALERAS["normal"]),
                            "escalon_rapida": escalon(dd, ESCALERAS["rapida"])})
        except Exception as e:
            indices.append({"nombre": nombre, "ticker": t, "error": str(e)[:120]})

    historico = {}
    try:
        px = bajar(PRUEBA)
        vix = bajar("^VIX")
        fin = px.index[-1]
        pf, pu = plan_semanal(px)
        historico["plan_semanal"] = {"tir_anual_pct": tir(pf, pu * px.iloc[-1], fin),
                                     "subida_media_12m_pct": tras_12m(px[INICIO:], list(px[INICIO:].index[::5]))}
        for clave, esc in ESCALERAS.items():
            c, u = simular_escalera(px, esc)
            flujos = [(f, a) for f, a, _ in c]
            invertido = sum(a for _, a in flujos)
            historico["escalera_" + clave] = {
                "regla": " / ".join(f"{u_} %: {a} €" for u_, a in esc),
                "activaciones": len(c), "por_escalon": [sum(1 for f, a, d in c if a == imp) for _, imp in esc],
                "invertido_eur": round(invertido), "valor_hoy_eur": round(u * px.iloc[-1]),
                "tir_anual_pct": tir(flujos, u * px.iloc[-1], fin),
                "subida_media_12m_pct": tras_12m(px, [f for f, _, _ in c]),
                "fechas": [f.strftime("%Y-%m") for f, _, _ in c]}
        c, u = simular_vix(px, vix)
        flujos = [(f, a) for f, a, _ in c]
        historico["vix_30"] = {"regla": "VIX > 30: 250 €, como mucho 1 vez cada 30 días", "activaciones": len(c),
                               "invertido_eur": round(sum(a for _, a in flujos)), "valor_hoy_eur": round(u * px.iloc[-1]),
                               "tir_anual_pct": tir(flujos, u * px.iloc[-1], fin),
                               "subida_media_12m_pct": tras_12m(px, [f for f, _, _ in c]),
                               "fechas": [f.strftime("%Y-%m") for f, _, _ in c]}
        anos = (fin - pd.Timestamp(INICIO)).days / 365.25
        base = historico["plan_semanal"]["tir_anual_pct"]
        for k, v in historico.items():
            if k != "plan_semanal" and isinstance(v, dict):
                v["ganancia_eur_por_ano"] = round((v["valor_hoy_eur"] - v["invertido_eur"]) / anos)
                v["ventaja_frente_al_plan_pp"] = None if v["tir_anual_pct"] is None or base is None else round(v["tir_anual_pct"] - base, 2)
        historico["periodo"] = f"{INICIO[:4]}-{fin.year} con {PRUEBA} (MSCI World en euros)"
    except Exception as e:
        historico["error"] = str(e)[:200]

    aw = next((i for i in indices if i.get("ticker") == "VWCE.DE" and "caida_pct" in i), None)
    alerta = None
    if aw and aw["escalon_actual"] > 0:
        u, imp = ESCALERAS["normal"][aw["escalon_actual"] - 1]
        alerta = f"All-World {aw['caida_pct']} % desde su máximo de 52 semanas: escalón {aw['escalon_actual']} ({u} %), compra extra de {imp} € de la reserva"
    elif aw and aw["escalon_rapida"] > 0:
        alerta = f"All-World {aw['caida_pct']} % desde su máximo: solo la escalera rápida estaría activa"

    json.dump({"generado_utc": ahora.isoformat(timespec="minutes"), "escaleras": ESCALERAS, "rearme_pct": REARME,
               "indices": indices, "historico": historico, "alerta": alerta},
              open("rebajas.json", "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
