"""Alertas y semaforo de mercado. Lee lo que ya calculo robot.py y las reglas de config.json.
Reglas (4-dic-2026): stop -25 % desde el precio medio, aviso si queda a menos de un 3 % del stop,
entrada solo en zona y con nota >= 70, no comprar la semana antes de resultados."""

def semaforo(res):
    m = {x["nombre"]: x for x in res.get("mercado", [])}
    vw = next((v for v in res["valores"].values() if v.get("nombre", "").startswith("FTSE All-World")), {})
    puntos, motivos = 0, []
    if vw.get("precio_eur") and vw.get("media10meses"):
        if vw["precio_eur"] > vw["media10meses"]: puntos += 1; motivos.append("All-World sobre su media de 10 meses")
        else: puntos -= 2; motivos.append("All-World BAJO su media de 10 meses")
    vix = m.get("VIX", {}).get("valor")
    if vix is not None:
        if vix < 20: puntos += 1; motivos.append(f"VIX {vix} tranquilo")
        elif vix > 30: puntos -= 2; motivos.append(f"VIX {vix} en pánico")
        else: motivos.append(f"VIX {vix} algo nervioso")
    hy = res.get("macro", {}).get("Diferencial high yield EE. UU.", {})
    if hy.get("valor") is not None and hy.get("hace_3m") is not None:
        if hy["valor"] - hy["hace_3m"] > 1: puntos -= 1; motivos.append("crédito tensionándose (high yield +1 punto en 3 meses)")
        else: puntos += 1; motivos.append("crédito tranquilo")
    amp = res.get("amplitud_sectores_sobre_media200_pct")
    if amp is not None:
        if amp >= 60: puntos += 1
        elif amp < 40: puntos -= 1
        motivos.append(f"{amp} % de sectores sobre su media de 200 sesiones")
    se = res.get("sentimiento") or {}
    if se.get("valor") is not None:
        txt = "miedo extremo (históricamente, buen momento para el largo plazo)" if se["valor"] < 25 else "codicia extrema (prudencia con compras nuevas)" if se["valor"] > 75 else se.get("etiqueta") or ""
        motivos.append(f"Miedo y Codicia {se['valor']}: {txt}")
    color = "verde" if puntos >= 2 else ("rojo" if puntos <= -2 else "amarillo")
    return {"color": color, "puntos": puntos, "motivos": motivos}

def _verificacion():
    """Decisión del buscador (ranking.json) por ticker: reglas del 8-dic, solo se compra lo que queda en 'candidata'."""
    import json
    try:
        rk = json.load(open("ranking.json"))
        return {x["ticker"]: x for x in rk.get("ranking", []) if x.get("decision")}
    except Exception:
        return {}


def alertas(res, cfg):
    out = []
    verif = _verificacion()
    rojo = res["semaforo"]["color"] == "rojo"
    vix = next((x.get("valor") for x in res.get("mercado", []) if x.get("nombre") == "VIX"), None)
    if vix is not None and vix > 30:
        out.append({"valor": "Mercado", "tipo": "verde", "texto": f"PÁNICO: VIX {vix} > 30. Regla de pánico activa: proponer usar la mitad de la reserva para oportunidades (acción en zona o índice), máx. 1 vez cada 30 días."})
    for v in cfg["valores"]:
        x = res["valores"].get(v["id"], {})
        p = x.get("precio_eur")
        if p is None or v["grupo"] == "fondos": continue
        nombre = v["nombre"]; nota = x.get("puntuacion")
        dias = (x.get("empresa") or {}).get("dias_a_resultados")
        compra = v.get("compra_eur")
        if compra:
            stop = compra * (1 - v.get("stop_pct", 25) / 100)
            if p <= stop: out.append({"valor": nombre, "tipo": "rojo", "texto": f"{nombre} ha tocado el stop ({p} € ≤ {round(stop, 2)} €)."})
            elif p <= stop * 1.03: out.append({"valor": nombre, "tipo": "rojo", "texto": f"{nombre} a menos de un 3 % del stop ({p} €, stop {round(stop, 2)} €)."})
            if v.get("objetivo_eur") and p >= v["objetivo_eur"]:
                out.append({"valor": nombre, "tipo": "amarillo", "texto": f"{nombre} alcanza su objetivo ({p} € ≥ {v['objetivo_eur']} €): revisar la tesis."})
        lo, hi = v.get("entrada_min_eur"), v.get("entrada_max_eur")
        if lo and hi and lo <= p <= hi and not compra:
            bloqueos = []
            if nota is not None and nota < 70: bloqueos.append(f"nota {nota} < 70")
            if dias is not None and 0 <= dias <= 7: bloqueos.append(f"resultados en {dias} días")
            if rojo: bloqueos.append("semáforo de mercado en rojo")
            vr = verif.get(v.get("yahoo"))
            if vr and vr["decision"] != "candidata":
                fallos = [t_["prueba"] for t_ in vr.get("verificacion") or [] if t_.get("ok") is False]
                bloqueos.append(f"la verificación la deja en «{vr['decision']}»" + (f" (no pasa: {'; '.join(fallos)})" if fallos else ""))
            if bloqueos: out.append({"valor": nombre, "tipo": "amarillo", "texto": f"{nombre} en zona de entrada ({p} €), pero: " + ", ".join(bloqueos) + "."})
            else: out.append({"valor": nombre, "tipo": "verde", "texto": f"{nombre} en zona de entrada ({p} €, {lo}-{hi} €) con nota {nota}: candidata a compra (confirmar con una 2.ª fuente)."})
        if nota is not None and nota < 40:
            out.append({"valor": nombre, "tipo": "rojo", "texto": f"{nombre} con nota {nota} < 40: revisar la tesis."})
    return out
