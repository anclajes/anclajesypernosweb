# =====================================================================================
# v43.12 · VERIFICACIÓN POR BULTO: HOJA A4 POR PALETA ("tarjeta de existencia"), en blanco y negro.
# Una hoja por PALETA FÍSICA (se juntan los bultos con el mismo N° de paleta en la verificación; un lote contado
# junto —#2 + #3— sale en la hoja de cada paleta). Según cuántas medidas tiene la paleta:
#   1 medida  → código gigante, QR grande, datos de importación y tabla de salidas a todo lo ancho (~20 filas)
#   2 medidas → dos secciones apiladas (A arriba, B abajo), cada una con su tabla (~10 filas)
#   3 medidas → cuadrícula 2 × 2: A, B, C y un cuadro de NOTAS / RECUENTO (~11 filas cada una)
#   4 medidas → cuadrícula 2 × 2: A, B, C, D
#   5 o más   → se reparte en varias hojas de 4 ("Hoja 1 de 2")
# Cada medida: letra, código, descripción, lo CONTADO (no es el stock de hoy), "TAMBIÉN EN" (otras paletas con el
# mismo código, al imprimir) y su QR → ficha del bulto (stock de hoy). Su tabla de salidas lleva su propio "Queda".
# VerifHoja guarda la "firma" de lo impreso: si la paleta cambia, se avisa "Hoja desactualizada: reimprimir".
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS) después de etiquetas.py.
# =====================================================================================
import hashlib as _verif_hashlib

_HW, _HH = _VERIF_A4
_HM = 11 * _VERIF_MM
_MMH = _VERIF_MM
_HOJA_COLS_ANCHO = [('FECHA', 17), ('GUÍA / NOTA DE SALIDA / OC', 50), ('CAJAS', 15), ('SALE (pzas)', 24), ('QUEDA (pzas)', 26), ('QUIÉN / FIRMA', 0)]
_HOJA_COLS_MEDIO = [('FECHA', 12), ('GUÍA / NOTA / OC', 25), ('SALE', 15), ('QUEDA', 17), ('FIRMA', 0)]
VERIF_MAX_PALETAS_HOJA = 60


# ------------------------------------------------------------------ datos
def _verif_hoja_firma(bultos):
    partes = [f"{b.id}|{b.sku}|{b.descripcion}|{b.cantidad_total}|{b.detalle_conteo}|{b.lote_con}|{b.estado_paleta}|"
              f"{b.nota_paleta}|{b.packing_doc_id}|{b.ubicacion}" for b in sorted(bultos, key=lambda x: x.id)]
    return _verif_hashlib.sha1('\n'.join(partes).encode('utf-8')).hexdigest()[:40]


def _verif_hoja_clave(num, doc_id):
    """Clave de la paleta física para VerifHoja: N° + packing list ('3@12'; '3@0' = sin packing)."""
    return f"{_verif_num_paleta(num)}@{doc_id or 0}"[:20]


def verif_hoja_estado(cid, num, doc_id=None):
    """{'estado': 'NUNCA' | 'OK' | 'DESACTUALIZADA', 'impresa_en', 'veces', 'medidas'} de la hoja A4 de la paleta."""
    bultos = _verif_bultos_paleta(cid, num, doc_id)
    h = VerifHoja.query.filter_by(campana_id=cid, paleta=_verif_hoja_clave(num, doc_id)).first()
    if not h:
        return {'estado': 'NUNCA', 'impresa_en': None, 'veces': 0, 'medidas': len(bultos)}
    return {'estado': 'OK' if h.firma == _verif_hoja_firma(bultos) else 'DESACTUALIZADA', 'impresa_en': h.impresa_en,
            'veces': h.veces or 0, 'medidas': len(bultos)}


app.add_template_global(verif_hoja_estado, 'verif_hoja_estado')


def _verif_tambien_en(b, num, campana):
    """Otras paletas / bultos sueltos con el MISMO producto (cualquier verificación), sin contar esta paleta."""
    q = VerifBulto.query.filter(VerifBulto.anulado.is_(False), VerifBulto.id != b.id)
    if b.empresa == 'IMPORTBOLTS' and b.product_importbolts_id:
        q = q.filter(VerifBulto.empresa == 'IMPORTBOLTS', VerifBulto.product_importbolts_id == b.product_importbolts_id)
    elif b.empresa == 'ANCLAJES' and b.product_id:
        q = q.filter(VerifBulto.empresa == 'ANCLAJES', VerifBulto.product_id == b.product_id)
    else:
        q = q.filter(VerifBulto.empresa == 'NINGUNO', VerifBulto.descripcion == b.descripcion)
    res, vistos = [], set()
    for x in q.order_by(VerifBulto.id).all():
        if (x.tipo == 'PALETA' and num in x.paletas and x.campana_id == b.campana_id
                and (x.packing_doc_id or None) == (b.packing_doc_id or None)):
            continue                                                       # es esta misma paleta (mismo N° y packing)
        donde = ('Paleta ' + x.paleta_ref) if x.tipo == 'PALETA' else 'Suelto'      # v43.17: "#15 (28-10)"
        if x.campana_id != campana.id and x.campana:
            donde = f"{x.campana.almacen}: {donde}"
        txt = f"{donde} ({x.numero})"
        if txt not in vistos:
            vistos.add(txt)
            res.append(txt)
    if len(res) > 4:
        res = res[:4] + [f"+{len(res) - 4} más"]
    return ' · '.join(res)


def _verif_imp_txt(b):
    d = b.packing_doc
    if not d:
        return ''
    partes = [('Importación Nº ' + d.numero_importacion) if d.numero_importacion else None, d.proveedor,
              ('llegó ' + d.fecha_llegada.strftime('%d/%m/%Y')) if d.fecha_llegada else None]
    partes = [p for p in partes if p]
    return ' · '.join(partes) if partes else ('PL: ' + (d.titulo or d.nombre or ''))


def _verif_medida(b, num, campana):
    total = f"{b.cantidad_total or 0:,}"
    lote = ''
    if b.es_lote:
        lote = f" ENTRE {b.paleta_txt} (lote)"
    return {'b': b, 'id': b.id, 'sku': b.sku or 'NO ESTÁ EN SISTEMA', 'desc': (b.descripcion or '')[:120],
            'empresa': VERIF_EMPRESAS.get(b.empresa, b.empresa or ''),
            'fecha': b.fecha.strftime('%d/%m/%Y') if b.fecha else '', 'contado': total, 'lote': lote,
            'detalle': b.detalle_conteo or '', 'cajas': f"{b.num_cajas:,}" if b.num_cajas else '',
            'tambien': _verif_tambien_en(b, num, campana), 'por': _verif_usuario_nombre(b.verificado_por) or '',
            'url': url_for('verif_bulto', bid=b.id, _external=True)}


# ------------------------------------------------------------------ dibujo
def _hfit(cv, txt, font, size, ancho, minimo=5.5):
    txt = _verif_texto_pdf(txt)
    while size > minimo and _verif_ancho(txt, font, size) > ancho:
        size -= 0.5
    cv.setFont(font, size)
    if _verif_ancho(txt, font, size) > ancho:                       # ni al mínimo: corta con "..."
        while txt and _verif_ancho(txt + '...', font, size) > ancho:
            txt = txt[:-1]
        txt += '...'
    return size, txt


def _htexto(cv, x, y, txt, font, size, ancho, derecha=False, minimo=5.5, centro=False):
    _s, t = _hfit(cv, txt, font, size, ancho, minimo)
    (cv.drawCentredString if centro else cv.drawRightString if derecha else cv.drawString)(x, y, t)
    return _s


def _hoja_encabezado(cv, pal, n, parte):
    W, H, M, mm = _HW, _HH, _HM, _MMH
    cv.setFillColorRGB(0, 0, 0); cv.setStrokeColorRGB(0, 0, 0)
    cv.setFont('Helvetica-Bold', 12.5); cv.drawString(M, H - 10 * mm, 'TARJETA DE EXISTENCIA · ' + ('PALETA' if pal['tipo'] == 'PALETA' else 'BULTO SUELTO'))
    derecha = pal['titulo'] + (f'  ·  {n} MEDIDAS' if n > 1 else '') + (f'  ·  HOJA {parte[0]} DE {parte[1]}' if parte[1] > 1 else '')
    _htexto(cv, W - M, H - 9.5 * mm, derecha, 'Helvetica-Bold', 17, (95 if pal['tipo'] == 'PALETA' else 76) * mm, derecha=True, minimo=9)
    _htexto(cv, M, H - 14 * mm, pal['linea'], 'Helvetica', 8, 95 * mm)
    _htexto(cv, W - M, H - 14 * mm, pal['imp'], 'Helvetica', 8, 100 * mm, derecha=True)
    cv.setLineWidth(1.5); cv.line(M, H - 16.5 * mm, W - M, H - 16.5 * mm); cv.setLineWidth(0.5)


def _hoja_pie(cv, pal, parte, impresa):
    W, M, mm = _HW, _HM, _MMH
    cv.setFillColorRGB(0.2, 0.2, 0.2)
    _htexto(cv, M, M + 6.5 * mm, 'Anota cada salida en la sección de SU medida. "Queda" = la fila anterior menos lo que sale. '
                                 'Sección llena o paleta vacía: entrégala a Almacén para cuadrar con el sistema.', 'Helvetica', 7, W - 2 * M)
    _htexto(cv, M, M + 3 * mm, pal['pie'] if pal.get('pie') else 'Lo CONTADO no es el stock de hoy: el stock real está en el QR. "También en" es al imprimir '
                               '(las paletas registradas después salen en el QR).', 'Helvetica', 7, W - 2 * M)
    cv.setFillColorRGB(0, 0, 0); cv.setFont('Helvetica-Bold', 7)
    cv.drawRightString(W - M, M - 0.5 * mm, _verif_texto_pdf(f"{pal['titulo']} · {pal['campana']} · impresa {impresa}"
                                                             + (f" · hoja {parte[0]}/{parte[1]}" if parte[1] > 1 else '')))


def _hoja_cab_medida(cv, x, y, ancho, m, letra, qr_mm, grande=False):
    """Cabecera de una medida con la esquina superior izquierda en (x, y). Devuelve la altura usada."""
    mm = _MMH
    if letra:
        cv.setLineWidth(1.4); cv.rect(x, y - 11 * mm, 11 * mm, 11 * mm, stroke=1, fill=0); cv.setLineWidth(0.5)
        cv.setFont('Helvetica-Bold', 20); cv.drawCentredString(x + 5.5 * mm, y - 8.6 * mm, letra)
        tx = x + 14 * mm
    else:
        tx = x
    cv.drawImage(_verif_qr_imagen(m['url']), x + ancho - qr_mm, y - qr_mm, qr_mm, qr_mm)
    tw = ancho - (tx - x) - qr_mm - 3 * mm
    s, t = _hfit(cv, m['sku'], 'Helvetica-Bold', 40 if grande else 17, tw, 11)
    cv.drawString(tx, y - s * 0.78, t)
    yy = y - s * 0.78 - (7.5 if grande else 5) * mm
    _htexto(cv, tx, yy, m['desc'], 'Helvetica-Bold', 16 if grande else 9.5, tw, minimo=6.5)
    yy -= (6.5 if grande else 4.3) * mm
    det = f"  ({m['detalle']})" if m['detalle'] else ''
    _htexto(cv, tx, yy, f"{m['empresa']} · {m.get('cant_et', 'CONTADO')} {m['fecha']}: {m['contado']} pzas{m['lote']}{det}", 'Helvetica',
            10 if grande else 8, tw, minimo=5.5)
    yy -= (5.5 if grande else 3.9) * mm
    _htexto(cv, tx, yy, 'TAMBIÉN EN: ' + (m['tambien'] or 'ninguna otra paleta registrada'),
            'Helvetica-Bold' if m['tambien'] else 'Helvetica', 9 if grande else 7.3, tw, minimo=5)
    return max(qr_mm + 1 * mm, y - yy + 2 * mm)


def _hoja_tabla(cv, x, y, ancho, filas, m, cols, fh, hh=6.5 * _VERIF_MM, fs=7):
    mm = _MMH
    fijo = sum(w for _, w in cols if w) * mm
    anchos = [w * mm if w else ancho - fijo for _, w in cols]
    cv.setLineWidth(1.1); cv.rect(x, y - hh, ancho, hh, stroke=1, fill=0); cv.setLineWidth(0.5)
    xx = x
    for (t, _), a in zip(cols, anchos):
        _htexto(cv, xx + a / 2, y - hh + 2.2 * mm, t, 'Helvetica-Bold', fs, a - 1.5 * mm, minimo=4.5, centro=True)
        xx += a
    ybot = y - hh - filas * fh
    cv.rect(x, ybot, ancho, y - ybot, stroke=1, fill=0)
    for i in range(1, filas):
        cv.line(x, y - hh - i * fh, x + ancho, y - hh - i * fh)
    xx = x
    for a in anchos[:-1]:
        xx += a
        cv.line(xx, y, xx, ybot)
    y0 = y - hh - fh + 2.8 * mm                                    # 1.ª fila: el conteo inicial
    xx = x
    valores = {'FECHA': m['fecha'][:5], 'GUÍA / NOTA / OC': m.get('fila1', 'CONTEO INICIAL'), 'GUÍA / NOTA DE SALIDA / OC': m.get('fila1', 'CONTEO INICIAL (verificación)'),
               'CAJAS': m['cajas'], 'SALE': '—', 'SALE (pzas)': '—', 'QUEDA': m['contado'], 'QUEDA (pzas)': m['contado'],
               'FIRMA': '', 'QUIÉN / FIRMA': m['por']}
    for (t, _), a in zip(cols, anchos):
        v = valores.get(t, '')
        f = 'Helvetica-Bold' if t.startswith('QUEDA') or t.startswith('GUÍA') else 'Helvetica'
        if t in ('CAJAS', 'SALE', 'SALE (pzas)', 'QUEDA', 'QUEDA (pzas)'):
            _htexto(cv, xx + a - 1.5 * mm, y0, v, f, fs + 1.5, a - 3 * mm, derecha=True, minimo=5)
        else:
            _htexto(cv, xx + 1.5 * mm, y0, v, f, fs + 1.5, a - 3 * mm, minimo=5)
        xx += a
    return y - ybot


def _hoja_1(cv, pal, m, letra=None):
    """Hoja entera para una medida. Con letra (v43.21): la 5.ª medida de una paleta va sola en la hoja siguiente."""
    W, H, M, mm = _HW, _HH, _HM, _MMH
    y = H - 21 * mm
    y -= _hoja_cab_medida(cv, M, y, W - 2 * M, m, letra, 44 * mm, grande=True) + 3 * mm
    b = m['b']
    d = b.packing_doc
    alto = 21 * mm
    cv.roundRect(M, y - alto, W - 2 * M, alto, 2.5 * mm, stroke=1, fill=0)
    col = (W - 2 * M) / 2
    if d:
        imp = (('Nº ' + d.numero_importacion) if d.numero_importacion else 'sin Nº todavía') + ((' · ' + d.proveedor) if d.proveedor else '')
    else:
        imp = '—'
    pk = m.get('pk_txt') or '—'                                      # v47: hojas desde el packing de la OC
    if b.cantidad_packing is not None:
        # v43.14: el packing es del PRODUCTO en todo el embarque → se compara con la suma de sus paletas de ese packing
        q = VerifBulto.query.filter(VerifBulto.campana_id == b.campana_id, VerifBulto.anulado.is_(False),
                                    VerifBulto.empresa == b.empresa)
        q = q.filter(VerifBulto.packing_doc_id == b.packing_doc_id) if b.packing_doc_id else q.filter(VerifBulto.packing_doc_id.is_(None))
        if b.empresa == 'IMPORTBOLTS':
            q = q.filter(VerifBulto.product_importbolts_id == b.product_importbolts_id)
        elif b.empresa == 'ANCLAJES':
            q = q.filter(VerifBulto.product_id == b.product_id)
        else:
            q = q.filter(VerifBulto.descripcion == b.descripcion)
        hermanos = q.all() if b.empresa != 'NINGUNO' or b.descripcion else [b]
        total = sum(x.cantidad_total or 0 for x in hermanos)
        dif = total - b.cantidad_packing
        estado = 'cuadra' if not dif else f"{'sobran' if dif > 0 else 'faltan'} {abs(dif):,}"
        if len(hermanos) > 1:
            pk = f"{b.cantidad_packing:,} · en {len(hermanos)} bultos se contó {total:,} · {estado}"
        else:
            pk = f"{b.cantidad_packing:,} · {estado}"
    pares = [[('IMPORTACIÓN', imp), ('PACKING LIST', (d.titulo or d.nombre) if d else (b.packing_ref or '—'))],
             [('LLEGÓ', d.fecha_llegada.strftime('%d/%m/%Y') if d and d.fecha_llegada else '—'), ('SEGÚN PACKING (todo el producto)', pk)]]
    for i, fila in enumerate(pares):
        for j, (et, val) in enumerate(fila):
            x = M + 4 * mm + j * col
            yy = y - 6 * mm - i * 9 * mm
            cv.setFont('Helvetica-Bold', 6.5); cv.drawString(x, yy, et)
            _htexto(cv, x, yy - 4.2 * mm, val, 'Helvetica', 10.5, col - 8 * mm, minimo=6)
    y -= alto + 3 * mm
    if b.es_lote:
        cv.setLineWidth(1.2); cv.setDash(3, 2)
        cv.roundRect(M, y - 10 * mm, W - 2 * M, 10 * mm, 2 * mm, stroke=1, fill=0)
        cv.setDash(); cv.setLineWidth(0.5)
        _htexto(cv, M + 4 * mm, y - 6.3 * mm, f"LOTE CONTADO JUNTO: {b.paleta_txt}. {m['contado']} es el total de todas. "
                                             "Al separarlas, recuenta y anota lo de cada una.", 'Helvetica-Bold', 9.5, W - 2 * M - 8 * mm)
        y -= 17 * mm
    else:
        y -= 3 * mm
    cv.setFont('Helvetica-Bold', 10.5)
    cv.drawString(M, y, f'SALIDAS DE LA MEDIDA {letra}' if letra else ('SALIDAS DE ESTA PALETA' if pal['tipo'] == 'PALETA' else 'SALIDAS DE ESTE BULTO'))
    y -= 3 * mm
    filas = int((y - 6.5 * mm - M - 10 * mm) // (8.4 * mm))
    _hoja_tabla(cv, M, y, W - 2 * M, filas, m, _HOJA_COLS_ANCHO, fh=8.4 * mm)


def _hoja_2(cv, pal, ms, letra0=0):
    W, H, M, mm = _HW, _HH, _HM, _MMH
    y_top = H - 20 * mm
    alto_sec = (y_top - (M + 10 * mm)) / 2
    for i, m in enumerate(ms):
        y = y_top - i * alto_sec
        if i:
            cv.setDash(4, 2); cv.line(M, y + 1.5 * mm, W - M, y + 1.5 * mm); cv.setDash()
        h = _hoja_cab_medida(cv, M, y - 1 * mm, W - 2 * M, m, 'ABCDEFGHIJKLMNOP'[letra0 + i], 22 * mm)
        yt = y - 1 * mm - h - 0.5 * mm
        fh = 8.2 * mm
        filas = int((yt - (y - alto_sec) - 6.5 * mm - 2.5 * mm) // fh)
        _hoja_tabla(cv, M, yt, W - 2 * M, filas, m, _HOJA_COLS_ANCHO, fh=fh)


def _hoja_rejilla(cv, pal, ms, letra0=0):
    """3 o 4 medidas: cuadrícula 2 × 2. Con 3, el 4.° cuadro es para NOTAS / RECUENTO."""
    W, H, M, mm = _HW, _HH, _HM, _MMH
    y_top = H - 20 * mm
    gap = 5 * mm
    ancho = (W - 2 * M - gap) / 2
    alto = (y_top - (M + 10 * mm) - gap) / 2
    for i in range(4):
        x = M + (i % 2) * (ancho + gap)
        y = y_top - (i // 2) * (alto + gap)
        if i < len(ms):
            m = ms[i]
            h = _hoja_cab_medida(cv, x, y - 1 * mm, ancho, m, 'ABCDEFGHIJKLMNOP'[letra0 + i], 18 * mm)
            yt = y - 1 * mm - h - 0.5 * mm
            fh = 7.6 * mm
            filas = int((yt - (y - alto) - 6 * mm - 1 * mm) // fh)
            _hoja_tabla(cv, x, yt, ancho, filas, m, _HOJA_COLS_MEDIO, fh=fh, hh=6 * mm, fs=6.5)
        else:
            cv.setLineWidth(1.1); cv.rect(x, y - alto, ancho, alto - 1 * mm, stroke=1, fill=0); cv.setLineWidth(0.5)
            cv.setFont('Helvetica-Bold', 11); cv.drawString(x + 3 * mm, y - 7 * mm, 'NOTAS / RECUENTO')
            _htexto(cv, x + 3 * mm, y - 11.5 * mm, 'Cajas dañadas, observaciones, recuento al separar un lote...', 'Helvetica', 7.5, ancho - 6 * mm)
            cv.setDash(1, 2)
            yy = y - 19 * mm
            while yy > y - alto + 4 * mm:
                cv.line(x + 3 * mm, yy, x + ancho - 3 * mm, yy)
                yy -= 7.6 * mm
            cv.setDash()


def _verif_pdf_hojas(paletas):
    """paletas: [{'tipo','titulo','linea','imp','campana','medidas': [...]}] → BytesIO del PDF."""
    buf = io.BytesIO()
    cv = _verif_canvas.Canvas(buf, pagesize=_VERIF_A4)
    cv.setTitle('Hojas A4 por paleta · Verificación por bulto')
    impresa = hora_peru().strftime('%d/%m/%Y %H:%M')
    for pal in paletas:
        ms = pal['medidas']
        trozos = [ms[i:i + 4] for i in range(0, len(ms), 4)] or [[]]
        for k, trozo in enumerate(trozos, 1):
            parte = (k, len(trozos))
            n = len(ms)
            _hoja_encabezado(cv, pal, n, parte)
            letra0 = (k - 1) * 4
            if len(trozo) == 1 and len(trozos) == 1:
                _hoja_1(cv, pal, trozo[0])                               # 1 medida: hoja completa
            elif len(trozo) == 1:
                _hoja_1(cv, pal, trozo[0], 'ABCDEFGHIJKLMNOP'[letra0])   # v43.21: la 5.ª (9.ª...) sola → hoja entera
            elif len(trozo) <= 2:
                _hoja_2(cv, pal, trozo, letra0)                          # 2 (o lo que sobra en la última hoja)
            else:
                _hoja_rejilla(cv, pal, trozo, letra0)                    # 3 o 4: cuadrícula
            _hoja_pie(cv, pal, parte, impresa)
            cv.showPage()
    cv.save()
    buf.seek(0)
    return buf


def _verif_armar_paletas(campana, bultos_elegidos):
    """De los bultos elegidos → las paletas físicas (cada una con TODAS sus medidas) y los sueltos."""
    paletas, vistas = [], set()
    for b in sorted(bultos_elegidos, key=lambda x: x.id):
        if b.tipo == 'PALETA' and b.paletas:
            for num in b.paletas:
                clave = _verif_hoja_clave(num, b.packing_doc_id)          # v43.13: N° + packing list
                if clave in vistas:
                    continue
                vistas.add(clave)
                bs = _verif_bultos_paleta(campana.id, num, b.packing_doc_id)
                if not bs:
                    continue
                estados = sorted({x.estado_paleta_txt for x in bs if x.estado_paleta_txt})
                notas = [x.nota_paleta for x in bs if x.nota_paleta]
                ubic = next((x.ubicacion for x in bs if x.ubicacion), campana.almacen)
                imps = []
                for x in bs:
                    t = _verif_imp_txt(x)
                    if t and t not in imps:
                        imps.append(t)
                lote = any(x.es_lote for x in bs)
                paletas.append({'tipo': 'PALETA', 'num': num, 'clave': clave,
                                'titulo': f"PALETA #{num}" + (f" ({b.paleta_tag})" if b.paleta_tag else ''),
                                'picking': _verif_doc_corto(b.packing_doc),
                                'linea': ' · '.join([ubic] + ([] if b.packing_doc else ['SIN PACKING LIST']) +
                                                    ([', '.join(estados).upper()] if estados else []) +
                                                    (['LOTE'] if lote else []) + notas[:1]),
                                'imp': ' | '.join(imps[:2]) + (' ...' if len(imps) > 2 else ''),
                                'campana': campana.nombre, 'bultos': bs,
                                'medidas': [_verif_medida(x, num, campana) for x in bs]})
        elif b.tipo != 'PALETA' or not b.paletas:
            paletas.append({'tipo': 'SUELTO' if b.tipo != 'PALETA' else 'PALETA', 'num': None, 'clave': None,
                            'titulo': ('SUELTO' if b.tipo != 'PALETA' else 'PALETA') + f" · {b.numero}",
                            'linea': ' · '.join(x for x in [b.ubicacion or campana.almacen, (b.ref_bulto or '').strip()] if x), 'imp': _verif_imp_txt(b), 'campana': campana.nombre,
                            'bultos': [b], 'medidas': [_verif_medida(b, None, campana)]})
    return paletas


def _verif_responder_hojas(campana, bultos):
    paletas = _verif_armar_paletas(campana, bultos)
    if not paletas:
        return "<h3>No hay paletas para imprimir.</h3>", 400
    if len(paletas) > VERIF_MAX_PALETAS_HOJA:
        return f"<h3>Máximo {VERIF_MAX_PALETAS_HOJA} paletas por impresión. Imprime en varias tandas.</h3>", 400
    try:
        pdf = _verif_pdf_hojas(paletas)
    except Exception as e:
        app.logger.exception("Verificación: error al generar las hojas A4")
        return f"<h3>No se pudo generar el PDF de las hojas</h3><p>{html.escape(str(e))}</p>", 500
    ahora = hora_peru()
    for pal in paletas:
        if pal['clave']:
            h = VerifHoja.query.filter_by(campana_id=campana.id, paleta=pal['clave']).first()
            if not h:
                h = VerifHoja(campana_id=campana.id, paleta=pal['clave'], veces=0)
                db.session.add(h)
            h.firma = _verif_hoja_firma(pal['bultos'])
            h.veces = (h.veces or 0) + 1
            h.impresa_en = ahora
            h.impresa_por = session.get('nombre')
        for x in pal['bultos']:
            x.anotar(session.get('nombre'), 'HOJA A4', f"{pal['titulo']} ({len(pal['bultos'])} medida(s))")
    registrar_log(f"Imprimió {len(paletas)} hoja(s) A4 de paleta (verificación «{campana.nombre}»)", 'bi-printer', 'text-secondary')
    db.session.commit()
    nombre = 'hojas_' + '_'.join((p['num'] or str(p['bultos'][0].id)) for p in paletas[:6]) + '.pdf'
    return send_file(pdf, mimetype='application/pdf', as_attachment=request.values.get('descargar') == '1', download_name=nombre)


@app.route('/verificacion/hojas', methods=['POST'])
def verif_hojas():
    """Desde "Imprimir marcados": los bultos elegidos → una hoja por paleta física (con todas sus medidas)."""
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    ids = [int(x) for x in (request.form.get('ids') or '').replace(' ', '').split(',') if x.isdigit()]
    bultos = VerifBulto.query.filter(VerifBulto.id.in_(ids or [-1]), VerifBulto.anulado.is_(False)).all()
    if not bultos:
        return "<h3>No elegiste ningún bulto (o están anulados).</h3>", 400
    campanas = {b.campana_id for b in bultos}
    if len(campanas) > 1:
        return "<h3>Elige bultos de una sola verificación.</h3>", 400
    return _verif_responder_hojas(bultos[0].campana, bultos)


@app.route('/verificacion/<int:cid>/hoja')
def verif_hoja(cid):
    """Hoja A4 de UNA paleta (?paleta=7) o de la paleta de un bulto (?bulto=12)."""
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    c = _verif_campana_o_404(cid)
    if request.args.get('bulto'):
        b = VerifBulto.query.get_or_404(_verif_int(request.args.get('bulto')))
        if b.campana_id != c.id or b.anulado:
            return "<h3>El bulto no es de esta verificación o está anulado.</h3>", 400
        return _verif_responder_hojas(c, [b])
    bs = _verif_bultos_paleta(c.id, request.args.get('paleta'), _verif_int(request.args.get('doc')) or None)
    if not bs:
        return "<h3>No hay bultos en esa paleta.</h3>", 404
    return _verif_responder_hojas(c, bs[:1])
