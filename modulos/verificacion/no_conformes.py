# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v48 · REPORTES DE MATERIAL NO CONFORME (solo Gerencia, ver MAPA.md)
# El picking / packing list de una importación se ve bien en general, pero al revisar uno por uno Almacén encuentra material
# distinto (caso Importación Nº 28: decía TUERCA 7/8 B8M y llegó más pequeña, estándar). Aquí Gerencia elige la importación y
# los ítems observados, escribe qué decía el packing y qué llegó, adjunta fotos y sale un PDF con el membrete de la empresa.
#   · Los productos salen solos de lo que el sistema ya sabe de esa importación (VerifDoc): packing de la OC (OCPacking),
#     bultos verificados (VerifBulto, con sus fotos) y stock por paleta (StockPaleta).
#   · v48.4: también se elige cualquier producto del INVENTARIO (el packing puede no estar cargado o no tener ese ítem) y, si la
#     importación no está registrada, se escriben sus datos (doc_id queda vacío).
#   · v48.5: filtros del inventario al elegir; cada FOTO lleva sus medidas y su observación (NCFoto); y el packing list de la
#     importación puede ir dentro del PDF, completo o como capturas (se guarda una copia del archivo con el reporte).
#   · Es un DOCUMENTO: no cambia el stock, el Kardex, el packing ni la verificación.
#   · Los datos de la importación se guardan COPIADOS en el reporte: si después se corrige el packing, el reporte no cambia.
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS), DESPUÉS de compras/packing_interno.py.
# =====================================================================================

import threading

NC_ROLES = ('admin',)                          # solo Gerencia
NC_MAX_ITEMS = 30
NC_MAX_FOTOS = 8                               # por ítem
NC_MAX_FOTOS_TOTAL = 40                        # por reporte
NC_LIMITE_BYTES = 60 * 1024 * 1024             # el navegador achica cada foto a 1600 px antes de subirla
NC_MAX_MEDIDAS = 6                             # por foto
NC_MAX_HOJAS = 40                              # páginas del packing que se muestran para elegir y que entran al PDF
NC_ANEXOS = ('COMPLETO', 'CAPTURAS')
NC_PROBLEMAS = {
    'TIPO': 'Otro tipo o norma (ej. estándar en vez de pesada)',
    'MEDIDA': 'Medida distinta',
    'CALIDAD': 'Calidad o grado distinto',
    'PRODUCTO': 'Llegó otro producto',
    'FALTANTE': 'Llegó menos cantidad',
    'SOBRANTE': 'Llegó más cantidad',
    'DANADO': 'Dañado, oxidado o mal acabado',
    'MARCADO': 'Marcado o etiqueta incorrecta',
    'OTRO': 'Otro problema',
}
NC_PROBLEMAS_PDF = dict(NC_PROBLEMAS, TIPO='Otro tipo o norma')
NC_ACCIONES = {
    'REPOSICION': 'Reposición con el material correcto',
    'CREDITO': 'Nota de crédito',
    'DESCUENTO': 'Descuento en la próxima compra',
    'DEVOLUCION': 'Devolución del material',
    'ACLARACION': 'Aclaración del proveedor',
    'INTERNO': 'Ninguna: solo registro interno',
}

NOMBRES_PAGINA.update({
    'nc_lista': ('Inventario', 'Material no conforme'),
    'nc_nuevo': ('Inventario', 'Nuevo reporte de material no conforme'),
    'nc_editar': ('Inventario', 'Editar reporte de material no conforme'),
    'nc_ver': ('Inventario', 'Reporte de material no conforme'),
    'nc_pdf': ('Inventario', 'PDF de material no conforme'),
})


# ------------------------------------------------------------------ tablas
class NCReporte(db.Model):
    __tablename__ = 'nc_reporte'
    __table_args__ = (db.UniqueConstraint('anio', 'numero', name='uq_nc_reporte_anio_num'), {'extend_existing': True})
    id = db.Column(db.Integer, primary_key=True)
    anio = db.Column(db.Integer, nullable=False)
    numero = db.Column(db.Integer, nullable=False)
    empresa = db.Column(db.String(12), nullable=False, default='ANCLAJES')     # membrete del PDF
    # importación: doc_id = VerifDoc (sin FK: el reporte se conserva aunque el packing se quite) + copia de sus datos
    doc_id = db.Column(db.Integer, index=True)
    imp_numero = db.Column(db.String(50))
    imp_proveedor = db.Column(db.String(200))
    imp_llegada = db.Column(db.Date)
    imp_titulo = db.Column(db.String(200))
    imp_ordenes = db.Column(db.String(300))
    fecha_deteccion = db.Column(db.Date)
    detectado_por = db.Column(db.String(150))
    explicacion = db.Column(db.Text)
    accion = db.Column(db.String(15))
    accion_detalle = db.Column(db.Text)
    anulado = db.Column(db.Boolean, nullable=False, default=False)
    motivo_anulacion = db.Column(db.String(300))
    # v48.5: packing list dentro del PDF. anexo = COMPLETO (hojas originales al final) / CAPTURAS (imágenes) / vacío
    anexo = db.Column(db.String(10))
    anexo_paginas = db.Column(db.String(200))          # '1,3,4'; vacío = todas
    anexo_key = db.Column(db.String(500))              # copia propia del reporte: no cambia si después se reemplaza el packing
    anexo_origen = db.Column(db.String(500))           # s3_key del VerifDoc del que se copió
    creado_por = db.Column(db.String(100))
    fecha_creacion = db.Column(db.DateTime, default=hora_peru)
    actualizado_por = db.Column(db.String(100))
    fecha_actualizacion = db.Column(db.DateTime)
    items = db.relationship('NCItem', backref='reporte', cascade='all, delete-orphan', order_by='NCItem.orden')

    @property
    def codigo(self):
        return f'NC-{self.anio}-{self.numero:03d}'

    @property
    def imp_txt(self):
        return f'Importación Nº {self.imp_numero}' if self.imp_numero else (self.imp_titulo or 'Importación sin Nº')

    @property
    def fotos_n(self):
        return sum(len(i.fotos) for i in self.items)


class NCItem(db.Model):
    """Un material observado: qué decía el packing y qué llegó."""
    __tablename__ = 'nc_item'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    reporte_id = db.Column(db.Integer, db.ForeignKey('nc_reporte.id'), nullable=False, index=True)
    orden = db.Column(db.Integer, nullable=False, default=1)
    codigo = db.Column(db.String(60))
    descripcion = db.Column(db.String(500), nullable=False)
    calidad = db.Column(db.String(200))
    problema = db.Column(db.String(12), nullable=False)
    segun_packing = db.Column(db.String(500))
    recibido = db.Column(db.String(500), nullable=False)
    paletas = db.Column(db.String(300))
    cant_packing = db.Column(db.Integer)
    cant_revisada = db.Column(db.Integer)
    cant_afectada = db.Column(db.Integer, nullable=False)
    um = db.Column(db.String(30))
    medidas = db.Column(db.Text)                       # JSON [{'que', 'segun', 'real'}]
    observacion = db.Column(db.Text)
    fotos = db.relationship('NCFoto', backref='item', cascade='all, delete-orphan', order_by='NCFoto.orden')

    @property
    def medidas_lista(self):                           # desde v48.5 las medidas van en cada foto; aquí quedan las de antes
        return _nc_medidas_json(self.medidas)

    @property
    def problema_txt(self):
        return NC_PROBLEMAS_PDF.get(self.problema, self.problema)


def _nc_medidas_json(txt):
    try:
        return json.loads(txt or '[]')
    except ValueError:
        return []


class NCFoto(db.Model):
    __tablename__ = 'nc_foto'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('nc_item.id'), nullable=False, index=True)
    orden = db.Column(db.Integer, nullable=False, default=1)
    s3_key = db.Column(db.String(500), nullable=False)
    leyenda = db.Column(db.String(200))                # hasta v48.4; ahora se usa observacion
    observacion = db.Column(db.Text)
    medidas = db.Column(db.Text)                       # JSON [{'que', 'segun', 'real'}]

    @property
    def medidas_lista(self):
        return _nc_medidas_json(self.medidas)

    @property
    def texto(self):
        return self.observacion or self.leyenda or ''


_nc_listo = False


def _nc_asegurar():
    global _nc_listo
    if _nc_listo:
        return True
    try:
        for modelo in (NCReporte, NCItem, NCFoto):
            modelo.__table__.create(bind=db.engine, checkfirst=True)
        _agregar_columnas_si_faltan('nc_reporte', [('anexo', 'VARCHAR(10)'), ('anexo_paginas', 'VARCHAR(200)'), ('anexo_key', 'VARCHAR(500)'), ('anexo_origen', 'VARCHAR(500)')])
        _agregar_columnas_si_faltan('nc_foto', [('observacion', 'TEXT'), ('medidas', 'TEXT')])
        _nc_listo = True
    except Exception:
        db.session.rollback()
        app.logger.exception('Material no conforme: no se pudieron crear las tablas')
    return _nc_listo


with app.app_context():
    _nc_asegurar()


def _nc_ruta(f):
    """Solo Gerencia (admin)."""
    @_wraps_insumos(f)
    def envoltura(*args, **kwargs):
        if not session.get('user_id'):
            return redirect(url_for('login'))
        if session.get('role') not in NC_ROLES:
            return ({'ok': False, 'msg': 'Solo Gerencia puede ver estos reportes.'}, 403) if _quiere_json() else ('Acceso denegado', 403)
        if not (_nc_asegurar() and _pk_asegurar()):
            return ({'ok': False, 'msg': 'No disponible. Intenta otra vez.'}, 500) if _quiere_json() else ('No disponible. Intenta otra vez.', 500)
        return f(*args, **kwargs)
    return envoltura


# ------------------------------------------------------------------ lo que el sistema sabe de la importación
def _nc_txt(v, n):
    return ' '.join(str(v or '').split())[:n]


def _nc_parrafo(v, n):
    """Texto largo: conserva los saltos de línea."""
    return '\n'.join(' '.join(x.split()) for x in str(v or '').strip().splitlines())[:n]


def _nc_ordenes(did):
    """Las OC que tienen este packing."""
    ids = [x for (x,) in db.session.query(OCPacking.orden_id).filter(OCPacking.doc_id == did).distinct()]
    return OrdenCompra.query.filter(OrdenCompra.id.in_(ids)).order_by(OrdenCompra.id).all() if ids else []


def _nc_empresa(d, ordenes, productos=()):
    """Empresa del membrete: la de la OC; si no hay, la del nombre del packing; si no, donde están la mayoría de productos."""
    if ordenes:
        return ordenes[0].empresa if ordenes[0].empresa in EMPRESAS_OC else 'ANCLAJES'
    t = _verif_norm(d.titulo)
    if t.startswith(('IMPORT BOLTS', 'IMPORTBOLTS')):
        return 'IMPORTBOLTS'
    if t.startswith('ANCLAJES'):
        return 'ANCLAJES'
    n = sum(1 if p['empresa'] == 'IMPORTBOLTS' else -1 for p in productos)
    return 'IMPORTBOLTS' if n > 0 else 'ANCLAJES'


def _nc_productos(did):
    """Los productos de la importación, uno por código, con lo que dice el packing, lo contado, sus paletas y las fotos que ya
    se tomaron en la verificación. Solo lee."""
    res = {}

    def fila(codigo, desc, empresa):
        clave = _verif_norm(codigo) or _verif_norm(desc)
        return res.setdefault(clave, {'codigo': codigo or '', 'descripcion': desc or '', 'empresa': empresa, 'calidad': '', 'familia': '', 'um': '',
                                      'packing': 0, 'contado': 0, 'paletas': [], 'fotos': [], '_pk': False, '_pl': 0})

    def paleta(p, txt):
        if txt and txt not in p['paletas']:
            p['paletas'].append(txt)
    # 1) packing de la OC
    ordenes = {o.id: o for o in _nc_ordenes(did)}
    for pk in OCPacking.query.filter_by(doc_id=did).order_by(OCPacking.id).all():
        o = ordenes.get(pk.orden_id)
        por_id = {i.id: i for i in o.items} if o else {}
        por_cod = {_pk_txt(i.codigo): i for i in o.items if i.codigo} if o else {}
        for f in sorted(pk.filas, key=_pk_orden_num):
            i = por_cod.get(_pk_txt(f.item_codigo)) or por_id.get(f.item_id)      # al re-editar la OC sus ítems cambian de id
            p = fila(f.item_codigo or (i.codigo if i else ''), f.item_desc or (i.descripcion if i else ''), (o.empresa if o else None) or 'ANCLAJES')
            p['_pk'] = True
            p['packing'] += f.cantidad or 0
            if i:
                p['calidad'], p['familia'], p['um'] = p['calidad'] or i.calidad or '', p['familia'] or i.familia or '', p['um'] or i.um or ''
            paleta(p, f.nombre)
    # 2) bultos verificados
    bultos = VerifBulto.query.filter(VerifBulto.packing_doc_id == did, VerifBulto.anulado.is_(False)).order_by(VerifBulto.id).all()
    fotos = {}
    if bultos:
        for ft in VerifFoto.query.filter(VerifFoto.bulto_id.in_([b.id for b in bultos])).order_by(VerifFoto.id).all():
            fotos.setdefault(ft.bulto_id, []).append(ft)
    for b in bultos:
        p = fila(b.sku, b.descripcion, b.empresa if b.empresa in EMPRESAS_OC else 'ANCLAJES')
        p['contado'] += b.cantidad_total or 0
        p['_pl'] += b.cantidad_packing or 0
        p['calidad'], p['familia'] = p['calidad'] or b.calidad or '', p['familia'] or b.familia or ''
        paleta(p, b.paleta_txt if b.tipo == 'PALETA' else ('Suelto ' + b.paleta_txt).strip())
        p['fotos'] += [{'id': ft.id, 'url': url_for('verif_foto', fid=ft.id), 'txt': b.numero + (' · ' + b.paleta_txt if b.paleta_txt else '')} for ft in fotos.get(b.id, [])]
    # 3) stock por paleta: solo los que no salieron en lo anterior
    antes, entro = set(res), None
    for s in StockPaleta.query.filter_by(doc_id=did).order_by(StockPaleta.id).all():
        prod = _pal_producto(s.empresa, s.product_id)
        if not prod or _verif_norm(prod.sku) in antes:
            continue
        entro = _pal_entro_mapa() if entro is None else entro
        p = fila(prod.sku, prod.nombre, s.empresa)
        p['contado'] += entro.get(s.id, 0)
        paleta(p, s.ref.split(' (')[0])
    # datos del producto en el inventario
    for M in (Product, ProductImportBolts):
        faltan = [p['codigo'].upper() for p in res.values() if p['codigo'] and not (p['calidad'] and p['familia'])]
        if faltan:
            for x in M.query.filter(func.upper(M.sku).in_(faltan)).all():
                p = res.get(_verif_norm(x.sku))
                if p:
                    p['calidad'], p['familia'] = p['calidad'] or x.calidad or '', p['familia'] or x.categoria or ''
    lista = []
    for p in res.values():
        if not p.pop('_pk'):
            p['packing'] = p['_pl']                    # sin packing de OC: lo que se anotó del packing al verificar
        p.pop('_pl')
        p['paletas'] = _pki_rangos(p['paletas'])
        cal = p['calidad'].strip()
        p['segun'] = p['descripcion'] + (f' · {cal}' if cal and _verif_norm(cal) not in _verif_norm(p['descripcion']) else '')
        lista.append(p)
    return sorted(lista, key=lambda p: (p['codigo'] or 'ZZZ', p['descripcion']))


def _nc_importaciones(incluir=None):
    """Para elegir: todas las importaciones con packing (la más reciente primero) y cuántos productos se conocen de cada una."""
    n = {}
    for did, sku in db.session.query(OCPacking.doc_id, OCPackingFila.item_codigo).join(OCPackingFila, OCPackingFila.packing_id == OCPacking.id).distinct():
        n.setdefault(did, set()).add(_verif_norm(sku))
    for did, sku in db.session.query(VerifBulto.packing_doc_id, VerifBulto.sku).filter(VerifBulto.anulado.is_(False), VerifBulto.packing_doc_id.isnot(None)).distinct():
        n.setdefault(did, set()).add(_verif_norm(sku))
    docs = (VerifDoc.query.filter(db.or_(VerifDoc.activo.is_(True), VerifDoc.id == (incluir or 0)))
            .order_by(VerifDoc.fecha_llegada.desc().nullslast(), VerifDoc.id.desc()).limit(500).all())
    return [{'id': d.id, 'txt': _verif_doc_etiqueta(d) + (f' · {len(n[d.id])} producto(s)' if n.get(d.id) else '')} for d in docs]


# ------------------------------------------------------------------ packing list dentro del PDF
_NC_PDFIUM = threading.Lock()                          # pdfium no admite dos usos a la vez


def _nc_tipo_packing(key):
    ext = key.rsplit('.', 1)[-1].lower() if key and '.' in key else ''
    return '' if not key else 'pdf' if ext == 'pdf' else 'imagen' if ext in ('jpg', 'jpeg', 'png', 'webp') else 'otro'


def _nc_hojas(datos, ext, cuales, lado, calidad):
    """(total de hojas, [(número, jpg en memoria, ancho, alto)]): las hojas del packing como imagen, de una en una para no gastar
    memoria. cuales: números de hoja o None = todas (hasta NC_MAX_HOJAS)."""
    from PIL import Image as _Img, ImageOps as _Ops

    def jpg(im):
        im = im.convert('RGB')
        im.thumbnail((lado, lado))
        b = io.BytesIO()
        im.save(b, 'JPEG', quality=calidad)
        b.seek(0)
        return b, im.width, im.height
    if ext != 'pdf':
        return 1, [(1, *jpg(_Ops.exif_transpose(_Img.open(io.BytesIO(datos)))))]
    import pypdfium2
    with _NC_PDFIUM:
        doc = pypdfium2.PdfDocument(datos)
        try:
            total, salida = len(doc), []
            for n in ([x for x in cuales if 1 <= x <= total] if cuales else range(1, total + 1))[:NC_MAX_HOJAS]:
                hoja = doc[n - 1]
                mapa = hoja.render(scale=min(lado / max(hoja.get_size()), 4))
                salida.append((n, *jpg(mapa.to_pil())))
                mapa.close()
                hoja.close()
            return total, salida
        finally:
            doc.close()


def _nc_anexo(r):
    """Lo que se agrega al PDF: None, {'pdf': bytes, 'n': hojas}, {'imagenes': [...], 'n': hojas} o {'error': True}."""
    if r.anexo not in NC_ANEXOS or not r.anexo_key:
        return None
    try:
        datos, ext = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=r.anexo_key)['Body'].read(), r.anexo_key.rsplit('.', 1)[-1].lower()
        cuales = [int(x) for x in (r.anexo_paginas or '').split(',') if x] or None
        if r.anexo == 'COMPLETO' and ext == 'pdf':
            try:
                from pypdf import PdfReader, PdfWriter
                lee, sale, b = PdfReader(io.BytesIO(datos)), PdfWriter(), io.BytesIO()
                if lee.is_encrypted and not lee.decrypt(''):
                    raise ValueError('con contraseña')
                total = len(lee.pages)
                elegidas = [x for x in (cuales or range(1, total + 1)) if 1 <= x <= total][:NC_MAX_HOJAS]
                for x in elegidas:
                    sale.add_page(lee.pages[x - 1])
                sale.write(b)
                if elegidas:
                    return {'pdf': b.getvalue(), 'n': len(elegidas)}
            except Exception:                          # PDF raro o protegido: va como imágenes
                app.logger.warning('Material no conforme: el packing de %s no se pudo unir, va como imagen', r.codigo)
        total, hojas = _nc_hojas(datos, ext, cuales, 1700, 80)
        return {'imagenes': hojas, 'n': len(hojas), 'total': total} if hojas else {'error': True}
    except Exception:
        app.logger.exception('Material no conforme: no se pudo adjuntar el packing de %s', r.codigo)
        return {'error': True}


# ------------------------------------------------------------------ páginas
@app.route('/inventario/no-conformes')
@_nc_ruta
def nc_lista():
    q = _nc_txt(request.args.get('q'), 80)
    con = NCReporte.query
    if q:
        num = re.sub(r'^(IMP(ORTACI[OÓ]N)?\.?\s*)?N[º°O.]*\s*(?=\d)', '', q.upper())
        t = f'%{q}%'
        con = con.filter(db.or_(NCReporte.imp_numero == num, NCReporte.imp_proveedor.ilike(t), NCReporte.imp_titulo.ilike(t), NCReporte.imp_ordenes.ilike(t),
                                NCReporte.items.any(db.or_(NCItem.codigo.ilike(t), NCItem.descripcion.ilike(t), NCItem.recibido.ilike(t))),
                                *([db.and_(NCReporte.anio == int(m.group(1)), NCReporte.numero == int(m.group(2)))] if (m := re.fullmatch(r'NC-?(\d{4})-?(\d{1,6})', q.upper())) else [])))
    lista = con.order_by(NCReporte.anio.desc(), NCReporte.numero.desc()).limit(300).all()
    return render_template('nc_lista.html', lista=lista, q=q)


def _nc_form(r=None):
    doc_id = r.doc_id if r else request.args.get('doc', type=int)
    datos = {'items': []}
    if r:
        for i in r.items:
            datos['items'].append({'id': i.id, 'codigo': i.codigo or '', 'descripcion': i.descripcion, 'calidad': i.calidad or '', 'problema': i.problema, 'segun': i.segun_packing or '',
                                   'recibido': i.recibido, 'paletas': i.paletas or '', 'packing': i.cant_packing, 'revisada': i.cant_revisada, 'afectada': i.cant_afectada, 'um': i.um or '',
                                   'medidas': i.medidas_lista, 'observacion': i.observacion or '',
                                   'fotos': [{'id': f.id, 'url': url_for('nc_foto', fid=f.id), 'observacion': f.texto, 'medidas': f.medidas_lista} for f in i.fotos]})
    personas = [u.nombre_completo for u in User.query.filter(User.role.in_(('almacen', 'auditor_stock'))).all() if u.nombre_completo]
    return render_template('nc_form.html', r=r, doc_id=doc_id, importaciones=_nc_importaciones(doc_id), datos=datos, problemas=NC_PROBLEMAS, acciones=NC_ACCIONES, personas=sorted(set(personas)),
                           hoy=hora_peru().date(), max_fotos=NC_MAX_FOTOS, max_total=NC_MAX_FOTOS_TOTAL, max_items=NC_MAX_ITEMS,
                           familias=_verif_familias(), max_medidas=NC_MAX_MEDIDAS)


@app.route('/inventario/no-conformes/nuevo')
@_nc_ruta
def nc_nuevo():
    return _nc_form()


@app.route('/inventario/no-conformes/<int:rid>/editar')
@_nc_ruta
def nc_editar(rid):
    r = NCReporte.query.get_or_404(rid)
    if r.anulado:
        flash('Error: el reporte está anulado y ya no se edita.', 'error')
        return redirect(url_for('nc_ver', rid=r.id))
    return _nc_form(r)


@app.route('/inventario/no-conformes/<int:rid>')
@_nc_ruta
def nc_ver(rid):
    r = NCReporte.query.get_or_404(rid)
    return render_template('nc_ver.html', r=r, acciones=NC_ACCIONES)


@app.route('/inventario/no-conformes/api/importacion/<int:did>')
@_nc_ruta
def nc_api_importacion(did):
    d = db.session.get(VerifDoc, did)
    if not d:
        return {'ok': False, 'msg': 'No se encontró la importación.'}, 404
    ordenes, productos = _nc_ordenes(did), _nc_productos(did)
    otros = NCReporte.query.filter_by(doc_id=did, anulado=False).order_by(NCReporte.id).all()
    return {'ok': True, 'numero': d.numero_importacion or '', 'proveedor': d.proveedor or '', 'llegada': d.fecha_llegada.strftime('%d/%m/%Y') if d.fecha_llegada else '',
            'titulo': d.titulo or d.nombre or '', 'pdf': url_for('verif_doc', did=d.id) if d.s3_key else '', 'ordenes': [_oc_codigo(o) for o in ordenes],
            'packing': _nc_tipo_packing(d.s3_key), 'empresa': _nc_empresa(d, ordenes, productos), 'productos': productos,
            'reportes': [{'id': x.id, 'codigo': x.codigo, 'url': url_for('nc_ver', rid=x.id), 'items': [i.codigo or i.descripcion[:40] for i in x.items]} for x in otros]}


@app.route('/inventario/no-conformes/api/packing/<int:did>')
@_nc_ruta
def nc_api_packing(did):
    """Miniaturas de las hojas del packing list, para elegir cuáles van en el PDF."""
    d = db.session.get(VerifDoc, did)
    if not d or _nc_tipo_packing(d.s3_key) not in ('pdf', 'imagen'):
        return {'ok': False, 'msg': 'Esta importación no tiene un PDF que se pueda incluir.'}, 404
    try:
        total, hojas = _nc_hojas(s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=d.s3_key)['Body'].read(), d.ext, None, 420, 60)
    except Exception:
        app.logger.exception('Material no conforme: no se pudo leer el packing %s', d.s3_key)
        return {'ok': False, 'msg': 'No se pudo leer el packing list.'}, 500
    return {'ok': True, 'total': total, 'hojas': [{'n': n, 'img': 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()} for n, b, _w, _h in hojas]}


@app.route('/inventario/no-conformes/api/inventario')
@_nc_ruta
def nc_api_inventario():
    """Productos del inventario (uno por código) con los filtros de la Vista General: texto, inventario, familia, calidad y orden.
    Si se verificaron en un bulto SIN packing, trae sus paletas, lo contado y sus fotos."""
    a = request.args
    q, familia, calidad, orden = _nc_txt(a.get('q'), 80), _nc_txt(a.get('familia'), 150), _nc_txt(a.get('calidad'), 200), a.get('orden')
    if len(q) < 2:
        q = ''
    if not (q or familia or calidad):
        return {'ok': True, 'productos': [], 'total': 0}
    tope, res = min(max(a.get('n', 40, type=int), 1), 400), {}
    empresas = [a.get('emp')] if a.get('emp') in EMPRESAS_OC else ['ANCLAJES', 'IMPORTBOLTS']

    def como(col, valor, existe):                      # igual que el inventario: exacto si está en la lista, si no por parte del texto
        limpio = func.upper(func.trim(col))
        return limpio == valor.upper() if existe else col.ilike(f'%{valor}%')
    mapa = _verif_familias() if familia or calidad else {}
    hay_f, hay_c = familia.upper() in {x.upper() for x in mapa}, calidad.upper() in {c.upper() for v in mapa.values() for c in v}
    for emp in empresas:
        M = _verif_modelo(emp)
        con = _verif_q_productos(emp).with_entities(M.sku, M.nombre, M.categoria, M.calidad, M.stock_actual)
        if q:
            con = con.filter(_filtro_busqueda_flexible(q, M.sku, M.nombre, M.categoria, M.calidad))
        if familia:
            con = con.filter(como(M.categoria, familia, hay_f))
        if calidad:
            con = con.filter(como(M.calidad, calidad, hay_c))
        for sku, nombre, cat, cal, stock in con.order_by(M.sku).all():
            p = res.setdefault(_verif_norm(sku) or _verif_norm(nombre), {
                'codigo': sku or '', 'descripcion': nombre or '', 'empresa': emp, 'calidad': cal or '', 'familia': cat or '', 'um': '',
                'packing': 0, 'contado': 0, 'paletas': [], 'fotos': [], 'stock': []})
            p['stock'].append({'empresa': EMPRESAS_OC[emp]['corto'], 'stock': int(stock or 0)})
    exacto, suma = _verif_norm(q), lambda k: sum(x['stock'] for x in res[k]['stock'])
    orden_de = {'nombre': lambda k: (_verif_norm(res[k]['descripcion']), k), 'stock_asc': lambda k: (suma(k), k), 'stock_desc': lambda k: (-suma(k), k)}
    claves = sorted(res, key=orden_de.get(orden) or (lambda k: (k != exacto, not (exacto and k.startswith(exacto)), k)))
    total = len(claves)
    res = {k: res[k] for k in claves[:tope]}
    codigos = [p['codigo'].upper() for p in res.values() if p['codigo']]
    bultos = (VerifBulto.query.filter(VerifBulto.packing_doc_id.is_(None), VerifBulto.anulado.is_(False), func.upper(VerifBulto.sku).in_(codigos))
              .order_by(VerifBulto.id).all()) if codigos else []
    for b in bultos:
        p = res.get(_verif_norm(b.sku))
        if not p:
            continue
        p['contado'] += b.cantidad_total or 0
        txt = b.paleta_txt if b.tipo == 'PALETA' else ('Suelto ' + b.paleta_txt).strip()
        if txt and txt not in p['paletas']:
            p['paletas'].append(txt)
        p['fotos'] += [{'id': ft.id, 'url': url_for('verif_foto', fid=ft.id), 'txt': b.numero + (' · ' + b.paleta_txt if b.paleta_txt else '')} for ft in b.fotos]
    for p in res.values():
        p['paletas'] = _pki_rangos(p['paletas'])
        cal = p['calidad'].strip()
        p['segun'] = p['descripcion'] + (f' · {cal}' if cal and _verif_norm(cal) not in _verif_norm(p['descripcion']) else '')
    return {'ok': True, 'productos': list(res.values()), 'total': total}


@app.route('/inventario/no-conformes/foto/<int:fid>')
@_nc_ruta
def nc_foto(fid):
    ft = NCFoto.query.get_or_404(fid)
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=ft.s3_key)
        ext = ft.s3_key.rsplit('.', 1)[-1].lower()
        return send_file(io.BytesIO(obj['Body'].read()), mimetype=VERIF_DOC_EXT.get(ext, 'application/octet-stream'), max_age=3600)
    except Exception:
        app.logger.exception('Material no conforme: no se pudo abrir la foto %s', ft.s3_key)
        return 'No se pudo abrir la foto', 404


# ------------------------------------------------------------------ guardar
def _nc_entero(v):
    """'11,000' → 11000; vacío → None; algo que no es un número → ValueError."""
    t = str(v if v is not None else '').replace(',', '').replace(' ', '').strip()
    if not t:
        return None
    n = int(t)
    if n < 0 or n > 2_000_000_000:
        raise ValueError(t)
    return n


def _nc_leer_items(crudos):
    """Lo escrito en el formulario → (ítems limpios, errores)."""
    items, errores = [], []
    if not isinstance(crudos, list) or not crudos:
        return [], ['Agrega al menos un material observado.']
    if len(crudos) > NC_MAX_ITEMS:
        return [], [f'Máximo {NC_MAX_ITEMS} materiales por reporte.']
    for n, x in enumerate(crudos, start=1):
        if not isinstance(x, dict):
            return [], ['No se pudo leer el formulario. Recarga la página.']
        it = {'id': x.get('id'), 'codigo': _nc_txt(x.get('codigo'), 60).upper(), 'descripcion': _nc_txt(x.get('descripcion'), 500), 'calidad': _nc_txt(x.get('calidad'), 200), 'problema': x.get('problema'),
              'segun_packing': _nc_txt(x.get('segun'), 500), 'recibido': _nc_txt(x.get('recibido'), 500), 'paletas': _nc_txt(x.get('paletas'), 300), 'um': _nc_txt(x.get('um'), 30),
              'observacion': _nc_parrafo(x.get('observacion'), 3000), 'medidas': [], 'fotos': []}
        quien = f'Material {n}' + (f" ({it['codigo'] or it['descripcion'][:30]})" if it['codigo'] or it['descripcion'] else '')
        if len(it['descripcion']) < 3:
            errores.append(f'{quien}: falta la descripción.')
        if it['problema'] not in NC_PROBLEMAS:
            errores.append(f'{quien}: elige qué problema tiene.')
        if len(it['recibido']) < 3:
            errores.append(f'{quien}: escribe qué llegó en realidad.')
        for campo, nombre in (('packing', 'la cantidad del packing'), ('revisada', 'la cantidad revisada'), ('afectada', 'la cantidad con el problema')):
            try:
                it['cant_' + campo] = _nc_entero(x.get(campo))
            except ValueError:
                it['cant_' + campo] = None
                errores.append(f'{quien}: {nombre} debe ser un número entero.')
            else:
                if campo == 'afectada' and not it['cant_afectada']:
                    errores.append(f'{quien}: escribe cuántas piezas tienen el problema.')
        def medidas(crudas, tope, donde):
            buenas = []
            for m in (crudas if isinstance(crudas, list) else [])[:tope]:
                m = {k: _nc_txt(m.get(k), 80) for k in ('que', 'segun', 'real')} if isinstance(m, dict) else {}
                if any(m.values()):                    # basta con qué se midió: los dos valores son opcionales
                    if not m['que']:
                        errores.append(f'{donde}: escribe qué se midió.')
                    buenas.append(m)
            return buenas
        it['medidas'] = medidas(x.get('medidas'), 12, quien)
        for k, ft in enumerate(x.get('fotos') or [], start=1):
            if isinstance(ft, dict):
                it['fotos'].append({'id': ft.get('id'), 'verif': ft.get('verif'), 'archivo': ft.get('archivo'), 'observacion': _nc_parrafo(ft.get('observacion'), 600),
                                    'medidas': medidas(ft.get('medidas'), NC_MAX_MEDIDAS, f'{quien}, foto {k}')})
        if len(it['fotos']) > NC_MAX_FOTOS:
            errores.append(f'{quien}: máximo {NC_MAX_FOTOS} fotos.')
        items.append(it)
    if sum(len(i['fotos']) for i in items) > NC_MAX_FOTOS_TOTAL:
        errores.append(f'Máximo {NC_MAX_FOTOS_TOTAL} fotos en todo el reporte.')
    return items, errores


def _nc_guardar_fotos(r, item, nuevas, claves):
    """Fotos del ítem en el orden del formulario: las que ya tenía, las copiadas de la verificación y las nuevas. claves: lo
    subido a S3 (se borra si algo falla después)."""
    tenia, quedan = {f.id: f for f in item.fotos}, []
    for n, x in enumerate(nuevas, start=1):
        if x['id']:
            ft = tenia.get(x['id'])
            if not ft:
                continue
        elif x['verif']:
            v = db.session.get(VerifFoto, int(x['verif']))
            if not v:
                raise ValueError('Una foto de la verificación ya no existe. Quítala y vuelve a guardar.')
            ft = NCFoto(s3_key=_verif_copiar_s3(v.s3_key, f'no_conformes/{r.id}'))
            claves.append(ft.s3_key)
        else:
            a = request.files.get(str(x['archivo'] or ''))
            ok, ext = _validar_archivo_imagen(a) if a else (False, 'Una foto no llegó completa. Vuelve a agregarla.')
            if not ok:
                raise ValueError(ext)
            key = f'no_conformes/{r.id}/{uuid.uuid4().hex}.{ext}'
            s3_client.upload_fileobj(a.stream, S3_BUCKET_NAME, key, ExtraArgs={'ContentType': VERIF_DOC_EXT[ext]})
            claves.append(key)
            ft = NCFoto(s3_key=key)
        ft.orden, ft.leyenda, ft.observacion = n, None, x['observacion'] or None
        ft.medidas = json.dumps(x['medidas'], ensure_ascii=False) if x['medidas'] else None
        quedan.append(ft)
    item.fotos = quedan


@app.route('/inventario/no-conformes/guardar', methods=['POST'])
@_nc_ruta
def nc_guardar():
    """Crea o actualiza el reporte (formulario con fotos). Responde JSON."""
    request.max_content_length = NC_LIMITE_BYTES
    request.max_form_memory_size = 5 * 1024 * 1024
    f, claves, viejas = request.form, [], []
    error = lambda m: ({'ok': False, 'msg': m}, 400)
    rid = f.get('id', type=int)
    r = db.session.get(NCReporte, rid) if rid else None
    if rid and (not r or r.anulado):
        return error('El reporte ya no se puede editar.')
    sin = f.get('doc_id') == 'sin'                     # v48.4: la importación no está registrada, sus datos se escriben
    d = None if sin else db.session.get(VerifDoc, f.get('doc_id', type=int) or 0)
    if not sin and not d and not (r and r.doc_id == f.get('doc_id', type=int)):
        return error('Elige la importación (packing list).')
    try:
        items, errores = _nc_leer_items(json.loads(f.get('datos') or '[]'))
    except ValueError:
        return error('No se pudo leer el formulario. Recarga la página.')
    try:
        fecha = datetime.strptime(f.get('fecha_deteccion') or '', '%Y-%m-%d').date()
        if fecha > hora_peru().date():
            errores.append('La fecha en que se detectó no puede ser futura.')
    except ValueError:
        fecha = None
        errores.append('Escribe la fecha en que se detectó.')
    detectado = _nc_txt(f.get('detectado_por'), 150)
    if len(detectado) < 3:
        errores.append('Escribe quién lo detectó.')
    imp = {'numero': re.sub(r'^(IMP\S*\s+)?(N[º°O]?\.?\s*)?(?=\d)', '', _nc_txt(f.get('imp_numero'), 50), flags=re.I), 'proveedor': _nc_txt(f.get('imp_proveedor'), 200), 'llegada': None}
    if sin:
        if not imp['numero'] and len(imp['proveedor']) < 3:
            errores.append('Escribe el Nº de importación o el proveedor.')
        if f.get('imp_llegada'):
            try:
                imp['llegada'] = datetime.strptime(f['imp_llegada'], '%Y-%m-%d').date()
                if imp['llegada'] > hora_peru().date():
                    errores.append('La fecha de llegada no puede ser futura.')
            except ValueError:
                errores.append('La fecha de llegada no es válida.')
    accion = f.get('accion') if f.get('accion') in NC_ACCIONES else None
    anexo, hojas = f.get('anexo') if f.get('anexo') in NC_ANEXOS else None, sorted({int(x) for x in re.findall(r'\d{1,4}', f.get('anexo_paginas') or '')} - {0})[:NC_MAX_HOJAS]
    if anexo:
        propio = r and r.anexo_key and not sin and r.doc_id == f.get('doc_id', type=int)      # ya tiene su copia
        if not (d and _nc_tipo_packing(d.s3_key) in ('pdf', 'imagen')) and not propio:
            errores.append('Esta importación no tiene un PDF del packing list para incluirlo en el reporte.')
    if errores:
        return error('\n'.join(errores))
    quien, nuevo = session.get('nombre') or session.get('username') or '', r is None
    try:
        if nuevo:
            anio = hora_peru().year
            ultimo = db.session.query(func.max(NCReporte.numero)).filter(NCReporte.anio == anio).scalar()
            r = NCReporte(anio=anio, numero=(ultimo or 0) + 1, creado_por=quien, empresa='ANCLAJES')
            db.session.add(r)
        else:
            r.actualizado_por, r.fecha_actualizacion = quien, hora_peru()
            viejas = [x.s3_key for i in r.items for x in i.fotos]
        r.empresa = f.get('empresa') if f.get('empresa') in EMPRESAS_OC else 'ANCLAJES'
        if d and (nuevo or r.doc_id != d.id or f.get('refrescar') == '1'):       # al editar, los datos copiados no cambian solos
            r.doc_id, r.imp_numero, r.imp_proveedor, r.imp_llegada = d.id, d.numero_importacion, d.proveedor, d.fecha_llegada
            r.imp_titulo, r.imp_ordenes = (d.titulo or d.nombre or '')[:200], ', '.join(_oc_codigo(o) for o in _nc_ordenes(d.id))[:300] or None
        if sin:
            r.doc_id, r.imp_titulo, r.imp_ordenes = None, None, None
            r.imp_numero, r.imp_proveedor, r.imp_llegada = imp['numero'] or None, imp['proveedor'] or None, imp['llegada']
        r.fecha_deteccion, r.detectado_por = fecha, detectado
        r.explicacion = _nc_parrafo(f.get('explicacion'), 4000) or None
        r.accion, r.accion_detalle = accion, _nc_parrafo(f.get('accion_detalle'), 2000) or None
        db.session.flush()
        antes = r.anexo_key
        if not anexo:
            r.anexo_key = r.anexo_origen = None
        elif d and _nc_tipo_packing(d.s3_key) in ('pdf', 'imagen') and (not r.anexo_key or r.anexo_origen != d.s3_key):
            r.anexo_key, r.anexo_origen = _verif_copiar_s3(d.s3_key, f'no_conformes/{r.id}'), d.s3_key
            claves.append(r.anexo_key)
        r.anexo, r.anexo_paginas = anexo, ','.join(map(str, hojas)) or None if anexo else None
        if antes:
            viejas.append(antes)
        tenia, quedan = {i.id: i for i in r.items}, []
        for n, x in enumerate(items, start=1):
            i = tenia.get(x['id']) or NCItem()
            i.orden = n
            for c in ('codigo', 'descripcion', 'calidad', 'problema', 'segun_packing', 'recibido', 'paletas', 'um', 'cant_packing', 'cant_revisada', 'cant_afectada', 'observacion'):
                setattr(i, c, x[c] if x[c] != '' else None)
            i.medidas = json.dumps(x['medidas'], ensure_ascii=False) if x['medidas'] else None
            _nc_guardar_fotos(r, i, x['fotos'], claves)
            quedan.append(i)
        r.items = quedan
        db.session.flush()
        siguen = {x.s3_key for i in quedan for x in i.fotos} | {r.anexo_key}
        registrar_log(f"{'Creó' if nuevo else 'Editó'} el reporte de material no conforme {r.codigo} ({r.imp_txt}: {', '.join(i.codigo or i.descripcion[:30] for i in quedan)})",
                      'bi-exclamation-octagon', 'text-danger')
        db.session.commit()
    except Exception as ex:
        db.session.rollback()
        _borrar_de_s3(claves)
        if isinstance(ex, ValueError):
            return error(str(ex))
        if isinstance(ex, IntegrityError):
            return error('Otra persona guardó un reporte al mismo tiempo. Presiona Guardar otra vez.')
        app.logger.exception('Material no conforme: no se pudo guardar')
        return {'ok': False, 'msg': 'No se pudo guardar. Lo que escribiste sigue en la página: intenta otra vez.'}, 500
    _borrar_de_s3([k for k in viejas if k not in siguen])
    flash(f"Reporte {r.codigo} {'creado' if nuevo else 'actualizado'}.", 'success')
    return {'ok': True, 'url': url_for('nc_ver', rid=r.id)}


@app.route('/inventario/no-conformes/<int:rid>/anular', methods=['POST'])
@_nc_ruta
def nc_anular(rid):
    r = NCReporte.query.get_or_404(rid)
    motivo = _nc_txt(request.form.get('motivo'), 300)
    if len(motivo) < 4:
        flash('Error: escribe el motivo para anular el reporte.', 'error')
    elif not r.anulado:
        r.anulado, r.motivo_anulacion, r.actualizado_por, r.fecha_actualizacion = True, motivo, session.get('nombre') or '', hora_peru()
        registrar_log(f'Anuló el reporte de material no conforme {r.codigo}: {motivo}', 'bi-x-octagon', 'text-danger')
        db.session.commit()
        flash(f'Reporte {r.codigo} anulado.', 'success')
    return redirect(url_for('nc_ver', rid=r.id))


# ------------------------------------------------------------------ PDF
def _nc_fotos_pdf(claves):
    """{clave: (png/jpg en memoria, ancho, alto)}: baja las fotos de S3 en paralelo, las endereza y las achica para el PDF."""
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image as _Img, ImageOps as _Ops

    def bajar(k):
        try:
            im = _Ops.exif_transpose(_Img.open(io.BytesIO(s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=k)['Body'].read()))).convert('RGB')
            im.thumbnail((1200, 1200))
            b = io.BytesIO()
            im.save(b, 'JPEG', quality=82)
            b.seek(0)
            return k, (b, *im.size)
        except Exception:
            app.logger.warning('Material no conforme: no se pudo leer la foto %s', k)
            return k, None
    with ThreadPoolExecutor(6) as ex:
        return dict(ex.map(bajar, claves))


def _nc_pdf(r):
    """A4 vertical con el membrete y el color de la empresa (mismo estilo que el packing interno)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, KeepTogether, PageBreak
    emp, cfg = EMPRESAS_OC[r.empresa], _oc_cfg(r.empresa)
    color = colors.HexColor(TEMAS_PDF_OC[r.empresa]['azul'])
    linea, gris, tenue, rojo, rosa = (colors.HexColor(x) for x in ('#cbd5e1', '#f1f5f9', '#475569', '#b91c1c', '#fef2f2'))
    est = lambda n, **k: ParagraphStyle(n, fontName=k.pop('fontName', 'Helvetica'), fontSize=k.pop('fontSize', 8.5), leading=k.pop('leading', 11), **k)
    N, B, G = est('n'), est('b', fontName='Helvetica-Bold'), est('g', fontSize=9.5, leading=13)
    C, CB = est('c', alignment=1), est('cb', fontName='Helvetica-Bold', alignment=1)
    H, HC = est('h', fontName='Helvetica-Bold', textColor=colors.white), est('hc', fontName='Helvetica-Bold', textColor=colors.white, alignment=1)
    T = est('t', fontName='Helvetica-Bold', fontSize=11, leading=15, textColor=color)
    # Helvetica no trae ≤ ≥ ″ ′ ni comillas tipográficas de medida: se cambian por su equivalente para que no salga un cuadro negro
    cambios = str.maketrans({'″': '"', '′': "'", '≤': '<=', '≥': '>=', '⌀': 'Ø', '−': '-', '\u200b': None, '→': '->', '≠': 'distinto de', '⅞': '7/8', '⅝': '5/8', '⅜': '3/8', '⅛': '1/8'})
    e = lambda t: html.escape(str(t if t not in (None, '') else '-').translate(cambios)).replace('\n', '<br/>')
    num = lambda v: '-' if v is None else f'{v:,}'
    fecha = lambda x: x.strftime('%d/%m/%Y') if x else '-'
    ancho = A4[0] - 56
    fotos = _nc_fotos_pdf(list(dict.fromkeys(x.s3_key for i in r.items for x in i.fotos)))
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
        app.logger.warning('Material no conforme: no se pudo poner el logo en el PDF')
    caja = [Paragraph('REPORTE DE<br/>MATERIAL NO CONFORME', est('p1', fontName='Helvetica-Bold', fontSize=10.5, leading=13, alignment=1, textColor=color)),
            Paragraph(r.codigo, est('p2', fontName='Helvetica-Bold', fontSize=11, leading=15, alignment=1)), Paragraph(fecha(r.fecha_creacion), C)]
    partes = [Table([[logo, [Paragraph(e(cfg['razon_social']), est('e1', fontName='Helvetica-Bold', fontSize=10.5, leading=13)), Paragraph(f"RUC {e(cfg['ruc'])}", est('e2', leading=11))]
                      + ([Paragraph(e(cfg.get('direccion')), est('e3', fontSize=7, leading=9, textColor=tenue))] if cfg.get('direccion') else []), caja]],
                    colWidths=[128, ancho - 128 - 176, 176], style=[('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BOX', (2, 0), (2, 0), 1.1, color), ('LEFTPADDING', (0, 0), (0, 0), 0)]), Spacer(1, 10)]
    if r.anulado:
        partes += [Table([[Paragraph(f'<b>REPORTE ANULADO</b> · {e(r.motivo_anulacion)}', est('an', textColor=rojo))]], colWidths=[ancho], style=[('BOX', (0, 0), (-1, -1), 1, rojo), ('BACKGROUND', (0, 0), (-1, -1), rosa)]), Spacer(1, 8)]
    # --- datos de la importación
    pares = [('Importación Nº', r.imp_numero), ('Fecha de llegada', fecha(r.imp_llegada)), ('Proveedor', r.imp_proveedor), ('Orden de compra', r.imp_ordenes),
             ('Se detectó el', fecha(r.fecha_deteccion)), ('Detectado por', r.detectado_por)]
    filas = [[Paragraph(a, B), Paragraph(e(b), N), Paragraph(c, B), Paragraph(e(d), N)] for (a, b), (c, d) in zip(pares[::2], pares[1::2])]
    anexo = _nc_anexo(r)
    nota = ''
    if anexo:
        nota = ' <b>(no se pudo adjuntar)</b>' if anexo.get('error') else f" <b>(se adjunta al final: {anexo['n']} página{'s' if anexo['n'] > 1 else ''})</b>"
    filas.append([Paragraph('Packing list', B), Paragraph(e(r.imp_titulo) + nota, N), '', ''])
    partes += [Table(filas, colWidths=[92, ancho / 2 - 92, 92, ancho / 2 - 92], style=[('GRID', (0, 0), (-1, -1), 0.4, linea), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BACKGROUND', (0, 0), (0, -1), gris),
               ('BACKGROUND', (2, 0), (2, -2), gris), ('SPAN', (1, -1), (3, -1)), ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]), Spacer(1, 10)]
    if r.explicacion:
        partes += [Paragraph('Qué pasó', T), Paragraph(e(r.explicacion), G), Spacer(1, 10)]
    # --- resumen (con un solo material sobra: su detalle va justo debajo)
    if len(r.items) > 1:
        filas = [[Paragraph(t, H) for t in ('N°', 'Código', 'Según el packing', 'Lo que llegó')] + [Paragraph(t, HC) for t in ('En packing', 'Con problema')]]
        for i in r.items:
            filas.append([Paragraph(str(i.orden), N), Paragraph(e(i.codigo), B), Paragraph(e(i.segun_packing or i.descripcion), N), Paragraph(e(i.recibido), N), Paragraph(num(i.cant_packing), C), Paragraph(num(i.cant_afectada), CB)])
        fijo = [22, 82, 58, 62]
        libre = (ancho - sum(fijo)) / 2
        partes += [Paragraph('Materiales observados', T), Table(filas, colWidths=[fijo[0], fijo[1], libre, libre, fijo[2], fijo[3]], repeatRows=1, style=[('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BACKGROUND', (0, 0), (-1, 0), color),
                   ('LINEBELOW', (0, 0), (-1, -1), 0.4, linea), ('BOX', (0, 0), (-1, -1), 0.6, linea), ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4)]), Spacer(1, 12)]
    def medidas_pdf(lista, w):
        cols = [(k, t) for k, t in (('segun', 'Según packing'), ('real', 'En lo que llegó')) if any(m.get(k) for m in lista)]      # la columna que nadie llenó no sale
        filas = [[Paragraph('Qué se midió', B)] + [Paragraph(t, CB) for _k, t in cols]]
        for m in lista:
            distinto = m.get('segun') and m.get('real') and _verif_norm(m['segun']) != _verif_norm(m['real'])
            filas.append([Paragraph(e(m.get('que')), N)] + [Paragraph(f"<font color='#b91c1c'><b>{e(m[k])}</b></font>" if distinto and k == 'real' else e(m.get(k)), C) for k, _t in cols])
        return Table(filas, colWidths=[w - w * .31 * len(cols)] + [w * .31] * len(cols), style=[('GRID', (0, 0), (-1, -1), 0.4, linea), ('BACKGROUND', (0, 0), (-1, 0), gris), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                     ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4)])
    # --- un bloque por material
    for i in r.items:
        cab = Table([[Paragraph((f'{i.orden}. ' if len(r.items) > 1 else '') + ' · '.join(e(x) for x in (i.codigo, i.descripcion) if x), est('ic', fontName='Helvetica-Bold', fontSize=9.5, leading=12, textColor=colors.white))]],
                    colWidths=[ancho], style=[('BACKGROUND', (0, 0), (-1, -1), color), ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 5)])
        chico, chico_r = est('ch', fontName='Helvetica-Bold', fontSize=7.5, textColor=tenue), est('cr', fontName='Helvetica-Bold', fontSize=7.5, textColor=rojo)
        grande = est('gr', fontName='Helvetica-Bold', fontSize=10, leading=13)
        versus = Table([[[Paragraph('SEGÚN EL PACKING', chico), Paragraph(e(i.segun_packing or i.descripcion), grande)], [Paragraph('LO QUE LLEGÓ', chico_r), Paragraph(e(i.recibido), grande)]]],
                       colWidths=[ancho / 2] * 2, style=[('GRID', (0, 0), (-1, -1), 0.6, linea), ('BACKGROUND', (1, 0), (1, 0), rosa), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 7)])
        um = f' {i.um}' if i.um else ''
        pct = f' ({i.cant_afectada / i.cant_packing:.0%})' if i.cant_packing and i.cant_afectada <= i.cant_packing and i.cant_afectada / i.cant_packing >= .005 else ''
        celdas = [('Problema', i.problema_txt), ('Paletas', i.paletas), ('Cantidad en packing', num(i.cant_packing) + um if i.cant_packing else None), ('Cantidad revisada', num(i.cant_revisada) + um if i.cant_revisada else None),
                  ('Cantidad con problema', num(i.cant_afectada) + um + pct)]
        celdas = [x for x in celdas if x[1]]
        datos = Table([[Paragraph(a, est('dk', fontSize=7.5, leading=9, alignment=1, textColor=tenue)) for a, _b in celdas], [Paragraph(e(b), CB) for _a, b in celdas]], colWidths=[ancho / len(celdas)] * len(celdas),
                      style=[('BOX', (0, 0), (-1, -1), 0.6, linea), ('LINEAFTER', (0, 0), (-2, -1), 0.4, linea), ('VALIGN', (0, 0), (-1, 0), 'BOTTOM'), ('VALIGN', (0, 1), (-1, 1), 'TOP'), ('BOTTOMPADDING', (0, 0), (-1, 0), 0), ('BOTTOMPADDING', (0, 1), (-1, 1), 6)])
        bloque = [cab, versus, datos]
        if i.medidas_lista:
            bloque += [Spacer(1, 6), medidas_pdf(i.medidas_lista, ancho)]
        partes.append(KeepTogether(bloque))
        if i.observacion:
            partes += [Spacer(1, 6), Paragraph('<b>Observación:</b> ' + e(i.observacion), G)]
        partes.append(Spacer(1, 8))
        # fotos: con medidas o texto largo van una por fila, con su información al lado; las demás de a dos
        def imagen(x, w, tope):
            ft = fotos.get(x.s3_key)
            if not ft:
                return Paragraph('No se pudo cargar esta foto', est('nf', alignment=1, textColor=rojo))
            esc = min(w / ft[1], tope / ft[2])
            return Image(io.BytesIO(ft[0].getvalue()), width=ft[1] * esc, height=ft[2] * esc)
        nombre = lambda n: f"<b>Foto {f'{i.orden}.{n}' if len(r.items) > 1 else n}</b>"
        marco = [('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4), ('TOPPADDING', (0, 0), (-1, 0), 4)]
        lista, k = list(enumerate(i.fotos, start=1)), 0
        while k < len(lista):
            n, x = lista[k]
            con_info = lambda f: bool(f.medidas_lista) or len(f.texto) > 90 or '\n' in f.texto
            if con_info(x):
                info = [Paragraph(nombre(n), est('fn', fontSize=9.5, leading=13))]
                if x.medidas_lista:
                    info += [Spacer(1, 3), medidas_pdf(x.medidas_lista, ancho * .5 - 14)]
                if x.texto:
                    info += [Spacer(1, 5), Paragraph(e(x.texto), G)]
                partes += [Table([[imagen(x, ancho * .5 - 8, 240), info]], colWidths=[ancho * .5] * 2, style=marco + [('BOX', (0, 0), (-1, -1), 0.6, linea), ('ALIGN', (0, 0), (0, 0), 'CENTER'), ('VALIGN', (0, 0), (0, 0), 'MIDDLE'),
                                 ('VALIGN', (1, 0), (1, 0), 'TOP'), ('RIGHTPADDING', (1, 0), (1, 0), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)], splitByRow=0), Spacer(1, 8)]
                k += 1
                continue
            par = [lista[k]] + ([lista[k + 1]] if k + 1 < len(lista) and not con_info(lista[k + 1][1]) else [])
            k += len(par)
            w, tope = (ancho / 2, 200) if len(par) == 2 else (ancho * .72, 270)
            partes += [Table([[imagen(x, w - 8, tope) for _n, x in par], [Paragraph(nombre(n) + (f' · {e(x.texto)}' if x.texto else ''), est('lf', fontSize=8, leading=10, alignment=1)) for n, x in par]],
                             colWidths=[w] * len(par), hAlign='CENTER', style=marco + [('BOX', (c, 0), (c, 1), 0.6, linea) for c in range(len(par))]
                             + [('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'), ('VALIGN', (0, 1), (-1, 1), 'TOP'), ('BOTTOMPADDING', (0, 1), (-1, 1), 5)], splitByRow=0), Spacer(1, 8)]
        partes.append(Spacer(1, 6))
    if (r.accion and r.accion != 'INTERNO') or r.accion_detalle:
        partes += [KeepTogether([Paragraph('Qué se solicita', T)] + ([Paragraph(f'<b>{e(NC_ACCIONES[r.accion])}</b>', G)] if r.accion and r.accion != 'INTERNO' else [])
                                + ([Paragraph(e(r.accion_detalle), G)] if r.accion_detalle else [])), Spacer(1, 8)]
    firma = lambda t, n: [Paragraph(t, CB), Paragraph(e(n) if n else '&nbsp;', C)]
    partes.append(KeepTogether([Spacer(1, 46), Table([[firma('Detectado por', r.detectado_por), '', firma('Gerencia', r.creado_por)]], colWidths=[ancho * .38, ancho * .24, ancho * .38],
                                                     style=[('LINEABOVE', (0, 0), (0, 0), 0.7, colors.black), ('LINEABOVE', (2, 0), (2, 0), 0.7, colors.black)])]))

    if anexo and anexo.get('imagenes'):
        for k, (n, b, w_, h_) in enumerate(anexo['imagenes']):
            esc = min(ancho / w_, 715 / h_)
            partes += [PageBreak(), Paragraph('Packing list de la importación' + (f" · página {n} de {anexo['total']}" if anexo['total'] > 1 else ''), T), Spacer(1, 4),
                       Table([[Image(b, width=w_ * esc, height=h_ * esc)]], hAlign='CENTER', style=[('BOX', (0, 0), (-1, -1), 0.6, linea)] + [(x, (0, 0), (-1, -1), 0) for x in ('LEFTPADDING', 'RIGHTPADDING', 'TOPPADDING', 'BOTTOMPADDING')])]

    pie = f"{r.codigo} · {r.imp_txt}" + (f' · {_pk_prov_corto(r.imp_proveedor)}' if r.imp_proveedor else '')

    class Numerado(Canvas):                            # "Página 1 de 3": el total se sabe recién al final
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._hojas = []

        def showPage(self):
            self._hojas.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            for h in self._hojas:
                self.__dict__.update(h)
                self.setFont('Helvetica', 7)
                self.setFillColor(colors.HexColor('#64748b'))
                self.drawString(28, 18, pie.translate(cambios)[:120])
                self.drawRightString(A4[0] - 28, 18, f'Página {self._pageNumber} de {len(self._hojas)}')
                super().showPage()
            super().save()
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=24, bottomMargin=34, title=f'{r.codigo} · Material no conforme · {r.imp_txt}', author=emp['nombre']).build(partes, canvasmaker=Numerado)
    if anexo and anexo.get('pdf'):
        from pypdf import PdfReader, PdfWriter
        todo, sale = PdfWriter(clone_from=PdfReader(buf)), io.BytesIO()
        todo.append(io.BytesIO(anexo['pdf']), import_outline=False)
        todo.write(sale)
        return sale.getvalue()
    return buf.getvalue()


@app.route('/inventario/no-conformes/<int:rid>/pdf')
@_nc_ruta
def nc_pdf(rid):
    r = NCReporte.query.get_or_404(rid)
    nombre = ' - '.join(x for x in (r.codigo, 'MATERIAL NO CONFORME', f'IMPORTACION {r.imp_numero}' if r.imp_numero else '', _pk_prov_corto(r.imp_proveedor)[:60]) if x)
    try:
        datos = _nc_pdf(r)
    except Exception:
        app.logger.exception('Material no conforme: no se pudo generar el PDF %s', r.codigo)
        return '<h3>No se pudo generar el PDF</h3><p>Vuelve atrás e intenta otra vez.</p>', 500
    return send_file(io.BytesIO(datos), mimetype='application/pdf', as_attachment=request.args.get('descargar') == '1',
                     download_name=re.sub(r'[\\/:*?"<>|]', '-', nombre) + '.pdf')
