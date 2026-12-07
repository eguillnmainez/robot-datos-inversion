"""Compras y ventas de acciones de congresistas de EE. UU. (declaraciones públicas de la ley STOCK Act).
Fuente: Capitol Trades (JSON público que usa su web). Solo librería estándar.
Escribe politicos.json y añade a politicos_historico.csv las compras nuevas (para medir después si aciertan).
Ojo: se declaran con hasta 45 días (o más) de retraso; por eso el JSON guarda el retraso de cada operación."""
import json, csv, os, time, urllib.request
from datetime import datetime, timezone, timedelta

UA = {"User-Agent": "Mozilla/5.0 (robot-datos-inversion)", "Accept": "application/json"}
URL = "https://bff.capitoltrades.com/trades?pageSize=100&page={p}&sortBy=-pubDate"
PAGINAS = 25
DIAS = 60
# Líderes del Congreso (los únicos con ventaja demostrada: "Captain Gains on Capitol Hill", NBER 2025)
LIDERES = ["mike johnson", "steve scalise", "tom emmer", "hakeem jeffries", "katherine clark", "pete aguilar",
           "john thune", "john barrasso", "schumer", "durbin", "nancy pelosi", "mcconnell"]


def leer(p):
    req = urllib.request.Request(URL.format(p=p), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def nombre(t):
    pol = t.get("politician") or {}
    n = " ".join(x for x in [pol.get("nickname") or pol.get("firstName"), pol.get("lastName")] if x)
    return n or t.get("_politicianId") or "?"


def main():
    ahora = datetime.now(timezone.utc)
    lim = (ahora - timedelta(days=DIAS)).date().isoformat()
    cfg = json.load(open("config.json"))
    nuestros = {}
    for v in cfg["valores"]:
        y = v.get("yahoo") or ""
        if y and "." not in y: nuestros[y.upper()] = v["id"]  # solo bolsas de EE. UU. (evita confundir EL.PA con EL)
    nuestros.update({"ASML": "asml", "NVO": "novo", "TTE": "tte"})  # europeas que cotizan también en EE. UU.
    try:
        rk = json.load(open("ranking.json"))
        for f in rk.get("ranking", rk if isinstance(rk, list) else []):
            y = f.get("ticker") or f.get("yahoo") or ""
            if y and "." not in y: nuestros.setdefault(y.upper(), f.get("nombre") or y)
    except Exception:
        pass
    ops, error = [], None
    for p in range(1, PAGINAS + 1):
        try:
            d = leer(p)
        except Exception as e:
            error = str(e)[:100]; break
        datos = d.get("data") or []
        for t in datos:
            iss = t.get("issuer") or {}
            tk = (iss.get("issuerTicker") or "").split(":")[0].upper()
            if not tk or t.get("txType") not in ("buy", "sell"):
                continue
            pol = t.get("politician") or {}
            n = nombre(t)
            ops.append({"politico": n, "partido": pol.get("party"), "camara": t.get("chamber"),
                        "lider": any(l in n.lower() for l in LIDERES),
                        "ticker": tk, "empresa": iss.get("issuerName"), "tipo": "compra" if t["txType"] == "buy" else "venta",
                        "fecha_operacion": t.get("txDate"), "fecha_declaracion": t.get("filingDate"),
                        "retraso_dias": t.get("reportingGap"), "importe_usd_aprox": t.get("value"),
                        "nuestro": nuestros.get(tk), "enlace": t.get("filingURL")})
        if not datos or (datos and (datos[-1].get("filingDate") or "9") < lim):
            break
        time.sleep(1.5)
    ops = [o for o in ops if (o["fecha_declaracion"] or "") >= lim]
    # resumen por empresa: cuántos políticos distintos compran y venden
    por = {}
    for o in ops:
        r = por.setdefault(o["ticker"], {"ticker": o["ticker"], "empresa": o["empresa"], "compradores": set(), "vendedores": set(),
                                         "lideres_compran": set(), "lideres_venden": set(), "nuestro": o["nuestro"]})
        (r["compradores"] if o["tipo"] == "compra" else r["vendedores"]).add(o["politico"])
        if o["lider"]:
            (r["lideres_compran"] if o["tipo"] == "compra" else r["lideres_venden"]).add(o["politico"])
    resumen = []
    for r in por.values():
        x = {k: (sorted(v) if isinstance(v, set) else v) for k, v in r.items()}
        x["neto"] = len(x["compradores"]) - len(x["vendedores"])
        resumen.append(x)
    resumen.sort(key=lambda x: (-(len(x["lideres_compran"]) * 3 + x["neto"]), x["ticker"]))
    retrasos = sorted(o["retraso_dias"] for o in ops if isinstance(o.get("retraso_dias"), (int, float)))
    res = {
        "generado_utc": ahora.isoformat(timespec="minutes"), "fuente": "Capitol Trades (declaraciones STOCK Act)",
        "error": error, "ventana_dias": DIAS, "operaciones": len(ops),
        "retraso_mediano_dias": retrasos[len(retrasos) // 2] if retrasos else None,
        "mas_compradas": [x for x in resumen if x["neto"] > 0][:15],
        "mas_vendidas": sorted([x for x in resumen if x["neto"] < 0], key=lambda x: x["neto"])[:10],
        "lideres": [o for o in ops if o["lider"]][:30],
        "en_nuestra_lista": [x for x in resumen if x["nuestro"]],
        "aviso": "Dato informativo. Los estudios no encuentran ventaja en el congresista medio; solo en los líderes, y llega con semanas de retraso.",
    }
    json.dump(res, open("politicos.json", "w"), ensure_ascii=False, indent=1)
    # histórico de compras para medir después (sin duplicar)
    vistos = set()
    if os.path.exists("politicos_historico.csv"):
        with open("politicos_historico.csv") as f:
            for row in csv.DictReader(f):
                vistos.add((row["politico"], row["ticker"], row["fecha_operacion"], row["tipo"]))
    nuevo = not os.path.exists("politicos_historico.csv")
    with open("politicos_historico.csv", "a", newline="") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["fecha_declaracion", "fecha_operacion", "politico", "lider", "ticker", "tipo", "retraso_dias"])
        for o in ops:
            k = (o["politico"], o["ticker"], o["fecha_operacion"] or "", o["tipo"])
            if k in vistos: continue
            vistos.add(k)
            w.writerow([o["fecha_declaracion"], o["fecha_operacion"], o["politico"], int(o["lider"]), o["ticker"], o["tipo"], o["retraso_dias"]])
    print(f"operaciones {len(ops)}, error {error}, retraso mediano {res['retraso_mediano_dias']}")


if __name__ == "__main__":
    main()
