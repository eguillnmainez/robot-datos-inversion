"""Precios al momento (cada 30 minutos en horario de bolsa) de todo lo que sigue el robot.
Primera fuente: Tradegate (en euros, casi en tiempo real; cotizan casi todos los fondos y acciones que se compran en
Trade Republic). Reserva: Yahoo Finance (velas de 1 minuto, unos 15 minutos de retraso), pasado a euros.
Escribe precios.json: {generado_utc, valores: {id: {nombre, precio_eur, hora_utc, fuente, var_dia_pct}}, eurusd, ibex}."""
import json, datetime as dt, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (robot-datos-inversion)"}
AHORA = dt.datetime.now(dt.timezone.utc)


def _num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    # Tradegate usa espacio como separador de miles ("1 344,20"): quitarlo antes de convertir
    s = str(x).strip().replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    try:
        return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)
    except Exception:
        return None


def tradegate(isin):
    try:
        req = urllib.request.Request(f"https://www.tradegatebsx.com/refresh.php?isin={isin}", headers=UA)
        d = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore"))
    except Exception:
        return None
    last, bid, ask, close = _num(d.get("last")), _num(d.get("bid")), _num(d.get("ask")), _num(d.get("close"))
    p = last or ((bid + ask) / 2 if bid and ask else None) or close
    if not p:
        return None
    var = _num(d.get("delta"))
    return {"precio_eur": round(p, 4), "fuente": "Tradegate (€, casi en tiempo real)",
            "var_dia_pct": round(var, 2) if var is not None else None, "hora_utc": AHORA.isoformat(timespec="minutes")}


def yahoo(tick):
    try:
        import yfinance as yf
        h = yf.download(tick, period="2d", interval="1m", progress=False, auto_adjust=False)["Close"]
        if hasattr(h, "columns"):
            h = h.iloc[:, 0]
        h = h.dropna()
        if not len(h):
            return None, None
        t = h.index[-1]
        t = t.tz_convert("UTC") if getattr(t, "tzinfo", None) else t.tz_localize("UTC")
        return float(h.iloc[-1]), t.isoformat(timespec="minutes")
    except Exception:
        return None, None


def main():
    cfg = json.load(open("config.json"))
    eurusd, _ = yahoo("EURUSD=X")
    eurdkk, _ = yahoo("EURDKK=X")
    fx = {"EUR": 1.0, "USD": eurusd, "DKK": eurdkk}
    out = {}
    for v in cfg["valores"]:
        r = tradegate(v["isin"]) if v.get("isin") else None
        if r is None and v.get("yahoo"):
            p, hora = yahoo(v["yahoo"])
            moneda = "EUR" if v["yahoo"].endswith((".DE", ".AS", ".PA", ".MC", ".MI")) else ("USD" if "." not in v["yahoo"] else None)
            if p and moneda and fx.get(moneda):
                r = {"precio_eur": round(p / fx[moneda], 4), "fuente": "Yahoo Finance (unos 15 min de retraso)", "var_dia_pct": None, "hora_utc": hora}
        if r and r["fuente"].startswith("Tradegate") and v.get("yahoo"):
            # segunda fuente (12-dic): si Tradegate y Yahoo no cuadran, se avisa para comprobar (no se cambia el precio)
            p2, hora2 = yahoo(v["yahoo"])
            moneda = "EUR" if v["yahoo"].endswith((".DE", ".AS", ".PA", ".MC", ".MI", ".CO")) else ("USD" if "." not in v["yahoo"] else None)
            # 17-dic: por la tarde la bolsa europea ya ha cerrado y Tradegate sigue al valor en EE. UU.; entonces se compara
            # con su ADR en Nueva York (1 ADR = 1 acción en estos tres), no con el cierre de Ámsterdam o París
            adr = {"asml": "ASML", "novo": "NVO", "tte": "TTE"}.get(v["id"])
            try:
                viejo = hora2 and (AHORA - dt.datetime.fromisoformat(hora2)).total_seconds() > 45 * 60
            except Exception:
                viejo = False
            if adr and viejo:
                pa, ha = yahoo(adr)
                if pa and ha:
                    p2, hora2, moneda = pa, ha, "USD"
            if v["yahoo"].endswith(".CO") and moneda != "USD":
                moneda = "DKK"  # 15-dic: coronas danesas con el cambio EUR/DKK de Yahoo
            if p2 and moneda and fx.get(moneda):
                p2 = p2 / fx[moneda]
                dif = (r["precio_eur"] / p2 - 1) * 100
                try:
                    min_ = abs((AHORA - dt.datetime.fromisoformat(hora2)).total_seconds()) / 60
                except Exception:
                    min_ = 999
                limite = 2.0 if min_ <= 45 else 4.0
                r["segunda_fuente"] = {"yahoo_eur": round(p2, 4), "hora_utc": hora2, "dif_pct": round(dif, 2)}
                if abs(dif) > limite:
                    r["dudoso"] = True
                    r["aviso"] = f"Tradegate y Yahoo difieren {str(round(dif, 1)).replace('.', ',')} %: comprobar en la app antes de decidir"
        if r:
            out[v["id"]] = dict(r, nombre=v["nombre"], isin=v.get("isin"))
        else:
            out[v["id"]] = {"nombre": v["nombre"], "isin": v.get("isin"), "precio_eur": None, "error": "sin precio en Tradegate ni Yahoo"}
    ibex, hora_ibex = yahoo("^IBEX")
    res = {"generado_utc": AHORA.isoformat(timespec="minutes"), "eurusd": round(eurusd, 4) if eurusd else None,
           "ibex": {"puntos": round(ibex, 1) if ibex else None, "hora_utc": hora_ibex}, "valores": out,
           "nota": "Precio en euros. Tradegate es una bolsa alemana con horario 8-22 h; Trade Republic usa LS Exchange, que suele diferir menos de un 0,5 %."}
    json.dump(res, open("precios.json", "w"), ensure_ascii=False, indent=1)
    print({k: (v.get("precio_eur"), v.get("fuente", v.get("error"))[:9]) for k, v in out.items()})


if __name__ == "__main__":
    main()
