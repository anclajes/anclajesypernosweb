# =====================================================================================
# v45 · STOCK POR PALETA (ver MAPA.md). Cada producto puede tener su stock repartido en paletas o bultos sueltos
# (StockPaleta); la suma de sus paletas es el stock del producto. Parte de lo CONTADO en la verificación por bulto
# (se crean solas la primera vez que se consultan) y desde ahí:
#   · Salida del inventario (formulario "Movimiento de Kardex"): es OBLIGATORIO decir de qué paleta(s) sale.
#   · Ingreso del inventario: se elige a qué paleta suma o se crea una nueva (N°, almacén y su importación: un PDF ya
#     subido o uno nuevo con Nº de importación, fecha de llegada y proveedor).
#   · Eliminar el movimiento devuelve lo que se sacó/sumó a cada paleta.
#   · "Paletas del producto" (/paletas/<emp>/<id>, Gerencia y Almacén): corregir cantidades, cerrar o agregar paletas
#     (no toca el stock ni el Kardex: es para que las paletas coincidan con lo físico).
#   · "Stock 0 con datos" (/inventario/stock0): productos en 0 que aún tienen paletas, marca de importación o PDF, y
#     paletas vacías; "Limpiar" quita esos datos (queda el historial).
# Las paletas se muestran en el inventario (celda Ubicación, "N paletas · total") y sus PDF en la etiqueta IMPORTACIÓN.
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS) después de modulos/verificacion/hojas.py.
# =====================================================================================
import json as _pal_json
from models import (VerifBulto, VerifDoc, VerifCampana, VerifImportacion, Product, ProductImportBolts,
                    ProductMovement, ProductMovementImportBolts)

PAL_ROLES = ('admin', 'almacen')                 # corrigen paletas y limpian los de stock 0
PAL_MAX_LISTA = 300


class StockPaleta(db.Model):
    """Una paleta (o bulto suelto) de UN producto con lo que tiene hoy. tipo PALETA: numero '18' o '2+3' (lote);
    SUELTO: numero = texto libre. doc = el packing list / importación de donde vino."""
    __tablename__ = 'stock_paleta'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    empresa = db.Column(db.String(12), nullable=False, index=True)
    product_id = db.Column(db.Integer, nullable=False, index=True)
    tipo = db.Column(db.String(10), nullable=False, default='PALETA')
    numero = db.Column(db.String(60))
    doc_id = db.Column(db.Integer, db.ForeignKey('verif_doc.id'), nullable=True)
    almacen = db.Column(db.String(100))
    cantidad = db.Column(db.Integer, nullable=False, default=0)
    activo = db.Column(db.Boolean, nullable=False, default=True, index=True)
    clave = db.Column(db.String(80), index=True)          # 'P:18|27' / 'B:33': para no duplicar desde la verificación
    origen = db.Column(db.String(200))                    # 'Verificación V-00033, V-00034' / 'Ingreso Kardex #123'
    creado_por = db.Column(db.String(100))
    fecha_creacion = db.Column(db.DateTime, default=hora_peru)
    fecha_actualizacion = db.Column(db.DateTime, default=hora_peru)
    doc = db.relationship('VerifDoc')

    @property
    def es_anterior(self):
        """Lo que ya había del producto antes de su primera paleta (v47.1): está en su ubicación de siempre, o suelto si no tenía."""
        return self.clave == 'ANTERIOR' and (self.numero or '') == 'STOCK ANTERIOR'

    @property
    def ref(self):
        if self.es_anterior:
            return 'Stock anterior' if self.almacen else 'Stock anterior (suelto)'
        if self.tipo == 'PALETA':
            nums = ' + '.join('#' + x.strip() for x in (self.numero or '').split('+') if x.strip()) or '#?'
            return f"{nums} ({self.doc.etiqueta_corta})" if self.doc else nums
        return ('Suelto ' + (self.numero or '')).strip()

    @property
    def lugar(self):
        return ' · '.join(x for x in [self.almacen, ('PALETA ' + self.ref) if self.tipo == 'PALETA' else self.ref] if x)


class MovPaleta(db.Model):
    """Historial de cada paleta: INICIO (desde la verificación), SALIDA / ENTRADA (con su movimiento del Kardex),
    REVERSION (se eliminó el movimiento), CORRECCION, VERIFICACION (recuento), CIERRE / LIMPIEZA, NUEVA."""
    __tablename__ = 'mov_paleta'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    paleta_id = db.Column(db.Integer, db.ForeignKey('stock_paleta.id'), nullable=False, index=True)
    empresa = db.Column(db.String(12), nullable=False)
    product_id = db.Column(db.Integer, nullable=False, index=True)
    movimiento_id = db.Column(db.Integer, nullable=True, index=True)      # id del movimiento del Kardex de esa empresa
    tipo = db.Column(db.String(20), nullable=False)
    cantidad = db.Column(db.Integer, nullable=False, default=0)            # con signo
    antes = db.Column(db.Integer)
    despues = db.Column(db.Integer)
    motivo = db.Column(db.String(250))
    usuario = db.Column(db.String(100))
    fecha = db.Column(db.DateTime, default=hora_peru)
    paleta = db.relationship('StockPaleta', backref=db.backref('movs', order_by='MovPaleta.id'))


class PalMapeo(db.Model):
    """Foto de cómo estaba el producto ANTES de limpiarlo o de cambiarle la ubicación desde sus paletas: ubicación,
    paletas (con cantidad, almacén e importación), PDF y marca IMPORTACIÓN. Para revisar lo que había."""
    __tablename__ = 'pal_mapeo'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    empresa = db.Column(db.String(12), nullable=False, index=True)
    product_id = db.Column(db.Integer, nullable=False, index=True)
    sku = db.Column(db.String(50))
    motivo = db.Column(db.String(250))
    datos = db.Column(db.Text)                 # JSON
    usuario = db.Column(db.String(100))
    fecha = db.Column(db.DateTime, default=hora_peru)

    @property
    def d(self):
        try:
            return _pal_json.loads(self.datos or '{}')
        except ValueError:
            return {}


_pal_listo = False


def _pal_asegurar():
    global _pal_listo
    if _pal_listo:
        return True
    try:
        if not _asegurar_verif():
            return False
        for modelo in (StockPaleta, MovPaleta, PalMapeo):
            modelo.__table__.create(bind=db.engine, checkfirst=True)
        _pal_listo = True
    except Exception:
        db.session.rollback()
        app.logger.exception("Paletas: no se pudieron crear las tablas")
    return _pal_listo


@app.before_request
def _pal_asegurar_al_inicio():
    # Las tablas se crean al empezar una petición (sin transacción abierta), no a mitad de un guardado.
    if not _pal_listo and session.get('user_id'):
        _pal_asegurar()


def _pal_emp(emp):
    return 'IMPORTBOLTS' if str(emp).upper() == 'IMPORTBOLTS' else 'ANCLAJES'


def _pal_producto(emp, pid):
    return db.session.get(ProductImportBolts if _pal_emp(emp) == 'IMPORTBOLTS' else Product, int(pid))


def _pal_quien():
    return session.get('nombre') or session.get('username') or 'Sistema'


def _pal_mov(p, delta, tipo, motivo, movimiento_id=None):
    antes = p.cantidad or 0
    p.cantidad = antes + delta
    p.fecha_actualizacion = hora_peru()
    db.session.add(MovPaleta(paleta=p, empresa=p.empresa, product_id=p.product_id, movimiento_id=movimiento_id, tipo=tipo,
                             cantidad=delta, antes=antes, despues=p.cantidad, motivo=(motivo or '')[:250], usuario=_pal_quien()))


def _pal_bultos(emp, pid):
    col = VerifBulto.product_importbolts_id if emp == 'IMPORTBOLTS' else VerifBulto.product_id
    return (VerifBulto.query.filter(VerifBulto.anulado.is_(False), VerifBulto.empresa == emp, col == int(pid))
            .order_by(VerifBulto.id).all())


def _pal_grupos(bultos):
    """Agrupa bultos por paleta física: {clave: {'tipo', 'numero', 'doc_id', 'almacen', 'cantidad', 'bultos': [...]}}."""
    res = {}
    for b in bultos:
        if b.tipo == 'PALETA' and b.paletas:
            clave = f"P:{'+'.join(b.paletas)}|{b.packing_doc_id or 0}"
            tipo, numero = 'PALETA', '+'.join(b.paletas)
        else:
            clave, tipo, numero = f"B:{b.id}", 'SUELTO', (b.ref_bulto or b.numero)
        g_ = res.setdefault(clave, {'tipo': tipo, 'numero': numero[:60], 'doc_id': b.packing_doc_id, 'cantidad': 0, 'bultos': [],
                                    'almacen': ((b.ubicacion or (b.campana.almacen if b.campana else '')) or '')[:100]})
        g_['cantidad'] += b.cantidad_total or 0
        g_['bultos'].append(b)
    return res


def _pal_iniciar(emp, pid):
    """La primera vez: crea las paletas del producto desde lo contado en la verificación. Devuelve cuántas creó."""
    emp = _pal_emp(emp)
    if StockPaleta.query.filter_by(empresa=emp, product_id=int(pid)).first():
        return 0
    n = 0
    for clave, gr in _pal_grupos(_pal_bultos(emp, pid)).items():
        p = StockPaleta(empresa=emp, product_id=int(pid), tipo=gr['tipo'], numero=gr['numero'], doc_id=gr['doc_id'],
                        almacen=gr['almacen'], cantidad=0, clave=clave, creado_por=_pal_quien(),
                        origen=('Verificación ' + ', '.join(b.numero for b in gr['bultos']))[:200])
        db.session.add(p)
        _pal_mov(p, gr['cantidad'], 'INICIO', 'Lo contado en la verificación (' + ', '.join(b.numero for b in gr['bultos']) + ')')
        n += 1
    if n:
        db.session.flush()
    return n


def _pal_lista(emp, pid, iniciar=True):
    emp = _pal_emp(emp)
    if not _pal_asegurar():
        return []
    if iniciar:
        _pal_iniciar(emp, pid)
    filas = StockPaleta.query.filter_by(empresa=emp, product_id=int(pid), activo=True).all()

    def orden(p):
        num = (p.numero or '').split('+')[0].strip()
        llegada = p.doc.fecha_llegada.toordinal() if p.doc and p.doc.fecha_llegada else 0
        return (0 if p.tipo == 'PALETA' else 1, llegada, int(num) if num.isdigit() else 9999, p.id)
    return sorted(filas, key=orden)


def _pal_ubic_txt(paletas):
    """'ALMACEN 2 · PALETAS #18 (02-09), #19 (02-09)' (+ ' + ' otro almacén / sueltos), como la verificación."""
    por_alm = {}
    anterior = next((p for p in paletas if p.es_anterior), None)       # v47.1: conserva su ubicación tal cual; sin ubicación, nada
    for p in paletas:
        if p.es_anterior:
            continue
        por_alm.setdefault(p.almacen or '', []).append(p)
    partes = [anterior.almacen] if anterior and anterior.almacen else []
    for alm, ps in por_alm.items():
        pal = [p.ref for p in ps if p.tipo == 'PALETA']
        sue = [p.ref.upper() for p in ps if p.tipo != 'PALETA']
        trozo = []
        if pal:
            trozo.append(('PALETAS ' if len(pal) > 1 else 'PALETA ') + ', '.join(pal))
        trozo += sue
        partes.append(' · '.join(x for x in [alm] + [', '.join(trozo)] if x))
    return ' + '.join(partes)[:200]


def _pal_resumen(emp, prod):
    pal = _pal_lista(emp, prod.id)
    total = sum(p.cantidad or 0 for p in pal)
    return {'paletas': [{'id': p.id, 'ref': p.ref, 'lugar': p.lugar, 'cantidad': p.cantidad or 0, 'tipo': p.tipo,
                         'numero': p.numero, 'almacen': p.almacen or '', 'doc': p.doc.info_corta if p.doc else '',
                         'doc_url': url_for('verif_doc', did=p.doc_id) if p.doc_id else ''} for p in pal],
            'total': total, 'stock': int(prod.stock_actual or 0), 'cuadra': total == int(prod.stock_actual or 0)}


def _pal_campana_ingresos():
    """Verificación "contenedor" donde quedan los PDF de importación subidos desde un ingreso del inventario."""
    nombre = 'Ingresos del inventario (PDF de importación)'
    c = VerifCampana.query.filter_by(nombre=nombre).first()
    if not c:
        c = VerifCampana(nombre=nombre, almacen='INVENTARIO', estado='CERRADA', creado_por_id=session.get('user_id'),
                         nota='Creada sola: guarda los packing list / PDF de importación adjuntados al registrar un ingreso.')
        db.session.add(c)
        db.session.flush()
    return c


def _pal_subir_doc(a, f):
    """Sube un PDF de importación desde la página de paletas. Devuelve (VerifDoc, error)."""
    if not a or not a.filename:
        return None, 'Adjunta el PDF de la importación.'
    ext = a.filename.rsplit('.', 1)[-1].lower() if '.' in a.filename else ''
    if ext not in VERIF_DOC_EXT:
        return None, f'"{a.filename}": formato no permitido (PDF, Excel o imagen).'
    numero_imp = ' '.join((f.get('numero_importacion') or '').split()).upper().lstrip('Nº°').strip()[:50]
    titulo = ' '.join((f.get('titulo') or '').split())[:150] or (f'Importación Nº {numero_imp}' if numero_imp else '')
    if len(titulo) < 3:
        return None, 'Del PDF escribe el Nº de importación o un nombre.'
    c = _pal_campana_ingresos()
    key = f"verificacion/{c.id}/docs/{uuid.uuid4().hex}.{ext}"
    s3_client.upload_fileobj(a, S3_BUCKET_NAME, key, ExtraArgs={'ContentType': VERIF_DOC_EXT[ext]})
    d = VerifDoc(campana_id=c.id, titulo=titulo, s3_key=key, mime=VERIF_DOC_EXT[ext], subido_por_id=session.get('user_id'),
                 nombre=secure_filename(a.filename) or f'documento.{ext}')
    _verif_doc_datos_form(d, {'proveedor': f.get('proveedor') or '', 'numero_importacion': numero_imp,
                              'fecha_llegada': f.get('fecha_llegada') or '', 'sugerir': '1'})
    db.session.add(d)
    db.session.flush()
    return d, None


def _pal_docs_para_elegir():
    try:
        return [{'id': d.id, 'txt': (d.info_corta + ((' · ' + d.titulo) if d.titulo and d.titulo not in d.info_corta else ''))[:160]}
                for d in VerifDoc.query.filter(VerifDoc.activo.is_(True))
                .order_by(VerifDoc.fecha_llegada.desc().nullslast(), VerifDoc.id.desc()).limit(80).all()]
    except Exception:
        db.session.rollback()
        return []


# ------------------------------------------------ API para el formulario "Movimiento de Kardex" ------------------------------------------------
@app.route('/api/paletas/<emp>/<int:pid>')
def api_paletas_producto(emp, pid):
    if session.get('user_id') is None:
        return {'ok': False}, 401
    emp = _pal_emp(emp)
    prod = _pal_producto(emp, pid)
    if not prod or not _pal_asegurar():
        return {'ok': False, 'paletas': []}
    res = _pal_resumen(emp, prod)
    db.session.commit()                                 # guarda las paletas creadas desde la verificación (si es la 1ª vez)
    res.update(ok=True, docs=_pal_docs_para_elegir(), puede_corregir=session.get('role') in PAL_ROLES,
               mapeos=PalMapeo.query.filter_by(empresa=emp, product_id=pid).count(),
               url_paletas=url_for('pal_producto', emp=emp, pid=pid))
    return res


def _pal_preparar(origen, prod_id, tipo_kardex, cantidad):
    """Valida lo de las paletas ANTES de tocar el stock (lo llama _preparar_extras_movimiento). Solo si el formulario
    trae la sección de paletas (pal_form=1). Devuelve (plan | None, error | None)."""
    f = request.form
    if f.get('pal_form') != '1' or not _pal_asegurar():
        return None, None
    emp = _pal_emp(origen)
    pal = {p.id: p for p in _pal_lista(emp, prod_id)}
    if tipo_kardex == 'SALIDA':
        if not pal:
            return None, None
        try:
            elegido = {int(k): int(v) for k, v in (_pal_json.loads(f.get('pal_salida') or '{}') or {}).items() if int(v or 0) > 0}
        except (ValueError, TypeError, AttributeError):
            return None, '⛔ Paletas: no se entendió de qué paleta sale. Vuelve a elegirla.'
        if not elegido:
            return None, '⛔ Este producto está en paletas: indica de qué paleta(s) sale la cantidad.'
        for k, v in elegido.items():
            if k not in pal:
                return None, '⛔ Una de las paletas elegidas ya no existe. Vuelve a abrir el movimiento.'
            if v > (pal[k].cantidad or 0):
                return None, f'⛔ La paleta {pal[k].ref} tiene {pal[k].cantidad or 0:,}: no puedes sacar {v:,} de ahí.'
        if sum(elegido.values()) != cantidad:
            return None, (f'⛔ Lo que sacas de las paletas ({sum(elegido.values()):,}) debe sumar la cantidad del movimiento '
                          f'({cantidad:,}).')
        return {'tipo': 'SALIDA', 'reparto': elegido}, None
    # ENTRADA
    try:
        d = _pal_json.loads(f.get('pal_ingreso') or '{}') or {}
    except ValueError:
        d = {}
    modo = d.get('modo') or 'ninguna'
    if modo == 'ninguna':
        if pal:
            return None, '⛔ Este producto está en paletas: elige a qué paleta suma el ingreso o crea una nueva.'
        return None, None
    if modo == 'existente':
        try:
            pid_ = int(d.get('id'))
        except (TypeError, ValueError):
            pid_ = None
        if pid_ not in pal:
            return None, '⛔ Elige a qué paleta suma el ingreso.'
        return {'tipo': 'ENTRADA', 'modo': 'existente', 'id': pid_}, None
    if modo != 'nueva':
        return None, '⛔ Paletas: opción no válida.'
    tipo = 'SUELTO' if d.get('tipo') == 'SUELTO' else 'PALETA'
    numero = ' '.join(str(d.get('numero') or '').split()).upper().lstrip('#')[:60]
    if tipo == 'PALETA':
        numero = '+'.join(x.strip().lstrip('#') for x in numero.replace(',', '+').split('+') if x.strip())
    if not numero:
        return None, ('⛔ Escribe el N° de la paleta nueva.' if tipo == 'PALETA' else '⛔ Escribe una referencia para el bulto suelto (dónde está).')
    almacen = ' '.join(str(d.get('almacen') or '').split()).upper()[:100]
    if not almacen:
        return None, '⛔ Escribe en qué almacén queda la paleta nueva.'
    plan = {'tipo': 'ENTRADA', 'modo': 'nueva', 'ptipo': tipo, 'numero': numero, 'almacen': almacen, 'doc': None}
    doc = str(d.get('doc') or '')
    if doc.isdigit():
        dd = db.session.get(VerifDoc, int(doc))
        if not dd or not dd.activo:
            return None, '⛔ El PDF de importación elegido ya no existe.'
        plan['doc'] = dd.id
    elif doc == 'nuevo':
        a = request.files.get('pal_doc')
        if not a or not a.filename:
            return None, '⛔ Adjunta el PDF de la importación nueva (o elige uno ya subido).'
        ext = a.filename.rsplit('.', 1)[-1].lower() if '.' in a.filename else ''
        if ext not in VERIF_DOC_EXT:
            return None, f'⛔ "{a.filename}": formato no permitido (PDF, Excel o imagen).'
        a.stream.seek(0, 2)
        tam = a.stream.tell()
        a.stream.seek(0)
        if tam > 20 * 1024 * 1024:
            return None, f'⛔ "{a.filename}" pesa más de 20 MB.'
        titulo = ' '.join(str(d.get('imp_titulo') or '').split())[:150]
        numero_imp = ' '.join(str(d.get('imp_numero') or '').split()).upper().lstrip('Nº°').strip()[:50]
        if not numero_imp and len(titulo) < 3:
            return None, '⛔ Del PDF nuevo escribe al menos el Nº de importación o un nombre.'
        plan['doc_nuevo'] = {'archivo': a, 'ext': ext, 'titulo': titulo or f'Importación Nº {numero_imp}',
                             'numero_importacion': numero_imp, 'fecha_llegada': str(d.get('imp_fecha') or ''),
                             'proveedor': str(d.get('imp_proveedor') or '')}
    clave_dup = f"P:{numero}|{plan['doc'] or 0}" if tipo == 'PALETA' else None
    if clave_dup and plan['doc'] and any(p.clave == clave_dup for p in pal.values()):
        return None, f'⛔ Ya existe la paleta #{numero} de esa importación: elígela en "Suma a una paleta".'
    return plan, None


def _pal_aplicar(origen, mov, plan, claves):
    """Después de crear el movimiento (con flush): descuenta / suma en las paletas y deja su historial."""
    if not plan:
        return
    emp = _pal_emp(origen)
    avisos = []
    if plan['tipo'] == 'SALIDA':
        for k, v in plan['reparto'].items():
            p = db.session.get(StockPaleta, k)
            _pal_mov(p, -v, 'SALIDA', f"{mov.motivo or 'Salida'} · Kardex #{mov.id}", movimiento_id=mov.id)
            if (p.cantidad or 0) == 0:
                avisos.append(f"la paleta {p.ref} quedó vacía")
    elif plan['modo'] == 'existente':
        p = db.session.get(StockPaleta, plan['id'])
        _pal_mov(p, mov.cantidad, 'ENTRADA', f"{mov.motivo or 'Ingreso'} · Kardex #{mov.id}", movimiento_id=mov.id)
    else:
        _pal_stock_anterior(emp, _pal_producto(emp, mov.product_id), mov.stock_anterior)      # v47
        doc_id = plan['doc']
        if plan.get('doc_nuevo'):
            dn = plan['doc_nuevo']
            c = _pal_campana_ingresos()
            key = f"verificacion/{c.id}/docs/{uuid.uuid4().hex}.{dn['ext']}"
            s3_client.upload_fileobj(dn['archivo'], S3_BUCKET_NAME, key, ExtraArgs={'ContentType': VERIF_DOC_EXT[dn['ext']]})
            claves.append(key)
            d = VerifDoc(campana_id=c.id, titulo=dn['titulo'][:150], s3_key=key, mime=VERIF_DOC_EXT[dn['ext']],
                         nombre=secure_filename(dn['archivo'].filename) or f"documento.{dn['ext']}", subido_por_id=session.get('user_id'))
            _verif_doc_datos_form(d, {'proveedor': dn['proveedor'], 'numero_importacion': dn['numero_importacion'],
                                      'fecha_llegada': dn['fecha_llegada'], 'sugerir': '1'})
            db.session.add(d)
            db.session.flush()
            doc_id = d.id
        p = StockPaleta(empresa=emp, product_id=mov.product_id, tipo=plan['ptipo'], numero=plan['numero'], doc_id=doc_id,
                        almacen=plan['almacen'], cantidad=0, creado_por=_pal_quien(), origen=f"Ingreso Kardex #{mov.id}",
                        clave=(f"P:{plan['numero']}|{doc_id or 0}" if plan['ptipo'] == 'PALETA' else f"N:{mov.id}"))
        db.session.add(p)
        _pal_mov(p, mov.cantidad, 'NUEVA', f"Paleta nueva con el ingreso · {mov.motivo or ''} · Kardex #{mov.id}", movimiento_id=mov.id)
        if doc_id and not VerifImportacion.query.filter_by(empresa=emp, product_id=mov.product_id).first():
            prod = _pal_producto(emp, mov.product_id)
            db.session.add(VerifImportacion(empresa=emp, product_id=mov.product_id, sku=prod.sku if prod else None,
                                            marcado_por_id=session.get('user_id')))
        db.session.flush()
        prod = _pal_producto(emp, mov.product_id)
        if prod:
            prod.ubicacion = _pal_ubic_txt(_pal_lista(emp, prod.id, iniciar=False)) or prod.ubicacion
    prod = _pal_producto(emp, mov.product_id)
    if prod and (prod.stock_actual or 0) == 0:
        avisos.append(f"{prod.sku} quedó con stock 0: revisa sus paletas, importación y ubicación en «Stock 0 con datos»")
    if avisos:
        flash('⚠️ ' + '; '.join(avisos) + '.', 'warning')


def _pal_revertir_mov(origen, movimiento_id):
    """Al eliminar un movimiento del Kardex: devuelve a cada paleta lo que ese movimiento le sacó o sumó."""
    if not _pal_asegurar():
        return 0
    emp = _pal_emp(origen)
    filas = MovPaleta.query.filter(MovPaleta.empresa == emp, MovPaleta.movimiento_id == movimiento_id,
                                   MovPaleta.tipo.in_(('SALIDA', 'ENTRADA', 'NUEVA'))).all()
    for mp in filas:
        _pal_mov(mp.paleta, -mp.cantidad, 'REVERSION', f"Se eliminó el movimiento del Kardex #{movimiento_id}")
        mp.movimiento_id = None
    if '_pk_revertir' in globals():              # v47: vuelven a quedar pendientes en el packing de la OC
        _pk_revertir(emp, movimiento_id)
    return len(filas)


def _pal_stock_anterior(emp, prod, stock_antes):
    """v47 · El producto tenía stock pero ninguna paleta y ahora entra una: lo que ya había queda como bulto suelto "STOCK
    ANTERIOR" en la ubicación que tenía registrada (sin ubicación = suelto, con la ubicación vacía). Así la suma de paletas sigue siendo el stock y se distingue lo nuevo de lo viejo."""
    if (stock_antes or 0) <= 0 or StockPaleta.query.filter_by(empresa=emp, product_id=prod.id, activo=True).first():
        return None
    p = StockPaleta(empresa=emp, product_id=prod.id, tipo='SUELTO', numero='STOCK ANTERIOR', almacen=' '.join((prod.ubicacion or '').split())[:100] or None,
                    cantidad=0, creado_por=_pal_quien(), origen='Lo que había antes de la primera paleta', clave='ANTERIOR')
    db.session.add(p)
    _pal_mov(p, int(stock_antes), 'INICIO', 'Stock que ya había, sin paleta')
    db.session.flush()
    return p


def _pal_desde_verificacion(emp, pid, campana_id):
    """Recuento: al actualizar el inventario desde una verificación, las paletas contadas en ella quedan con lo contado."""
    if not _pal_asegurar():
        return 0
    emp = _pal_emp(emp)
    if _pal_iniciar(emp, pid):
        return 1
    n = 0
    existentes = {p.clave: p for p in StockPaleta.query.filter_by(empresa=emp, product_id=int(pid)).all() if p.clave}
    for clave, gr in _pal_grupos(_pal_bultos(emp, pid)).items():
        if not any(b.campana_id == campana_id for b in gr['bultos']):
            continue
        nums = ', '.join(b.numero for b in gr['bultos'])
        p = existentes.get(clave)
        if not p:
            p = StockPaleta(empresa=emp, product_id=int(pid), tipo=gr['tipo'], numero=gr['numero'], doc_id=gr['doc_id'],
                            almacen=gr['almacen'], cantidad=0, clave=clave, creado_por=_pal_quien(), origen=('Verificación ' + nums)[:200])
            db.session.add(p)
        p.activo = True
        if (p.cantidad or 0) != gr['cantidad'] or not p.id:
            _pal_mov(p, gr['cantidad'] - (p.cantidad or 0), 'VERIFICACION', f"Recuento en la verificación ({nums})")
            n += 1
    return n


# ------------------------------------------------ inventario: paletas en vivo y sus PDF ------------------------------------------------
def _pal_mapa():
    """{(empresa, product_id): {'activas': [StockPaleta], 'tiene': True}} de toda la página (una consulta, en g)."""
    if 'pal_mapa' not in g:
        res = {}
        try:
            if _pal_asegurar():
                for p in StockPaleta.query.all():
                    it = res.setdefault((p.empresa, p.product_id), {'activas': [], 'todas': []})
                    it['todas'].append(p)
                    if p.activo:
                        it['activas'].append(p)
        except Exception:
            db.session.rollback()
        g.pal_mapa = res
    return g.pal_mapa


PAL_TIPOS_ENTRO = ('INICIO', 'NUEVA', 'ENTRADA')


def _pal_entro_mapa():
    """v47 · {paleta_id: cuánto ENTRÓ a esa paleta} (contado al inicio + ingresos − ingresos eliminados). Una consulta, en g."""
    if 'pal_entro' not in g:
        try:
            g.pal_entro = {k: int(v or 0) for k, v in db.session.query(MovPaleta.paleta_id, db.func.sum(MovPaleta.cantidad)).filter(
                db.or_(MovPaleta.tipo.in_(PAL_TIPOS_ENTRO), db.and_(MovPaleta.tipo == 'REVERSION', MovPaleta.cantidad < 0)))
                .group_by(MovPaleta.paleta_id).all()}
        except Exception:
            db.session.rollback()
            g.pal_entro = {}
    return g.pal_entro


def _pal_por_importacion(emp, pid):
    """v47 · [{'doc', 'txt', 'tag', 'entro', 'queda', 'refs', 'contado', 'ocs'}]: cuánto entró y cuánto queda del producto por cada
    importación (lo que no tiene importación, al final)."""
    it = _pal_mapa().get((_pal_emp(emp), int(pid)))
    if not it:
        return []
    entro, res = _pal_entro_mapa(), {}
    for p in it['todas']:
        r = res.setdefault(p.doc_id or 0, {'doc': p.doc, 'entro': 0, 'queda': 0, 'refs': [], 'contado': False, 'ocs': []})
        r['entro'] += entro.get(p.id, 0)
        if p.activo:
            r['queda'] += p.cantidad or 0
            r['refs'].append(p.ref.split(' (')[0])
        r['contado'] = r['contado'] or (p.origen or '').startswith('Verificación')
        oc = (p.origen or '').split(' · entrega')[0] if ' · entrega' in (p.origen or '') else None
        if oc and oc not in r['ocs']:
            r['ocs'].append(oc)
    lista = []
    for r in res.values():
        d = r['doc']
        r['txt'] = d.info_corta if d else 'Sin importación'
        r['tag'] = (('Nº ' + d.numero_importacion + ' ') if d.numero_importacion else '') + (f"({d.fecha_llegada.strftime('%d-%m')})" if d.fecha_llegada else '') if d else 'sin imp.'
        r['tag'] = r['tag'].strip() or (d.etiqueta_corta if d else '')
        if r['entro'] or r['queda']:
            lista.append(r)
    return sorted(lista, key=lambda r: (0 if r['doc'] else 1, r['doc'].fecha_llegada.toordinal() if r['doc'] and r['doc'].fecha_llegada else 0))


def _pal_vivo(emp, pid):
    """Para verif_paletas_producto: las paletas en vivo del producto (None si nunca tuvo paletas registradas)."""
    it = _pal_mapa().get((_pal_emp(emp), int(pid)))
    if it is None:
        return None
    pal = sorted(it['activas'], key=lambda p: (0 if p.tipo == 'PALETA' else 1,
                                               p.doc.fecha_llegada.toordinal() if p.doc and p.doc.fecha_llegada else 0, p.id))
    total = sum(p.cantidad or 0 for p in pal)
    prod = _pal_producto(emp, pid)
    stock = int(prod.stock_actual or 0) if prod else total
    return {'paletas': [{'ref': p.ref + (f' · {p.almacen}' if p.es_anterior and p.almacen else ''), 'cantidad': p.cantidad or 0, 'bultos': [p.almacen or '']} for p in pal],
            'total': total, 'etiqueta': 'stock por paleta' + ('' if total == stock else f' · ⚠ suman {total:,} y el stock es {stock:,}'),
            'por_imp': [{'tag': r['tag'], 'txt': r['txt'], 'entro': r['entro'], 'queda': r['queda']}
                        for r in _pal_por_importacion(emp, pid)] if any(p.doc_id for p in pal) else [],
            'fecha': '', 'mov': None, 'vivo': True, 'url': url_for('pal_producto', emp=_pal_emp(emp), pid=int(pid))}


def _pal_docs_producto(emp, pid):
    """Los PDF de las paletas activas del producto (None si nunca tuvo paletas: se usan los de la verificación)."""
    it = _pal_mapa().get((_pal_emp(emp), int(pid)))
    if it is None:
        return None
    docs = []
    for p in it['activas']:
        if p.doc and p.doc.activo and p.doc not in docs:
            docs.append(p.doc)
    return sorted(docs, key=lambda d: (d.fecha_llegada.toordinal() if d.fecha_llegada else 0, d.id), reverse=True)


# ------------------------------------------------ Paletas del producto (corregir / cerrar / agregar) ------------------------------------------------
@app.route('/paletas/<emp>/<int:pid>', methods=['GET', 'POST'])
def pal_producto(emp, pid):
    if session.get('role') not in PAL_ROLES:
        return "Acceso denegado", 403
    emp = _pal_emp(emp)
    prod = _pal_producto(emp, pid)
    if not prod or not _pal_asegurar():
        flash('El producto no existe.', 'error')
        return redirect(url_for('inventario'))
    destino = url_for('pal_producto', emp=emp, pid=pid, volver=request.args.get('volver') or None)
    if request.method == 'POST':
        f = request.form
        accion = f.get('accion')
        motivo = ' '.join((f.get('motivo') or '').split())[:200]
        try:
            if accion == 'corregir':
                if len(motivo) < 4:
                    flash('Escribe por qué corriges las paletas (ej. "recuento físico", "salida que no se descontó").', 'error')
                    return redirect(destino)
                n = 0
                for p in _pal_lista(emp, pid):
                    v = (f.get(f'cant_{p.id}') or '').replace(',', '').strip()
                    if v.isdigit() and int(v) != (p.cantidad or 0):
                        _pal_mov(p, int(v) - (p.cantidad or 0), 'CORRECCION', motivo)
                        n += 1
                flash(f'✅ {n} paleta(s) corregida(s). El stock y el Kardex no cambian.' if n else 'No cambiaste ninguna cantidad.',
                      'success' if n else 'info')
            elif accion == 'cerrar':
                p = db.session.get(StockPaleta, int(f.get('id') or 0))
                if not p or p.empresa != emp or p.product_id != pid:
                    flash('La paleta no existe.', 'error')
                    return redirect(destino)
                if p.cantidad:
                    _pal_mov(p, -(p.cantidad or 0), 'CIERRE', motivo or 'Se cerró la paleta')
                else:
                    db.session.add(MovPaleta(paleta=p, empresa=emp, product_id=pid, tipo='CIERRE', cantidad=0, antes=0, despues=0,
                                             motivo=motivo or 'Paleta vacía: se cerró', usuario=_pal_quien()))
                p.activo = False
                if f.get('ubic') == '1':
                    prod.ubicacion = _pal_ubic_txt([x for x in _pal_lista(emp, pid, iniciar=False) if x.id != p.id]) or prod.ubicacion
                flash(f'✅ Paleta {p.ref} cerrada.', 'success')
            elif accion == 'nueva':
                tipo = 'SUELTO' if f.get('tipo') == 'SUELTO' else 'PALETA'
                numero = ' '.join((f.get('numero') or '').split()).upper().lstrip('#')[:60]
                if tipo == 'PALETA':
                    numero = '+'.join(x.strip().lstrip('#') for x in numero.replace(',', '+').split('+') if x.strip())
                almacen = ' '.join((f.get('almacen') or '').split()).upper()[:100]
                cant = (f.get('cantidad') or '').replace(',', '').strip()
                doc = f.get('doc') or ''
                if not numero or not almacen or not cant.isdigit():
                    flash('Para agregar una paleta escribe su N° (o referencia), el almacén y la cantidad.', 'error')
                    return redirect(destino)
                if doc == 'nuevo':                       # PDF de importación nuevo (queda en "Ingresos del inventario")
                    d, err = _pal_subir_doc(request.files.get('pal_doc'), f)
                    if err:
                        flash(err, 'error')
                        return redirect(destino)
                    doc = str(d.id)
                p = StockPaleta(empresa=emp, product_id=pid, tipo=tipo, numero=numero, almacen=almacen, cantidad=0,
                                doc_id=int(doc) if doc.isdigit() else None, creado_por=_pal_quien(), origen='Agregada a mano')
                p.clave = f"P:{numero}|{p.doc_id or 0}" if tipo == 'PALETA' else None
                db.session.add(p)
                _pal_mov(p, int(cant), 'NUEVA', motivo or 'Agregada a mano (sin movimiento del Kardex)')
                flash(f'✅ Paleta {p.ref} agregada con {int(cant):,}. El stock y el Kardex no cambian.', 'success')
            elif accion == 'editar':
                p = db.session.get(StockPaleta, int(f.get('id') or 0))
                if not p or p.empresa != emp or p.product_id != pid:
                    flash('La paleta no existe.', 'error')
                    return redirect(destino)
                antes = f"{p.ref} · {p.almacen or ''}"
                numero = ' '.join((f.get('numero') or '').split()).upper().lstrip('#')[:60]
                if p.tipo == 'PALETA':
                    numero = '+'.join(x.strip().lstrip('#') for x in numero.replace(',', '+').split('+') if x.strip())
                almacen = ' '.join((f.get('almacen') or '').split()).upper()[:100]
                doc = f.get('doc') or ''
                if not numero or not almacen:
                    flash('La paleta necesita N° (o referencia) y almacén.', 'error')
                    return redirect(destino)
                p.numero, p.almacen = numero, almacen
                p.doc_id = int(doc) if doc.isdigit() else None
                if p.tipo == 'PALETA':
                    p.clave = f"P:{numero}|{p.doc_id or 0}"
                db.session.flush()
                db.session.add(MovPaleta(paleta=p, empresa=emp, product_id=pid, tipo='EDICION', cantidad=0, antes=p.cantidad,
                                         despues=p.cantidad, motivo=f"{antes} → {p.ref} · {p.almacen}", usuario=_pal_quien()))
                flash(f'✅ Paleta actualizada: {p.ref} · {p.almacen}.', 'success')
            elif accion == 'ubicacion':
                _pal_mapeo(emp, prod, 'Antes de cambiar la ubicación por la de sus paletas')
                prod.ubicacion = _pal_ubic_txt(_pal_lista(emp, pid, iniciar=False))
                flash(f'✅ Ubicación del producto: {prod.ubicacion or "(vacía)"}', 'success')
            registrar_log(f"Paletas de {prod.sku} ({emp}): {accion}{(' · ' + motivo) if motivo else ''}", 'bi-boxes', 'text-primary')
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            app.logger.exception("Paletas: error")
            flash(f'No se pudo guardar: {e}', 'error')
        return redirect(destino)
    pal = _pal_lista(emp, pid)
    db.session.commit()
    ids = [p.id for p in StockPaleta.query.filter_by(empresa=emp, product_id=pid).all()]
    hist = (MovPaleta.query.filter(MovPaleta.paleta_id.in_(ids)).order_by(MovPaleta.id.desc()).limit(80).all()) if ids else []
    mapeos = PalMapeo.query.filter_by(empresa=emp, product_id=pid).order_by(PalMapeo.id.desc()).limit(20).all()
    return render_template('paletas_producto.html', emp=emp, prod=prod, pal=pal, total=sum(p.cantidad or 0 for p in pal),
                           hist=hist, docs=_pal_docs_para_elegir(), ubic_sugerida=_pal_ubic_txt(pal), mapeos=mapeos,
                           por_imp=_pal_por_importacion(emp, pid),
                           volver=request.args.get('volver') or '')


# ------------------------------------------------ Stock 0 con datos ------------------------------------------------
def _pal_stock0(emp, q=''):
    """Productos con stock 0 que aún tienen paletas, marca de importación o PDF; y paletas vacías de productos con stock."""
    P = ProductImportBolts if emp == 'IMPORTBOLTS' else Product
    mapa = _pal_mapa()
    marcas = {m.product_id for m in VerifImportacion.query.filter_by(empresa=emp).all()}
    con_bultos = {k[1] for k in _verif_bultos_por_producto().keys() if k[0] == emp}
    con_pal = {k[1] for k, v in mapa.items() if k[0] == emp and v['activas']}
    nunca_pal = con_bultos - {k[1] for k in mapa.keys() if k[0] == emp}      # con verificación pero sin paletas registradas
    ids = marcas | con_pal | nunca_pal
    cero, vacias = [], []
    if ids:
        qry = P.query.filter(P.id.in_(ids))
        if q:
            like = f"%{q}%"
            qry = qry.filter(db.or_(P.sku.ilike(like), P.nombre.ilike(like)))
        for p in qry.order_by(P.sku).limit(PAL_MAX_LISTA * 3).all():
            activas = (mapa.get((emp, p.id)) or {}).get('activas', []) if p.id not in nunca_pal else None
            if (p.stock_actual or 0) <= 0:
                info = verif_importacion_info(emp, p.id)
                cero.append({'p': p, 'emp': emp, 'paletas': activas, 'marca': p.id in marcas, 'imp': info,
                             'bultos': p.id in nunca_pal})
            elif activas:
                for x in activas:
                    if (x.cantidad or 0) == 0:
                        vacias.append({'p': p, 'emp': emp, 'pal': x})
    return cero[:PAL_MAX_LISTA], vacias[:PAL_MAX_LISTA]


def _pal_mapeo(emp, prod, motivo):
    """Guarda cómo está hoy el producto (antes de limpiarlo o cambiarlo)."""
    pal = StockPaleta.query.filter_by(empresa=emp, product_id=prod.id, activo=True).all()
    docs = {}
    for x in pal:
        if x.doc:
            docs[x.doc.id] = x.doc
    if not pal:
        for b in _pal_bultos(emp, prod.id):
            if b.packing_doc:
                docs[b.packing_doc.id] = b.packing_doc
    datos = {'stock': int(prod.stock_actual or 0), 'ubicacion': prod.ubicacion or '',
             'marca': bool(VerifImportacion.query.filter_by(empresa=emp, product_id=prod.id).first()),
             'paletas': [{'ref': x.ref, 'almacen': x.almacen or '', 'cantidad': x.cantidad or 0,
                          'doc': x.doc.info_corta if x.doc else ''} for x in pal],
             'bultos': [{'numero': b.numero, 'lugar': b.lugar_txt, 'cantidad': b.cantidad_total or 0}
                        for b in _pal_bultos(emp, prod.id)][:40],
             'docs': [{'id': d.id, 'txt': d.info_corta, 'titulo': d.titulo or d.nombre or ''} for d in docs.values()]}
    db.session.add(PalMapeo(empresa=emp, product_id=prod.id, sku=prod.sku, motivo=(motivo or '')[:250],
                            datos=_pal_json.dumps(datos, ensure_ascii=False), usuario=_pal_quien()))


def _pal_limpiar(emp, p, quitar_ubic=True, quitar_marca=True, cerrar=True):
    _pal_mapeo(emp, p, 'Antes de limpiar (stock 0 con datos)')
    hechos = []
    if cerrar:
        _pal_iniciar(emp, p.id)
        for x in StockPaleta.query.filter_by(empresa=emp, product_id=p.id, activo=True).all():
            if x.cantidad:
                _pal_mov(x, -(x.cantidad or 0), 'LIMPIEZA', 'Stock 0: se limpió el producto')
            else:
                db.session.add(MovPaleta(paleta=x, empresa=emp, product_id=p.id, tipo='LIMPIEZA', cantidad=0, antes=0, despues=0,
                                         motivo='Stock 0: se limpió el producto', usuario=_pal_quien()))
            x.activo = False
            hechos.append('paleta ' + x.ref)
    if quitar_marca:
        for m in VerifImportacion.query.filter_by(empresa=emp, product_id=p.id).all():
            db.session.delete(m)
            hechos.append('marca de importación')
    if quitar_ubic and p.ubicacion:
        hechos.append(f'ubicación «{p.ubicacion}»')
        p.ubicacion = ''
    return hechos


@app.route('/inventario/stock0', methods=['GET', 'POST'])
def pal_stock0():
    if session.get('role') not in PAL_ROLES:
        return "Acceso denegado", 403
    if not _pal_asegurar():
        return "No disponible", 500
    if request.method == 'POST':
        f = request.form
        volver = f.get('volver') or url_for('pal_stock0')
        try:
            n, detalle = 0, []
            if f.get('accion') == 'cerrar_vacias':
                for k in f.getlist('pal'):
                    x = db.session.get(StockPaleta, int(k)) if k.isdigit() else None
                    if x and x.activo and not x.cantidad:
                        db.session.add(MovPaleta(paleta=x, empresa=x.empresa, product_id=x.product_id, tipo='CIERRE', cantidad=0,
                                                 antes=0, despues=0, motivo='Paleta vacía: se cerró', usuario=_pal_quien()))
                        x.activo = False
                        if f.get('ubic') == '1':
                            prod = _pal_producto(x.empresa, x.product_id)
                            if prod:
                                db.session.flush()
                                prod.ubicacion = _pal_ubic_txt(_pal_lista(x.empresa, prod.id, iniciar=False)) or prod.ubicacion
                        n += 1
                        detalle.append(x.ref)
                msg = f'✅ {n} paleta(s) vacía(s) cerrada(s).'
            else:
                for k in f.getlist('item'):
                    emp, _, pid = k.partition(':')
                    if not pid.isdigit():
                        continue
                    emp = _pal_emp(emp)
                    p = _pal_producto(emp, int(pid))
                    if not p or (p.stock_actual or 0) > 0:
                        continue
                    h = _pal_limpiar(emp, p, f.get('ubic') == '1', f.get('marca') == '1', f.get('cerrar') == '1')
                    if h:
                        n += 1
                        detalle.append(f"{p.sku}: " + ', '.join(h))
                msg = f'✅ {n} producto(s) limpiado(s). Queda el historial de sus paletas y de la verificación.'
            if n:
                registrar_log("Stock 0 con datos: " + ' | '.join(detalle)[:240], 'bi-eraser', 'text-warning')
            db.session.commit()
            flash(msg if n else 'No había nada que limpiar en lo marcado.', 'success' if n else 'info')
        except Exception as e:
            db.session.rollback()
            app.logger.exception("Stock 0: error al limpiar")
            flash(f'No se pudo limpiar: {e}', 'error')
        return redirect(volver)
    emp = request.args.get('empresa', 'AMBOS')
    q = (request.args.get('q') or '').strip()
    cero, vacias = [], []
    for e in (['ANCLAJES', 'IMPORTBOLTS'] if emp not in ('ANCLAJES', 'IMPORTBOLTS') else [emp]):
        c_, v_ = _pal_stock0(e, q)
        cero += c_
        vacias += v_
    return render_template('paletas_stock0.html', cero=cero, vacias=vacias, empresa=emp, q=q)


def pal_stock0_n():
    """Cuántos productos en 0 con datos (para el botón del inventario)."""
    if 'pal_s0' not in g:
        try:
            g.pal_s0 = sum(len(_pal_stock0(e)[0]) for e in ('ANCLAJES', 'IMPORTBOLTS')) if session.get('role') in PAL_ROLES else 0
        except Exception:
            db.session.rollback()
            g.pal_s0 = 0
    return g.pal_s0


app.add_template_global(pal_stock0_n, 'pal_stock0_n')
