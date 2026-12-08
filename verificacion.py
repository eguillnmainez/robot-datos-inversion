"""Verificación automática de una empresa con sus cuentas anuales (Yahoo Finance) y un segundo precio.
- Piotroski F-Score (0-9): Piotroski 2000; internacional: Walkshäusl 2020 (altas - bajas ≈ 10 %/año, también en grandes empresas).
- Altman Z (no financieras): >2,99 sana, 1,81-2,99 zona gris, <1,81 riesgo de quiebra.
- Rentabilidad bruta sobre activos (Novy-Marx 2013): ventas - coste de ventas / activos.
- Beneficio positivo todos los años disponibles, deuda neta / EBITDA, rentabilidad EBIT/valor empresa (Greenblatt).
Todo es tolerante: si falta un dato, la prueba queda en null ("sin dato") y no suma ni resta."""
import math, re, urllib.request
import datetime as dt


def _n(x):
    try:
        x = float(x)
        return None if math.isnan(x) else x
    except Exception:
        return None


def _fila(df, nombres, col=0):
    if df is None or not hasattr(df, "index") or df.shape[1] <= col:
        return None
    for n in nombres:
        if n in df.index:
            return _n(df.loc[n].iloc[col])
    return None


def estados(t, info):
    """t = yf.Ticker. Devuelve un dict con las cifras y las pruebas calculadas."""
    out = {}
    try:
        inc, bal, cf = t.financials, t.balance_sheet, t.cashflow
    except Exception:
        return out
    if inc is None or bal is None or not len(inc.columns) or not len(bal.columns):
        return out
    g = lambda df, n, c=0: _fila(df, n, c)
    NI = ["Net Income", "Net Income Common Stockholders"]
    TA = ["Total Assets"]
    CFO = ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]
    LTD = ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"]
    CA, CL = ["Current Assets"], ["Current Liabilities"]
    GP, REV = ["Gross Profit"], ["Total Revenue", "Operating Revenue"]
    SH = ["Ordinary Shares Number", "Share Issued"]
    ni0, ni1 = g(inc, NI, 0), g(inc, NI, 1)
    ta0, ta1, ta2 = g(bal, TA, 0), g(bal, TA, 1), g(bal, TA, 2)
    cfo0 = g(cf, CFO, 0)
    rev0, rev1 = g(inc, REV, 0), g(inc, REV, 1)
    gp0, gp1 = g(inc, GP, 0), g(inc, GP, 1)
    roa0 = ni0 / ta0 if ni0 is not None and ta0 else None
    roa1 = ni1 / ta1 if ni1 is not None and ta1 else None
    f, detalle, n_prueba = 0, [], 0

    def punto(ok, texto):
        nonlocal f, n_prueba
        if ok is None:
            return
        n_prueba += 1
        if ok:
            f += 1
        detalle.append(("✓ " if ok else "✗ ") + texto)

    punto(None if roa0 is None else roa0 > 0, "gana dinero (ROA > 0)")
    punto(None if cfo0 is None else cfo0 > 0, "genera caja de las operaciones")
    punto(None if roa0 is None or roa1 is None else roa0 > roa1, "la rentabilidad sobre activos sube")
    punto(None if cfo0 is None or ni0 is None else cfo0 > ni0, "la caja supera al beneficio contable (beneficio de calidad)")
    l0, l1 = g(bal, LTD, 0), g(bal, LTD, 1)
    punto(None if l0 is None or l1 is None or not ta0 or not ta1 else (l0 / ta0) <= (l1 / ta1), "no aumenta la deuda a largo plazo")
    ca0, cl0, ca1, cl1 = g(bal, CA, 0), g(bal, CL, 0), g(bal, CA, 1), g(bal, CL, 1)
    punto(None if None in (ca0, cl0, ca1, cl1) or not cl0 or not cl1 else (ca0 / cl0) >= (ca1 / cl1), "mejora la liquidez a corto plazo")
    s0, s1 = g(bal, SH, 0), g(bal, SH, 1)
    punto(None if s0 is None or s1 is None else s0 <= s1 * 1.005, "no emite acciones nuevas")
    punto(None if None in (gp0, gp1, rev0, rev1) or not rev0 or not rev1 else (gp0 / rev0) >= (gp1 / rev1), "el margen bruto no empeora")
    punto(None if None in (rev0, rev1, ta0, ta1) or not ta0 or not ta1 else (rev0 / ta0) >= (rev1 / ta1), "vende más por euro de activo")
    if n_prueba >= 6:
        out["fscore"] = round(f * 9 / n_prueba)  # si faltan pruebas, se escala a 9
        out["fscore_pruebas"] = n_prueba
        out["fscore_detalle"] = detalle
    # Rentabilidad bruta (Novy-Marx)
    if gp0 is not None and ta0:
        out["rent_bruta_activos"] = round(gp0 / ta0, 3)
    # Beneficio positivo todos los años
    nis = [g(inc, NI, c) for c in range(min(4, inc.shape[1]))]
    nis = [x for x in nis if x is not None]
    if len(nis) >= 3:
        out["beneficio_siempre_positivo"] = all(x > 0 for x in nis)
        out["anos_con_datos"] = len(nis)
    # Financieras: Altman y deuda/EBITDA no aplican
    sector = (info.get("sector") or "").lower()
    financiera = "financial" in sector or "bank" in (info.get("industry") or "").lower()
    out["financiera"] = financiera
    if not financiera:
        wc = g(bal, ["Working Capital"], 0)
        if wc is None and ca0 is not None and cl0 is not None:
            wc = ca0 - cl0
        re_ = g(bal, ["Retained Earnings"], 0)
        ebit = g(inc, ["EBIT", "Operating Income"], 0)
        tl = g(bal, ["Total Liabilities Net Minority Interest", "Total Liabilities"], 0)
        mv = _n(info.get("marketCap"))
        if None not in (wc, re_, ebit, tl, mv, rev0) and ta0 and tl:
            # el valor de mercado puede venir en otra moneda que las cuentas: se usa el de las cuentas si Yahoo lo da
            fx = 1.0
            fc, mc = info.get("financialCurrency"), info.get("currency")
            if fc and mc and fc != mc:
                fx = None
            if fx:
                z = 1.2 * wc / ta0 + 1.4 * re_ / ta0 + 3.3 * ebit / ta0 + 0.6 * mv / tl + 1.0 * rev0 / ta0
                out["altman_z"] = round(z, 2)
        ebitda = g(inc, ["EBITDA", "Normalized EBITDA"], 0)
        nd = g(bal, ["Net Debt"], 0)
        if nd is None:
            td, cash = g(bal, ["Total Debt"], 0), g(bal, ["Cash And Cash Equivalents"], 0)
            nd = td - cash if td is not None and cash is not None else None
        if nd is not None and ebitda and ebitda > 0:
            out["deuda_neta_ebitda"] = round(nd / ebitda, 2)
        ev = _n(info.get("enterpriseValue"))
        if ebit is not None and ev and ev > 0 and not (info.get("financialCurrency") and info.get("currency") and info.get("financialCurrency") != info.get("currency")):
            out["rent_ebit_ve"] = round(ebit / ev, 3)  # Greenblatt: cuanto más alto, más barata
    return out


GOOGLE = {".PA": "EPA", ".MC": "BME", ".DE": "ETR", ".AS": "AMS", ".L": "LON", ".SW": "SWX", ".CO": "CPH", ".ST": "STO", ".MI": "BIT"}


def segundo_precio(tick):
    """Precio en moneda local de Google Finance (2.ª fuente). None si no se puede."""
    m = re.match(r"^(.+?)(\.[A-Z]+)?$", tick)
    base, suf = m.group(1), m.group(2)
    base = base.replace("-", ".") if suf in (".CO", ".ST") else base.replace("-", ".")
    mercados = [GOOGLE[suf]] if suf in GOOGLE else (["NYSE", "NASDAQ"] if not suf else [])
    for mk in mercados:
        try:
            req = urllib.request.Request(f"https://www.google.com/finance/quote/{base}:{mk}?hl=en",
                                         headers={"User-Agent": "Mozilla/5.0 (robot-datos-inversion)"})
            h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
            x = re.search(r'data-last-price="([0-9.]+)"', h)
            if x:
                return float(x.group(1)), mk
        except Exception:
            pass
    return None, None


def verificar(tick, f, m, precio_local, alarma_noticias=None):
    """Devuelve (lista de pruebas, críticas falladas, avisos). Cada prueba: {prueba, ok, dato}."""
    v, criticas, avisos = [], [], []

    def add(prueba, ok, dato, critica=False):
        v.append({"prueba": prueba, "ok": ok, "dato": dato})
        if ok is False and critica:
            criticas.append(prueba)
        elif ok is False:
            avisos.append(prueba)

    fs = f.get("fscore")
    add("Salud contable (Piotroski F-Score)", None if fs is None else fs >= 6,
        "sin cuentas suficientes" if fs is None else f"{fs}/9 (≥ 6 sana; ≤ 3 descartar)", critica=(fs is not None and fs <= 3))
    z = f.get("altman_z")
    if f.get("financiera"):
        add("Riesgo de quiebra (Altman Z)", None, "no aplica a bancos y aseguradoras")
    else:
        add("Riesgo de quiebra (Altman Z)", None if z is None else z >= 1.81,
            "sin dato" if z is None else f"{z} ({'sana' if z > 2.99 else 'zona gris' if z >= 1.81 else 'riesgo'})", critica=True)
    bp = f.get("beneficio_siempre_positivo")
    add("Beneficio positivo todos los años", bp, "sin dato" if bp is None else f"{f.get('anos_con_datos')} años revisados")
    nd = f.get("deuda_neta_ebitda")
    if not f.get("financiera"):
        add("Deuda razonable (deuda neta / EBITDA < 3)", None if nd is None else nd < 3, "sin dato" if nd is None else f"{nd} veces")
    rb = f.get("rent_bruta_activos")
    add("Rentabilidad bruta sobre activos ≥ 20 % (Novy-Marx)", None if rb is None else rb >= 0.20, "sin dato" if rb is None else f"{round(rb * 100)} %")
    s200 = m.get("sobre_media200_pct")
    add("Precio por encima de su media de 200 sesiones (filtro de riesgo)", None if s200 is None else s200 > 0,
        "sin dato" if s200 is None else f"{s200} %", critica=True)
    dias = f.get("dias_a_resultados")
    add("Sin resultados en los próximos 7 días", None if dias is None else not (0 <= dias <= 7),
        "fecha desconocida" if dias is None else f"resultados en {dias} días", critica=True)
    p2, mk = segundo_precio(tick)
    if p2 and precio_local:
        dif = (p2 / precio_local - 1) * 100
        add("Precio confirmado con 2.ª fuente (Google Finance, ±3 %)", abs(dif) <= 3, f"Yahoo {round(precio_local, 2)} / Google {p2} ({mk}): {round(dif, 1)} %", critica=True)
    else:
        add("Precio confirmado con 2.ª fuente (Google Finance, ±3 %)", None, "la 2.ª fuente no respondió")
    if alarma_noticias is not None:
        add("Sin noticias graves confirmadas por ≥ 2 medios", not alarma_noticias, "alarma en las noticias" if alarma_noticias else "nada grave")
    return v, criticas, avisos
