# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v47 · PACKING Y PALETAS DE UNA ORDEN DE COMPRA (ver MAPA.md)
# Cada OC para el inventario puede llevar uno o más PACKING (normalmente uno; otro si parte del pedido llegó en otra
# importación): Nº de importación, fecha de llegada, proveedor, PDF (nuevo o uno ya cargado en la verificación) y sus
# PALETAS / CAJAS O BULTOS SUELTOS: qué ítems trae cada una, cajas, piezas por caja y total. Una paleta puede traer varias
# medidas y una medida puede venir en varias paletas.
#   · Se llena al crear la OC o cuando llega (Logística, Gerencia o Almacén). No pasa por la aprobación de Gerencia.
#   · Al INGRESAR la entrega al Kardex se marcan las paletas que llegaron (deben sumar lo que entra): se crean en el stock
#     por paleta (StockPaleta, verificacion/paletas.py) con su importación. Lo ingresado queda bloqueado en el packing.
#   · Si ese movimiento se elimina o se revierte, sus paletas vuelven a quedar pendientes en el packing.
#   · Hoja A4 por paleta: la misma de la verificación (hojas.py), antes o después del ingreso.
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS), DESPUÉS de verificacion/paletas.py.
# =====================================================================================
from types import SimpleNamespace as _PkNS

PK_ROLES_EDITAN = ('admin', 'logistica', 'almacen')
PK_MAX_FILAS = 600
PK_LIMITE_BYTES = 25 * 1024 * 1024


class OCPacking(db.Model):
    """Una importación / embarque de la OC. doc = VerifDoc (Nº, llegada, proveedor y PDF): es lo que identifica a la paleta
    en todo el sistema ("#3 (28-12)"). El PDF puede faltar todavía (VerifDoc con s3_key vacío)."""
    __tablename__ = 'oc_packing'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    orden_id = db.Column(db.Integer, db.ForeignKey('orden_compra.id'), nullable=False, index=True)
    doc_id = db.Column(db.Integer, db.ForeignKey('verif_doc.id'), nullable=True)
    almacen = db.Column(db.String(100))
    creado_por = db.Column(db.String(100))
    fecha_creacion = db.Column(db.DateTime, default=hora_peru)
    actualizado_por = db.Column(db.String(100))
    fecha_actualizacion = db.Column(db.DateTime)
    impreso_en = db.Column(db.DateTime)
    doc = db.relationship('VerifDoc')
    filas = db.relationship('OCPackingFila', backref='packing', cascade='all, delete-orphan', order_by='OCPackingFila.id')


class OCPackingFila(db.Model):
    """UN ítem de la OC dentro de UNA paleta (o bulto suelto). item_id sin FK: al re-editar la OC sus ítems se crean de nuevo
    (_pk_reenlazar los vuelve a unir por código / descripción)."""
    __tablename__ = 'oc_packing_fila'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    packing_id = db.Column(db.Integer, db.ForeignKey('oc_packing.id'), nullable=False, index=True)
    item_id = db.Column(db.Integer, nullable=False, index=True)
    item_num = db.Column(db.Integer)
    item_codigo = db.Column(db.String(60))
    item_desc = db.Column(db.String(400))
    tipo = db.Column(db.String(10), nullable=False, default='PALETA')      # PALETA / SUELTO
    numero = db.Column(db.String(60), nullable=False)                      # '18' · '2+3' (lote) · texto si es suelto
    almacen = db.Column(db.String(100))
    cajas = db.Column(db.Integer)
    por_caja = db.Column(db.Integer)
    saldo = db.Column(db.String(120))                                      # cajas con otra cantidad: '1x60+2x35' (v47.4)
    cantidad = db.Column(db.Integer, nullable=False)
    # ingreso al Kardex
    origen_mov = db.Column(db.String(12))
    mov_id = db.Column(db.Integer, index=True)
    paleta_id = db.Column(db.Integer, index=True)                          # StockPaleta
    fecha_ingreso = db.Column(db.DateTime)

    @property
    def nombre(self):
        if self.tipo == 'PALETA':
            return ' + '.join('#' + x for x in (self.numero or '').split('+') if x)
        return 'Suelto ' + (self.numero or '')

    @property
    def saldos(self):
        """Cajas menores o con saldo: [(cajas, piezas por caja), ...]."""
        return [tuple(int(y) for y in x.split('x')) for x in (self.saldo or '').split('+') if x]

    @property
    def total_cajas(self):
        return (self.cajas or 0) + sum(c for c, _p in self.saldos)

    @property
    def cajas_txt(self):
        """39 cajas x 100 + 1 caja x 60"""
        partes = ([(self.cajas, self.por_caja)] if self.cajas and self.por_caja else []) + self.saldos
        return ' + '.join(f"{c:,} caja{'s' if c != 1 else ''} x {p:,}" for c, p in partes)


_pk_listo = False


def _pk_asegurar():
    global _pk_listo
    if _pk_listo:
        return True
    try:
        if not _pal_asegurar():
            return False
        for modelo in (OCPacking, OCPackingFila):
            modelo.__table__.create(bind=db.engine, checkfirst=True)
        _agregar_columnas_si_faltan('oc_packing_fila', [('saldo', 'VARCHAR(120)')])
        _pk_listo = True
    except Exception:
        db.session.rollback()
        app.logger.exception("Packing de OC: no se pudieron crear las tablas")
    return _pk_listo


@app.before_request
def _pk_asegurar_al_inicio():
    if not _pk_listo and session.get('user_id'):
        _pk_asegurar()


# ------------------------------------------------------------------ datos
def _pk_aplica(orden):
    """Packing solo en compras que van al inventario (no servicios, insumos, uso directo ni tema contable)."""
    return bool(orden) and orden.tipo == 'OC' and orden.destino == 'GENERAL' and not orden.es_contable


def _pk_txt(v):
    return ' '.join((v or '').split()).strip().upper()


def _pk_reenlazar(orden, packings):
    """Al editar la OC sus ítems se borran y se crean de nuevo: cada fila se une al ítem equivalente. Devuelve las que ya no
    tienen ítem en la orden."""
    items = {i.id: i for i in orden.items}
    sueltas = []

    def igual(f, i):
        return (_pk_txt(f.item_codigo) and _pk_txt(f.item_codigo) == _pk_txt(i.codigo)) or _pk_txt(f.item_desc) == _pk_txt(i.descripcion)
    for pk in packings:
        for f in pk.filas:
            i = items.get(f.item_id)
            if i is None or not igual(f, i):
                candidatos = [x for x in orden.items if igual(f, x)]
                i = (next((x for x in candidatos if x.item == f.item_num), None) or (candidatos[0] if candidatos else None)
                     or (i if i is not None else None))
                if i is None:
                    sueltas.append(f)
                    continue
            if (f.item_id, f.item_num, f.item_codigo, f.item_desc) != (i.id, i.item, i.codigo, i.descripcion):
                f.item_id, f.item_num, f.item_codigo, f.item_desc = i.id, i.item, i.codigo, i.descripcion
    return sueltas


def _pk_de(orden):
    """Packings de la orden (con sus filas ya unidas a los ítems de hoy)."""
    if not _pk_aplica(orden) or not _pk_asegurar():
        return []
    pks = OCPacking.query.filter_by(orden_id=orden.id).order_by(OCPacking.id).all()
    if pks:
        _pk_reenlazar(orden, pks)
    return pks


def _pk_completar_llegada(orden, pk):
    """Si la importación no tiene fecha de llegada y la OC ya registró una entrega, se pone esa: es la que distingue a las
    paletas del mismo número (#3 (28-12))."""
    d = pk.doc
    if d and not d.fecha_llegada:
        es = _oc_entregas(orden)
        n = OCPacking.query.filter(OCPacking.orden_id == orden.id, OCPacking.id < pk.id).count()     # 2.º packing → 2.ª entrega
        if n < len(es) and es[n].fecha:
            _pk_doc_datos(d, orden, fecha=es[n].fecha.date())        # y el nombre automático toma la fecha
            return True
    return False


def _pk_orden_num(f):
    n = (f.numero or '').split('+')[0]
    return (0 if f.tipo == 'PALETA' else 1, int(n) if n.isdigit() else 99999, f.numero or '', f.item_num or 0, f.id or 0)


def _pk_grupos(filas):
    """Filas → [{'tipo','numero','nombre','almacen','filas','total','cajas','ingresadas'}] (una por paleta / bulto)."""
    res = {}
    for f in sorted(filas, key=_pk_orden_num):
        g_ = res.setdefault((f.tipo, f.numero), {'tipo': f.tipo, 'numero': f.numero, 'nombre': f.nombre, 'almacen': f.almacen or '',
                                                 'filas': [], 'total': 0, 'cajas': 0, 'ingresadas': 0})
        g_['filas'].append(f)
        g_['total'] += f.cantidad or 0
        g_['cajas'] += f.total_cajas
        g_['ingresadas'] += 1 if f.mov_id else 0
    return list(res.values())


def oc_packing_resumen(orden):
    """Para el detalle de la OC, el formulario e Ingresos pendientes. None si la orden no lleva packing."""
    if not _pk_aplica(orden):
        return None
    try:
        pks = _pk_de(orden)
    except Exception:
        db.session.rollback()
        app.logger.exception("Packing de OC: no se pudo leer")
        return None
    res, por_item = [], {}
    for pk in pks:
        gr = _pk_grupos(pk.filas)
        d = pk.doc
        for f in pk.filas:
            por_item[f.item_id] = por_item.get(f.item_id, 0) + (f.cantidad or 0)
        res.append({'id': pk.id, 'numero': d.numero_importacion if d else None, 'info': d.info_corta if d else '', 'grupos': gr,
                    'tag': d.etiqueta_corta if d else '', 'pdf': bool(d and d.s3_key), 'doc_id': d.id if d else None,
                    'paletas': sum(1 for x in gr if x['tipo'] == 'PALETA'), 'sueltos': sum(1 for x in gr if x['tipo'] != 'PALETA'),
                    'total': sum(x['total'] for x in gr), 'pendientes': sum(1 for f in pk.filas if not f.mov_id), 'n': len(pk.filas)})
    difs = []
    for i in orden.items:
        enp = por_item.get(i.id, 0)
        if enp and abs(enp - (i.cantidad or 0)) > 1e-9:
            difs.append({'item': i, 'en': enp, 'dif': enp - (i.cantidad or 0)})
    return {'packings': res, 'por_item': por_item, 'difs': difs, 'numero': next((x['numero'] for x in res if x['numero']), None),
            'puede': session.get('role') in PK_ROLES_EDITAN and orden.estado != 'ANULADA', 'hay_filas': any(x['n'] for x in res)}


app.add_template_global(oc_packing_resumen, 'oc_packing_resumen')


# ------------------------------------------------------------------ Nº de importación y PDF (VerifDoc)
def _pk_num_imp(v):
    return _pk_txt(v).lstrip('Nº°').strip()[:50]


PK_EMPRESA_TITULO = {'ANCLAJES': 'ANCLAJES Y PERNOS', 'IMPORTBOLTS': 'IMPORT BOLTS'}
_PK_SUFIJO = re.compile(r'[\s,.]+(CO\W{0,3}LTD|LTD|LIMITED|INC|LLC|CORP|CORPORATION|COMPANY|GMBH|S\.?A\.?C|S\.?A|S\.?R\.?L|E\.?I\.?R\.?L)\.?$')


def _pk_prov_corto(nombre):
    """HEBEI CHENGYI ENGINEERING CO., LTD → HEBEI CHENGYI ENGINEERING (la misma regla está en _packing_editor.html)."""
    t = _pk_txt(nombre).strip(' .,')
    while _PK_SUFIJO.search(t):
        t = _PK_SUFIJO.sub('', t).strip(' .,')
    return t


def _pk_titulo_auto(empresa, proveedor, fecha, numero):
    """Nombre del PDF con el formato de la empresa: ANCLAJES Y PERNOS - HEBEI CHENGYI ENGINEERING - 28-10-2026 N°30.
    Sin Nº ni fecha devuelve '' (no habría cómo distinguirlo). La misma regla está en _packing_editor.html."""
    cola = ' '.join(x for x in (fecha.strftime('%d-%m-%Y') if fecha else '', f'N°{numero}' if numero else '') if x)
    if not cola:
        return ''
    return ' - '.join(x for x in (PK_EMPRESA_TITULO.get(empresa or 'ANCLAJES', 'ANCLAJES Y PERNOS'), _pk_prov_corto(proveedor)[:80], cola) if x)[:150]


def _pk_doc_datos(d, orden, numero=None, fecha=None, proveedor=None, titulo=''):
    """titulo: el que se escribió; '' = no tocar el que le pusieron; None = automático."""
    automatico = titulo is None or not _pk_titulo_propio(d)      # se mira ANTES de cambiar el Nº o la fecha
    if numero:
        d.numero_importacion = numero
    if fecha:
        d.fecha_llegada = fecha
    if proveedor:
        d.proveedor = proveedor[:200]
    if titulo:
        d.titulo = titulo[:150]
    elif automatico:
        d.titulo = _pk_titulo_auto(orden.empresa, d.proveedor, d.fecha_llegada, d.numero_importacion) or f'Packing {_oc_codigo(orden)}'


def _pk_doc_nuevo(orden):
    """VerifDoc todavía SIN archivo (s3_key vacío): el PDF se adjunta después en la misma página."""
    c = _pal_campana_ingresos()
    d = VerifDoc(campana_id=c.id, titulo='', s3_key='', nombre='', mime='application/pdf', subido_por_id=session.get('user_id'),
                 proveedor=(_pk_txt(orden.razon_social)[:200] or None))
    db.session.add(d)
    db.session.flush()
    return d


def _pk_abrir_limites():
    """El formulario de la OC con PDF: más peso y más campos que el límite general (una orden de 40 ítems pasa de 1000 campos)."""
    request.max_content_length = PK_LIMITE_BYTES
    request.max_form_parts = 20000
    request.max_form_memory_size = 5 * 1024 * 1024


def _pk_form_trae(f):
    """¿El formulario de la OC trae algo de packing? (la sección es opcional)"""
    if f.get('pk_seccion') != '1':
        return False
    a = request.files.get('imp_pdf')
    try:
        pal = (json.loads(f.get('pk_datos') or '{}') or {}).get('paletas') or []
    except (ValueError, AttributeError):
        pal = [1]
    return bool(pal or (a and a.filename) or any((f.get(k) or '').strip() for k in ('imp_doc', 'imp_numero', 'imp_fecha')) or (f.get('imp_titulo_auto') != '1' and (f.get('imp_titulo') or '').strip()))


def _pk_form_aplica(datos):
    return datos.get('tipo') == 'OC' and datos.get('destino') == 'GENERAL' and not datos.get('es_contable')


def _pk_revisar_oc_form(f, datos, items, orden=None):
    """Antes de guardar la OC: errores del packing (así no se guarda la orden a medias ni se pierde lo escrito)."""
    if not _pk_form_aplica(datos) or f.get('pk_seccion') != '1':
        return []
    if not _pk_asegurar():
        return ['Packing: no se pudo preparar. Intenta otra vez.'] if _pk_form_trae(f) else []
    if not _pk_form_trae(f) and not (orden and _pk_de(orden)):
        return []
    falsos = [_PkNS(id=n, item=n) for n in range(1, len(items) + 1)]
    _f, errores = _pk_leer(falsos, f)
    errores += _pk_revisar_doc(f, bool(datos.get('es_importacion')))[-1]
    return ['Packing · ' + e for e in dict.fromkeys(errores)]


def _pk_guardar_oc_form(orden, f):
    """Con la OC ya guardada: su packing (nuevo o el que tenía). Devuelve el texto para el aviso, o None."""
    if not _pk_aplica(orden) or f.get('pk_seccion') != '1' or not _pk_asegurar():
        return None
    pks = _pk_de(orden)
    pk = pks[0] if pks else None
    if len(pks) > 1 or (pk and any(x.mov_id for x in pk.filas)) or not (pk or _pk_form_trae(f)):
        return None                                    # con varios packing o ya ingresado se edita en su página
    claves, oid = [], orden.id
    try:
        _p, errores, resumen = _pk_guardar(orden, pk, f, claves, avisar=pk is None or f.get('pk_cambio') == '1')
        if errores:
            raise ValueError(' '.join(errores))
        db.session.commit()
        return resumen
    except Exception as ex:
        db.session.rollback()
        _borrar_de_s3(claves)
        app.logger.exception("Packing: no se pudo guardar junto con la OC %s", oid)
        flash(f'⚠️ La orden sí se guardó, pero el packing no: {ex} Cárgalo en «Packing y paletas».', 'warning')
        return None


def oc_packing_form(orden):
    """Para la sección "Packing y paletas" del formulario de la OC: qué mostrar. Si hubo errores, lo que se escribió."""
    vacio = {'doc': '', 'numero': '', 'fecha': '', 'titulo': '', 'almacen': 'ALMACEN 2', 'paletas': []}
    res = {'datos': vacio, 'docs': [], 'aparte': False, 'orden_id': orden.id if orden else None, 'actual': None}
    try:
        if not _pk_asegurar():
            return res
        pks = _pk_de(orden) if orden else []
        pk = pks[0] if pks else None
        res['aparte'] = len(pks) > 1 or bool(pk and any(x.mov_id for x in pk.filas))
        d = pk.doc if pk else None
        res['docs'], res['actual'] = _pk_docs_json(d), d.id if d else None
        if request.method == 'POST' and request.form.get('pk_seccion') == '1':
            f = request.form
            res['datos'] = {'doc': f.get('imp_doc') or '', 'numero': f.get('imp_numero') or '', 'fecha': f.get('imp_fecha') or '', 'titulo': '' if f.get('imp_titulo_auto') == '1' else f.get('imp_titulo') or '',
                            'almacen': f.get('pk_almacen') or '', 'paletas': (json.loads(f.get('pk_datos') or '{}') or {}).get('paletas') or []}
            res['escrito'], res['pdf_perdido'] = True, bool(request.files.get('imp_pdf') and request.files['imp_pdf'].filename)
        elif pk:
            res['datos'] = _pk_datos_json(pk, {i.id: n for n, i in enumerate(orden.items, 1)})
    except Exception:
        db.session.rollback()
        app.logger.exception("Packing: no se pudo preparar la sección del formulario de la OC")
    return res


app.add_template_global(oc_packing_form, 'oc_packing_form')


def _pk_titulo_propio(d):
    """El nombre que le pusieron ('' si es el automático)."""
    t = (d.titulo or '') if d else ''
    if t.startswith('Importación Nº') or t.startswith('Packing OC'):
        return ''
    return '' if t and any(t == _pk_titulo_auto(e, d.proveedor, d.fecha_llegada, d.numero_importacion) for e in PK_EMPRESA_TITULO) else t


def _pk_datos_json(pk, num_de=None):
    """Lo guardado en un packing, como lo usa el editor. num_de: {item_id: N° de ítem} para el formulario de la OC."""
    d = pk.doc if pk else None
    return {'doc': str(d.id) if d else '', 'numero': (d.numero_importacion or '') if d else '', 'proveedor': (d.proveedor or '') if d else '',
            'fecha': d.fecha_llegada.isoformat() if d and d.fecha_llegada else '', 'titulo': _pk_titulo_propio(d),
            'almacen': (pk.almacen if pk else None) or 'ALMACEN 2',
            'paletas': [{'tipo': g_['tipo'], 'numero': g_['numero'], 'almacen': g_['almacen'],
                         'lineas': [{'id': r.id, 'item_id': (num_de.get(r.item_id, '') if num_de is not None else r.item_id), 'cajas': r.cajas or '',
                                     'por_caja': r.por_caja or '', 'saldos': [{'cajas': c, 'por_caja': p} for c, p in r.saldos], 'cantidad': r.cantidad, 'ingresada': bool(r.mov_id)} for r in g_['filas']]}
                        for g_ in (_pk_grupos(pk.filas) if pk else [])]}


def _pk_docs_json(actual=None):
    docs = VerifDoc.query.filter(VerifDoc.activo.is_(True)).order_by(VerifDoc.fecha_llegada.desc().nullslast(), VerifDoc.id.desc()).limit(120).all()
    if actual and actual not in docs:
        docs.insert(0, actual)
    def txt(d):
        t = d.titulo or ''
        if t and d.numero_importacion and d.numero_importacion in t and _verif_leer_titulo(t)['proveedor']:
            return t                                  # ya dice empresa, proveedor, fecha y Nº
        return d.info_corta + (f' · {t}' if t and not t.startswith('Importación Nº') and t not in d.info_corta else '') or f'PL{d.id}'
    return [{'id': d.id, 'txt': txt(d)[:160],
             'numero': d.numero_importacion or '', 'fecha': d.fecha_llegada.isoformat() if d.fecha_llegada else '',
             'proveedor': d.proveedor or '', 'titulo': _pk_titulo_propio(d), 'pdf': bool(d.s3_key), 'url': url_for('verif_doc', did=d.id)} for d in docs]


# ------------------------------------------------------------------ página
def _pk_int(v):
    v = str(v if v is not None else '').replace(',', '').strip()
    try:
        n = float(v) if v else 0
    except ValueError:
        return None
    return int(n) if n == int(n) and 0 <= n <= 100_000_000 else None


def _pk_leer(lista_items, f):
    """Lee las paletas del formulario (JSON). En el formulario de la OC (por_num) los ítems vienen por su N° de orden, porque
    todavía no tienen id. Devuelve (lista de filas, errores)."""
    try:
        crudo = json.loads(f.get('pk_datos') or '{}') or {}
        pal = crudo.get('paletas') or []
    except (ValueError, AttributeError):
        return [], ['No se entendió la lista de paletas. Vuelve a intentarlo.']
    items = {(i.item if crudo.get('por_num') else i.id): i for i in lista_items}
    filas, errores, vistas = [], [], set()
    for n, p in enumerate(pal, 1):
        tipo = 'SUELTO' if p.get('tipo') == 'SUELTO' else 'PALETA'
        numero = _pk_txt(str(p.get('numero') or '')).lstrip('#')[:60]
        if tipo == 'PALETA':
            numero = '+'.join(y for y in (_verif_num_paleta(x) for x in numero.replace(',', '+').split('+')) if y)[:60]
        lineas = [x for x in (p.get('lineas') or []) if x.get('item_id') or x.get('cantidad')]
        if not lineas and not numero:
            continue
        quien = (f'Paleta #{numero}' if tipo == 'PALETA' else f'Suelto {numero}') if numero else f'La paleta en la posición {n}'
        if not numero:
            errores.append(f"{quien}: {'escribe su N°' if tipo == 'PALETA' else 'escribe una referencia'}.")
        if not lineas:
            errores.append(f'{quien}: no tiene ningún ítem. Agrégale uno o quítala.')
        for x in lineas:
            it = items.get(_pk_int(x.get('item_id')) or 0)
            if not it:
                errores.append(f'{quien}: elige el ítem de la orden.')
                continue
            cajas, por, cant = _pk_int(x.get('cajas')), _pk_int(x.get('por_caja')), _pk_int(x.get('cantidad'))
            if cajas is None or por is None or not cant:
                errores.append(f'{quien} · ítem {it.item}: la cantidad debe ser un número entero mayor a 0.')
                continue
            saldos = [(_pk_int(s.get('cajas')), _pk_int(s.get('por_caja'))) for s in (x.get('saldos') or []) if s.get('cajas') or s.get('por_caja')]
            if any(not c or not p for c, p in saldos) or len(saldos) > 8 or len('+'.join(f'{c}x{p_}' for c, p_ in saldos)) > 120:
                errores.append(f'{quien} · ítem {it.item}: en las cajas con otra cantidad escribe cuántas cajas y cuántas piezas (máximo 8 filas).')
                continue
            suma = (cajas or 0) * (por or 0) + sum(c * p for c, p in saldos)
            if saldos and bool(cajas) == bool(por) and suma != cant:
                errores.append(f'{quien} · ítem {it.item}: las cajas suman {suma:,} y el total dice {cant:,}.')
                continue
            clave = (tipo, numero, it.id)
            if numero and clave in vistas:
                errores.append(f'{quien}: el ítem {it.item} está dos veces. Súmalo en una sola línea.')
                continue
            vistas.add(clave)
            filas.append({'id': _pk_int(x.get('id')) or None, 'item': it, 'tipo': tipo, 'numero': numero, 'almacen': _pk_txt(p.get('almacen'))[:100],
                          'cajas': cajas or None, 'por_caja': por or None, 'cantidad': cant,
                          'saldo': '+'.join(f'{c}x{p}' for c, p in saldos)[:120] or None})
    if len(filas) > PK_MAX_FILAS:
        errores.append(f'Máximo {PK_MAX_FILAS} líneas por packing.')
    return filas, errores


def _pk_revisar_doc(f, es_importacion):
    """(numero, fecha, proveedor, nombre, archivo, extensión, VerifDoc elegido, errores) de la importación del formulario."""
    from datetime import datetime as _dt
    errores = []
    titulo = None if f.get('imp_titulo_auto') == '1' else ' '.join((f.get('imp_titulo') or '').split())[:150]
    numero, prov = _pk_num_imp(f.get('imp_numero')), _pk_txt(f.get('imp_proveedor'))[:200]
    try:
        fecha = _dt.strptime(f.get('imp_fecha'), '%Y-%m-%d').date() if (f.get('imp_fecha') or '').strip() else None
    except ValueError:
        fecha = None
        errores.append('La fecha de llegada no es válida.')
    a = request.files.get('imp_pdf')
    a = a if a and a.filename else None
    ext = a.filename.rsplit('.', 1)[-1].lower() if a and '.' in a.filename else ''
    if a and ext not in VERIF_DOC_EXT:
        errores.append(f'"{a.filename}": formato no permitido (PDF, Excel o imagen).')
    if a and not errores:
        a.stream.seek(0, 2)
        if a.stream.tell() > 20 * 1024 * 1024:
            errores.append(f'"{a.filename}" pesa más de 20 MB.')
        a.stream.seek(0)
    sel = f.get('imp_doc') or ''
    elegido = db.session.get(VerifDoc, int(sel)) if sel.isdigit() else None
    if sel.isdigit() and (not elegido or not elegido.activo):
        errores.append('La importación elegida ya no existe.')
    if es_importacion and not elegido and not (numero or fecha):
        errores.append('Escribe el Nº de importación (o su fecha de llegada): sirve para distinguir las paletas del mismo número.')
    return numero, fecha, prov, titulo, a, ext, elegido, errores


def _pk_guardar(orden, pk, f, claves, avisar=True):
    """Guarda el packing. Devuelve (pk, errores, resumen). Con errores no se debe hacer commit."""
    filas, errores = _pk_leer(orden.items, f)
    numero, fecha, prov, titulo, a, ext, elegido, err_doc = _pk_revisar_doc(f, orden.es_importacion)
    errores += err_doc
    bloqueadas = [x for x in pk.filas if x.mov_id] if pk else []
    if pk and bloqueadas and (elegido.id if elegido else None) != pk.doc_id:
        errores.append('Este packing ya tiene paletas ingresadas al Kardex: no se cambia por otra importación (sí puedes corregir su Nº, fecha o PDF).')
    ya = {(x.tipo, x.numero, x.item_id) for x in bloqueadas}
    if pk is not None and any((x['tipo'], x['numero'], x['item'].id) in ya and x['id'] not in {b.id for b in bloqueadas} for x in filas):
        errores.append('Hay una paleta con un ítem que ya se ingresó al Kardex: usa otro número.')
    if errores:
        return pk, list(dict.fromkeys(errores)), None
    nuevo = pk is None
    if nuevo:
        pk = OCPacking(orden_id=orden.id, creado_por=_pal_quien())
        db.session.add(pk)
    anterior = pk.doc
    if elegido:
        pk.doc = elegido
    elif numero or fecha or a or titulo:
        pk.doc = _pk_doc_nuevo(orden)
    else:
        pk.doc = None
    if anterior and anterior is not pk.doc and not anterior.s3_key and not StockPaleta.query.filter_by(doc_id=anterior.id).first():
        anterior.activo = False                       # era solo de este packing y nunca tuvo PDF
    if pk.doc:
        _pk_doc_datos(pk.doc, orden, numero, fecha, prov, titulo)
        if a:
            key = f"verificacion/{pk.doc.campana_id}/docs/{uuid.uuid4().hex}.{ext}"
            s3_client.upload_fileobj(a, S3_BUCKET_NAME, key, ExtraArgs={'ContentType': VERIF_DOC_EXT[ext]})
            claves.append(key)
            pk.doc.s3_key, pk.doc.mime = key, VERIF_DOC_EXT[ext]
            pk.doc.nombre = secure_filename(a.filename) or f'packing.{ext}'
    pk.almacen = _pk_txt(f.get('pk_almacen'))[:100] or None
    pk.actualizado_por, pk.fecha_actualizacion = _pal_quien(), hora_peru()
    db.session.flush()
    actuales = {x.id: x for x in pk.filas if not x.mov_id}
    ids_bloq = {x.id for x in bloqueadas}
    usados = set()
    for x in filas:
        if x['id'] in ids_bloq:                       # ya ingresada: no se toca
            continue
        o = actuales.get(x['id']) if x['id'] not in usados else None
        if o is None:
            o = OCPackingFila(packing_id=pk.id)
            pk.filas.append(o)
        else:
            usados.add(o.id)
        it = x['item']
        o.item_id, o.item_num, o.item_codigo, o.item_desc = it.id, it.item, it.codigo, it.descripcion
        o.tipo, o.numero, o.almacen = x['tipo'], x['numero'], x['almacen'] or pk.almacen
        o.cajas, o.por_caja, o.saldo, o.cantidad = x['cajas'], x['por_caja'], x['saldo'], x['cantidad']
    for i, o in actuales.items():
        if i not in usados:
            pk.filas.remove(o)
    db.session.flush()
    _pk_completar_llegada(orden, pk)
    gr = _pk_grupos(pk.filas)
    resumen = (f"{('Importación Nº ' + pk.doc.numero_importacion) if pk.doc and pk.doc.numero_importacion else 'Packing'}: "
               + (f"{sum(1 for g_ in gr if g_['tipo'] == 'PALETA')} paleta(s), {sum(1 for g_ in gr if g_['tipo'] != 'PALETA')} suelto(s), "
                  f"{sum(g_['total'] for g_ in gr):,} pzas" if gr else 'todavía sin paletas') + (f" · PDF {pk.doc.nombre}" if a else ''))
    if not avisar:
        return pk, [], None
    _oc_evento(orden, 'PACKING', ('Packing agregado · ' if nuevo else 'Packing actualizado · ') + resumen)
    registrar_log(f"Packing de {_oc_codigo(orden)}: {resumen}", 'bi-boxes', 'text-primary')
    return pk, [], resumen


@app.route('/ordenes/<int:orden_id>/packing', methods=['GET', 'POST'])
@_ruta_oc('docs')
def oc_packing(orden_id):
    if request.method == 'POST':
        request.max_content_length = PK_LIMITE_BYTES
    orden = OrdenCompra.query.get_or_404(orden_id)
    ve_oc = session.get('role') in ROLES_OC_VEN
    volver = url_for('oc_detalle', orden_id=orden.id) if ve_oc else url_for('oc_ingresos_pendientes') + f'#oc{orden.id}'
    if not _pk_aplica(orden) or not _pk_asegurar():
        flash('⛔ El packing es solo para órdenes de compra que van al inventario.')
        return redirect(volver)
    puede = session.get('role') in PK_ROLES_EDITAN and orden.estado != 'ANULADA'
    pks = _pk_de(orden)
    sel = request.values.get('pk') or ''
    pk = next((x for x in pks if str(x.id) == sel), None) if sel != 'nuevo' else None
    if pk is None and sel != 'nuevo' and pks:
        pk = pks[0]
    errores, previo = [], None
    if request.method == 'POST':
        if not puede:
            return "Acceso denegado", 403
        f, claves = request.form, []
        try:
            if f.get('accion') == 'eliminar':
                if pk is None or any(x.mov_id for x in pk.filas):
                    flash('⛔ No se puede quitar: ya tiene paletas ingresadas al Kardex.')
                    return redirect(url_for('oc_packing', orden_id=orden.id))
                _oc_evento(orden, 'PACKING', f"Packing quitado ({pk.doc.info_corta if pk.doc else 'sin importación'}, {len(pk.filas)} línea(s))")
                if pk.doc and not pk.doc.s3_key and not StockPaleta.query.filter_by(doc_id=pk.doc_id).first():
                    pk.doc.activo = False
                db.session.delete(pk)
                db.session.commit()
                flash('Packing quitado de la orden.')
                return redirect(url_for('oc_packing', orden_id=orden.id))
            pk_id = pk.id if pk else None
            guardado, errores, resumen = _pk_guardar(orden, pk, f, claves)
            if not errores:
                db.session.commit()
                flash(f'✅ {resumen}.')
                return redirect(url_for('oc_packing', orden_id=orden.id, pk=guardado.id))
            db.session.rollback()
            pks = _pk_de(orden)
            pk = next((x for x in pks if x.id == pk_id), None)
        except Exception as ex:
            db.session.rollback()
            _borrar_de_s3(claves)
            app.logger.exception("Packing de OC: no se pudo guardar")
            errores = [f'No se pudo guardar (no se cambió nada): {ex}']
            pks = _pk_de(orden)
            pk = next((x for x in pks if str(x.id) == sel), None)
        try:                                          # se devuelve lo que se escribió
            previo = {'paletas': json.loads(f.get('pk_datos') or '{}').get('paletas') or [], 'doc': f.get('imp_doc') or '', 'numero': f.get('imp_numero') or '',
                      'fecha': f.get('imp_fecha') or '', 'proveedor': f.get('imp_proveedor') or '', 'almacen': f.get('pk_almacen') or '', 'titulo': '' if f.get('imp_titulo_auto') == '1' else f.get('imp_titulo') or ''}
        except (ValueError, AttributeError):
            previo = None
    sueltas = _pk_reenlazar(orden, pks)
    if pk:
        _pk_completar_llegada(orden, pk)
    if request.method == 'GET':
        db.session.commit()
    stock = {}
    Modelo, _m, _o = _modelos_inv_orden(orden)
    for i in orden.items:
        pr = _producto_de_item(orden, i)
        stock[i.id] = {'sku': pr.sku, 'stock': int(pr.stock_actual or 0)} if pr else None
    d = pk.doc if pk else None
    otros = {}
    for x in pks:
        if pk is None or x.id != pk.id:
            for r in x.filas:
                otros[r.item_id] = otros.get(r.item_id, 0) + (r.cantidad or 0)
    datos = previo or _pk_datos_json(pk)
    if not datos.get('proveedor') and d is None and orden.es_importacion:
        datos['proveedor'] = _pk_txt(orden.razon_social)
    items = [{'id': i.id, 'item': i.item, 'txt': f"{i.item}. {(i.codigo + ' · ') if i.codigo else ''}{i.descripcion}"[:140], 'codigo': i.codigo or '',
              'desc': i.descripcion, 'cantidad': i.cantidad or 0, 'um': i.um, 'otros': otros.get(i.id, 0)} for i in orden.items]
    return render_template('oc_packing.html', orden=orden, pk=pk, pks=pks, datos=datos, items=items, stock=stock, puede=puede, errores=errores,
                           docs=_pk_docs_json(d), sueltas=sueltas, volver=volver, ve_oc=ve_oc, nuevo=pk is None,
                           ingresadas=[x for x in pk.filas if x.mov_id] if pk else [], emp=EMPRESAS_OC[orden.empresa or 'ANCLAJES'],
                           estados=ESTADOS_OC, seccion='lista' if ve_oc else 'ingresos')


# ------------------------------------------------------------------ ingreso al Kardex (lo llama entregas.py)
def _pk_para_ingreso(orden, item, cantidad):
    """Paletas pendientes de un ítem, para marcar en el modal de ingreso cuáles llegaron. Viene marcado lo que suma justo lo
    que llegó: todas, o las de un solo packing; si nada calza, todas (y se avisa la diferencia)."""
    pend = [(pk, f) for pk in _pk_de(orden) for f in pk.filas if f.item_id == item.id and not f.mov_id]
    if not pend:
        return []
    marcadas = {f.id for _, f in pend}
    if abs(sum(f.cantidad for _, f in pend) - (cantidad or 0)) > 1e-9:
        for pk in dict.fromkeys(p for p, _ in pend):
            suyas = [f for p, f in pend if p is pk]
            if abs(sum(f.cantidad for f in suyas) - (cantidad or 0)) < 1e-9:
                marcadas = {f.id for f in suyas}
                break
    return [{'id': f.id, 'ref': f.nombre + (f" ({pk.doc.etiqueta_corta})" if pk.doc else ''), 'almacen': f.almacen or pk.almacen or '',
             'cajas': f.total_cajas, 'cantidad': f.cantidad, 'sel': f.id in marcadas, 'imp': pk.doc.info_corta if pk.doc else ''}
            for pk, f in sorted(pend, key=lambda t: (t[0].id,) + _pk_orden_num(t[1]))]


def _pk_validar(orden, item, ei_id, cant, form):
    """(filas elegidas, error). Sin paletas pendientes de ese ítem → ([], None): entra como siempre."""
    pend = {f.id: f for pk in _pk_de(orden) for f in pk.filas if f.item_id == item.id and not f.mov_id}
    if not pend:
        return [], None
    if form.get(f'pk_sin_{ei_id}') == '1':
        return [], None
    if form.get(f'pk_form_{ei_id}') == '1':
        ids = {int(x) for x in form.getlist(f'pk_{ei_id}') if (x or '').isdigit()}
        if ids - set(pend):
            return [], f'Ítem {item.item}: una de las paletas ya se ingresó o cambió. Vuelve a abrir el ingreso.'
        filas = [pend[i] for i in sorted(ids)]
    else:
        filas = list(pend.values())
    suma = sum(f.cantidad for f in filas)
    if not filas:
        return [], f'Ítem {item.item}: marca qué paletas llegaron (o «entra sin paletas»).'
    if suma != cant:
        return [], (f'Ítem {item.item}: las paletas marcadas suman {suma:,} y entran {cant:,}. Marca las que llegaron o corrige sus cantidades '
                    f'en «Packing y paletas».')
    return filas, None


def _pk_ingresar(orden, entrega, prod, mov, filas, origen):
    """Con el movimiento ya creado (flush): cada paleta marcada pasa al stock por paleta del producto."""
    if not filas:
        return ''
    emp = _pal_emp(origen)
    _pal_lista(emp, prod.id)                                  # crea las de la verificación si aún no estaban
    _pal_stock_anterior(emp, prod, mov.stock_anterior or 0)
    refs, con_doc = [], False
    for f in filas:
        pk = f.packing
        if _pk_completar_llegada(orden, pk):
            db.session.flush()
        doc = pk.doc
        con_doc = con_doc or bool(doc)
        clave = f"P:{f.numero}|{doc.id if doc else 0}" if f.tipo == 'PALETA' else f"K:{f.id}"
        p = StockPaleta.query.filter_by(empresa=emp, product_id=prod.id, clave=clave).order_by(StockPaleta.activo.desc()).first()
        origen_txt = f"{_oc_codigo(orden)} · entrega {entrega.numero}"
        tipo_mov = 'ENTRADA'
        if p is None:
            p = StockPaleta(empresa=emp, product_id=prod.id, tipo=f.tipo, numero=f.numero, doc_id=doc.id if doc else None, cantidad=0,
                            clave=clave, creado_por=_pal_quien())
            db.session.add(p)
            tipo_mov = 'NUEVA'
        elif not p.activo:
            p.activo, tipo_mov = True, 'NUEVA'
        if tipo_mov == 'NUEVA':
            p.almacen, p.origen = f.almacen or pk.almacen, origen_txt[:200]
        _pal_mov(p, f.cantidad, tipo_mov, f"Llegó con {origen_txt}" + (f" · {doc.info_corta}" if doc else '') + f" · Kardex #{mov.id}", movimiento_id=mov.id)
        db.session.flush()
        f.origen_mov, f.mov_id, f.paleta_id, f.fecha_ingreso = emp, mov.id, p.id, hora_peru()
        refs.append(f"{p.ref}: {f.cantidad:,}")
    if con_doc and not VerifImportacion.query.filter_by(empresa=emp, product_id=prod.id).first():
        db.session.add(VerifImportacion(empresa=emp, product_id=prod.id, sku=prod.sku, marcado_por_id=session.get('user_id')))
    db.session.flush()
    prod.ubicacion = _pal_ubic_txt(_pal_lista(emp, prod.id, iniciar=False)) or prod.ubicacion
    return ', '.join(refs)


def _pk_revertir(emp, movimiento_id):
    """Se eliminó / revirtió el movimiento: sus paletas vuelven a quedar pendientes en el packing (paletas.py lo llama)."""
    if not _pk_listo:                    # se preparan al empezar la petición; nunca a mitad de un guardado
        return
    tocados = set()
    for f in OCPackingFila.query.filter_by(origen_mov=emp, mov_id=movimiento_id).all():
        p = db.session.get(StockPaleta, f.paleta_id) if f.paleta_id else None
        if p and not p.cantidad:
            p.activo = False
        if p:
            tocados.add(p.product_id)
        f.origen_mov = f.mov_id = f.paleta_id = f.fecha_ingreso = None
    db.session.flush()
    for pid in tocados:                                       # la ubicación ya no nombra las paletas que se fueron
        prod, quedan = _pal_producto(emp, pid), _pal_lista(emp, pid, iniciar=False)
        if prod and [x.clave for x in quedan] == ['ANTERIOR']:
            prod.ubicacion = quedan[0].almacen or ''
        elif prod:
            prod.ubicacion = _pal_ubic_txt(quedan)


# ------------------------------------------------------------------ hojas A4 por paleta
def _pk_medida(emp_txt, sku, desc, cantidad, cajas, detalle, et, fila1, url, doc, tambien, quien, pk_txt=''):
    return {'b': _PkNS(packing_doc=doc, cantidad_packing=None, packing_ref=None, es_lote=False, paleta_txt=''), 'id': 0,
            'sku': sku or 'SIN CÓDIGO', 'desc': (desc or '')[:120], 'empresa': emp_txt, 'fecha': hora_peru().strftime('%d/%m/%Y'),
            'contado': f"{cantidad or 0:,}", 'lote': '', 'detalle': detalle or '',
            'cajas': f"{cajas:,}" if cajas else '', 'tambien': tambien, 'por': quien or '', 'url': url, 'cant_et': et, 'fila1': fila1, 'pk_txt': pk_txt}


def _pk_pal_pdf(tipo, nombre, doc, linea, medidas, pie):
    return {'tipo': tipo, 'num': None, 'clave': None, 'titulo': (('PALETA ' if tipo == 'PALETA' else '') + nombre + (f" ({doc.etiqueta_corta})" if doc else '')).upper(),
            'linea': linea, 'imp': ((('Importación Nº ' + doc.numero_importacion + ' · ') if doc.numero_importacion else '')
                                    + ' · '.join(x for x in [doc.proveedor, ('llegó ' + doc.fecha_llegada.strftime('%d/%m/%Y')) if doc.fecha_llegada else None] if x)) if doc else '',
            'campana': linea.split(' · ')[-1], 'bultos': [], 'medidas': medidas, 'pie': pie}


def _pk_responder_pdf(paletas, nombre):
    if not paletas:
        return "<h3>No hay paletas para imprimir.</h3>", 400
    if len(paletas) > VERIF_MAX_PALETAS_HOJA:
        return f"<h3>Máximo {VERIF_MAX_PALETAS_HOJA} paletas por impresión. Imprime en varias tandas.</h3>", 400
    try:
        pdf = _verif_pdf_hojas(paletas)
    except Exception as e:
        app.logger.exception("Hojas por paleta: error al generar el PDF")
        return f"<h3>No se pudo generar el PDF</h3><p>{html.escape(str(e))}</p>", 500
    return send_file(pdf, mimetype='application/pdf', as_attachment=request.values.get('descargar') == '1', download_name=nombre)


def _pk_tambien(emp, pid, menos=()):
    """Otras paletas del producto con stock hoy."""
    if not pid:
        return []
    return [p.ref for p in StockPaleta.query.filter_by(empresa=emp, product_id=pid, activo=True).order_by(StockPaleta.id).all()
            if (p.cantidad or 0) > 0 and p.id not in menos]


@app.route('/ordenes/packing/<int:pk_id>/hojas')
@_ruta_oc('docs')
def oc_packing_hojas(pk_id):
    """Hoja A4 de cada paleta del packing (?n=3&n=4 solo esas). Antes del ingreso: lo que dice el packing; después: lo que queda."""
    if not _pk_asegurar():
        return "No disponible", 500
    pk = OCPacking.query.get_or_404(pk_id)
    orden = OrdenCompra.query.get_or_404(pk.orden_id)
    todos = _pk_de(orden)
    _pk_completar_llegada(orden, pk)
    emp = _pal_emp(orden.empresa)
    elegidas = set(request.args.getlist('n'))
    items = {i.id: i for i in orden.items}
    cache = {}
    paletas = []
    for g_ in _pk_grupos(pk.filas):
        if elegidas and f"{g_['tipo']}:{g_['numero']}" not in elegidas:
            continue
        medidas = []
        for f in g_['filas']:
            it = items.get(f.item_id)
            if f.item_id not in cache:
                cache[f.item_id] = _producto_de_item(orden, it) if it else None
            pal = db.session.get(StockPaleta, f.paleta_id) if f.paleta_id else None
            pr = _pal_producto(emp, pal.product_id) if pal else cache[f.item_id]
            otras = _pk_tambien(emp, pr.id if pr else None, {pal.id} if pal else ())
            otras += [x.nombre + (f" ({q.doc.etiqueta_corta})" if q.doc else '') for q in todos for x in q.filas
                      if x.item_id == f.item_id and not x.mov_id and x.id != f.id]
            otras = list(dict.fromkeys(otras))
            tot = sum(x.cantidad or 0 for x in pk.filas if x.item_id == f.item_id)
            n_p = len({(x.tipo, x.numero) for x in pk.filas if x.item_id == f.item_id})
            medidas.append(_pk_medida(EMPRESAS_OC[orden.empresa or 'ANCLAJES']['corto'], (pr.sku if pr else f.item_codigo), pr.nombre if pr else f.item_desc,
                                      pal.cantidad if pal else f.cantidad, f.total_cajas, f.cajas_txt, 'STOCK' if pal else 'SEGÚN PACKING',
                                      'STOCK AL IMPRIMIR' if pal else 'INGRESO (PACKING)', url_for('oc_packing_qr', fila_id=f.id, _external=True), pk.doc,
                                      ' · '.join(otras[:4]) + (f' · +{len(otras) - 4} más' if len(otras) > 4 else ''), session.get('nombre') or '',
                                      f"{tot:,} en {n_p} paleta(s) / bulto(s)"))
        linea = ' · '.join(x for x in [g_['almacen'] or pk.almacen, _oc_codigo(orden)] if x)
        paletas.append(_pk_pal_pdf(g_['tipo'], g_['nombre'], pk.doc, linea, medidas, 'La cantidad inicial es la del packing (o la de hoy si ya ingresó): el stock real está en el QR.'))
    r = _pk_responder_pdf(paletas, f"hojas_{_oc_codigo(orden)}.pdf".replace(' ', '_'))
    if paletas and not isinstance(r, tuple):
        pk.impreso_en = hora_peru()
        registrar_log(f"Imprimió {len(paletas)} hoja(s) de paleta del packing de {_oc_codigo(orden)}", 'bi-printer', 'text-secondary')
        db.session.commit()
    return r


@app.route('/ordenes/packing/qr/<int:fila_id>')
def oc_packing_qr(fila_id):
    """QR de la hoja: si la paleta ya ingresó, sus paletas con el stock de hoy; si no, el packing."""
    if not session.get('user_id'):
        return redirect(url_for('login'))
    f = OCPackingFila.query.get(fila_id) if _pk_asegurar() else None
    if f is None:
        return "<h3>Esta paleta ya no está en el packing de la orden.</h3>", 404
    p = db.session.get(StockPaleta, f.paleta_id) if f.paleta_id else None
    if p:
        if session.get('role') in PAL_ROLES:
            return redirect(url_for('pal_producto', emp=p.empresa, pid=p.product_id))
        prod = _pal_producto(p.empresa, p.product_id)
        return redirect(url_for('inventario_importbolts' if p.empresa == 'IMPORTBOLTS' else 'inventario', busqueda=prod.sku if prod else ''))
    if session.get('role') in ROLES_OC_VEN + ROLES_OC_INGRESAN:
        return redirect(url_for('oc_packing', orden_id=f.packing.orden_id, pk=f.packing_id))
    return f"<h3>{html.escape(f.nombre)}: todavía no ingresa al inventario.</h3>"


@app.route('/paletas/hojas')
def pal_hojas():
    """Hoja A4 de paletas del stock por paleta (?ids=1,2), con lo que tienen HOY. Una hoja por paleta física: junta las demás
    medidas que están en la misma paleta de la misma importación."""
    if session.get('role') not in PAL_ROLES:
        return "Acceso denegado", 403
    if not _pal_asegurar():
        return "No disponible", 500
    ids = [int(x) for x in (request.args.get('ids') or '').split(',') if x.strip().isdigit()]
    paletas, vistas = [], set()
    for p in StockPaleta.query.filter(StockPaleta.id.in_(ids or [-1]), StockPaleta.activo.is_(True)).order_by(StockPaleta.id).all():
        if p.id in vistas:
            continue
        juntas = [p]
        if p.tipo == 'PALETA' and p.doc_id:
            juntas = (StockPaleta.query.filter_by(tipo='PALETA', numero=p.numero, doc_id=p.doc_id, activo=True).order_by(StockPaleta.id).all())
            juntas = [x for x in juntas if (x.cantidad or 0) > 0 or x.id == p.id]
        medidas = []
        for x in juntas:
            vistas.add(x.id)
            pr = _pal_producto(x.empresa, x.product_id)
            otras = _pk_tambien(x.empresa, x.product_id, {x.id})
            medidas.append(_pk_medida('Import Bolts' if x.empresa == 'IMPORTBOLTS' else 'Anclajes', pr.sku if pr else '', pr.nombre if pr else '', x.cantidad, None, None,
                                      'STOCK', 'STOCK AL IMPRIMIR', url_for('pal_producto', emp=x.empresa, pid=x.product_id, _external=True), x.doc,
                                      ' · '.join(otras[:4]) + (f' · +{len(otras) - 4} más' if len(otras) > 4 else ''), session.get('nombre') or ''))
        paletas.append(_pk_pal_pdf(p.tipo, p.ref.split(' (')[0] if p.tipo == 'PALETA' else p.ref, p.doc, p.almacen or 'ALMACÉN', medidas,
                                   'La cantidad inicial es el stock de la paleta al imprimir: el de hoy está en el QR.'))
    return _pk_responder_pdf(paletas, 'hojas_paletas.pdf')
