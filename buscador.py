"""Buscador de candidatas (cada día laborable): puntúa unas 60 empresas de calidad de Europa y EE. UU. con la
nota del robot (0-100), verifica las mejores con pruebas automáticas (verificacion.py) y escribe ranking.json con,
para cada una: decisión, resumen, por qué, verificación, umbrales en €, riesgos y fuentes.
Tecnológicas excluidas salvo ASML (la parte indexada ya lleva mucha tecnología)."""
import json, time
import pandas as pd
import yfinance as yf
from robot import historial, metricas, r, CFG, AHORA
from fundamentales import datos_empresa, nota
from verificacion import verificar

UNIVERSO = {
 # Europa
 "MC.PA": "LVMH", "RMS.PA": "Hermès", "OR.PA": "L'Oréal", "SU.PA": "Schneider Electric", "AI.PA": "Air Liquide",
 "EL.PA": "EssilorLuxottica", "SAF.PA": "Safran", "DG.PA": "Vinci", "RI.PA": "Pernod Ricard", "TTE.PA": "TotalEnergies",
 "ITX.MC": "Inditex", "IBE.MC": "Iberdrola", "SAN.MC": "Banco Santander", "BBVA.MC": "BBVA", "FER.MC": "Ferrovial",
 "ALV.DE": "Allianz", "MUV2.DE": "Munich Re", "DTE.DE": "Deutsche Telekom", "SIE.DE": "Siemens", "DB1.DE": "Deutsche Börse",
 "ADS.DE": "Adidas", "BEI.DE": "Beiersdorf", "RACE.MI": "Ferrari", "NOVO-B.CO": "Novo Nordisk", "NOVN.SW": "Novartis",
 "ROG.SW": "Roche", "NESN.SW": "Nestlé", "ZURN.SW": "Zurich Insurance", "LONN.SW": "Lonza", "SIKA.SW": "Sika",
 "ATCO-A.ST": "Atlas Copco", "ASML.AS": "ASML", "WKL.AS": "Wolters Kluwer", "HEIA.AS": "Heineken", "ULVR.L": "Unilever",
 "AZN.L": "AstraZeneca", "REL.L": "RELX", "DGE.L": "Diageo", "LSEG.L": "London Stock Exchange",
 # EE. UU.
 "V": "Visa", "MA": "Mastercard", "JNJ": "Johnson & Johnson", "PG": "Procter & Gamble", "KO": "Coca-Cola",
 "PEP": "PepsiCo", "COST": "Costco", "WMT": "Walmart", "MCD": "McDonald's", "UNH": "UnitedHealth", "LLY": "Eli Lilly",
 "ABBV": "AbbVie", "MRK": "Merck & Co", "JPM": "JPMorgan", "BRK-B": "Berkshire Hathaway", "SPGI": "S&P Global",
 "MCO": "Moody's", "HD": "Home Depot", "LIN": "Linde", "TMO": "Thermo Fisher", "ISRG": "Intuitive Surgical",
 "HON": "Honeywell", "CAT": "Caterpillar", "UNP": "Union Pacific", "NKE": "Nike",
}
VERIFICAR_TOP = 25
NOMBRE_BLOQUE = {"calidad": "Calidad", "tendencia": "Momentum", "valoracion": "Valoración", "revisiones": "Revisiones de beneficios",
                 "dinero_inteligente": "Dinero inteligente", "riesgo": "Riesgo"}
MAX_BLOQUE = {"calidad": 30, "tendencia": 10, "valoracion": 20, "revisiones": 20, "dinero_inteligente": 10, "riesgo": 10}
CAMBIO = {}  # divisa -> serie de "unidades por euro"


def fx(moneda, idx):
    if moneda in (None, "EUR"): return None
    base = "GBP" if moneda in ("GBp", "GBX") else moneda
    if base not in CAMBIO:
        h = historial(f"EUR{base}=X")
        CAMBIO[base] = h["Close"] if h is not None else None
    s = CAMBIO[base]
    if s is None: return None
    s = s.reindex(idx, method="ffill").bfill()
    return s * 100 if base != moneda else s  # peniques


def alarmas_noticias():
    """{nombre: True/False} desde noticias.json del propio repo (solo alarmas confirmadas por >= 2 medios)."""
    try:
        n = json.load(open("noticias.json"))
        return {v["nombre"]: bool(v.get("alarma_confirmada")) for v in n.get("valores", {}).values()}
    except Exception:
        return {}


def motivo_13f(tick):
    for v in CFG["valores"]:
        if v["yahoo"] == tick:
            return v.get("dinero_13f_motivo", "13F revisado a mano")
    return "13F revisado a mano"


def umbrales(x, cfg_v):
    p, m50 = x["precio_eur"], x.get("media50_eur")
    obj = x.get("objetivo_eur")
    if cfg_v and cfg_v.get("entrada_min_eur"):
        lo, hi = cfg_v["entrada_min_eur"], cfg_v["entrada_max_eur"]
        entrada = f"Zona de compra {lo}–{hi} € (fijada en su ficha)"
        obj = cfg_v.get("objetivo_eur") or obj
    elif m50:
        lo, hi = round(m50 * 0.95, 2), round(m50 * 1.05, 2)
        entrada = f"Zona de compra {lo}–{hi} € (±5 % de su media de 50 sesiones: no perseguir subidas)"
    else:
        lo = hi = None
        entrada = "Sin zona calculada"
    if lo and hi:
        entrada += " · HOY ESTÁ DENTRO" if lo <= p <= hi else f" · hoy está {'por encima' if p > hi else 'por debajo'} ({p} €)"
    base = min(p, hi) if hi else p
    return {
        "entrada": entrada, "entrada_min_eur": lo, "entrada_max_eur": hi, "en_zona": bool(lo and hi and lo <= p <= hi),
        "mantener": "Mantener mientras la nota sea >= 55, el F-Score >= 4 y la tesis siga intacta (revisarla tras cada resultado).",
        "vender": f"Vender si cae un 25 % desde la compra (≈ {round(base * 0.75, 2)} € si compras a {round(base, 2)} €) "
                  "o si la tesis se rompe: F-Score <= 3, Altman Z < 1,81, nota < 50 dos semanas seguidas o 2 trimestres de previsiones a la baja.",
        "objetivo": (f"{obj} € (media de los analistas; ojo: solo se cumple al año en un 38 % de los casos)" if obj else "sin objetivo de analistas"),
        "objetivo_eur": obj, "stop_eur": round(base * 0.75, 2),
    }


def main():
    bh = historial(CFG["benchmark"]); bench = bh["Close"] if bh is not None else None
    cfg_por_yahoo = {v["yahoo"]: v for v in CFG["valores"]}
    trece_f = {v["yahoo"]: v["dinero_13f"] for v in CFG["valores"] if v.get("dinero_13f") is not None}
    filas, extra = [], {}
    for tick, nombre in UNIVERSO.items():
        try:
            h = historial(tick)
            if h is None or len(h) < 260: continue
            try: moneda = yf.Ticker(tick).fast_info["currency"]
            except Exception: moneda = "USD" if "." not in tick else "EUR"
            m = metricas(h, fx(moneda, h.index), bench)
            f = datos_empresa(tick)
            total, bloques = nota(f, m)
            if tick in trece_f:  # 13F revisado a mano manda sobre Yahoo
                total = round(total - bloques["dinero_inteligente"]["puntos"] + trece_f[tick])
                bloques["dinero_inteligente"]["puntos"] = trece_f[tick]
                bloques["dinero_inteligente"]["motivo"] = motivo_13f(tick)
            precio_local = r(h["Close"].dropna().iloc[-1])
            a_eur = (m["precio_eur"] / precio_local) if precio_local else None
            obj_eur = r(f["objetivo_medio"] * a_eur) if f.get("objetivo_medio") and a_eur else None
            filas.append({"yahoo": tick, "ticker": tick, "nombre": nombre, "moneda_original": moneda, "precio_eur": m["precio_eur"],
                "fecha": m["fecha"], "puntuacion": total, "bloques": {k: v["puntos"] for k, v in bloques.items()},
                "puntuacion_bloques": bloques,
                "var_12m": m["var_12m"], "sobre_media200_pct": m["sobre_media200_pct"], "media50_eur": m.get("media50"),
                "fuerza_vs_allworld_12m": m.get("fuerza_vs_allworld_12m"), "per_futuro": f.get("per_adelantado") or f.get("per"),
                "potencial_analistas_pct": f.get("potencial_objetivo_pct"), "objetivo_eur": obj_eur,
                "proximos_resultados": f.get("proximos_resultados"), "fscore": f.get("fscore"), "altman_z": f.get("altman_z"),
                "sector": f.get("sector"), "ya_seguida": tick in cfg_por_yahoo})
            extra[tick] = (f, m, precio_local)
        except Exception as e:
            print("fallo", tick, e)
        time.sleep(1)
    filas.sort(key=lambda x: x["puntuacion"] or 0, reverse=True)
    alarmas = alarmas_noticias()
    for i, x in enumerate(filas, 1):
        x["puesto"] = i
        if i > VERIFICAR_TOP and not x.get("ya_seguida"):  # lo que ya sigues se verifica siempre, aunque no esté arriba
            continue
        f, m, pl = extra[x["yahoo"]]
        try:
            ver, criticas, avisos = verificar(x["yahoo"], f, m, pl, alarmas.get(x["nombre"]))
        except Exception as e:
            ver, criticas, avisos = [{"prueba": "Verificación", "ok": None, "dato": f"falló: {str(e)[:60]}"}], [], []
        x["verificacion"] = ver
        nota_ = x["puntuacion"] or 0
        if criticas or nota_ < 60:
            x["decision"] = "descartada"
        elif nota_ >= 70 and len(avisos) <= 1:
            x["decision"] = "candidata"
        else:
            x["decision"] = "vigilar"
        x["umbrales"] = umbrales(x, cfg_por_yahoo.get(x["yahoo"]))
        b = x["puntuacion_bloques"]
        fuertes = sorted([k for k in b if k != "riesgo" and (k != "dinero_inteligente" or b[k]["puntos"] / MAX_BLOQUE[k] >= 0.8)],
                         key=lambda k: -(b[k]["puntos"] / MAX_BLOQUE[k]))
        x["por_que"] = [f"{NOMBRE_BLOQUE[k]} {b[k]['puntos']}/{MAX_BLOQUE[k]}: {b[k]['motivo']}" for k in fuertes[:3]]
        ok_n = sum(1 for t in ver if t["ok"]); tot_n = sum(1 for t in ver if t["ok"] is not None)
        x["riesgos"] = ([f"No pasa: {c}" for c in criticas] + [f"Aviso: {a}" for a in avisos]
                        + [f"Más débil en {NOMBRE_BLOQUE[k].lower()}: {b[k]['motivo']}" for k in fuertes[-2:] if b[k]["puntos"] / MAX_BLOQUE[k] < 0.5])
        if (x.get("sobre_media200_pct") or 0) > 25:
            x["riesgos"].append(f"Ha subido mucho: {x['sobre_media200_pct']} % sobre su media de 200 sesiones")
        estado = {"candidata": "Candidata", "vigilar": "Vigilar", "descartada": "Descartada"}[x["decision"]]
        x["resumen"] = (f"{estado}: nota {nota_}/100, pasa {ok_n} de {tot_n} pruebas"
                        + (f", F-Score {x['fscore']}/9" if x.get("fscore") is not None else "")
                        + (" y está en zona de compra" if x["umbrales"]["en_zona"] else ""))
        x["justificacion"] = (f"{x['nombre']} queda en el puesto {i} de {len(filas)} por la nota del robot (calidad, revisiones de beneficios, "
                              f"valoración, momentum, dinero inteligente y riesgo). Sus puntos fuertes: {', '.join(NOMBRE_BLOQUE[k].lower() for k in fuertes[:2])}. "
                              + ("Pasa todas las pruebas críticas (cuentas sanas, sin riesgo de quiebra, tendencia de fondo positiva, sin resultados inminentes y precio confirmado). "
                                 if not criticas else f"No pasa: {', '.join(criticas)}. ")
                              + "La nota usa los factores con más evidencia: calidad y rentabilidad (Novy-Marx, AQR), salud contable (Piotroski), "
                                "revisiones de beneficios y valoración (Greenblatt).")
        x["fuentes"] = ["Yahoo Finance: cotización, cuentas anuales, estimaciones y analistas",
                        "Tradegate: segunda fuente de precio, en €", "Lector de noticias del robot (22 medios)",
                        "13F de grandes fondos revisado a mano (cuando lo hay)"]
    candidatas = [x for x in filas if x.get("decision") == "candidata"]
    nuevas = [x for x in candidatas if not x["ya_seguida"]][:8]
    json.dump({"generado_utc": AHORA.isoformat(timespec="minutes"), "fuente": "Yahoo Finance + Tradegate (nota 0-100 v3 y verificación)",
               "analizadas": len(filas), "verificadas": sum(1 for x in filas if x.get("verificacion")),
               "candidatas": [x["nombre"] for x in candidatas], "candidatas_nuevas": [x["nombre"] for x in nuevas],
               "ranking": filas}, open("ranking.json", "w"), ensure_ascii=False, indent=1, default=str)
    print("ok", len(filas), "candidatas", len(candidatas))


if __name__ == "__main__":
    main()
