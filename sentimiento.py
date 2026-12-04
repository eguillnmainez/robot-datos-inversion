"""Sentimiento del mercado: índice Miedo y Codicia de CNN (0-100) y sus 7 componentes.
Es informativo: no está probado como señal. Extremos (<25 miedo extremo, >75 codicia extrema)
se citan en el semáforo como contexto contrario."""
import json, urllib.request

def sentimiento():
    url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=30))
    except Exception as e:
        return {"error": str(e)}
    fg = d.get("fear_and_greed", {})
    out = {"fuente": "CNN Fear & Greed", "valor": round(fg.get("score", 0), 1) if fg.get("score") is not None else None,
           "etiqueta": fg.get("rating"), "fecha": fg.get("timestamp"),
           "hace_1_semana": fg.get("previous_1_week"), "hace_1_mes": fg.get("previous_1_month"),
           "hace_1_ano": fg.get("previous_1_year"), "componentes": {}}
    for k, v in d.items():
        if isinstance(v, dict) and k != "fear_and_greed" and "score" in v:
            out["componentes"][k] = {"valor": round(v["score"], 1) if v.get("score") is not None else None, "etiqueta": v.get("rating")}
    return out
