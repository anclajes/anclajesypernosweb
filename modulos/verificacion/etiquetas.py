# =====================================================================================
# v43 · VERIFICACIÓN POR BULTO: ETIQUETAS ADHESIVAS A4 (ver MAPA.md, "## Verificación por bulto")
# PDF hecho con reportlab (medidas exactas en mm, para hojas A4 de etiquetas precortadas). Se elige el formato
# (4, 8 o 10 por hoja), desde qué etiqueta empezar (para aprovechar una hoja ya usada) y un ajuste fino de la
# impresora (mm). Cada etiqueta: EMPRESA en grande, N° V-00001, QR a la ficha del bulto, producto, cantidad,
# paleta / packing, ubicación, fecha y quién verificó. Imprimir SIEMPRE al 100 % ("tamaño real"), no "ajustar a la página".
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS) después de modulos/verificacion/base.py.
# =====================================================================================
from reportlab.lib.pagesizes import A4 as _VERIF_A4
from reportlab.lib.units import mm as _VERIF_MM
from reportlab.lib.utils import ImageReader as _VerifImageReader, simpleSplit as _verif_split
from reportlab.pdfgen import canvas as _verif_canvas
from reportlab.pdfbase.pdfmetrics import stringWidth as _verif_ancho

# formato → columnas, filas, ancho y alto de cada etiqueta (mm), margen superior e izquierdo de la hoja (mm)
VERIF_FORMATOS_ETIQUETA = {
    '8': {'nombre': '8 por hoja · 105 × 74 mm (recomendada)', 'cols': 2, 'filas': 4, 'w': 105, 'h': 74.25, 'top': 0, 'left': 0},
    '4': {'nombre': '4 por hoja · 105 × 148 mm (grande, para ver de lejos)', 'cols': 2, 'filas': 2, 'w': 105, 'h': 148.5, 'top': 0, 'left': 0},
    '10': {'nombre': '10 por hoja · 105 × 57 mm', 'cols': 2, 'filas': 5, 'w': 105, 'h': 57, 'top': 6, 'left': 0},
}


def _verif_ajustar(texto, fuente, tam_max, tam_min, ancho, max_lineas):
    """Tamaño de letra más grande (entre tam_max y tam_min) con el que el texto entra en max_lineas; corta con '…' si no."""
    tam = tam_max
    while tam >= tam_min:
        lineas = _verif_split(texto, fuente, tam, ancho)
        if len(lineas) <= max_lineas:
            return lineas, tam
        tam -= 0.5
    lineas = _verif_split(texto, fuente, tam_min, ancho)[:max_lineas]
    if lineas:
        ultima = lineas[-1]
        while ultima and _verif_ancho(ultima + '...', fuente, tam_min) > ancho:
            ultima = ultima[:-1]
        lineas[-1] = ultima + '...'
    return lineas, tam_min



def _verif_texto_pdf(s):
    """reportlab con las fuentes base solo dibuja Latin-1: reemplaza lo que no entra."""
    s = str(s or '')
    reemplazos = {'“': '"', '”': '"', '″': '"', '’': "'", '‘': "'", '–': '-', '—': '-', '…': '...', '•': '·'}
    for a, b_ in reemplazos.items():
        s = s.replace(a, b_)
    return s.encode('latin-1', 'replace').decode('latin-1')


def _verif_qr_imagen(texto):
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=1)
    qr.add_data(texto)
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white').convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return _VerifImageReader(buf)


def _verif_dibujar_etiqueta(cv, x, y, w, h, b, url_qr, borde):
    """Dibuja UNA etiqueta con su esquina inferior izquierda en (x, y), en puntos."""
    M = _VERIF_MM
    pad = 3 * M
    escala = min(1.3, max(0.75, h / (74.25 * M), w / (105 * M) if h > w * 1.2 else 0))   # letras según el tamaño de la etiqueta
    if borde:
        cv.setLineWidth(0.4)
        cv.setStrokeGray(0.6)
        cv.rect(x + 1.2 * M, y + 1.2 * M, w - 2.4 * M, h - 2.4 * M)
    cv.setStrokeGray(0)
    cv.setFillGray(0)
    xi, xf = x + pad, x + w - pad
    yt = y + h - pad

    # --- banda superior negra: EMPRESA + número ---
    banda = 11 * M * escala
    cv.rect(xi, yt - banda, xf - xi, banda, stroke=0, fill=1)
    num = _verif_texto_pdf(b.numero)
    tam_num = 11 * escala
    ancho_num = cv.stringWidth(num, 'Helvetica-Bold', tam_num) + 4 * M
    cv.setFillGray(1)
    cv.roundRect(xf - ancho_num - 1.5 * M, yt - banda + 1.8 * M * escala, ancho_num, banda - 3.6 * M * escala, 1.5 * M, stroke=0, fill=1)
    cv.setFillGray(0)
    cv.setFont('Helvetica-Bold', tam_num)
    cv.drawCentredString(xf - 1.5 * M - ancho_num / 2, yt - banda / 2 - tam_num * 0.35, num)
    empresa = VERIF_ETIQUETA_EMPRESA.get(b.empresa, b.empresa)
    ancho_emp = (xf - xi) - ancho_num - 6 * M
    tam_emp = 20 * escala
    while tam_emp > 8 and cv.stringWidth(empresa, 'Helvetica-Bold', tam_emp) > ancho_emp:
        tam_emp -= 0.5
    cv.setFillGray(1)
    cv.setFont('Helvetica-Bold', tam_emp)
    cv.drawString(xi + 2.5 * M, yt - banda / 2 - tam_emp * 0.35, empresa)
    cv.setFillGray(0)

    # --- banda inferior: ubicación | fecha · verificó ---
    tam_pie = 7.5 * escala
    y_pie = y + pad + 0.5 * M
    cv.setLineWidth(0.6)
    cv.line(xi, y_pie + tam_pie + 1.6 * M, xf, y_pie + tam_pie + 1.6 * M)
    cv.setFont('Helvetica', tam_pie)
    fecha = b.fecha.strftime('%d/%m/%Y') if b.fecha else ''
    quien = _verif_texto_pdf(_verif_usuario_nombre(b.verificado_por))
    der = f"{fecha} · {quien}"
    while len(quien) > 3 and cv.stringWidth(f"{fecha} · {quien}", 'Helvetica', tam_pie) > (xf - xi) * 0.55:
        quien = quien[:-1]
    der = f"{fecha} · {quien}"
    cv.drawRightString(xf, y_pie + 0.6 * M, der)
    ubic = _verif_texto_pdf(b.ubicacion or '')
    ancho_ubic = (xf - xi) - cv.stringWidth(der, 'Helvetica', tam_pie) - 3 * M
    cv.setFont('Helvetica-Bold', tam_pie)
    while ubic and cv.stringWidth(ubic, 'Helvetica-Bold', tam_pie) > ancho_ubic:
        ubic = ubic[:-1]
    cv.drawString(xi, y_pie + 0.6 * M, ubic)

    # --- cuerpo ---
    cuerpo_top = yt - banda - 2 * M
    cuerpo_bot = y_pie + tam_pie + 3 * M
    desc = _verif_texto_pdf(b.descripcion or 'SIN DESCRIPCION')
    estado_prod = _verif_estado(b.producto.estado) if b.producto is not None else ''
    sub = ' · '.join(s for s in [b.sku or ('Material no registrado en el sistema' if b.empresa == 'NINGUNO' else ''), b.calidad or '',
                                 ('ESTADO: ' + estado_prod) if estado_prod else '', 'IMPORTACIÓN' if b.es_importacion else ''] if s)
    cant = f"{b.cantidad_total:,} pzas"
    det = b.detalle_conteo
    lugar = _verif_texto_pdf(b.lugar_txt)                                  # v43.12: "PALETA #7", "PALETA #7 + #8 (LOTE)"
    pl = _verif_texto_pdf(('PL: ' + b.packing_txt) if b.packing_txt else '')

    def _medir(texto, fuente, tam_max, tam_min, ancho, max_lineas):
        """(líneas, tamaño) con que el texto entra en el ancho y en max_lineas (achica la letra; corta con ... si no entra)."""
        return _verif_ajustar(texto, fuente, tam_max, tam_min, ancho, max_lineas)

    def _parrafo(texto, fuente, tam_max, tam_min, x0, yy, ancho, max_lineas, interlinea=1.15):
        """Dibuja el texto en varias líneas (cada una DENTRO del ancho) y devuelve dónde terminó."""
        lineas, tam = _medir(texto, fuente, tam_max, tam_min, ancho, max_lineas)
        cv.setFont(fuente, tam)
        for ln in lineas:
            yy -= tam * interlinea
            cv.drawString(x0, yy, ln)
        return yy

    def _cantidad(x0, ancho, yy, tam_max, tam_det):
        tam_cant = tam_max
        while tam_cant > 9 and cv.stringWidth(cant, 'Helvetica-Bold', tam_cant) > ancho:
            tam_cant -= 0.5
        yy -= tam_cant * 1.12
        cv.setFont('Helvetica-Bold', tam_cant)
        cv.drawString(x0, yy, cant)
        if det:
            yy = _parrafo(_verif_texto_pdf(det), 'Helvetica', tam_det, 6, x0, yy - tam_det * 0.2, ancho, 1, 1.3)
        return yy

    if h > w * 1.2:
        # ETIQUETA ALTA (4 por hoja): todo apilado y grande, QR abajo
        ancho_t = xf - xi
        yy = _parrafo(desc, 'Helvetica-Bold', 17, 9, xi, cuerpo_top, ancho_t, 3, 1.1)
        if sub:
            yy = _parrafo(_verif_texto_pdf(sub), 'Helvetica', 11, 7, xi, yy, ancho_t, 2, 1.3)
        yy = _cantidad(xi, ancho_t, yy - 2 * M, 38, 12)
        yy = _parrafo(lugar, 'Helvetica-Bold', 14, 8, xi, yy - 2 * M, ancho_t, 1, 1.3)
        if pl:
            yy = _parrafo(pl, 'Helvetica-Bold', 11, 7, xi, yy, ancho_t, 3, 1.25)
        q = min(yy - cuerpo_bot - 3 * M, 48 * M)
        if q > 15 * M:
            cv.drawImage(_verif_qr_imagen(url_qr), xi, cuerpo_bot, q, q)
            cv.setFont('Helvetica-Bold', 22)
            cv.drawString(xi + q + 4 * M, cuerpo_bot + q / 2, _verif_texto_pdf(b.numero))
            cv.setFont('Helvetica', 9)
            cv.drawString(xi + q + 4 * M, cuerpo_bot + q / 2 - 5 * M, 'Escanea para ver la ficha')
        return

    # ETIQUETA ANCHA (8 o 10 por hoja)
    # abajo, a todo el ancho: PALETA / SUELTO y el packing list (hasta 2 líneas, siempre dentro de la etiqueta)
    ancho_total = xf - xi
    tam_lugar = 10 * escala
    pl_lineas, tam_pl = _medir(pl, 'Helvetica-Bold', 8.5 * escala, 6, ancho_total, 2) if pl else ([], 0)
    alto_abajo = tam_lugar * 1.25 + len(pl_lineas) * tam_pl * 1.2 + 1 * M
    tope_abajo = cuerpo_bot + alto_abajo
    # arriba: QR a la izquierda y datos a la derecha, en el espacio que queda
    alto_arriba = cuerpo_top - tope_abajo - 1 * M
    q = max(min(alto_arriba, ancho_total * 0.32), 14 * M)
    cv.drawImage(_verif_qr_imagen(url_qr), xi, cuerpo_top - q, q, q)
    xt = xi + q + 3 * M
    ancho_t = xf - xt
    yy = _parrafo(desc, 'Helvetica-Bold', 12 * escala, 7, xt, cuerpo_top, ancho_t, 3, 1.08)
    if sub:
        yy = _parrafo(_verif_texto_pdf(sub), 'Helvetica', 8.5 * escala, 6, xt, yy, ancho_t, 2, 1.3)
    _cantidad(xt, ancho_t, yy - 0.8 * M, 22 * escala, 8.5 * escala)
    # bloque de abajo
    yb = tope_abajo + 0.2 * M
    yb = _parrafo(lugar, 'Helvetica-Bold', tam_lugar, 7, xi, yb + tam_lugar * 0.05, ancho_total, 1, 1.1)
    if pl_lineas:
        cv.setFont('Helvetica-Bold', tam_pl)
        for ln in pl_lineas:
            yb -= tam_pl * 1.2
            cv.drawString(xi, yb, ln)

def _verif_pdf_etiquetas(bultos, formato='8', inicio=1, ajuste_x=0.0, ajuste_y=0.0, borde=False):
    f = VERIF_FORMATOS_ETIQUETA.get(str(formato)) or VERIF_FORMATOS_ETIQUETA['8']
    por_hoja = f['cols'] * f['filas']
    inicio = min(max(int(inicio or 1), 1), por_hoja)
    M = _VERIF_MM
    w, h = f['w'] * M, f['h'] * M
    _, alto_hoja = _VERIF_A4
    buf = io.BytesIO()
    cv = _verif_canvas.Canvas(buf, pagesize=_VERIF_A4)
    cv.setTitle('Etiquetas de verificación')
    cv.setAuthor('ERP Anclajes y Pernos')
    pos = inicio - 1
    for b in bultos:
        if pos >= por_hoja:
            cv.showPage()
            pos = 0
        fila, col = divmod(pos, f['cols'])
        x = (f['left'] + ajuste_x) * M + col * w
        y = alto_hoja - (f['top'] + ajuste_y) * M - (fila + 1) * h
        _verif_dibujar_etiqueta(cv, x, y, w, h, b, url_for('verif_bulto', bid=b.id, _external=True), borde)
        pos += 1
    cv.showPage()
    cv.save()
    buf.seek(0)
    return buf, (inicio - 1 + len(bultos)) % por_hoja + 1


@app.route('/verificacion/etiquetas', methods=['POST'])
def verif_etiquetas():
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    ids = []
    for x in (request.form.get('ids') or '').replace(' ', '').split(','):
        if x.isdigit() and int(x) not in ids:
            ids.append(int(x))
    if not ids:
        return "<h3>No elegiste ninguna etiqueta para imprimir.</h3>", 400
    if len(ids) > VERIF_MAX_ETIQUETAS:
        return f"<h3>Máximo {VERIF_MAX_ETIQUETAS} etiquetas por impresión. Imprime en varias tandas.</h3>", 400
    por_id = {b.id: b for b in VerifBulto.query.filter(VerifBulto.id.in_(ids), VerifBulto.anulado.is_(False)).all()}
    bultos = [por_id[i] for i in ids if i in por_id]
    if not bultos:
        return "<h3>Los bultos elegidos no existen o están anulados.</h3>", 400
    orden = request.form.get('orden') or 'numero'
    if orden == 'numero':
        bultos.sort(key=lambda b: b.id)

    def _f(nombre):
        try:
            return max(-15.0, min(15.0, float((request.form.get(nombre) or '0').replace(',', '.'))))
        except ValueError:
            return 0.0
    try:
        pdf, _siguiente = _verif_pdf_etiquetas(bultos, request.form.get('formato') or '8',
                                               _verif_int(request.form.get('inicio'), 1), _f('ajuste_x'), _f('ajuste_y'),
                                               request.form.get('borde') == '1')
    except Exception as e:
        app.logger.exception("Verificación: error al generar etiquetas")
        return f"<h3>No se pudo generar el PDF de etiquetas</h3><p>{html.escape(str(e))}</p>", 500
    ahora = hora_peru()
    for b in bultos:
        b.impresiones = (b.impresiones or 0) + 1
        b.ultima_impresion = ahora
        b.anotar(session.get('nombre'), 'ETIQUETA', f"impresión N° {b.impresiones}")
    registrar_log(f"Imprimió {len(bultos)} etiqueta(s) de verificación por bulto", 'bi-printer', 'text-secondary')
    db.session.commit()
    nombre = f"etiquetas_{bultos[0].numero}" + (f"_a_{bultos[-1].numero}" if len(bultos) > 1 else '') + '.pdf'
    return send_file(pdf, mimetype='application/pdf', as_attachment=request.form.get('descargar') == '1',
                     download_name=nombre)
