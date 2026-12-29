# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v47.5 · PACKING LIST INTERNO en PDF y Excel (ver MAPA.md)
# Documento propio (no el del proveedor), con el membrete de la empresa que compra: datos de la importación, qué trae cada
# paleta / bulto y resumen por ítem contra lo pedido. SIN precios. Dos entradas con el MISMO formato:
#   · GET  /ordenes/packing/<pk>/interno.pdf|xlsx  → lo guardado (siempre disponible en la OC y en su packing)
#   · POST /ordenes/packing/interno/pdf|xlsx       → lo que se está escribiendo, sin guardar (sale marcado como BORRADOR)
# Lo incompleto no frena el documento: se genera con lo que está bien y al final dice qué falta.
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS), DESPUÉS de compras/packing.py.
# =====================================================================================


def _pki_datos(empresa, orden_txt, fecha_oc, proveedor, doc, almacen, items, filas, avisos=(), borrador=False):
    """Arma el contenido una sola vez para los dos formatos. items: con .id .item .codigo .descripcion .cantidad .um y peso;
    filas: con .item_id .tipo .numero .nombre .almacen .cajas_txt .total_cajas .cantidad. doc: numero, fecha, proveedor, titulo, pdf."""
    por_id = {i.id: i for i in items}

    def kg(i, cant):
        if i is None:
            return None
        u = (i.kgs_mpcs / 1000) if getattr(i, 'kgs_mpcs', None) else getattr(i, 'peso_unitario', None)
        return round(u * cant, 2) if u else None
    grupos, res = [], {i.id: {'cajas': 0, 'piezas': 0, 'en': [], 'kg': None} for i in items}
    for g_ in _pk_grupos(filas):
        lineas = []
        for f in g_['filas']:
            i = por_id.get(f.item_id)
            w = kg(i, f.cantidad or 0)
            lineas.append({'item': i.item if i else '', 'codigo': (i.codigo if i else getattr(f, 'item_codigo', '')) or '', 'desc': (i.descripcion if i else getattr(f, 'item_desc', '')) or '',
                           'detalle': f.cajas_txt, 'cajas': f.total_cajas or None, 'piezas': f.cantidad or 0, 'kg': w})
            if i:
                r = res[i.id]
                r['cajas'] += f.total_cajas or 0
                r['piezas'] += f.cantidad or 0
                r['kg'] = (r['kg'] or 0) + w if w is not None else r['kg']
                if g_['nombre'] not in r['en']:
                    r['en'].append(g_['nombre'])
        grupos.append({'nombre': ('Paleta ' if g_['tipo'] == 'PALETA' else '') + g_['nombre'], 'almacen': g_['almacen'] or almacen or '', 'lineas': lineas,
                       'piezas': g_['total'], 'cajas': g_['cajas'], 'suelto': g_['tipo'] != 'PALETA'})
    resumen = []
    for i in items:
        r, ped = res[i.id], i.cantidad or 0
        resumen.append({'item': i.item, 'codigo': i.codigo or '', 'desc': i.descripcion or '', 'um': i.um or '', 'pedido': ped or None, 'piezas': r['piezas'], 'cajas': r['cajas'] or None,
                        'dif': (r['piezas'] - ped) if ped and r['piezas'] else None, 'en': _pki_rangos(r['en']), 'kg': round(r['kg'], 2) if r['kg'] else None})
    n_pal, n_sue = sum(1 for x in grupos if not x['suelto']), sum(1 for x in grupos if x['suelto'])
    piezas, cajas = sum(x['piezas'] for x in grupos), sum(x['cajas'] for x in grupos)
    kgs = [x['kg'] for x in resumen if x['kg']]
    info = [('Proveedor', proveedor or doc.get('proveedor') or '-'), ('Nº de importación', doc.get('numero') or '-'),
            ('Fecha de llegada', doc['fecha'].strftime('%d/%m/%Y') if doc.get('fecha') else 'por confirmar'), ('Orden de compra', orden_txt),
            ('Fecha de la orden', fecha_oc.strftime('%d/%m/%Y') if fecha_oc else '-'), ('Almacén', almacen or '-'),
            ('Paletas y bultos', f"{n_pal} paleta(s)" + (f" · {n_sue} bulto(s) suelto(s)" if n_sue else '')),
            ('Total', f"{piezas:,} piezas" + (f" · {cajas:,} cajas" if cajas else '') + (f" · {sum(kgs):,.2f} kg" if kgs else '')),
            ('Packing del proveedor', (doc.get('titulo') or '-') + ('' if doc.get('pdf') else ' (falta adjuntar el PDF)'))]
    return {'empresa': empresa if empresa in EMPRESAS_OC else 'ANCLAJES', 'info': info, 'grupos': grupos, 'resumen': resumen, 'piezas': piezas, 'cajas': cajas, 'kg': round(sum(kgs), 2) if kgs else None,
            'numero': doc.get('numero') or '', 'orden': orden_txt, 'avisos': list(dict.fromkeys(avisos)), 'borrador': borrador, 'hay_dif': any(x['dif'] for x in resumen),
            'nombre': _pki_nombre(empresa, doc.get('proveedor') or proveedor, doc.get('fecha'), doc.get('numero'), orden_txt),
            'pie': f"Packing interno · {orden_txt} · generado el {hora_peru().strftime('%d/%m/%Y %H:%M')} por {session.get('nombre') or ''}"}


def _pki_rangos(nombres):
    """['#1', '#2', '#3', '#7', 'Suelto X'] → '#1 al #3, #7, Suelto X'"""
    nums = sorted({int(x[1:]) for x in nombres if re.fullmatch(r'#\d+', x)})
    partes, k = [], 0
    while k < len(nums):
        j = k
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        partes += [f'#{nums[k]} al #{nums[j]}'] if j - k >= 2 else [f'#{x}' for x in nums[k:j + 1]]
        k = j + 1
    return ', '.join(partes + [x for x in nombres if not re.fullmatch(r'#\d+', x)])


def _pki_nombre(empresa, proveedor, fecha, numero, orden_txt):
    base = _pk_titulo_auto(empresa, proveedor, fecha, numero) or ' - '.join(x for x in (PK_EMPRESA_TITULO.get(empresa, ''), _pk_prov_corto(proveedor), orden_txt) if x)
    return ' '.join(re.sub(r'[\\/:*?"<>|]', '-', 'PACKING INTERNO - ' + base).split())[:170]


# ------------------------------------------------------------------ PDF
def _pki_pdf(d):
    """A4 vertical con el membrete y el color de la empresa."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, KeepTogether
    emp, cfg = EMPRESAS_OC[d['empresa']], _oc_cfg(d['empresa'])
    color = colors.HexColor(TEMAS_PDF_OC[d['empresa']]['azul'])
    linea, gris, tenue = colors.HexColor('#cbd5e1'), colors.HexColor('#f1f5f9'), colors.HexColor('#475569')
    est = lambda n, **k: ParagraphStyle(n, fontName=k.pop('fontName', 'Helvetica'), fontSize=k.pop('fontSize', 8), leading=k.pop('leading', 10), **k)
    N, B, R_, C_ = est('n'), est('b', fontName='Helvetica-Bold'), est('r', alignment=2), est('c', alignment=1)
    H, HR = est('h', fontName='Helvetica-Bold', textColor=colors.white), est('hr', fontName='Helvetica-Bold', textColor=colors.white, alignment=2)
    T = est('t', fontName='Helvetica-Bold', fontSize=10.5, leading=14, textColor=color)
    e = lambda t: html.escape(str(t if t not in (None, '') else '-'))
    num = lambda v: f'{v:,.0f}' if v is not None and float(v) == int(v) else ('-' if v is None else f'{v:,.2f}')
    ancho = A4[0] - 56
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=24, bottomMargin=34, title=d['nombre'], author=emp['nombre'])
    logo = ''
    try:
        from PIL import Image as _Img
        im = _Img.open(os.path.join(app.root_path, 'static', 'img', emp['logo'])).convert('RGBA')
        im.thumbnail((520, 260))
        w_, h_ = im.size
        alto, png = min(46, 120 * h_ / w_), io.BytesIO()
        im.save(png, 'PNG', optimize=True)
        png.seek(0)
        logo = Image(png, width=alto * w_ / h_, height=alto)
    except Exception:
        app.logger.warning('Packing interno: no se pudo poner el logo en el PDF')
    caja = [Paragraph('PACKING LIST INTERNO', est('p1', fontName='Helvetica-Bold', fontSize=11, leading=14, alignment=1, textColor=color)),
            Paragraph(f"IMPORTACIÓN N° {e(d['numero'])}" if d['numero'] else e(d['orden']), est('p2', fontName='Helvetica-Bold', fontSize=10, leading=13, alignment=1))]
    if d['borrador']:
        caja.append(Paragraph('BORRADOR · sin guardar', est('p3', fontName='Helvetica-Bold', fontSize=7.5, leading=10, alignment=1, textColor=colors.HexColor('#b45309'))))
    partes = [Table([[logo, [Paragraph(e(cfg['razon_social']), est('e1', fontName='Helvetica-Bold', fontSize=10.5, leading=13)), Paragraph(f"RUC {e(cfg['ruc'])}", est('e2', leading=11))]
                      + ([Paragraph(e(cfg.get('direccion')), est('e3', fontSize=7, leading=9, textColor=tenue))] if cfg.get('direccion') else []), caja]],
                    colWidths=[128, ancho - 128 - 172, 172], style=[('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BOX', (2, 0), (2, 0), 1.1, color), ('LEFTPADDING', (0, 0), (0, 0), 0)]), Spacer(1, 8)]
    # --- datos de la importación, en dos columnas
    inf = d['info']
    pares = [(inf[0], None)] + [(inf[k], inf[k + 1] if k + 1 < len(inf) - 1 else None) for k in range(1, len(inf) - 1, 2)] + [(inf[-1], None)]
    filas, es = [], [('GRID', (0, 0), (-1, -1), 0.4, linea), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BACKGROUND', (0, 0), (0, -1), gris), ('TOPPADDING', (0, 0), (-1, -1), 2.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]
    for a, b in pares:
        y = len(filas)
        filas.append([Paragraph(a[0], B), Paragraph(e(a[1]), N), Paragraph(b[0], B) if b else '', Paragraph(e(b[1]), N) if b else ''])
        es.append(('BACKGROUND', (2, y), (2, y), gris) if b else ('SPAN', (1, y), (3, y)))
    partes += [Table(filas, colWidths=[92, ancho / 2 - 92, 92, ancho / 2 - 92], style=es), Spacer(1, 10)]
    con_kg = d['kg'] is not None
    base = [('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BACKGROUND', (0, 0), (-1, 0), color), ('LINEBELOW', (0, 0), (-1, -1), 0.4, linea), ('BOX', (0, 0), (-1, -1), 0.6, linea), ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4), ('TOPPADDING', (0, 0), (-1, -1), 2.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]
    # --- por paleta
    cab = [Paragraph(t, H) for t in ('Paleta / bulto', 'Código', 'Descripción', 'Detalle de cajas')] + [Paragraph(t, HR) for t in ['Cajas', 'Piezas'] + (['Kg'] if con_kg else [])]
    filas, es = [cab], list(base)
    for g_ in d['grupos']:
        for k, l in enumerate(g_['lineas']):
            y = len(filas)
            if k == 0 and y > 1:
                es.append(('LINEABOVE', (0, y), (-1, y), 0.9, color))
            if len(g_['lineas']) > 1:
                es.append(('BACKGROUND', (0, y), (0, y), gris))
            pal = (f"<b>{e(g_['nombre'])}</b>" + (f"<br/><font size='6.5' color='#475569'>{e(g_['almacen'])}</font>" if g_['almacen'] else '')) if k == 0 else (
                f"<font size='6.5' color='#475569'>{len(g_['lineas'])} medidas: {g_['piezas']:,} pzas</font>" if k == 1 else '')
            filas.append([Paragraph(pal, N), Paragraph(e(l['codigo']), B), Paragraph(e(l['desc']), N), Paragraph(e(l['detalle']), N), Paragraph(num(l['cajas']), R_), Paragraph(f"<b>{num(l['piezas'])}</b>", R_)]
                         + ([Paragraph(num(l['kg']), R_)] if con_kg else []))
    partes.append(Paragraph('Contenido por paleta', T))
    if len(filas) > 1:
        filas.append([Paragraph('<b>TOTAL</b>', N), '', '', '', Paragraph(f"<b>{num(d['cajas'] or None)}</b>", R_), Paragraph(f"<b>{num(d['piezas'])}</b>", R_)] + ([Paragraph(f"<b>{num(d['kg'])}</b>", R_)] if con_kg else []))
        es.append(('BACKGROUND', (0, -1), (-1, -1), gris))
        fijo = [84, 72, 104, 38, 52] + ([50] if con_kg else [])
        partes.append(Table(filas, colWidths=[fijo[0], fijo[1], ancho - sum(fijo)] + fijo[2:], repeatRows=1, style=TableStyle(es)))
    else:
        partes.append(Paragraph('Todavía no hay paletas ni bultos registrados.', N))
    partes.append(Spacer(1, 10))
    # --- resumen por ítem
    filas = [[Paragraph(t, H) for t in ('N°', 'Código', 'Descripción', 'Está en')] + [Paragraph(t, HR) for t in ('Pedido', 'En packing', 'Diferencia')]]
    for x in d['resumen']:
        dif = '-' if x['dif'] is None else ('0' if not x['dif'] else f"<font color='#b91c1c'><b>{'+' if x['dif'] > 0 else '-'}{num(abs(x['dif']))}</b></font>")
        en = x['en'] if len(x['en']) <= 150 else x['en'][:147].rsplit(',', 1)[0] + '…'
        filas.append([Paragraph(str(x['item']), N), Paragraph(e(x['codigo']), B), Paragraph(e(x['desc']), N), Paragraph(e(en), N), Paragraph(num(x['pedido']) + (f" <font size='6'>{e(x['um'])}</font>" if x['pedido'] and x['um'] else ''), R_),
                      Paragraph(f"<b>{num(x['piezas'])}</b>", R_), Paragraph(dif, R_)])
    fijo = [22, 72, 100, 62, 56, 54]
    tabla = Table(filas, colWidths=[fijo[0], fijo[1], ancho - sum(fijo)] + fijo[2:], repeatRows=1, style=TableStyle(base))
    partes += [KeepTogether([Paragraph('Resumen por ítem', T), tabla])] if len(filas) < 25 else [Paragraph('Resumen por ítem', T), tabla]
    if d['avisos']:
        partes += [Spacer(1, 8), Paragraph('<b>Falta completar:</b> ' + ' · '.join(e(x) for x in d['avisos'][:12]), est('av', fontSize=7.5, leading=10, textColor=colors.HexColor('#92400e')))]

    def pie(canv, d_):
        canv.saveState()
        canv.setFont('Helvetica', 6.8)
        canv.setFillColor(colors.HexColor('#64748b'))
        canv.drawString(28, 18, d['pie'][:120])
        canv.drawRightString(A4[0] - 28, 18, f'Página {d_.page}')
        canv.restoreState()
    doc.build(partes, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()


# ------------------------------------------------------------------ Excel
def _pki_xlsx(d):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter as L
    emp, cfg = EMPRESAS_OC[d['empresa']], _oc_cfg(d['empresa'])
    hx = TEMAS_PDF_OC[d['empresa']]['azul'].lstrip('#').upper()
    fondo, gris = PatternFill('solid', fgColor=hx), PatternFill('solid', fgColor='F1F5F9')
    fino = Side(style='thin', color='CBD5E1')
    borde = Border(left=fino, right=fino, top=fino, bottom=fino)
    F = lambda **k: Font(name='Arial', size=k.pop('size', 9), **k)
    medio, der, cen = Alignment(vertical='center', wrap_text=True), Alignment(horizontal='right', vertical='center'), Alignment(horizontal='center', vertical='center', wrap_text=True)

    def poner(c, v):
        c.value = v
        if isinstance(v, str) and v.startswith('='):      # un texto nunca se vuelve fórmula
            c.data_type = 's'
        return c
    wb = Workbook()

    def membrete(ws, anchos):
        ws.sheet_view.showGridLines = False
        for j, w in enumerate(anchos, start=1):
            ws.column_dimensions[L(j)].width = w
        nc = len(anchos)
        for f_ in (1, 2, 3):
            ws.row_dimensions[f_].height = 18
        try:
            from openpyxl.drawing.image import Image as XLImage
            from PIL import Image as _Img
            im = _Img.open(os.path.join(app.root_path, 'static', 'img', emp['logo'])).convert('RGBA')
            im.thumbnail((520, 260))
            png = io.BytesIO()
            im.save(png, 'PNG', optimize=True)
            png.seek(0)
            img = XLImage(png)
            k = min(66 / im.size[1], 130 / im.size[0])
            img.width, img.height = im.size[0] * k, im.size[1] * k
            ws.add_image(img, 'A1')
        except Exception:
            app.logger.warning('Packing interno: no se pudo poner el logo en el Excel')
        for f_, (t, fu) in enumerate([(cfg['razon_social'], F(bold=True, size=12)), (f"RUC {cfg['ruc']}", F(size=10)), (cfg.get('direccion') or '', F(size=8, color='475569'))], start=1):
            ws.cell(row=f_, column=3, value=t).font = fu
            ws.cell(row=f_, column=3).alignment = Alignment(vertical='center')
        for f_, t in enumerate(['PACKING LIST INTERNO', f"IMPORTACIÓN N° {d['numero']}" if d['numero'] else d['orden'], 'BORRADOR · sin guardar' if d['borrador'] else ''], start=1):
            ws.merge_cells(start_row=f_, start_column=nc - 2, end_row=f_, end_column=nc)
            c = ws.cell(row=f_, column=nc - 2, value=t)
            c.font, c.alignment = F(bold=True, size=12 if f_ == 1 else 10, color=hx if f_ == 1 else ('B45309' if f_ == 3 else None)), cen
        return nc

    def fila(ws, f_, valores, bold=False, fill=None, color=None, formatos=None):
        for j, v in enumerate(valores, start=1):
            c = poner(ws.cell(row=f_, column=j), v if v != '' else None)
            c.font, c.border, c.alignment = F(bold=bold, color=color), borde, (der if isinstance(v, (int, float)) else medio)
            if fill:
                c.fill = fill
            if isinstance(v, (int, float)):
                c.number_format = (formatos or {}).get(j, '#,##0')

    def imprimir(ws, cab):
        ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 'landscape', 9, 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = f'{cab}:{cab}'
        ws.oddFooter.left.text, ws.oddFooter.right.text = d['pie'].replace('&', '&&')[:200], 'Página &P de &N'
    ws = wb.active
    ws.title = 'Packing'
    con_kg = d['kg'] is not None
    nc = membrete(ws, [24, 18, 48, 36, 11, 13] + ([12] if con_kg else []) + [18])
    f_ = 5
    for t, v in d['info']:
        a, b = ws.cell(row=f_, column=1, value=t), poner(ws.cell(row=f_, column=2), v)
        ws.merge_cells(start_row=f_, start_column=2, end_row=f_, end_column=4)
        for j in range(1, 5):
            ws.cell(row=f_, column=j).border = borde
        a.font, a.fill, b.font, b.alignment = F(bold=True), gris, F(), Alignment(horizontal='left', vertical='center')
        f_ += 1
    f_ += 1
    cab = f_
    fila(ws, f_, ['Paleta / bulto', 'Código', 'Descripción', 'Detalle de cajas', 'Cajas', 'Piezas'] + (['Kg'] if con_kg else []) + ['Almacén'], bold=True, fill=fondo, color='FFFFFF')
    ws.freeze_panes = f'A{f_ + 1}'
    for g_ in d['grupos']:
        for l in g_['lineas']:                    # la paleta se repite en cada fila: así se puede filtrar y ordenar
            f_ += 1
            fila(ws, f_, [g_['nombre'], l['codigo'], l['desc'], l['detalle'], l['cajas'], l['piezas']] + ([l['kg']] if con_kg else []) + [g_['almacen']], formatos={7: '#,##0.00'})
    if d['grupos']:
        ws.auto_filter.ref = f'A{cab}:{L(nc)}{f_}'
        f_ += 1
        fila(ws, f_, ['TOTAL', '', '', '', d['cajas'] or None, d['piezas']] + ([d['kg']] if con_kg else []) + [''], bold=True, fill=gris, formatos={7: '#,##0.00'})
    else:
        f_ += 1
        ws.cell(row=f_, column=1, value='Todavía no hay paletas ni bultos registrados.').font = F(italic=True)
    if d['avisos']:
        f_ += 2
        ws.cell(row=f_, column=1, value='Falta completar: ' + ' · '.join(d['avisos'][:12])).font = F(size=8, color='92400E')
    imprimir(ws, cab)
    w2 = wb.create_sheet('Resumen por ítem')
    membrete(w2, [16, 18, 48, 9, 13, 13, 13, 11] + ([12] if con_kg else []) + [40])
    fila(w2, 5, ['N°', 'Código', 'Descripción', 'U.M.', 'Pedido', 'En packing', 'Diferencia', 'Cajas'] + (['Kg'] if con_kg else []) + ['Está en'], bold=True, fill=fondo, color='FFFFFF')
    for k, x in enumerate(d['resumen'], start=6):
        fila(w2, k, [x['item'], x['codigo'], x['desc'], x['um'], x['pedido'], x['piezas'], x['dif'], x['cajas']] + ([x['kg']] if con_kg else []) + [x['en']], formatos={5: '#,##0.##' if (x['pedido'] or 0) % 1 else '#,##0', 9: '#,##0.00'})
        if x['dif']:
            w2.cell(row=k, column=7).font = F(bold=True, color='B91C1C')
    w2.freeze_panes = 'A6'
    imprimir(w2, 5)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pki_responder(d, fmt):
    datos = _pki_pdf(d) if fmt == 'pdf' else _pki_xlsx(d)
    return send_file(io.BytesIO(datos), download_name=f"{d['nombre']}.{fmt}", as_attachment=fmt == 'xlsx' or request.values.get('descargar') == '1',
                     mimetype='application/pdf' if fmt == 'pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# ------------------------------------------------------------------ rutas
@app.route('/ordenes/packing/<int:pk_id>/interno.<any(pdf, xlsx):fmt>')
@_ruta_oc('docs')
def oc_packing_interno(pk_id, fmt):
    """Packing interno de lo GUARDADO."""
    if not _pk_asegurar():
        return "No disponible", 500
    pk = OCPacking.query.get_or_404(pk_id)
    orden = OrdenCompra.query.get_or_404(pk.orden_id)
    _pk_reenlazar(orden, [pk])
    v = pk.doc
    d = _pki_datos(orden.empresa or 'ANCLAJES', _oc_codigo(orden), orden.fecha, orden.razon_social,
                   {'numero': v.numero_importacion, 'fecha': v.fecha_llegada, 'proveedor': v.proveedor, 'titulo': v.titulo or v.nombre, 'pdf': bool(v.s3_key)} if v else {},
                   pk.almacen, list(orden.items), pk.filas)
    db.session.rollback()                             # solo se leyó
    registrar_log(f"Generó el packing interno ({'PDF' if fmt == 'pdf' else 'Excel'}) de {d['orden']}", 'bi-file-earmark-arrow-down', 'text-secondary')
    db.session.commit()
    return _pki_responder(d, fmt)


@app.route('/ordenes/packing/interno/<any(pdf, xlsx):fmt>', methods=['POST'])
@_ruta_oc('docs')
def oc_packing_interno_borrador(fmt):
    """Packing interno de lo que se está ESCRIBIENDO (formulario de la OC o página del packing). No guarda nada."""
    _pk_abrir_limites()
    if not _pk_asegurar():
        return {'status': 'error', 'msg': 'No disponible. Intenta otra vez.'}, 500
    f = request.form
    try:
        orden = db.session.get(OrdenCompra, f.get('pki_orden', type=int)) if f.get('pki_orden', type=int) else None
        if f.get('pki_oc') == '1':                    # formulario de la OC: los ítems todavía no están guardados
            n, items = 0, []
            extra = lambda k: f.getlist(k) + [''] * 9999
            for desc, cant, pu, um, cod, kgs, pm, pv in zip(f.getlist('descripcion[]'), f.getlist('cantidad[]'), extra('precio_unitario[]'), extra('um[]'), extra('codigo[]'), extra('kgs_mpcs[]'), extra('peso_modo[]'), extra('peso_valor[]')):
                if not (desc or '').strip() and not (cant or '').strip() and not (pu or '').strip():
                    continue
                n += 1
                c, p = _num(cant), _num(pv)
                items.append(_PkNS(id=n, item=n, codigo=_pk_txt(cod), descripcion=_pk_txt(desc)[:400], cantidad=c or 0, um=um, kgs_mpcs=_num(kgs) if f.get('es_importacion') else None,
                                   peso_unitario=(p / c if pm == 'T' and c else (p if pm != 'T' else None)) if p else None))
            empresa = f.get('empresa') or (orden.empresa if orden else 'ANCLAJES')
            prov = _pk_txt(f.get('razon_social'))
            try:
                fecha_oc = datetime.strptime(f.get('fecha') or '', '%Y-%m-%d')
            except ValueError:
                fecha_oc = orden.fecha if orden else None
        else:
            if not orden:
                return {'status': 'error', 'msg': 'No se encontró la orden.'}, 404
            items, empresa, prov, fecha_oc = list(orden.items), orden.empresa or 'ANCLAJES', orden.razon_social, orden.fecha
        leidas, avisos = _pk_leer(items, f)
        numero, fecha, prov_doc, titulo, _a, _x, elegido, err = _pk_revisar_doc(f, False)
        numero = numero or (elegido.numero_importacion if elegido else None)
        fecha = fecha or (elegido.fecha_llegada if elegido else None)
        prov_doc = prov_doc or (elegido.proveedor if elegido else '') or prov
        filas = [OCPackingFila(item_id=x['item'].id, tipo=x['tipo'], numero=x['numero'] or 'SIN N°', almacen=x['almacen'], cajas=x['cajas'], por_caja=x['por_caja'], saldo=x['saldo'], cantidad=x['cantidad']) for x in leidas]
        avisos += [f'Ítem {i.item}: falta la cantidad pedida.' for i in items if not i.cantidad]
        d = _pki_datos(empresa, _oc_codigo(orden) if orden else 'OC sin guardar', fecha_oc, prov,
                       {'numero': numero, 'fecha': fecha, 'proveedor': prov_doc, 'titulo': titulo or _pk_titulo_auto(empresa, prov_doc, fecha, numero), 'pdf': bool(elegido and elegido.s3_key) or f.get('pki_pdf') == '1'},
                       _pk_txt(f.get('pk_almacen')), items, filas, avisos + err, borrador=f.get('pki_borrador') == '1')
        r = _pki_responder(d, fmt)
        db.session.rollback()
        return r
    except Exception as ex:
        db.session.rollback()
        app.logger.exception('Packing interno: no se pudo generar')
        return {'status': 'error', 'msg': f'No se pudo generar ({ex.__class__.__name__}). Intenta otra vez.'}, 500
