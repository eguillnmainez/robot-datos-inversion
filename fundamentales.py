"""Datos de empresa y nota 0-100 (mapa-variables.md). Todo con try/except: si falta un dato, ese bloque vale la mitad."""
import datetime as dt
import math
import yfinance as yf


def _num(x):
    try:
        x = float(x)
        return None if math.isnan(x) else x
    except Exception:
        return None


def datos_empresa(tick):
    t = yf.Ticker(tick)
    d = {}
    try:
        info = t.info or {}
    except Exception:
        info = {}
    for k_out, k_in in [("roe", "returnOnEquity"), ("margen_operativo", "operatingMargins"), ("deuda_capital", "debtToEquity"),
                        ("per_adelantado", "forwardPE"), ("per", "trailingPE"), ("objetivo_medio", "targetMeanPrice"),
                        ("precio_local", "currentPrice"), ("n_analistas", "numberOfAnalystOpinions"),
                        ("recomendacion_media", "recommendationMean"), ("crec_beneficio", "earningsGrowth"),
                        ("crec_ventas", "revenueGrowth"), ("rentab_dividendo", "dividendYield")]:
        d[k_out] = _num(info.get(k_in))
    d["recomendacion"] = info.get("recommendationKey")
    try:
        ed = (t.calendar or {}).get("Earnings Date")
        if ed:
            d["proximos_resultados"] = str(ed[0])
    except Exception:
        pass
    try:
        rev = t.eps_revisions
        if rev is not None and len(rev):
            row = rev.iloc[0]
            d["revisiones_30d_suben"] = _num(row.get("upLast30days"))
            d["revisiones_30d_bajan"] = _num(row.get("downLast30days"))
    except Exception:
        pass
    try:
        eh = t.earnings_history
        if eh is not None and len(eh):
            d["ultima_sorpresa_pct"] = _num(eh["surprisePercent"].dropna().iloc[-1]) * 100 if "surprisePercent" in eh else None
    except Exception:
        pass
    try:
        ip = t.insider_purchases
        if ip is not None and len(ip):
            fila = ip[ip.iloc[:, 0].astype(str).str.contains("Net Shares", case=False)]
            if len(fila):
                d["directivos_neto_6m_acciones"] = _num(fila.iloc[0]["Shares"])
            fila = ip[ip.iloc[:, 0].astype(str).str.fullmatch("Purchases", case=False)]
            if len(fila):
                d["directivos_compras_6m_n"] = _num(fila.iloc[0]["Trans"])
    except Exception:
        pass
    return d


def nota(f, m):
    """f = datos_empresa, m = métricas de precio de robot.py. Devuelve nota total y por bloques con su motivo."""
    b = {}
    # NOTA v2 (6-dic-2026): más peso a lo que la evidencia sostiene (calidad/rentabilidad y momentum 12-1,
    # revisiones de beneficios); la "tendencia" de medias sola no predijo nada en nuestra prueba histórica.
    # Calidad 30
    roe, mo, de = f.get("roe"), f.get("margen_operativo"), f.get("deuda_capital")
    if roe is None and mo is None:
        b["calidad"] = (15, "sin datos de rentabilidad (vale la mitad)")
    else:
        p = 0
        p += 12 if (roe or 0) > 0.20 else 8 if (roe or 0) > 0.12 else 4 if (roe or 0) > 0 else 0
        p += 10 if (mo or 0) > 0.25 else 6 if (mo or 0) > 0.15 else 3 if (mo or 0) > 0.08 else 0
        p += 4 if de is None else 8 if de < 50 else 5 if de < 100 else 2 if de < 200 else 0
        b["calidad"] = (p, f"ROE {roe and round(roe*100)} %, margen {mo and round(mo*100)} %, deuda/capital {de and round(de)}")
    # Momentum 10 (v2.1: en la prueba histórica separa poco entre grandes empresas; se guarda como "tendencia")
    mom = m.get("momentum_12_1")
    if m.get("media200") is None or mom is None:
        b["tendencia"] = (5, "historia corta (vale la mitad)")
    else:
        p = 6 if mom > 10 else 4 if mom > 0 else 0
        p += 4 if (m.get("sobre_media200_pct") or 0) > 0 else 0
        b["tendencia"] = (p, f"momentum 12-1 meses {mom} %; {m.get('sobre_media200_pct')} % sobre media 200")
    # Valoración 20
    pe = f.get("per_adelantado") or f.get("per")
    obj, pl = f.get("objetivo_medio"), f.get("precio_local")
    up = (obj / pl - 1) * 100 if obj and pl else None
    p = 5.5 if pe is None else 11 if pe < 15 else 8 if pe < 22 else 4 if pe < 30 else 1
    p += 4.5 if up is None else 9 if up > 20 else 6 if up > 10 else 3 if up > 0 else 0
    b["valoracion"] = (p, f"PER {pe and round(pe, 1)}; potencial al objetivo medio {up and round(up, 1)} %")
    if up is not None:
        f["potencial_objetivo_pct"] = round(up, 1)
    # Revisiones 20
    su, ba, so = f.get("revisiones_30d_suben"), f.get("revisiones_30d_bajan"), f.get("ultima_sorpresa_pct")
    p = 5.5 if su is None else 11 if (su or 0) > (ba or 0) else 5.5 if (su or 0) == (ba or 0) else 0
    p += 4.5 if so is None else 9 if so > 0 else 0
    b["revisiones"] = (p, f"estimaciones 30 días: {su} suben / {ba} bajan; última sorpresa {so and round(so, 1)} %")
    # Dinero inteligente 10 (solo cuentan las compras de directivos)
    n = f.get("directivos_compras_6m_n")
    neto = f.get("directivos_neto_6m_acciones")
    p = 5 if n is None else 10 if (n >= 2 and (neto or 0) > 0) else 7 if n >= 1 else 4
    b["dinero_inteligente"] = (p, f"compras de directivos 6 meses: {n}; neto {neto} (13F: lo añade el informe)")
    # Riesgo 10 (resta)
    p, motivo = 10, []
    if (m.get("volatilidad_anual_pct") or 0) > 40:
        p -= 4; motivo.append("muy volátil")
    if (m.get("caida_max_1a_pct") or 0) < -30:
        p -= 3; motivo.append("caída >30 % en el año")
    pr = f.get("proximos_resultados")
    if pr:
        try:
            dias = (dt.date.fromisoformat(pr[:10]) - dt.date.today()).days
            f["dias_a_resultados"] = dias
            if 0 <= dias <= 7:
                p -= 3; motivo.append(f"resultados en {dias} días")
        except Exception:
            pass
    b["riesgo"] = (max(p, 0), ", ".join(motivo) or "sin alertas")
    total = round(sum(v[0] for v in b.values()))
    return total, {k: {"puntos": round(v[0], 1), "motivo": v[1]} for k, v in b.items()}
