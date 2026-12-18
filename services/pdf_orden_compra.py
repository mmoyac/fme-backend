"""PDF de la orden de compra para enviar al proveedor (add-ordenes-de-compra, D7)."""
from io import BytesIO
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

_TZ_CL = ZoneInfo("America/Santiago")


def _clp(valor) -> str:
    return "$" + f"{int(round(float(valor or 0))):,}".replace(",", ".")


def _cant(valor) -> str:
    v = float(valor or 0)
    texto = f"{v:,.3f}".rstrip("0").rstrip(".")
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _fecha(valor) -> str:
    if not valor:
        return "-"
    if hasattr(valor, "astimezone") and getattr(valor, "tzinfo", None):
        valor = valor.astimezone(_TZ_CL)
    return valor.strftime("%d-%m-%Y")


def _leer_logo(logo_url, dominio):
    """Bytes del logo: archivo del backend (/static/...), URL http(s) o, si es una ruta
    relativa de la landing (p. ej. /logo.png), descargado desde el dominio del tenant."""
    from pathlib import Path
    import httpx

    if logo_url.startswith(("http://", "https://")):
        url = logo_url
    else:
        raiz = Path(__file__).resolve().parent.parent
        ruta = (raiz / logo_url.lstrip("/")).resolve()
        if raiz in ruta.parents and ruta.is_file():
            return ruta.read_bytes()
        if not dominio:
            return None
        url = f"https://{dominio}/{logo_url.lstrip('/')}"
    resp = httpx.get(url, timeout=5, follow_redirects=True)
    resp.raise_for_status()
    return resp.content


def _cargar_logo(logo_url, dominio, max_ancho, max_alto):
    """Devuelve un Image de reportlab con el logo del tenant, o None si no se puede cargar.
    SVG no está soportado por reportlab: en ese caso se omite el logo."""
    if not logo_url or logo_url.lower().split("?")[0].endswith(".svg"):
        return None
    try:
        from PIL import Image as PILImage
        from reportlab.platypus import Image

        datos = _leer_logo(logo_url, dominio)
        if not datos:
            return None
        img = PILImage.open(BytesIO(datos))
        img.load()
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        png = BytesIO()
        img.save(png, format="PNG")
        png.seek(0)
        ancho, alto = img.size
        escala = min(max_ancho / ancho, max_alto / alto)
        logo = Image(png, width=ancho * escala, height=alto * escala)
        logo.hAlign = "LEFT"
        return logo
    except Exception:
        return None


def generar_pdf_oc(oc, tenant, logo_url=None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm,
                            topMargin=1.5 * cm, bottomMargin=1.5 * cm,
                            title=oc.codigo, author=tenant.nombre if tenant else "")
    st = getSampleStyleSheet()
    normal = ParagraphStyle("n", parent=st["Normal"], fontSize=9.5, leading=13)
    chico = ParagraphStyle("c", parent=normal, fontSize=8.5, leading=11)
    derecha = ParagraphStyle("d", parent=normal, alignment=TA_RIGHT)
    titulo = ParagraphStyle("t", parent=st["Title"], fontSize=17, leading=21, alignment=TA_RIGHT, spaceAfter=0)
    azul = colors.HexColor("#1F4E78")

    prov = oc.proveedor
    local = oc.local
    e = lambda s: escape(str(s)) if s else "-"  # noqa: E731

    nombre_tenant = Paragraph(f"<b><font size=13>{e(tenant.nombre if tenant else '')}</font></b>", normal)
    logo = _cargar_logo(logo_url, getattr(tenant, "dominio_principal", None), 5 * cm, 2.2 * cm)
    cabecera = Table([[
        logo or nombre_tenant,
        Paragraph("ORDEN DE COMPRA", titulo),
    ], [
        nombre_tenant if logo else "", Paragraph(f"<b>N° {oc.codigo}</b><br/>Emitida: {_fecha(oc.emitida_at or oc.created_at)}", derecha),
    ]], colWidths=[9 * cm, 8.8 * cm])
    cabecera.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))

    datos = Table([[
        Paragraph(
            f"<b>Proveedor</b><br/>{e(prov.nombre if prov else None)}<br/>"
            f"RUT: {e(prov.rut if prov else None)}<br/>Contacto: {e(prov.contacto if prov else None)}<br/>"
            f"Teléfono: {e(prov.telefono if prov else None)}<br/>Email: {e(prov.email if prov else None)}",
            normal),
        Paragraph(
            f"<b>Entregar en</b><br/>{e(local.nombre if local else None)}<br/>"
            f"{e(local.direccion if local else None)}<br/><br/>"
            f"<b>Fecha de entrega esperada:</b> {_fecha(oc.fecha_entrega_esperada)}",
            normal),
    ]], colWidths=[8.9 * cm, 8.9 * cm])
    datos.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#9AA7B5")),
        ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#9AA7B5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    filas = [["#", "Producto", "Unidad", "Cantidad", "Precio neto", "Subtotal"]]
    for i, d in enumerate(oc.detalles, start=1):
        p = d.producto
        nombre = e(p.nombre if p else f"Producto #{d.producto_id}")
        if p and p.sku:
            nombre += f"<br/><font size=7.5 color='#555555'>SKU {e(p.sku)}</font>"
        filas.append([
            str(i), Paragraph(nombre, chico), Paragraph(e(p.unidad_compra_descripcion if p else None), chico),
            _cant(d.cantidad), _clp(d.precio_unitario), _clp(float(d.cantidad) * float(d.precio_unitario)),
        ])
    neto = float(oc.monto_total or 0)
    iva = round(neto * 0.19)
    filas += [
        ["", "", "", "", "Neto", _clp(neto)],
        ["", "", "", "", "IVA 19%", _clp(iva)],
        ["", "", "", "", "Total", _clp(neto + iva)],
    ]
    n = len(oc.detalles)
    tabla = Table(filas, colWidths=[0.8 * cm, 7.2 * cm, 3 * cm, 2 * cm, 2.4 * cm, 2.4 * cm], repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), azul), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (3, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, n), 0.4, colors.HexColor("#9AA7B5")),
        ("ROWBACKGROUNDS", (0, 1), (-1, n), [colors.white, colors.HexColor("#F1F4F8")]),
        ("FONTNAME", (4, n + 1), (-1, -1), "Helvetica-Bold"),
        ("LINEABOVE", (4, n + 3), (-1, n + 3), 0.8, azul),
    ]))

    historia = [cabecera, Spacer(1, 10), datos, Spacer(1, 12), tabla]
    if oc.notas:
        historia += [Spacer(1, 12), Paragraph(f"<b>Observaciones:</b> {e(oc.notas)}", normal)]
    historia += [
        Spacer(1, 16),
        Paragraph(
            "Por favor entregue solo los productos y cantidades indicados en esta orden y "
            f"haga referencia a <b>{oc.codigo}</b> en su factura o guía de despacho. "
            "La mercadería se controla al recibirla; lo que no corresponda a esta orden podrá ser rechazado.",
            chico),
    ]
    doc.build(historia)
    return buf.getvalue()
