"""Prueba 2010-hoy: ¿meter los emergentes en la escalera de rebajas?
A: escalera solo en el MSCI World (IWDA, sustituto del All-World) -10/-15/-20 % -> 100/150/250 EUR.
B: A + escalera de emergentes con medio importe (50/75/125). C: A + emergentes con importe completo.
Los dos indices comparten una reserva de ejemplo de 500 EUR que se repone cada mes (REPOSICION) hasta 500.
Si un dia saltan los dos, va primero el World. Si no hay dinero suficiente se compra lo que haya y se anota.
Contrafactual: el dinero de cada escalon de emergentes metido ese mismo dia en el World.
Escribe rebajas_em.json. Sin importes personales."""
import json, datetime as dt
import pandas as pd
from rebajas import bajar, caida, tir, tras_12m, INICIO, REARME, SEMANAL

WORLD = "IWDA.AS"
EM_CANDIDATOS = ["IQQE.DE", "EUNM.DE", "IS3N.DE"]  # MSCI EM en euros; se usa el que tenga mas historia
ESC_W = [(-10, 100), (-15, 150), (-20, 250)]
OPCIONES = {"A": None, "B": [(-10, 50), (-15, 75), (-20, 125)], "C": [(-10, 100), (-15, 150), (-20, 250)]}
RESERVA = 500.0
REPOSICIONES = [100.0, 50.0]  # euros al mes que vuelven a la reserva (dos supuestos)


def simular(w, em, esc_em, repos):
    ddw, _ = caida(w)
    dde, _ = caida(em) if em is not None else (None, None)
    dias = w[INICIO:].index
    caja, mes = RESERVA, None
    usados = {"w": set(), "em": set()}
    uw = ue = 0.0
    compras, faltas, contra_u = [], [], 0.0
    for f in dias:
        if mes is not None and f.month != mes:
            caja = min(RESERVA, caja + repos)
        mes = f.month
        pares = [("w", ddw.get(f), ESC_W, w)]
        if esc_em is not None:
            pares.append(("em", dde.get(f) if f in dde.index else None, esc_em, em))
        for k, d, esc, serie in pares:
            if d is None or pd.isna(d):
                continue
            if d > REARME:
                usados[k] = set()
            for i, (umbral, imp) in enumerate(esc):
                if d <= umbral and i not in usados[k]:
                    usados[k].add(i)
                    p = serie.asof(f)
                    gasto = min(imp, caja)
                    if gasto < imp:
                        faltas.append({"fecha": f.strftime("%Y-%m-%d"), "indice": "World" if k == "w" else "Emergentes",
                                       "escalon": umbral, "pedia_eur": imp, "habia_eur": round(caja)})
                    if gasto <= 0:
                        continue
                    caja -= gasto
                    if k == "w":
                        uw += gasto / p
                    else:
                        ue += gasto / p
                        contra_u += gasto / w.asof(f)
                    compras.append((f, k, gasto, round(float(d), 1)))
    fin = w.index[-1]
    valor = uw * w.iloc[-1] + ue * em.iloc[-1] if em is not None else uw * w.iloc[-1]
    flujos = [(f, g) for f, _, g, _ in compras]
    em_c = [(f, g) for f, k, g, _ in compras if k == "em"]
    out = {"activaciones_world": sum(1 for c in compras if c[1] == "w"), "activaciones_emergentes": len(em_c),
           "invertido_eur": round(sum(g for _, g in flujos)), "valor_hoy_eur": round(valor),
           "tir_escalones_pct": tir(flujos, valor, fin), "faltas": faltas,
           "faltas_world": sum(1 for x in faltas if x["indice"] == "World"),
           "fechas_emergentes": [f.strftime("%Y-%m") for f, _ in em_c]}
    if em_c:
        inv = sum(g for _, g in em_c)
        out["emergentes"] = {"invertido_eur": round(inv), "valor_hoy_eur": round(ue * em.iloc[-1]),
                             "tir_pct": tir(em_c, ue * em.iloc[-1], fin),
                             "subida_media_12m_pct": tras_12m(em, [f for f, _ in em_c])}
        out["mismo_dinero_en_world"] = {"valor_hoy_eur": round(contra_u * w.iloc[-1]),
                                        "tir_pct": tir(em_c, contra_u * w.iloc[-1], fin),
                                        "subida_media_12m_pct": tras_12m(w, [f for f, _ in em_c])}
    return out, compras, valor


def main():
    w = bajar(WORLD)
    em, em_t = None, None
    for t in EM_CANDIDATOS:
        try:
            s = bajar(t)
            if len(s) and (em is None or s.index[0] < em.index[0]):
                em, em_t = s, t
        except Exception as e:
            print("sin", t, e)
    fin = w.index[-1]
    # plan semanal de ejemplo en el World, igual en las tres opciones
    sem = w[INICIO:].resample("W-MON").first().dropna()
    plan_f = [(f, SEMANAL) for f in sem.index]
    plan_u = sum(SEMANAL / p for p in sem.values)
    res = {}
    for repos in REPOSICIONES:
        r = {}
        for nombre, esc in OPCIONES.items():
            o, compras, valor = simular(w, em, esc, repos)
            o["tir_total_pct"] = tir(plan_f + [(f, g) for f, _, g, _ in compras], plan_u * w.iloc[-1] + valor, fin)
            r[nombre] = o
        for k in ("B", "C"):
            r[k]["mejora_frente_a_A_pp"] = round(r[k]["tir_total_pct"] - r["A"]["tir_total_pct"], 2)
            r[k]["euros_mas_que_A"] = r[k]["valor_hoy_eur"] - r["A"]["valor_hoy_eur"] - (r[k]["invertido_eur"] - r["A"]["invertido_eur"])
        res[f"reposicion_{int(repos)}_eur_mes"] = r
    out = {"generado_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "metodo": __doc__.strip(),
           "world": WORLD, "emergentes": em_t, "emergentes_desde": em.index[0].strftime("%Y-%m-%d") if em is not None else None,
           "periodo": f"{INICIO[:4]}-{fin.year}", "plan_semanal_ejemplo_eur": SEMANAL, "resultados": res}
    json.dump(out, open("rebajas_em.json", "w"), ensure_ascii=False, indent=1, default=str)
    for k, r in res.items():
        print(k, {n: (o["tir_total_pct"], o.get("mejora_frente_a_A_pp"), o["activaciones_emergentes"], o["faltas_world"]) for n, o in r.items()})


if __name__ == "__main__":
    main()
