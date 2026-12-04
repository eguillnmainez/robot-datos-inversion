"""Termómetro de sentimiento propio (0-100, 0 = miedo extremo, 100 = codicia extrema), hecho con
datos que el robot ya baja: VIX, % de sectores sobre su media de 200 sesiones, S&P 500 frente a su media
de 200 y diferencial high yield. Es informativo: NO está probado como señal. (El índice de CNN bloquea robots.)"""

def sentimiento(res):
    m = {x["nombre"]: x for x in res.get("mercado", [])}
    partes = {}
    vix = m.get("VIX", {}).get("valor")
    if vix is not None:  # VIX 12 -> 100 (codicia), 35 -> 0 (miedo)
        partes["volatilidad_vix"] = max(0, min(100, (35 - vix) / 23 * 100))
    amp = res.get("amplitud_sectores_sobre_media200_pct")
    if amp is not None:
        partes["amplitud_sectores"] = amp
    sp = m.get("S&P 500", {})
    if sp.get("var_1m") is not None:  # -8 % en un mes -> 0, +8 % -> 100
        partes["impulso_sp500_1m"] = max(0, min(100, (sp["var_1m"] + 8) / 16 * 100))
    hy = res.get("macro", {}).get("Diferencial high yield EE. UU.", {})
    if hy.get("valor") is not None:  # 2,5 puntos -> 100, 7 -> 0
        partes["credito_high_yield"] = max(0, min(100, (7 - hy["valor"]) / 4.5 * 100))
    if not partes:
        return {"error": "sin datos"}
    v = round(sum(partes.values()) / len(partes), 1)
    etiqueta = ("miedo extremo" if v < 25 else "miedo" if v < 45 else "neutral" if v <= 55 else
                "codicia" if v <= 75 else "codicia extrema")
    return {"fuente": "termómetro propio del robot", "valor": v, "etiqueta": etiqueta,
            "componentes": {k: round(x, 1) for k, x in partes.items()}}
