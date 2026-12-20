"""Ficha de analista para cada acción que se sigue (16-dic-2026), con los métodos de los grandes analistas:
1) Valor razonable por flujos de caja descontados en 3 etapas, como Morningstar: 5 años de previsión con el crecimiento
   que esperan los analistas, una etapa en la que la ventaja competitiva se va gastando (1 año sin foso, 7 con foso
   estrecho, 12 con foso ancho) y un valor final que crece como la economía. Coste del capital por bloques
   (rentabilidad real 6,5-7 % + inflación 2-2,5 % + riesgo propio por beta).
2) Foso (ventaja competitiva): rentabilidad sobre el capital (ROIC) frente a su coste, años seguidos, y márgenes estables.
3) Incertidumbre (baja / media / alta / muy alta) según volatilidad y lo que varían sus beneficios; fija el margen de
   seguridad que se pide para comprar (Morningstar: 20 / 30 / 40 / 50 %).
4) Múltiplos frente a su sector (PER futuro y valor empresa/EBITDA frente a la mediana de empresas parecidas): es lo que
   usan el 94 % de los informes de bancos (Ben-David y Chinco, 2024).
5) Consenso de analistas: precio objetivo medio, alto y bajo, número de analistas y recomendación.
6) Escenarios pesimista / base / optimista.
Todo en euros. Escribe analista.json. Es información para decidir, no una orden de compra."""
import json, math, datetime as dt, time
import yfinance as yf

COE_BASE = 0.09        # 6,75 % real + 2,25 % inflación
TERMINAL = 0.025
ANOS_FOSO = {"ancho": 12, "estrecho": 7, "ninguno": 1}
MARGEN = {"baja": 0.20, "media": 0.30, "alta": 0.40, "muy alta": 0.50}
SOBREVALORADA = {"baja": 1.15, "media": 1.25, "alta": 1.35, "muy alta": 1.55}


def _f(x):
    try:
        x = float(x)
        return x if math.isfinite(x) else None
    except Exception:
        return None


def fila(df, nombres):
    if df is None or getattr(df, "empty", True):
        return []
    # 16-dic noche: Yahoo a veces da los nombres sin espacios ("TotalRevenue"); se comparan sin espacios ni mayúsculas.
    # Se elige la fila con más años de datos.
    clave = lambda x: str(x).replace(" ", "").lower()
    idx = {clave(i): i for i in df.index}
    mejor = []
    for n in nombres:
        if clave(n) in idx:
            vals = [_f(v) for v in df.loc[idx[clave(n)]].values if _f(v) is not None]
            if len(vals) > len(mejor):
                mejor = vals
    return mejor


_FX = {}
def a_eur(moneda):
    """Euros por 1 unidad de la moneda."""
    if moneda in (None, "EUR"):
        return 1.0
    if moneda in ("GBp", "GBX"):
        return a_eur("GBP") / 100
    if moneda not in _FX:
        try:
            _FX[moneda] = 1 / float(yf.Ticker(f"EUR{moneda}=X").history(period="5d")["Close"].dropna().iloc[-1])
        except Exception:
            _FX[moneda] = None
    return _FX[moneda]


def dcf(fcf0, g1, wacc, anos_foso, acciones, deuda_neta):
    """Valor por acción. fcf0: flujo de caja libre del último año."""
    if not fcf0 or fcf0 <= 0 or not acciones or wacc <= TERMINAL + 0.01:
        return None
    v, f, t = 0.0, fcf0, 0
    for _ in range(5):                       # etapa I
        t += 1; f *= 1 + g1; v += f / (1 + wacc) ** t
    for k in range(anos_foso):               # etapa II: el crecimiento baja hasta el de la economía
        t += 1
        g = g1 + (TERMINAL - g1) * (k + 1) / (anos_foso + 1)
        f *= 1 + g; v += f / (1 + wacc) ** t
    v += f * (1 + TERMINAL) / (wacc - TERMINAL) / (1 + wacc) ** t   # etapa III
    return (v - (deuda_neta or 0)) / acciones


def foso(roic_anos, wacc, margenes):
    if not roic_anos:
        return "ninguno", "sin datos de rentabilidad sobre el capital"
    # 16-dic noche: como Morningstar, el foso es rentabilidad POR ENCIMA de su coste (antes se pedían 3 puntos de más y
    # empresas como Air Liquide, con foso ancho según Morningstar, salían sin foso)
    sobre = [r for r in roic_anos if r > wacc + 0.01]
    estable = len(margenes) >= 3 and (max(margenes) - min(margenes)) < 0.08
    media = sum(roic_anos) / len(roic_anos)
    if len(sobre) == len(roic_anos) and media > wacc + 0.05 and estable:
        return "ancho", f"rentabilidad sobre el capital del {media*100:.0f} % todos los años ({len(roic_anos)}), muy por encima de su coste ({str(round(wacc*100, 1)).replace(".", ",")} %), y márgenes estables"
    if len(sobre) >= max(1, len(roic_anos) - 1):
        return "estrecho", f"rentabilidad sobre el capital del {media*100:.0f} % frente a un coste del {str(round(wacc*100, 1)).replace(".", ",")} % en {len(sobre)} de {len(roic_anos)} años"
    return "ninguno", f"rentabilidad sobre el capital del {media*100:.0f} %, sin margen claro sobre su coste ({str(round(wacc*100, 1)).replace(".", ",")} %)"


def incertidumbre(vol, var_benef):
    pts = (0 if vol < 0.22 else 1 if vol < 0.30 else 2 if vol < 0.40 else 3) + (0 if var_benef < 0.15 else 1 if var_benef < 0.35 else 2)
    return ["baja", "media", "media", "alta", "muy alta", "muy alta"][min(pts, 5)]


def estrellas(precio, valor, inc):
    if not precio or not valor:
        return None
    r = precio / valor
    m = MARGEN[inc]
    if r <= 1 - m: return 5
    if r <= 1 - m / 2: return 4
    if r < SOBREVALORADA[inc] - (SOBREVALORADA[inc] - 1) / 2: return 3
    if r < SOBREVALORADA[inc]: return 2
    return 1


def datos(tk):
    t = yf.Ticker(tk)
    info = t.info or {}
    cf, inc, bs = t.cashflow, t.income_stmt, t.balance_sheet
    precio = _f(info.get("currentPrice") or info.get("regularMarketPrice"))
    return t, info, cf, inc, bs, precio


def analizar(tk, nombre):
    t, info, cf, inc, bs, precio = datos(tk)
    mon_px, mon_fin = info.get("currency"), info.get("financialCurrency") or info.get("currency")
    fx_px, fx_fin = a_eur(mon_px), a_eur(mon_fin)
    acciones = _f(info.get("sharesOutstanding"))
    fcf = fila(cf, ["Free Cash Flow"])
    if not fcf:
        ocf, capex = fila(cf, ["Operating Cash Flow"]), fila(cf, ["Capital Expenditure"])
        fcf = [a + b for a, b in zip(ocf, capex)]
    fcf_base = sum(fcf[:3]) / len(fcf[:3]) if fcf else None   # media de 3 años para no fiarse de uno raro
    ebit, ventas = fila(inc, ["EBIT", "Operating Income"]), fila(inc, ["Total Revenue", "Operating Revenue", "Revenue"])
    benef = fila(inc, ["Net Income"])
    # 16-dic: si la empresa invierte mucho para crecer (flujo de caja muy por debajo del beneficio), los analistas
    # "normalizan": flujo = 80 % del beneficio (como si la inversión extra fuera solo la de mantener el negocio)
    normalizado = False
    if fcf:
        fcf_base = max(fcf_base, fcf[0])
    if benef and benef[0] > 0 and (not fcf_base or fcf_base < 0.5 * benef[0]):
        fcf_base, normalizado = 0.8 * benef[0], True
    eq, deuda, caja = fila(bs, ["Stockholders Equity", "Common Stock Equity"]), fila(bs, ["Total Debt"]), fila(bs, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"])
    deuda_neta = (deuda[0] if deuda else 0) - (caja[0] if caja else 0)
    impuesto = 0.22
    roic = [e * (1 - impuesto) / (q + (d or 0)) for e, q, d in zip(ebit, eq, deuda + [0] * len(eq)) if q and q + (d or 0) > 0]
    margenes = [e / v for e, v in zip(ebit, ventas) if v]
    beta = _f(info.get("beta")) or 1.0
    wacc_e = COE_BASE + max(-0.015, min(0.045, (beta - 1) * 0.04))
    mcap = (precio or 0) * (acciones or 0)
    wacc = wacc_e if mcap <= 0 else (wacc_e * mcap + 0.05 * (1 - impuesto) * max(deuda_neta, 0)) / (mcap + max(deuda_neta, 0))
    wacc = max(0.065, wacc)
    # crecimiento: lo que esperan los analistas (beneficio a 5 años o del año que viene), acotado
    g = None
    try:
        ge = t.growth_estimates
        if ge is not None and not ge.empty:
            for k in ("+5y", "LTG", "+1y"):
                if k in ge.index:
                    g = _f(ge.loc[k].iloc[0]);
                    if g is not None: break
    except Exception:
        pass
    if g is None:
        g = _f(info.get("earningsGrowth")) or _f(info.get("revenueGrowth")) or 0.05
    g = max(-0.02, min(0.20, g))
    fos, fos_txt = foso(roic[:4], wacc, margenes[:4])
    # 19-dic: las petroleras no tienen foso ancho aunque sus años buenos lo parezcan: su rentabilidad depende del precio
    # del crudo, no de una ventaja propia (criterio Morningstar: TotalEnergies, Shell o Repsol no tienen foso ancho)
    if fos == "ancho" and info.get("sector") == "Energy":
        fos, fos_txt = "estrecho", fos_txt.replace(", y márgenes estables", "") + "; rebajado a estrecho porque sus beneficios dependen del precio del petróleo"
    hist = t.history(period="1y")["Close"].dropna()
    vol = float(hist.pct_change().std() * (252 ** 0.5)) if len(hist) > 50 else 0.3
    vb = (max(benef[:4]) - min(benef[:4])) / abs(sum(benef[:4]) / len(benef[:4])) if len(benef) >= 3 and sum(benef[:4]) else 0.5
    inc_ = incertidumbre(vol, vb)
    conv = lambda x: x * fx_fin if x is not None and fx_fin else None   # de moneda de cuentas a euros
    base = conv(dcf(fcf_base, g, wacc, ANOS_FOSO[fos], acciones, deuda_neta))
    pes = conv(dcf(fcf_base, g - 0.04, wacc + 0.01, max(1, ANOS_FOSO[fos] // 2), acciones, deuda_neta))
    opt = conv(dcf(fcf_base, g + 0.03, max(0.06, wacc - 0.005), ANOS_FOSO[fos] + 3, acciones, deuda_neta))
    precio_eur = precio * fx_px if precio and fx_px else None
    fiable = bool(base and precio_eur and 0.33 < precio_eur / base < 3)
    est = estrellas(precio_eur, base, inc_) if fiable else None
    # consenso de analistas (en la moneda de cotización)
    cons = {k: (round(_f(info.get(c)) * fx_px, 2) if _f(info.get(c)) and fx_px else None)
            for k, c in [("objetivo_medio_eur", "targetMeanPrice"), ("objetivo_alto_eur", "targetHighPrice"), ("objetivo_bajo_eur", "targetLowPrice")]}
    cons["analistas"] = info.get("numberOfAnalystOpinions")
    cons["recomendacion"] = {"strong_buy": "compra fuerte", "buy": "comprar", "hold": "mantener", "underperform": "peor que el mercado", "sell": "vender"}.get(info.get("recommendationKey"), info.get("recommendationKey"))
    cons["potencial_pct"] = round((cons["objetivo_medio_eur"] / precio_eur - 1) * 100, 1) if cons["objetivo_medio_eur"] and precio_eur else None
    cons["valor_frente_a_objetivo_pct"] = round((base / cons["objetivo_medio_eur"] - 1) * 100) if base and cons["objetivo_medio_eur"] else None
    if est and est >= 5 and cons["valor_frente_a_objetivo_pct"] is not None and cons["valor_frente_a_objetivo_pct"] > 25:
        est = 4   # prudencia: nuestro valor es mucho más alto que el que ven los analistas
    if cons["potencial_pct"] is not None and abs(cons["potencial_pct"]) > 60:   # suele ser un objetivo en otra moneda (p. ej. el ADR en dólares)
        cons = {"analistas": cons["analistas"], "recomendacion": cons["recomendacion"], "aviso": "precio objetivo descartado: no cuadra con el precio (probablemente en otra moneda)"}
    mult = {"per_futuro": _f(info.get("forwardPE")), "ve_ebitda": _f(info.get("enterpriseToEbitda")), "sector": info.get("sector")}
    return {"nombre": nombre, "ticker": tk, "precio_eur": round(precio_eur, 2) if precio_eur else None,
            "valor_razonable_eur": round(base, 2) if base else None,
            "escenarios_eur": {"pesimista": round(pes, 2) if pes else None, "base": round(base, 2) if base else None, "optimista": round(opt, 2) if opt else None},
            "precio_entre_valor": round(precio_eur / base, 2) if precio_eur and base else None,
            "estrellas": est, "fiable": fiable, "flujo_normalizado": normalizado,
            "aviso": None if fiable else "el valor razonable sale muy lejos del precio: el modelo sencillo no sirve para esta empresa, no se puntúa",
            "foso": fos, "foso_por_que": fos_txt, "incertidumbre": inc_,
            "margen_pedido_pct": int(MARGEN[inc_] * 100),
            "comprar_por_debajo_de_eur": round(base * (1 - MARGEN[inc_]), 2) if base else None,
            "supuestos": {"crecimiento_5a_pct": round(g * 100, 1), "coste_capital_pct": round(wacc * 100, 2), "beta": beta,
                          "flujo_caja_libre_medio": round(fcf_base) if fcf_base else None, "moneda_cuentas": mon_fin,
                          "volatilidad_pct": round(vol * 100), "anos_ventaja": ANOS_FOSO[fos],
                          "roic_pct": [round(r * 100, 1) for r in roic[:4]], "margen_pct": [round(m * 100, 1) for m in margenes[:4]],
                          "filas": {"ebit": len(ebit), "ventas": len(ventas), "capital": len(eq), "deuda": len(deuda)}},
            "consenso": cons, "multiplos": mult}


def main():
    cfg = json.load(open("config.json"))
    from buscador import UNIVERSO
    fichas = {}
    for v in cfg["valores"]:
        if v.get("grupo") == "fondos" or not v.get("yahoo"):
            continue
        try:
            fichas[v["id"]] = analizar(v["yahoo"], v["nombre"])
        except Exception as e:
            fichas[v["id"]] = {"nombre": v["nombre"], "error": str(e)[:150]}
        time.sleep(0.5)
    # múltiplos frente a empresas del mismo sector (universo del buscador)
    pares = []
    for tk in UNIVERSO:
        try:
            i = yf.Ticker(tk).info or {}
            pares.append({"tk": tk, "sector": i.get("sector"), "per": _f(i.get("forwardPE")), "ev": _f(i.get("enterpriseToEbitda"))})
        except Exception:
            pass
        time.sleep(0.2)
    med = lambda xs: sorted(xs)[len(xs) // 2] if xs else None
    for f in fichas.values():
        m = f.get("multiplos")
        if not m:
            continue
        mismos = [p for p in pares if p["sector"] == m.get("sector") and p["tk"] != f["ticker"]]
        if m.get("sector") == "Financial Services" and f["ticker"] in ("V", "MA"):
            mismos = [p for p in pares if p["tk"] in ("MA", "V", "AXP", "PYPL", "ADYEN.AS", "FI", "FIS") and p["tk"] != f["ticker"]]  # pagos, no bancos
        m["empresas_parecidas"] = len(mismos)
        m["per_sector"] = med([p["per"] for p in mismos if p["per"] and 0 < p["per"] < 80])
        m["ve_ebitda_sector"] = med([p["ev"] for p in mismos if p["ev"] and 0 < p["ev"] < 60])
        for a, b, k in [("per_futuro", "per_sector", "per_vs_sector_pct"), ("ve_ebitda", "ve_ebitda_sector", "ve_ebitda_vs_sector_pct")]:
            m[k] = round((m[a] / m[b] - 1) * 100) if m.get(a) and m.get(b) else None
        # veredicto sencillo
        e, p = f.get("estrellas"), f.get("consenso", {}).get("potencial_pct")
        partes = []
        if e:
            partes.append({5: "muy barata frente a su valor", 4: "barata frente a su valor", 3: "a precio justo",
                           2: "algo cara frente a su valor", 1: "cara frente a su valor"}[e] + f" ({f['precio_entre_valor']:.2f} veces su valor razonable, foso {f['foso']}, incertidumbre {f['incertidumbre']})".replace(".", ","))
        if m.get("per_vs_sector_pct") is not None:
            partes.append(f"PER futuro {m['per_vs_sector_pct']:+d} % frente a su sector")
        if p is not None:
            partes.append(f"los analistas le ven {str(p).replace('.', ',')} % de recorrido")
        f["resumen"] = "; ".join(partes)
    out = {"generado_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "metodo": __doc__.strip(),
           "estrellas_que_son": "5 = precio muy por debajo del valor razonable (margen de seguridad completo); 3 = precio justo; 1 = muy por encima. Como Morningstar.",
           "fichas": fichas}
    json.dump(out, open("analista.json", "w"), ensure_ascii=False, indent=1)
    for k, f in fichas.items():
        print(k, f.get("precio_eur"), f.get("valor_razonable_eur"), f.get("estrellas"), f.get("foso"), f.get("incertidumbre"), f.get("error", ""))


if __name__ == "__main__":
    main()
