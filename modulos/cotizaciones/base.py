# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v41 · COTIZACIONES RÁPIDAS (por vendedor). Ver MAPA.md → "## Cotizaciones".
#
#   · Cada vendedor arma, guarda y ordena SUS cotizaciones: sin revisión de Gerencia y sin pasar a Picking.
#     Las salidas de almacén siguen siendo solo de Almacén (Kardex): pasar una cotización a VENTA no mueve stock.
#   · Mismo formulario que Nueva Venta (cliente + SUNAT, directorio, contactos, inventario de Anclajes / Import Bolts,
#     servicios de fabricación, armados, descuentos, moneda y T.C.) y el MISMO PDF (pdf_cotizacion.html).
#   · Número único de la empresa por año: COT-2026-0001 (se asigna al guardar; como nada se borra, no quedan huecos).
#     Si se corrige una que ya no es borrador → revisión COT-2026-0001-R1 (la versión anterior queda en el historial).
#   · Estados: BORRADOR → ENVIADA → APROBADA (el cliente aceptó; se puede adjuntar su OC) → VENTA, o PERDIDA (con motivo)
#     / ANULADA (con motivo, se puede RESTAURAR). El vendedor los cambia libremente; todo queda en el historial.
#   · Quién ve qué: cada usuario solo las suyas; Gerencia (admin) ve las de todos (solo lectura de las ajenas).
#   · NADA se borra: no hay botón de eliminar cotizaciones; los contactos se DESACTIVAN (tabla cot_contacto_baja).
#   · El módulo antiguo (/nueva_venta, /historial_ventas) queda intacto; solo salió del menú.
# Este archivo NO se importa: app.py lo carga (lista MODULOS_EN_ARCHIVOS). Ver MAPA.md.
# =====================================================================================
from functools import wraps as _wraps_cot
from models import Cotizacion, CotizacionItem, CotizacionKitComp, CotizacionEvento, CotizacionDoc, CotContactoBaja

ROLES_COT = ['vendedor', 'admin', 'administracion']     # arman sus propias cotizaciones
ROLES_COT_VEN_TODO = ['admin']                          # Gerencia: ve las de todos (por ahora solo Gerencia)

ESTADOS_COT = {
    'BORRADOR': {'nombre': 'Borrador', 'color': '#64748b', 'fondo': '#f1f5f9', 'icono': 'bi-pencil-square'},
    'ENVIADA':  {'nombre': 'Enviada', 'color': '#0369a1', 'fondo': '#e0f2fe', 'icono': 'bi-send'},
    'APROBADA': {'nombre': 'Aprobada', 'color': '#4338ca', 'fondo': '#e0e7ff', 'icono': 'bi-hand-thumbs-up'},
    'VENTA':    {'nombre': 'Venta', 'color': '#15803d', 'fondo': '#dcfce7', 'icono': 'bi-trophy'},
    'PERDIDA':  {'nombre': 'Perdida', 'color': '#b45309', 'fondo': '#fef3c7', 'icono': 'bi-x-octagon'},
    'ANULADA':  {'nombre': 'Anulada', 'color': '#475569', 'fondo': '#e2e8f0', 'icono': 'bi-slash-circle'},
}
ESTADOS_COT_EDITABLES = ('BORRADOR', 'ENVIADA', 'APROBADA')
ESTADOS_COT_EN_CURSO = ('BORRADOR', 'ENVIADA', 'APROBADA')

# Motivos (los mismos grupos que usaba Gestión Comercial)
MOTIVOS_COT = {
    'PERDIDA': [
        {'titulo': 'Gestión comercial', 'opciones': ['Precio alto vs competencia', 'Falta de seguimiento', 'Mala experiencia previa',
                                                      'Sin stock', 'Demora en entrega']},
        {'titulo': 'Motivos del cliente', 'opciones': ['Compró a otro proveedor', 'Compró a fabricante', 'Proyecto postergado/cancelado',
                                                        'Problemas de presupuesto', 'Cambio de especificaciones', 'Cliente desistió',
                                                        'Cliente no respondió']},
        {'titulo': 'Otros', 'opciones': ['Otro']},
    ],
    'ANULADA': [
        {'titulo': 'Administrativos', 'opciones': ['Error de tipeo o cálculo', 'Se reemplazará por nueva', 'Cotización duplicada',
                                                   'Cotización de prueba', 'Cotización confusa']},
        {'titulo': 'Otros', 'opciones': ['Otro']},
    ],
}

COT_EXT_DOC = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}
COT_MAX_BYTES = 10 * 1024 * 1024
MAPA_SKU_SERVICIOS = {
    'SERVICIO DE CORTE': 'SRV-CORT', 'SERVICIO DE SOLDADURA': 'SRV-SOLD', 'SERVICIO DE GALVANIZADO': 'SRV-GALV',
    'SERVICIO DE ZINCADO': 'SRV-ZINC', 'SERVICIO DE ROSCADO': 'SRV-ROSC', 'SERVICIO DE TROPICALIZADO': 'SRV-TROP',
    'SERVICIO GENERAL': 'SRV-GEN',
}

NOMBRES_PAGINA.update({
    'cot_lista': ('Cotizaciones', 'Mis cotizaciones'),
    'cot_nueva': ('Cotizaciones', 'Nueva cotización'),
    'cot_editar': ('Cotizaciones', 'Editar cotización'),
    'cot_detalle': ('Cotizaciones', 'Ver cotización'),
    'cot_pdf': ('Cotizaciones', 'PDF de cotización'),
})

# ------------------------------------------------ tablas ------------------------------------------------
_cot_ok = False


def _asegurar_cot():
    """Crea las tablas del módulo si faltan (una sola vez). No toca ninguna tabla existente."""
    global _cot_ok
    if _cot_ok:
        return True
    try:
        for modelo in (Cotizacion, CotizacionItem, CotizacionKitComp, CotizacionEvento, CotizacionDoc, CotContactoBaja):
            modelo.__table__.create(bind=db.engine, checkfirst=True)
        _cot_ok = True
    except Exception as e:
        db.session.rollback()
        print(f"Aviso: no se pudo preparar el módulo de Cotizaciones: {e}")
    return _cot_ok


with app.app_context():
    _asegurar_cot()


@app.context_processor
def _cot_contexto():
    return {'ESTADOS_COT': ESTADOS_COT, 'ROLES_COT': ROLES_COT}


def _ruta_cot(como_json=False):
    def deco(fn):
        @_wraps_cot(fn)
        def envoltura(*args, **kwargs):
            if not session.get('user_id'):
                return ({'status': 'error', 'msg': 'Vuelve a ingresar.'}, 401) if como_json else redirect(url_for('login'))
            if session.get('role') not in ROLES_COT:
                return ({'status': 'error', 'msg': 'No autorizado.'}, 403) if como_json else ("Acceso denegado", 403)
            if not _asegurar_cot():
                msg = 'El módulo de Cotizaciones no está listo (no se pudo preparar la base de datos). Intenta en un momento.'
                return ({'status': 'error', 'msg': msg}, 503) if como_json else (msg, 503)
            return fn(*args, **kwargs)
        return envoltura
    return deco


# ------------------------------------------------ utilidades ------------------------------------------------
def _cot_usuario():
    return (session.get('nombre') or session.get('username') or 'Sistema')[:150]


def _cot_ve_todo():
    return session.get('role') in ROLES_COT_VEN_TODO


def _cot_puede_ver(c):
    return _cot_ve_todo() or c.vendedor_id == session.get('user_id')


def _cot_es_mia(c):
    """Solo el dueño modifica (Gerencia ve las ajenas, no las cambia)."""
    return c.vendedor_id == session.get('user_id')


def _cot_evento(c, accion, detalle='', datos=None):
    db.session.add(CotizacionEvento(cotizacion=c, fecha=hora_peru(), user_id=session.get('user_id'), usuario=_cot_usuario(),
                                    accion=accion, detalle=(detalle or '')[:500],
                                    datos=json.dumps(datos, ensure_ascii=False, default=str) if datos is not None else None))


def _cot_float(v, defecto=0.0):
    try:
        f = float(v)
        return f if math.isfinite(f) else defecto
    except (TypeError, ValueError):
        return defecto


def _cot_dias_validez(txt):
    nums = re.findall(r'\d+', txt or '')
    return int(nums[0]) if nums else 5


def _cot_snapshot(c):
    """Copia de la versión actual (se guarda en el historial antes de editar)."""
    return {
        'numero': c.numero_visual, 'fecha': c.fecha.strftime('%d/%m/%Y %H:%M') if c.fecha else '',
        'moneda': c.moneda, 'tc': c.tipo_cambio, 'subtotal_bruto': c.subtotal_bruto, 'descuento': c.descuento_total,
        'subtotal': c.subtotal, 'igv': c.igv, 'total': c.total, 'atencion': c.atencion, 'orden_compra': c.orden_compra,
        'condicion_pago': c.condicion_pago, 'validez': c.validez_oferta, 'entrega': _cot_texto_entrega(c),
        'items': [{'sku': i.sku, 'desc': i.descripcion, 'um': i.um, 'cant': i.cantidad, 'precio': i.precio_aplicado,
                   'subtotal': i.subtotal} for i in c.items],
    }


def _cot_texto_entrega(c):
    if c.dias_habiles_entrega is not None:
        return 'Inmediata' if c.dias_habiles_entrega == 0 else f"{c.dias_habiles_entrega} días hábiles"
    if c.fecha_entrega:
        return c.fecha_entrega.strftime('%d/%m/%Y')
    return 'A coordinar'


def _cot_descripcion_html(i):
    """Descripción para el PDF: el nombre del producto, o TÍTULO en negrita + detalle (servicios y armados)."""
    if i.item_type == 'PRODUCTO':
        return html.escape(i.descripcion or (i.producto.nombre if i.producto else ''))
    titulo = (i.nombre_personalizado_titulo or '').upper()
    cuerpo = (i.nombre_personalizado or '').upper()
    partes = []
    if titulo:
        partes.append(f"<b>{html.escape(titulo)}</b>")
    if cuerpo:
        partes.append(html.escape(cuerpo))
    return ' '.join(partes)


def _cot_numerar(c):
    """Pone el siguiente número del año. Si dos se guardan a la vez, el segundo toma el siguiente."""
    c.anio = hora_peru().year
    for _ in range(8):
        n = (db.session.query(func.max(Cotizacion.correlativo)).filter(Cotizacion.anio == c.anio).scalar() or 0) + 1
        c.correlativo, c.numero = n, f"COT-{c.anio}-{n:04d}"
        try:
            with db.session.begin_nested():
                db.session.add(c)
                db.session.flush()
            return True
        except IntegrityError:
            continue
    return False


def _cot_contactos_baja_ids(ids):
    if not ids:
        return set()
    return {b.contacto_id for b in CotContactoBaja.query.filter(CotContactoBaja.contacto_id.in_(list(ids)),
                                                                CotContactoBaja.inactivo.is_(True)).all()}


# ------------------------------------------------ LISTA ------------------------------------------------
@app.route('/cotizaciones')
@_ruta_cot()
def cot_lista():
    uid = session.get('user_id')
    ve_todo = _cot_ve_todo()
    vista = request.args.get('vista', 'curso')
    texto = (request.args.get('q') or '').strip()
    vendedor_f = request.args.get('vendedor', '')
    desde, hasta = request.args.get('desde', ''), request.args.get('hasta', '')

    base = Cotizacion.query
    if not ve_todo:
        base = base.filter(Cotizacion.vendedor_id == uid)
    elif vendedor_f.isdigit():
        base = base.filter(Cotizacion.vendedor_id == int(vendedor_f))
    try:
        if desde:
            base = base.filter(Cotizacion.fecha >= datetime.strptime(desde, '%Y-%m-%d'))
        if hasta:
            base = base.filter(Cotizacion.fecha < datetime.strptime(hasta, '%Y-%m-%d') + timedelta(days=1))
    except ValueError:
        pass
    if texto:
        like = f"%{texto}%"
        base = base.join(Client, Cotizacion.cliente_id == Client.id).filter(or_(
            Cotizacion.numero.ilike(like), Client.nombre.ilike(like), Client.documento.ilike(like),
            Cotizacion.atencion.ilike(like), Cotizacion.orden_compra.ilike(like)))

    # Conteo por estado (con los mismos filtros)
    conteo = {k: 0 for k in ESTADOS_COT}
    for est, n in base.with_entities(Cotizacion.estado, func.count(Cotizacion.id)).group_by(Cotizacion.estado).all():
        conteo[est] = n
    conteo['curso'] = sum(conteo[k] for k in ESTADOS_COT_EN_CURSO)
    conteo['todas'] = sum(conteo[k] for k in ESTADOS_COT)

    q = base
    if vista == 'curso':
        q = q.filter(Cotizacion.estado.in_(ESTADOS_COT_EN_CURSO))
    elif vista in ESTADOS_COT:
        q = q.filter(Cotizacion.estado == vista)
    else:
        vista = 'todas'

    # Montos por moneda de lo que se está viendo (sin anuladas)
    montos = {}
    for mon, est, tot in q.with_entities(Cotizacion.moneda, Cotizacion.estado, func.sum(Cotizacion.total)) \
                          .group_by(Cotizacion.moneda, Cotizacion.estado).all():
        if est == 'ANULADA':
            continue
        montos.setdefault(mon or 'USD', {}).setdefault(est, 0.0)
        montos[mon or 'USD'][est] += float(tot or 0)

    pagina = max(1, request.args.get('pagina', 1, type=int))
    por_pagina = 50
    total_filas = q.count()
    cotizaciones = q.order_by(Cotizacion.fecha.desc(), Cotizacion.id.desc()) \
                    .offset((pagina - 1) * por_pagina).limit(por_pagina).all()

    vendedores = []
    if ve_todo:
        ids = [r[0] for r in db.session.query(Cotizacion.vendedor_id).distinct().all()]
        vendedores = User.query.filter(User.id.in_(ids)).order_by(User.nombre_completo).all() if ids else []

    pestanas = [('curso', 'En curso')] + [(k, e['nombre']) for k, e in ESTADOS_COT.items()] + [('todas', 'Todas')]
    return render_template('cot_lista.html', cotizaciones=cotizaciones, conteo=conteo, pestanas=pestanas, vista=vista,
                           texto=texto, vendedor_f=vendedor_f, desde=desde, hasta=hasta, vendedores=vendedores,
                           ve_todo=ve_todo, montos=montos, pagina=pagina, paginas=max(1, math.ceil(total_filas / por_pagina)),
                           total_filas=total_filas, hoy=hora_peru().date(), MOTIVOS_COT=MOTIVOS_COT,
                           EDITABLES=ESTADOS_COT_EDITABLES)


# ------------------------------------------------ FORMULARIO ------------------------------------------------
def _cot_datos_formulario():
    """Lo mismo que necesita la pantalla de Nueva Venta."""
    config_tc = SystemConfig.query.get('tipo_cambio')
    return dict(
        categorias=Category.query.filter(Category.nombre != 'TRASLADO IMPORTBOLTS').all(),
        categorias_importbolts=CategoryImportBolts.query.all(),
        updated_at=config_tc.updated_at.strftime('%d/%m %H:%M') if config_tc and config_tc.updated_at else None,
        updated_by=config_tc.updated_by if config_tc else None,
        info_importacion=SystemConfig.query.get('ultima_importacion'),
        info_importacion_ib=SystemConfig.query.get('ultima_importacion_importbolts'),
    )


@app.route('/cotizaciones/nueva')
@_ruta_cot()
def cot_nueva():
    tc_hoy = obtener_tipo_cambio(usuario_solicitante="Sistema Automático")
    return render_template('cot_form.html', tc=tc_hoy, modo_edicion=False, orden=None, **_cot_datos_formulario())


@app.route('/cotizaciones/<int:cot_id>/editar')
@_ruta_cot()
def cot_editar(cot_id):
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        flash('Solo el vendedor dueño puede editar esta cotización.', 'error')
        return redirect(url_for('cot_detalle', cot_id=c.id))
    if c.estado not in ESTADOS_COT_EDITABLES:
        flash(f'La cotización está en "{ESTADOS_COT[c.estado]["nombre"]}". Para corregirla, cámbiala primero a Borrador, '
              f'Enviada o Aprobada.', 'error')
        return redirect(url_for('cot_detalle', cot_id=c.id))

    items_js = []
    for d in c.items:
        prod = d.producto
        item = {
            'id': (d.product_id_importbolts if d.origen_inventario == 'IMPORTBOLTS' else d.product_id),
            'sku': d.sku or (prod.sku if prod else 'GEN'),
            'nombre': d.descripcion or (prod.nombre if prod else (d.nombre_personalizado or 'Item')),
            'tipo': d.item_type, 'stock': 0, 'cantidad': d.cantidad, 'precio': d.precio_aplicado, 'subtotal': d.subtotal,
            'um': d.um or 'UND', 'origen_inventario': d.origen_inventario or 'ANCLAJES',
            'estado': (prod.estado or '') if (prod and hasattr(prod, 'estado')) else '',
            'precioBase': d.precio_base if d.precio_base is not None else d.precio_aplicado,
            'precio_catalogo_sistema': d.precio_catalogo_sistema or 0,
            'tipo_precio': d.tipo_precio_usado or 'Manual',
            'desc_tipo': d.desc_tipo or '', 'desc_valor': d.desc_valor or 0.0, 'desc_label': d.desc_label or '',
        }
        if d.item_type == 'PRODUCTO':
            item['stock'] = prod.stock_actual if prod else 0
            if prod:
                item['nombre'] = prod.nombre
                item['sku'] = prod.sku
        elif d.item_type == 'FABRICACION':
            item.update(titulo_glb=d.nombre_personalizado_titulo, descripcion_glb=d.nombre_personalizado, stock=9999,
                        um=d.um or 'SRV', origen_inventario='ANCLAJES',
                        nombre=f"<strong>{html.escape(d.nombre_personalizado_titulo or '')}</strong> {html.escape(d.nombre_personalizado or '')}")
        elif d.item_type == 'GLB':
            item.update(sku='GLB', titulo_glb=d.nombre_personalizado_titulo, descripcion_glb=d.nombre_personalizado, stock=9999,
                        um=d.um or 'GLB', origen_inventario='ANCLAJES',
                        nombre=f"<strong>{html.escape(d.nombre_personalizado_titulo or '')}</strong> {html.escape(d.nombre_personalizado or '')}",
                        componentes=[{'id': k.product_id, 'nombre': (k.product.nombre if k.product else k.nombre) or '',
                                      'qty': k.cantidad_requerida, 'stock_individual': k.product.stock_actual if k.product else 0}
                                     for k in d.kit_components])
        items_js.append(item)

    datos_cot = {
        'ruc': c.cliente.documento, 'nombre': c.cliente.nombre, 'dir_fiscal': c.cliente.direccion or '',
        'dir': c.direccion_envio or c.cliente.direccion or '', 'ubigeo': c.cliente.ubigeo or '',
        'departamento': c.cliente.departamento or '', 'provincia': c.cliente.provincia or '', 'distrito': c.cliente.distrito or '',
        'estado_sunat': c.cliente.estado or '', 'condicion_sunat': c.cliente.condicion or '',
        'contacto_id': c.contacto_id or '', 'atte': c.atencion or '', 'tel': c.contacto_telefono or '',
        'area': c.contacto_area or '', 'correo': c.contacto_correo or '', 'oc': c.orden_compra or '',
        'tipo_entrega': c.tipo_entrega or 'Recojo',
        'dias_habiles': '' if c.dias_habiles_entrega is None else str(c.dias_habiles_entrega),
        'fecha': c.fecha_entrega.strftime('%Y-%m-%d') if c.fecha_entrega else '',
        'condicion': c.condicion_pago or 'Contado', 'validez': c.validez_oferta or '5 días', 'obs': c.observacion or '',
        'agencia': c.agencia or 'NO REQUIERE', 'control_calidad': c.control_calidad or 'NO', 'penalidad': c.penalidad or 'NO',
        'moneda': c.moneda or 'USD', 'desc_tipo': c.descuento_tipo or 'MONTO', 'desc_valor': c.descuento_valor or 0,
        'origen': c.origen_inventario or 'ANCLAJES',
    }
    return render_template('cot_form.html', modo_edicion=True, orden=c, items_json=items_js, datos_cot=datos_cot,
                           tc=c.tipo_cambio or 1.0, **_cot_datos_formulario())


@app.route('/cotizaciones/guardar', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_guardar():
    """Crea o actualiza una cotización (JSON del formulario). Recalcula todos los montos en el servidor."""
    data = request.get_json(silent=True) or {}
    uid = session.get('user_id')
    cot_id = str(data.get('cot_id') or '').strip()
    items_in = data.get('items') or []
    ruc = (data.get('cliente_ruc') or '').strip()
    nombre_cli = (data.get('cliente_nombre') or '').strip()

    if not ruc or not nombre_cli:
        return {'status': 'error', 'msg': 'Elige o consulta el cliente (RUC / DNI y razón social).'}
    if not items_in:
        return {'status': 'error', 'msg': 'Agrega al menos un producto o servicio.'}
    if data.get('control_calidad') not in ('SI', 'NO') or data.get('penalidad') not in ('SI', 'NO'):
        return {'status': 'error', 'msg': 'Indica si requiere certificado de calidad y si aplica penalidad.'}

    c = None
    if cot_id:
        if not cot_id.isdigit():
            return {'status': 'error', 'msg': 'Cotización no válida.'}
        c = Cotizacion.query.get(int(cot_id))
        if not c:
            return {'status': 'error', 'msg': 'La cotización ya no existe.'}
        if not _cot_es_mia(c):
            return {'status': 'error', 'msg': 'Solo el vendedor dueño puede editar esta cotización.'}, 403
        if c.estado not in ESTADOS_COT_EDITABLES:
            return {'status': 'error', 'msg': f'La cotización está en "{ESTADOS_COT[c.estado]["nombre"]}": no se puede editar.'}

    try:
        # 1. CLIENTE (el mismo de siempre: se crea si es nuevo; solo se actualiza lo que viene con dato)
        cliente = Client.query.filter_by(documento=ruc).first()
        if not cliente:
            cliente = Client(documento=ruc[:20], nombre=nombre_cli[:100], direccion=(data.get('cliente_dir') or '')[:200],
                             telefono=(data.get('cliente_tel') or '')[:20] or None, contacto_nombre=(data.get('cliente_atte') or '')[:150] or None,
                             ubigeo=data.get('cliente_ubigeo') or None, distrito=data.get('cliente_distrito') or None,
                             provincia=data.get('cliente_provincia') or None, departamento=data.get('cliente_departamento') or None,
                             area=data.get('cliente_area') or None, correo=data.get('cliente_correo') or None,
                             rubro=data.get('cliente_rubro') or None, creado_por_id=uid, estado='ACTIVO', condicion='HABIDO',
                             last_updated=hora_peru(), updated_by=(session.get('username') or 'Sistema')[:50])
            db.session.add(cliente)
        else:
            cliente.nombre = nombre_cli[:100]
            if data.get('cliente_dir'):
                cliente.direccion = data['cliente_dir'][:200]
            for campo in ('ubigeo', 'distrito', 'provincia', 'departamento'):
                if data.get(f'cliente_{campo}'):
                    setattr(cliente, campo, data[f'cliente_{campo}'])
            if not cliente.telefono and data.get('cliente_tel'):
                cliente.telefono = data['cliente_tel'][:20]
        db.session.flush()

        # 2. MONTOS (recalculados aquí)
        moneda = 'PEN' if data.get('moneda') == 'PEN' else 'USD'
        tc = _cot_float(data.get('tc'), 1.0) or 1.0
        filas, subtotal_calc = [], 0.0
        for n, it in enumerate(items_in):
            tipo = it.get('tipo') if it.get('tipo') in ('PRODUCTO', 'FABRICACION', 'GLB') else 'PRODUCTO'
            cant = int(max(1, _cot_float(it.get('cantidad'), 1)))
            precio = max(0.0, _cot_float(it.get('precio_final_venta', it.get('precio')), 0.0))
            sub = round(cant * precio, 2)
            subtotal_calc += sub
            filas.append((n, it, tipo, cant, precio, sub))
        subtotal_calc = round(subtotal_calc, 2)
        desc_tipo = 'PORCENTAJE' if data.get('descuento_tipo') == 'PORCENTAJE' else 'MONTO'
        desc_valor = max(0.0, _cot_float(data.get('descuento_valor'), 0.0))
        if desc_tipo == 'PORCENTAJE':
            desc_valor = min(desc_valor, 100.0)
            monto_desc = round(subtotal_calc * desc_valor / 100, 2)
        else:
            monto_desc = round(min(desc_valor, subtotal_calc), 2)
        neto = round(subtotal_calc - monto_desc, 2)
        igv = round(neto * 0.18, 2)
        total = round(neto + igv, 2)

        # 3. CABECERA
        nueva = c is None
        if nueva:
            c = Cotizacion(vendedor_id=uid, estado='BORRADOR', creado_en=hora_peru())
        else:
            anterior = _cot_snapshot(c)
        ahora = hora_peru()
        c.cliente_id = cliente.id
        c.fecha = ahora
        contacto_id = str(data.get('contacto_id') or '').strip()
        c.contacto_id = int(contacto_id) if contacto_id.isdigit() else None
        c.atencion = (data.get('cliente_atte') or '').strip()[:150]
        c.contacto_telefono = (data.get('cliente_tel') or '').strip()[:30]
        c.contacto_area = (data.get('cliente_area') or '').strip()[:150]
        c.contacto_correo = (data.get('cliente_correo') or '').strip()[:150]
        c.orden_compra = (data.get('orden_compra') or '').strip()[:50]
        c.moneda, c.tipo_cambio = moneda, tc
        c.subtotal, c.igv, c.total = neto, igv, total
        c.descuento_tipo, c.descuento_valor, c.descuento_total = desc_tipo, desc_valor, monto_desc
        c.condicion_pago = (data.get('condicion_pago') or 'Contado')[:50]
        c.validez_oferta = (data.get('validez_oferta') or '5 días')[:50]
        c.fecha_vence = ahora.date() + timedelta(days=_cot_dias_validez(c.validez_oferta))
        c.observacion = (data.get('observacion') or '').strip()
        c.agencia = ((data.get('agencia') or '').strip() or 'NO REQUIERE')[:150]
        c.control_calidad, c.penalidad = data['control_calidad'], data['penalidad']
        c.tipo_entrega = 'Envio' if data.get('tipo_entrega') == 'Envio' else 'Recojo'
        c.direccion_envio = ('RECOJO EN TIENDA / ALMACÉN' if c.tipo_entrega == 'Recojo'
                             else (data.get('direccion_entrega') or cliente.direccion or ''))[:250]
        dias = str(data.get('dias_habiles_entrega') or '').strip().upper()
        c.dias_habiles_entrega = 0 if dias == 'HOY' else (min(int(dias), 365) if dias.isdigit() else None)
        try:
            c.fecha_entrega = datetime.strptime(data.get('fecha_entrega') or '', '%Y-%m-%d').date() if c.dias_habiles_entrega is None else None
        except ValueError:
            c.fecha_entrega = None

        # 4. ÍTEMS (con copia del código y la descripción)
        if not nueva:
            c.items = []
            db.session.flush()
        origen_cab = None
        for n, it, tipo, cant, precio, sub in filas:
            origen = 'IMPORTBOLTS' if (tipo == 'PRODUCTO' and it.get('origen_inventario') == 'IMPORTBOLTS') else 'ANCLAJES'
            item = CotizacionItem(orden=n, item_type=tipo, origen_inventario=origen, cantidad=cant, precio_aplicado=precio,
                                  subtotal=sub, precio_base=_cot_float(it.get('precioBase', precio), precio),
                                  tipo_precio_usado=(it.get('tipo_precio') or 'Manual')[:50],
                                  desc_tipo=(it.get('desc_tipo') or '')[:10], desc_valor=_cot_float(it.get('desc_valor'), 0.0),
                                  desc_label=(it.get('desc_label') or '')[:100],
                                  um=((it.get('um') or '').strip().upper() or {'FABRICACION': 'SRV', 'GLB': 'GLB'}.get(tipo, 'UND'))[:10])
            if tipo == 'PRODUCTO':
                Modelo = get_modelo_stock(origen)
                prod = Modelo.query.get(int(it['id'])) if str(it.get('id') or '').isdigit() else None
                if not prod:
                    db.session.rollback()
                    return {'status': 'error', 'msg': f'El producto "{it.get("sku") or it.get("nombre")}" ya no existe en el inventario. Quítalo y vuelve a agregarlo.'}
                if origen == 'IMPORTBOLTS':
                    item.product_id_importbolts = prod.id
                else:
                    item.product_id = prod.id
                item.sku, item.descripcion = prod.sku, prod.nombre[:600]
                cat = it.get('precio_catalogo_sistema')
                item.precio_catalogo_sistema = _cot_float(cat, 0.0) if cat is not None else \
                    round((prod.precio_unidad or 0) * (tc if moneda == 'PEN' else 1), 6)
                origen_cab = origen_cab or origen
            else:
                titulo = (it.get('titulo_glb') or '').strip().upper()[:200]
                cuerpo = (it.get('descripcion_glb') or re.sub(r'<[^>]*>', '', it.get('nombre') or '')).strip().upper()
                item.nombre_personalizado_titulo, item.nombre_personalizado = titulo, cuerpo
                item.descripcion = f"{titulo} {cuerpo}".strip()[:600]
                item.precio_catalogo_sistema = _cot_float(it.get('precio_catalogo_sistema'), 0.0)
                if tipo == 'FABRICACION':
                    sku = (it.get('sku') or '').strip()
                    prod = Product.query.filter_by(sku=sku).first() if sku else None
                    if prod:
                        item.product_id = prod.id
                    item.sku = (sku or MAPA_SKU_SERVICIOS.get(titulo, 'SRV-GEN'))[:50]
                else:
                    item.sku = 'GLB-001'
                    for comp in (it.get('componentes') or []):
                        pid = int(comp['id']) if str(comp.get('id') or '').isdigit() else None
                        p_comp = Product.query.get(pid) if pid else None
                        item.kit_components.append(CotizacionKitComp(
                            product_id=p_comp.id if p_comp else None, nombre=((p_comp.nombre if p_comp else comp.get('nombre')) or '')[:500],
                            cantidad_requerida=int(max(1, _cot_float(comp.get('qty'), 1)))))
            c.items.append(item)
        c.origen_inventario = origen_cab or 'ANCLAJES'

        # 5. NÚMERO / HISTORIAL
        if nueva:
            if not _cot_numerar(c):
                db.session.rollback()
                return {'status': 'error', 'msg': 'No se pudo numerar la cotización. Inténtalo de nuevo.'}
            c.estado_fecha, c.estado_por = ahora, _cot_usuario()
            _cot_evento(c, 'CREADA', f"{c.numero} · {cliente.nombre} · {moneda} {total:,.2f} · {len(filas)} ítem(s)")
            registrar_log(f"Creó la cotización {c.numero} ({cliente.nombre}, {moneda} {total:,.2f})", 'bi-file-earmark-plus', 'text-success')
        else:
            if c.estado != 'BORRADOR':
                c.revision = (c.revision or 0) + 1
                det = f"Corregida → {c.numero_visual} (estaba {ESTADOS_COT[c.estado]['nombre']})"
            else:
                det = 'Borrador corregido'
            _cot_evento(c, 'EDITADA', f"{det} · {anterior['moneda']} {anterior['total']:,.2f} → {moneda} {total:,.2f}", datos=anterior)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Error al guardar la cotización")
        return {'status': 'error', 'msg': f'No se pudo guardar: {e}'}, 500

    return {'status': 'success', 'cot_id': c.id, 'numero': c.numero_visual, 'nueva': nueva,
            'url_pdf': url_for('cot_pdf', cot_id=c.id), 'url_detalle': url_for('cot_detalle', cot_id=c.id),
            'url_editar': url_for('cot_editar', cot_id=c.id), 'url_lista': url_for('cot_lista'),
            'url_nueva': url_for('cot_nueva')}


# ------------------------------------------------ DETALLE ------------------------------------------------
@app.route('/cotizaciones/<int:cot_id>')
@_ruta_cot()
def cot_detalle(cot_id):
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_puede_ver(c):
        return "No autorizado", 403
    eventos = []
    for e in reversed(c.eventos):
        try:
            datos = json.loads(e.datos) if e.datos else None
        except ValueError:
            datos = None
        eventos.append((e, datos))
    return render_template('cot_detalle.html', c=c, eventos=eventos, es_mia=_cot_es_mia(c), hoy=hora_peru().date(),
                           MOTIVOS_COT=MOTIVOS_COT, EDITABLES=ESTADOS_COT_EDITABLES, texto_entrega=_cot_texto_entrega(c),
                           duplicada_de=Cotizacion.query.get(c.duplicada_de_id) if c.duplicada_de_id else None)


# ------------------------------------------------ PDF (la misma plantilla de siempre) ------------------------------------------------
@app.route('/cotizaciones/<int:cot_id>/pdf')
@_ruta_cot()
def cot_pdf(cot_id):
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_puede_ver(c):
        return "No autorizado", 403
    v = c.vendedor
    simbolo = "S/" if c.moneda == 'PEN' else "$"
    nombre_moneda = "SOLES" if c.moneda == 'PEN' else "DOLARES AMERICANOS"
    lista_items = [{'item': n, 'sku': i.sku or 'SERV', 'um': i.um or 'UND', 'desc': _cot_descripcion_html(i), 'cant': i.cantidad,
                    'unit': f"{i.precio_aplicado:,.2f}", 'subtotal': f"{i.subtotal:,.2f}"} for n, i in enumerate(c.items, start=1)]
    try:
        entera = int(c.total or 0)
        dec = int(round(((c.total or 0) - entera) * 100))
        if dec == 100:
            entera, dec = entera + 1, 0
        total_letras = f"{num2words(entera, lang='es').upper()} CON {dec:02d}/100 {nombre_moneda}"
    except Exception:
        total_letras = "---"
    texto_entrega = _cot_texto_entrega(c)
    if c.dias_habiles_entrega is None and not c.fecha_entrega:
        texto_entrega = "A coordinar"
    context = {
        'titulo_documento': 'COTIZACIÓN',
        'codigo_pedido': c.numero_visual,
        'mostrar_precios': True,
        'fecha': c.fecha.strftime("%d/%m/%Y") if c.fecha else '',
        'cliente_nombre': c.cliente.nombre,
        'cliente_ruc': c.cliente.documento,
        'cliente_direccion_fiscal': c.cliente.direccion or '',
        'cliente_telefono': c.contacto_telefono or c.cliente.telefono or "",
        'contacto_atte': c.atencion or "",
        'orden_compra': c.orden_compra or "",
        'vendedor_celular': (v.celular or "") if v else "",
        'tipo_entrega': c.tipo_entrega,
        'lugar_entrega': c.direccion_envio or '',
        'plazo_entrega': texto_entrega,
        'vendedor_nombre': v.nombre_completo if v else '',
        'vendedor_cargo': (v.cargo_formal or "Asesor Comercial") if v else "Asesor Comercial",
        'vendedor_email': (v.email_empresa or "ventas@importbolts.com") if v else "ventas@importbolts.com",
        'tbl_contents': lista_items,
        'simbolo': simbolo,
        'subtotal_bruto': f"{c.subtotal_bruto:,.2f}",
        'label_descuento': (f"DESCUENTO ({c.descuento_valor:g}%)" if c.descuento_tipo == 'PORCENTAJE' else "DESCUENTO"),
        'monto_descuento': f"- {(c.descuento_total or 0):,.2f}",
        'subtotal_neto': f"{(c.subtotal or 0):,.2f}",
        'igv': f"{(c.igv or 0):,.2f}",
        'total': f"{(c.total or 0):,.2f}",
        'son_letras': total_letras,
        'condicion_pago': c.condicion_pago or "Contado",
        'validez': c.validez_oferta or "5 días",
        'observacion': c.observacion or "",
        'logo_path': os.path.join(app.root_path, 'static', 'img', 'logo.png').replace('\\', '/'),
        'bancos_path': os.path.join(app.root_path, 'static', 'img', 'bancos.png').replace('\\', '/'),
    }
    html_pdf = render_template('pdf_cotizacion.html', **context)
    buf = io.BytesIO()
    res = pisa.CreatePDF(src=html_pdf, dest=buf, encoding='utf-8')
    if res.err:
        return "<h3>No se pudo generar el PDF de la cotización.</h3>", 500
    buf.seek(0)
    nombre = "".join(ch for ch in f"{c.numero_visual}_{c.cliente.nombre[:20]}" if ch.isalnum() or ch in (' ', '.', '-', '_')).strip()
    return send_file(buf, as_attachment=request.args.get('ver') != '1', download_name=f"{nombre}.pdf", mimetype='application/pdf')


# ------------------------------------------------ ESTADOS ------------------------------------------------
def _cot_subir_oc(c, archivo):
    """Sube la OC del cliente a S3 (PDF o foto). Las anteriores quedan NO vigentes (no se borran). Devuelve error o None."""
    nombre = archivo.filename or ''
    ext = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if ext not in COT_EXT_DOC:
        return 'La OC debe ser PDF o foto (JPG, PNG, WEBP).'
    datos = archivo.read()
    if not datos:
        return 'El archivo está vacío.'
    if len(datos) > COT_MAX_BYTES:
        return 'El archivo pesa más de 10 MB.'
    cab = datos[:12]
    if (ext == 'pdf' and not cab.startswith(b'%PDF')) or (ext in ('jpg', 'jpeg') and not cab.startswith(b'\xff\xd8\xff')) \
            or (ext == 'png' and not cab.startswith(b'\x89PNG')) or (ext == 'webp' and not (cab[:4] == b'RIFF' and cab[8:12] == b'WEBP')):
        return f'"{nombre}" no es un archivo válido (o su extensión no coincide).'
    key = f"cotizaciones/{c.numero}/oc_{uuid.uuid4().hex[:12]}.{ext}"
    s3_client.upload_fileobj(io.BytesIO(datos), S3_BUCKET_NAME, key, ExtraArgs={'ContentType': COT_EXT_DOC[ext]})
    for d in c.docs:
        if d.tipo == 'OC' and d.vigente:
            d.vigente = False
    c.docs.append(CotizacionDoc(tipo='OC', s3_key=key, nombre=secure_filename(nombre)[:200] or f'oc.{ext}',
                                content_type=COT_EXT_DOC[ext], bytes=len(datos), vigente=True, subido_por=_cot_usuario(),
                                fecha=hora_peru()))
    _cot_evento(c, 'OC', f"Adjuntó la OC del cliente: {nombre[:150]}")
    return None


@app.route('/cotizaciones/<int:cot_id>/estado', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_estado(cot_id):
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede cambiar el estado.'}, 403
    f = request.form
    nuevo = (f.get('estado') or '').strip().upper()
    actual = c.estado
    if nuevo == 'RESTAURAR':
        if actual != 'ANULADA':
            return {'status': 'error', 'msg': 'Solo se restaura una cotización anulada.'}
        nuevo = c.estado_previo if c.estado_previo in ESTADOS_COT and c.estado_previo != 'ANULADA' else 'BORRADOR'
    elif actual == 'ANULADA':
        return {'status': 'error', 'msg': 'Está anulada: primero restáurala.'}
    if nuevo not in ESTADOS_COT:
        return {'status': 'error', 'msg': 'Estado no válido.'}
    if nuevo == actual and nuevo != 'APROBADA':
        return {'status': 'error', 'msg': f'Ya está en "{ESTADOS_COT[nuevo]["nombre"]}".'}

    cat = (f.get('motivo_categoria') or '').strip()[:100]
    det = (f.get('motivo_detalle') or '').strip()[:300]
    if nuevo in ('PERDIDA', 'ANULADA'):
        if not cat:
            return {'status': 'error', 'msg': 'Elige el motivo.'}
        if cat == 'Otro' and not det:
            return {'status': 'error', 'msg': 'Escribe el motivo.'}

    ahora = hora_peru()
    try:
        if nuevo == 'APROBADA':
            oc = (f.get('orden_compra') or '').strip()[:50]
            if oc and oc != (c.orden_compra or ''):
                _cot_evento(c, 'OC', f"N° de OC del cliente: {c.orden_compra or '—'} → {oc}")
                c.orden_compra = oc
            archivo = request.files.get('archivo')
            if archivo and archivo.filename:
                err = _cot_subir_oc(c, archivo)
                if err:
                    db.session.rollback()
                    return {'status': 'error', 'msg': err}
            if actual != 'APROBADA':
                c.fecha_aprobada = ahora
        if nuevo == 'VENTA':
            c.fecha_venta = ahora
            c.fecha_aprobada = c.fecha_aprobada or ahora
        if nuevo != actual:
            if nuevo == 'ANULADA':
                c.estado_previo = actual
            c.estado, c.estado_fecha, c.estado_por = nuevo, ahora, _cot_usuario()
            if nuevo in ('PERDIDA', 'ANULADA'):
                c.motivo_categoria, c.motivo_detalle = cat, det
            else:
                c.motivo_categoria = c.motivo_detalle = None
            txt = f"{ESTADOS_COT[actual]['nombre']} → {ESTADOS_COT[nuevo]['nombre']}"
            if f.get('estado', '').upper() == 'RESTAURAR':
                txt = f"Restaurada ({txt})"
            if cat:
                txt += f" · Motivo: {cat}" + (f" ({det})" if det else '')
            elif det:
                txt += f" · {det}"
            _cot_evento(c, 'ESTADO', txt)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Error al cambiar el estado de la cotización")
        return {'status': 'error', 'msg': f'No se pudo guardar: {e}'}, 500
    return {'status': 'success', 'msg': f"{c.numero_visual}: {ESTADOS_COT[c.estado]['nombre']}", 'estado': c.estado}


@app.route('/cotizaciones/<int:cot_id>/oc', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_oc_subir(cot_id):
    """Adjuntar o reemplazar la OC del cliente (y su número) sin cambiar el estado."""
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede adjuntar la OC.'}, 403
    if c.estado == 'ANULADA':
        return {'status': 'error', 'msg': 'Está anulada: primero restáurala.'}
    try:
        oc = (request.form.get('orden_compra') or '').strip()[:50]
        if oc and oc != (c.orden_compra or ''):
            _cot_evento(c, 'OC', f"N° de OC del cliente: {c.orden_compra or '—'} → {oc}")
            c.orden_compra = oc
        archivo = request.files.get('archivo')
        if archivo and archivo.filename:
            err = _cot_subir_oc(c, archivo)
            if err:
                db.session.rollback()
                return {'status': 'error', 'msg': err}
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return {'status': 'error', 'msg': f'No se pudo guardar: {e}'}, 500
    return {'status': 'success', 'msg': 'OC guardada.'}


@app.route('/cotizaciones/documento/<int:doc_id>')
@_ruta_cot()
def cot_doc_ver(doc_id):
    d = CotizacionDoc.query.get_or_404(doc_id)
    if not _cot_puede_ver(d.cotizacion):
        return "No autorizado", 403
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=d.s3_key)
    except Exception as e:
        return f"<h3>No se pudo recuperar el archivo</h3><p>{html.escape(str(e))}</p>", 404
    resp = send_file(io.BytesIO(obj['Body'].read()), mimetype=d.content_type or 'application/octet-stream',
                     as_attachment=request.args.get('download') == '1', download_name=d.nombre or 'oc')
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Cache-Control'] = 'private, max-age=300'
    return resp


@app.route('/cotizaciones/<int:cot_id>/nota', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_nota(cot_id):
    """Nota de seguimiento (solo para el sistema, no sale en el PDF): 'llamé al cliente', 'pidió rebaja'..."""
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede anotar seguimiento.'}, 403
    txt = (request.form.get('nota') or '').strip()
    if not txt:
        return {'status': 'error', 'msg': 'Escribe la nota.'}
    _cot_evento(c, 'NOTA', txt[:500])
    db.session.commit()
    return {'status': 'success'}


@app.route('/cotizaciones/<int:cot_id>/duplicar', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_duplicar(cot_id):
    """Copia la cotización (cliente, condiciones e ítems) como un BORRADOR nuevo con su propio número."""
    o = Cotizacion.query.get_or_404(cot_id)
    if not _cot_puede_ver(o):
        return {'status': 'error', 'msg': 'No autorizado.'}, 403
    ahora = hora_peru()
    try:
        c = Cotizacion(vendedor_id=session.get('user_id'), estado='BORRADOR', creado_en=ahora, fecha=ahora, duplicada_de_id=o.id,
                       estado_fecha=ahora, estado_por=_cot_usuario())
        for campo in ('cliente_id', 'atencion', 'contacto_telefono', 'contacto_area', 'contacto_correo',
                      'origen_inventario', 'moneda', 'tipo_cambio', 'subtotal', 'igv', 'total', 'descuento_tipo', 'descuento_valor',
                      'descuento_total', 'condicion_pago', 'validez_oferta', 'observacion', 'agencia', 'control_calidad', 'penalidad',
                      'tipo_entrega', 'direccion_envio', 'fecha_entrega', 'dias_habiles_entrega'):
            setattr(c, campo, getattr(o, campo))
        if o.vendedor_id == c.vendedor_id:
            c.contacto_id = o.contacto_id       # el contacto es del vendedor: solo se copia si es el mismo
        c.fecha_vence = ahora.date() + timedelta(days=_cot_dias_validez(c.validez_oferta))
        for i in o.items:
            ni = CotizacionItem()
            for campo in ('orden', 'item_type', 'origen_inventario', 'product_id', 'product_id_importbolts', 'sku', 'descripcion', 'um',
                          'nombre_personalizado', 'nombre_personalizado_titulo', 'cantidad', 'precio_aplicado',
                          'precio_catalogo_sistema', 'precio_base', 'tipo_precio_usado', 'subtotal', 'desc_tipo', 'desc_valor', 'desc_label'):
                setattr(ni, campo, getattr(i, campo))
            for k in i.kit_components:
                ni.kit_components.append(CotizacionKitComp(product_id=k.product_id, nombre=k.nombre, cantidad_requerida=k.cantidad_requerida))
            c.items.append(ni)
        if not _cot_numerar(c):
            db.session.rollback()
            return {'status': 'error', 'msg': 'No se pudo numerar la cotización. Inténtalo de nuevo.'}
        _cot_evento(c, 'CREADA', f"Duplicada de {o.numero_visual}")
        _cot_evento(o, 'DUPLICADA', f"Se copió como {c.numero}")
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return {'status': 'error', 'msg': f'No se pudo duplicar: {e}'}, 500
    return {'status': 'success', 'msg': f'Se creó {c.numero} (borrador).', 'url': url_for('cot_editar', cot_id=c.id)}


# ------------------------------------------------ CONTACTOS (desactivar en vez de borrar) ------------------------------------------------
@app.route('/cotizaciones/api/contactos/<documento>')
@_ruta_cot(como_json=True)
def cot_api_contactos(documento):
    """Contactos del vendedor para ese cliente (activos e inactivos, marcados). vendedor_id: contexto del Directorio."""
    cliente = Client.query.filter_by(documento=documento).first()
    if not cliente:
        return {'status': 'success', 'contactos': []}
    q = ClientContact.query.filter_by(client_id=cliente.id)
    vid = request.args.get('vendedor_id', '')
    if vid.isdigit() and (_cot_ve_todo() or int(vid) == session.get('user_id')):
        q = q.filter(ClientContact.creado_por_id == int(vid))
    else:
        q = q.filter(ClientContact.creado_por_id == session.get('user_id'))
    contactos = q.order_by(ClientContact.created_at.desc()).all()
    bajas = _cot_contactos_baja_ids([x.id for x in contactos])
    return {'status': 'success', 'contactos': [{
        'id': x.id, 'nombre': x.nombre, 'telefono': x.telefono or '', 'area': x.area or '', 'correo': x.correo or '',
        'fecha': x.created_at.strftime('%d/%m/%Y') if x.created_at else '', 'activo': x.id not in bajas,
        'vendedor_nombre': x.creado_por.nombre_completo if x.creado_por else 'Sin asignar'} for x in contactos]}


@app.route('/cotizaciones/api/contacto/<int:contacto_id>/<accion>', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_api_contacto_estado(contacto_id, accion):
    if accion not in ('desactivar', 'reactivar'):
        return {'status': 'error', 'msg': 'Acción no válida.'}, 400
    x = ClientContact.query.get_or_404(contacto_id)
    if x.creado_por_id != session.get('user_id') and not _cot_ve_todo():
        return {'status': 'error', 'msg': 'Solo el dueño del contacto puede cambiarlo.'}, 403
    b = CotContactoBaja.query.filter_by(contacto_id=x.id).first()
    inactivo = accion == 'desactivar'
    if not b:
        b = CotContactoBaja(contacto_id=x.id)
        db.session.add(b)
    b.inactivo, b.fecha, b.por = inactivo, hora_peru(), _cot_usuario()
    registrar_log_contacto(x.client_id, x.id, 'DESACTIVADO' if inactivo else 'REACTIVADO',
                           nombre=x.nombre, telefono=x.telefono, area=x.area, correo=x.correo)
    db.session.commit()
    return {'status': 'success', 'msg': 'Contacto desactivado.' if inactivo else 'Contacto reactivado.'}


# ------------------------------------------------ v41.1 · CATÁLOGO Y STOCK DE LAS 2 EMPRESAS ------------------------------------------------
def _cot_fecha_corta(f):
    return f.strftime('%d/%m/%y') if f else ''


@app.route('/cotizaciones/api/productos')
@_ruta_cot(como_json=True)
def cot_api_productos():
    """Catálogo COMPLETO del inventario elegido (se carga una vez y se filtra en el navegador: familia, calidad y búsqueda
    al instante). Cada producto trae también el stock del MISMO código en la otra empresa (None si allí no existe)."""
    inv = 'IMPORTBOLTS' if request.args.get('inv') == 'IMPORTBOLTS' else 'ANCLAJES'
    anc = Product.query.with_entities(Product.id, Product.sku, Product.nombre, Product.categoria, Product.calidad,
                                       Product.stock_actual, Product.precio_unidad, Product.estado) \
        .filter(Product.es_shadow_importbolts.isnot(True), Product.activo.is_(True)).all()
    ib = ProductImportBolts.query.with_entities(ProductImportBolts.id, ProductImportBolts.sku, ProductImportBolts.nombre,
                                                ProductImportBolts.categoria, ProductImportBolts.calidad,
                                                ProductImportBolts.stock_actual, ProductImportBolts.precio_unidad,
                                                ProductImportBolts.estado) \
        .filter(ProductImportBolts.activo.is_(True)).all()
    propios, otros = (ib, anc) if inv == 'IMPORTBOLTS' else (anc, ib)
    stock_otro = {p.sku: (p.stock_actual or 0) for p in otros}
    return {'inv': inv, 'productos': [{
        'id': p.id, 'sku': p.sku, 'nombre': p.nombre, 'familia': p.categoria or '', 'calidad': p.calidad or '',
        'stock': p.stock_actual or 0, 'p_unidad': p.precio_unidad or 0, 'estado': p.estado or '',
        'otro': stock_otro.get(p.sku)} for p in sorted(propios, key=lambda x: x.sku or '')]}


def _cot_movs(Modelo, prod_id, n):
    movs = Modelo.query.filter_by(product_id=prod_id).order_by(Modelo.fecha.desc(), Modelo.id.desc()).limit(n).all()
    hoy = hora_peru().date()
    return [{'fecha': _cot_fecha_corta(m.fecha), 'dias': (hoy - m.fecha.date()).days if m.fecha else None,
             'tipo': (m.tipo or '').upper(), 'cantidad': m.cantidad, 'stock': m.stock_nuevo,
             'motivo': (m.motivo or '')[:60], 'quien': (m.cliente_razon or m.razon_social_proveedor or '')[:60],
             'ref': (m.referencia or m.oc_cliente or '')[:40]} for m in movs]


@app.route('/cotizaciones/api/movimientos')
@_ruta_cot(como_json=True)
def cot_api_movimientos():
    """Stock y últimos movimientos (Kardex) de uno o varios códigos en las DOS empresas. ?skus=A,B&n=3 (máx. 40 códigos).
    No manda costos ni precios de compra."""
    skus = [s.strip() for s in (request.args.get('skus') or '').split(',') if s.strip()][:40]
    n = min(max(request.args.get('n', 3, type=int), 1), 10)
    datos = {}
    for sku in dict.fromkeys(skus):
        pa = Product.query.filter(Product.sku == sku, Product.es_shadow_importbolts.isnot(True)).first()
        pi = ProductImportBolts.query.filter_by(sku=sku).first()
        datos[sku] = {
            'nombre': (pa or pi).nombre if (pa or pi) else '',
            'ANCLAJES': {'existe': bool(pa), 'stock': (pa.stock_actual or 0) if pa else None, 'ubicacion': (pa.ubicacion or '') if pa else '',
                         'movs': _cot_movs(ProductMovement, pa.id, n) if pa else []},
            'IMPORTBOLTS': {'existe': bool(pi), 'stock': (pi.stock_actual or 0) if pi else None, 'ubicacion': (pi.ubicacion or '') if pi else '',
                            'movs': _cot_movs(ProductMovementImportBolts, pi.id, n) if pi else []},
        }
    return {'status': 'success', 'datos': datos}
