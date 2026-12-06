"""Buscador semanal de candidatas: puntua (0-100, misma nota que el robot) unas 60 empresas
de calidad de Europa y EE. UU. y escribe ranking.json. Tecnologicas excluidas salvo ASML
(la parte indexada ya lleva mucha tecnologia)."""
import json, time
import pandas as pd
import yfinance as yf
from robot import historial, metricas, r, CFG, AHORA
from fundamentales import datos_empresa, nota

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

def main():
    bh = historial(CFG["benchmark"]); bench = bh["Close"] if bh is not None else None
    seguidos = {v["yahoo"] for v in CFG["valores"]}
    trece_f = {v["yahoo"]: v["dinero_13f"] for v in CFG["valores"] if v.get("dinero_13f") is not None}
    filas = []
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
            filas.append({"yahoo": tick, "nombre": nombre, "moneda_original": moneda, "precio_eur": m["precio_eur"],
                "fecha": m["fecha"], "puntuacion": total, "bloques": {k: v["puntos"] for k, v in bloques.items()},
                "var_12m": m["var_12m"], "sobre_media200_pct": m["sobre_media200_pct"],
                "fuerza_vs_allworld_12m": m.get("fuerza_vs_allworld_12m"), "per_futuro": f.get("per_adelantado") or f.get("per"),
                "potencial_analistas_pct": f.get("potencial_objetivo_pct"), "proximos_resultados": f.get("proximos_resultados"),
                "ya_seguida": tick in seguidos})
        except Exception as e:
            print("fallo", tick, e)
        time.sleep(1)
    filas.sort(key=lambda x: x["puntuacion"] or 0, reverse=True)
    for i, x in enumerate(filas, 1): x["puesto"] = i
    nuevas = [x for x in filas if not x["ya_seguida"] and (x["puntuacion"] or 0) >= 70][:8]
    json.dump({"generado_utc": AHORA.isoformat(timespec="minutes"), "fuente": "Yahoo Finance (nota 0-100 del robot)",
               "analizadas": len(filas), "candidatas_nuevas": [x["nombre"] for x in nuevas], "ranking": filas},
              open("ranking.json", "w"), ensure_ascii=False, indent=1)
    print("ok", len(filas))

if __name__ == "__main__":
    main()
