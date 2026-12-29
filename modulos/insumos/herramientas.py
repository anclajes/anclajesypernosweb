# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v30 · HERRAMIENTAS (ACTIVOS) dentro de Insumos internos  ·  v42: dos tipos de herramienta y control completo
# Hay DOS tipos de herramienta (campo insumo.control, ver base.py):
#   · HERRAMIENTAS MENORES (CONSUMO): cúter, wincha, discos, brocas... Son insumos normales: stock, salida, gasto. Salen en la tableta.
#   · EQUIPOS Y HERRAMIENTAS (ACTIVO): taladro, amoladora... Cada unidad es UNA ficha con código (HER-00001) que se PRESTA y se DEVUELVE.
#   · Lo que estaba en la antigua categoría "HERRAMIENTAS" queda POR CLASIFICAR (pantalla Clasificar, con sugerencia automática).
# Ficha de un activo (este archivo):
#   · Alta: a mano (las antiguas) o PASÁNDOLA DESDE EL STOCK DE INSUMOS ("Por codificar": lo que entró por OC). El ingreso de la OC NO pide
#     marca / serie: solo avisa; la codificación se hace después dentro de Insumos → Herramientas → Por codificar. Sale del stock de insumos (Kardex "PASÓ A HERRAMIENTAS", no es gasto) con el precio de su lote y su OC.
#   · Entrega: PRÉSTAMO (a una persona, con fecha para devolver opcional; si se pasa queda "vencido") o DOTACIÓN fija (a una persona o
#     a un área). Firma en pantalla. Se puede entregar / recibir VARIAS a la vez, y pasarla de una persona a otra (traspaso).
#   · Estados: En almacén → En uso → (devolución) En almacén / Malograda (por evaluar) / En reparación (taller, costo) → Baja.
#   · BAJA (malograda sin arreglo, fin de vida útil, perdida, robo...): la pide Almacén y la APRUEBA Logística o Gerencia.
#   · Constancia de cargo por trabajador (o área), para imprimir y firmar.
# Este archivo NO se importa: app.py lo carga (lista MODULOS_EN_ARCHIVOS), después de los de insumos. Ver MAPA.md.
# =====================================================================================
from models import Herramienta, HerramientaMovimiento     # los modelos nuevos se importan aquí (app.py solo importa los suyos)
from flask import abort

ROLES_HERR_BAJA = ['admin', 'logistica']          # aprueban la baja
CATEGORIA_HERRAMIENTAS = CATEGORIA_HERR_ACTIVO    # (v42) categoría por defecto de las herramientas con código
HERR_ESTADOS = {
    'DISPONIBLE': {'txt': 'En almacén', 'color': '#15803d', 'icono': 'bi-box-seam'},
    'ASIGNADA': {'txt': 'En uso', 'color': '#1d4ed8', 'icono': 'bi-person-badge'},
    'MALOGRADA': {'txt': 'Malograda', 'color': '#c2410c', 'icono': 'bi-exclamation-triangle'},
    'EN_REPARACION': {'txt': 'En reparación', 'color': '#b45309', 'icono': 'bi-wrench-adjustable'},
    'BAJA_PEDIDA': {'txt': 'Baja por aprobar', 'color': '#dc2626', 'icono': 'bi-hourglass-split'},
    'DE_BAJA': {'txt': 'De baja', 'color': '#64748b', 'icono': 'bi-x-octagon'},
}
HERR_ESTADOS_VIVOS = ('DISPONIBLE', 'ASIGNADA', 'MALOGRADA', 'EN_REPARACION')     # desde estos se puede pedir la baja
HERR_TIPOS_ASIG = {'PRESTAMO': {'txt': 'Préstamo', 'ayuda': 'Temporal: la devuelve al terminar el trabajo'},
                   'DOTACION': {'txt': 'Dotación fija', 'ayuda': 'Se queda con la persona o en el área (su herramienta de trabajo)'}}
HERR_CONDICIONES = {'BUENA': 'Buena', 'CON_DESGASTE': 'Con desgaste', 'MALOGRADA': 'Malograda'}
HERR_MOTIVOS_BAJA = {'MALOGRADA': 'Malograda / sin reparación', 'FIN_VIDA_UTIL': 'Terminó su vida útil', 'PERDIDA': 'Perdida',
                     'ROBO': 'Robada', 'OTRO': 'Otro motivo'}
HERR_TIPOS_MOV = {'ALTA': 'Alta', 'ASIGNACION': 'Entregada', 'TRASPASO': 'Cambió de responsable', 'DEVOLUCION': 'Devuelta',
                  'MALOGRADA': 'Reportada malograda', 'REVISADA': 'Revisada: está bien', 'REPARACION': 'A reparación',
                  'REPARADA': 'Volvió de reparación', 'BAJA_PEDIDA': 'Baja pedida', 'BAJA': 'Dada de baja', 'BAJA_RECHAZADA': 'Baja rechazada',
                  'EDICION': 'Datos corregidos'}
HERR_MAX_ALTA = 50
# v42 · palabras que delatan una herramienta CON CÓDIGO (para sugerir al clasificar). Lo demás se sugiere "se gasta".
HERR_PALABRAS_ACTIVO = ('TALADRO', 'AMOLADORA', 'ROTOMARTILLO', 'MARTILLO DEMOLEDOR', 'DEMOLEDOR', 'ESMERIL', 'SOLDADORA', 'MAQUINA DE SOLDAR',
                        'COMPRESORA', 'COMPRESOR', 'SIERRA CIRCULAR', 'SIERRA SABLE', 'SIERRA DE MESA', 'TRONZADORA', 'CORTADORA', 'CALADORA',
                        'PULIDORA', 'LIJADORA', 'ATORNILLADOR', 'DESTORNILLADOR ELECTRICO', 'LLAVE DE IMPACTO', 'NIVEL LASER', 'MEDIDOR LASER',
                        'DISTANCIOMETRO', 'MULTIMETRO', 'PINZA AMPERIMETRICA', 'MEGOMETRO', 'TORQUIMETRO', 'ESCALERA', 'ANDAMIO', 'HIDROLAVADORA',
                        'ASPIRADORA', 'GENERADOR', 'GRUPO ELECTROGENO', 'MOTOSIERRA', 'TECLE', 'POLIPASTO', 'GATA HIDRAULICA', 'GATO HIDRAULICO',
                        'PISTOLA DE CALOR', 'PISTOLA DE IMPACTO', 'ROUTER', 'FRESADORA', 'TALADRO DE BANCO', 'PRENSA', 'BANCO DE TRABAJO',
                        'EXTENSION ELECTRICA', 'CARRETILLA', 'ESTOCA', 'TRANSPALETA', 'BATERIA', 'CARGADOR', 'EQUIPO', 'MAQUINA')
_herr_ok = False
_herr_mig_ok = False


def _asegurar_herr():
    global _herr_ok
    if _herr_ok:
        return
    try:
        Herramienta.__table__.create(bind=db.engine, checkfirst=True)
        HerramientaMovimiento.__table__.create(bind=db.engine, checkfirst=True)
        # v42: préstamo / dotación, fecha para devolver, reparación (taller y costo)
        _agregar_columnas_si_faltan('herramienta', [('tipo_asignacion', 'VARCHAR(10)'), ('devolver_hasta', 'DATE'),
                                                    ('reparacion_taller', 'VARCHAR(150)'), ('fecha_reparacion', 'TIMESTAMP')])
        _agregar_columnas_si_faltan('herramienta_movimiento', [('costo', 'FLOAT'), ('taller', 'VARCHAR(150)')])
        _herr_ok = True
    except Exception as e:
        print(f"Aviso: no se pudo preparar Herramientas: {e}")


def _herr_migrar_v42():
    """UNA vez: crea las dos categorías nuevas y clasifica lo que ya se puede. Lo que estaba en "HERRAMIENTAS" queda POR CLASIFICAR
    (control vacío), salvo lo que ya se había pasado al registro de herramientas (eso es ACTIVO seguro)."""
    global _herr_mig_ok
    if _herr_mig_ok:
        return
    try:
        _agregar_columnas_si_faltan('insumo', [('control', 'VARCHAR(10)')])
        if SystemConfig.query.get('herr_v42_clasif'):
            _herr_mig_ok = True
            return
        cats = {(v.valor or '').upper() for v in CatalogoValor.query.filter_by(tipo='INSUMO_CATEGORIA').all()}
        for nombre in (CATEGORIA_HERR_CONSUMO, CATEGORIA_HERR_ACTIVO):
            if nombre not in cats:
                db.session.add(CatalogoValor(tipo='INSUMO_CATEGORIA', valor=nombre, activo=True, es_predeterminado=False))
        con_registro = {i for (i,) in db.session.query(Herramienta.insumo_id).filter(Herramienta.insumo_id.isnot(None)).distinct().all()}
        for ins in Insumo.query.filter(Insumo.control.is_(None)).all():
            c = _control_por_categoria(ins.categoria)
            if c is None and ins.id in con_registro:
                ins.control, ins.categoria = 'ACTIVO', CATEGORIA_HERR_ACTIVO
            else:
                ins.control = c
        db.session.add(SystemConfig(key='herr_v42_clasif', value='1', updated_by='Sistema'))
        db.session.commit()
        _herr_cerrar_categoria_antigua()
        _herr_mig_ok = True
    except Exception as e:
        db.session.rollback()
        print(f"Aviso: herramientas v42 (clasificación inicial) pendiente: {e}")


def _herr_cerrar_categoria_antigua():
    """Cuando ya no queda ningún insumo en la antigua categoría "HERRAMIENTAS", se desactiva en el catálogo (para no volver a usarla)."""
    try:
        if Insumo.query.filter(func.upper(Insumo.categoria) == CATEGORIA_HERR_ANTIGUA).first():
            return
        cambio = False
        for v in CatalogoValor.query.filter_by(tipo='INSUMO_CATEGORIA').all():
            if (v.valor or '').upper() == CATEGORIA_HERR_ANTIGUA and v.activo:
                v.activo, cambio = False, True
        if cambio:
            db.session.commit()
    except Exception:
        db.session.rollback()


with app.app_context():
    _asegurar_herr()
    _herr_migrar_v42()


def _ruta_herr(editar=False, baja=False):
    def deco(f):
        @_wraps_insumos(f)
        def envoltura(*args, **kwargs):
            rol = session.get('role')
            permitidos = ROLES_HERR_BAJA if baja else (ROLES_INSUMOS_EDITAN if editar else ROLES_INSUMOS_VEN)
            if rol not in permitidos:
                if request.method == 'POST':
                    flash('⛔ No tienes permiso para esto.')
                    return redirect(request.referrer or url_for('herramientas_lista'))
                return "Acceso denegado", 403
            _asegurar_insumos()
            _asegurar_herr()
            _herr_migrar_v42()
            return f(*args, **kwargs)
        return envoltura
    return deco


def _herr_siguiente_numero():
    n = 0
    for (c,) in db.session.query(Herramienta.codigo).all():
        m = re.match(r'HER-(\d+)$', c or '')
        if m:
            n = max(n, int(m.group(1)))
    return n + 1


def _herr_vida(h, hoy=None):
    """{'fin': fecha en que termina la vida útil, 'cumplida': bool, 'dias': días que faltan (negativo = pasada)} o None."""
    if not h.fecha_compra or not h.vida_util_meses:
        return None
    hoy = hoy or hora_peru().date()
    meses = h.fecha_compra.month - 1 + int(h.vida_util_meses)
    anio, mes = h.fecha_compra.year + meses // 12, meses % 12 + 1
    import calendar
    fin = date(anio, mes, min(h.fecha_compra.day, calendar.monthrange(anio, mes)[1]))
    return {'fin': fin, 'cumplida': fin <= hoy, 'dias': (fin - hoy).days}


app.add_template_global(_herr_vida, 'herr_vida')


def _herr_mov(h, tipo, ahora, trabajador=None, area=None, condicion=None, nota=None, firma=None, foto=None, taller=None):
    m = HerramientaMovimiento(herramienta_id=h.id, fecha=ahora, tipo=tipo, trabajador_id=trabajador.id if trabajador else None,
                              area_id=area.id if area else None, condicion=condicion, nota=(nota or '')[:500] or None, taller=taller,
                              firma_s3_key=firma, foto_s3_key=foto, usuario=session.get('nombre', '') or session.get('username', ''),
                              user_id=session.get('user_id'))
    db.session.add(m)
    return m


def _herr_subir_firma(data_url, h, claves):
    """Firma dibujada en pantalla -> S3 (None si no firmó). ValueError si no es válida."""
    if not data_url:
        return None
    if not data_url.startswith('data:image/png;base64,'):
        raise ValueError('Firma no válida.')
    datos = base64.b64decode(data_url.split(',', 1)[1], validate=True)
    if not datos.startswith(b'\x89PNG\r\n\x1a\n') or len(datos) > 400 * 1024:
        raise ValueError('Firma no válida o demasiado grande.')
    key = f"herramientas/firmas/{h.codigo}_{uuid.uuid4().hex[:10]}.png"
    s3_client.upload_fileobj(io.BytesIO(datos), S3_BUCKET_NAME, key, ExtraArgs={'ContentType': 'image/png'})
    claves.append(key)
    return key


def _herr_subir_foto(archivo, h, claves):
    """Foto / PDF opcional (evidencia de la baja, foto de la herramienta) -> S3. (key, None) o (None, error)."""
    if not archivo or not archivo.filename:
        return None, None
    ok, info = _validar_documento_kardex(archivo)
    if not ok:
        return None, info
    ext, mime, _t = info
    key = f"herramientas/fotos/{h.codigo}_{uuid.uuid4().hex[:10]}.{ext}"
    archivo.stream.seek(0)
    s3_client.upload_fileobj(archivo.stream, S3_BUCKET_NAME, key, ExtraArgs={'ContentType': mime})
    claves.append(key)
    return key, None


def _herr_trabajador(f, campo='trabajador_id'):
    t = InsumoTrabajador.query.get(f.get(campo, type=int)) if f.get(campo, type=int) else None
    return t if t and t.activo else None


def _herr_area(f, campo='area_id'):
    a = InsumoArea.query.get(f.get(campo, type=int)) if f.get(campo, type=int) else None
    return a if a and a.activo else None


def _herr_pendientes_insumos():
    """POR CODIFICAR: stock de insumos marcados como herramienta con código (control ACTIVO) que todavía no pasó al registro:
    [(insumo, empresa, cantidad)]. (v42: ya no mira el texto de la categoría.)"""
    try:
        filas = (db.session.query(Insumo, InsumoStock).join(InsumoStock, InsumoStock.insumo_id == Insumo.id)
                 .filter(Insumo.control == 'ACTIVO', InsumoStock.stock_actual > 1e-9).all())
    except Exception:
        db.session.rollback()
        return []
    return [(i, st.empresa, float(st.stock_actual or 0)) for i, st in sorted(filas, key=lambda x: (x[0].codigo, x[1].empresa))]


def _herr_compra_de_lote(lote):
    """v32 · De dónde vino un lote del stock de insumos: el ingreso (factura), su OC y los documentos de ambos.
    Sirve para la ficha de la herramienta y para ver, antes de pasar, con qué precio y papeles pasa cada unidad."""
    r = {'lote': lote, 'ingreso': None, 'oc': None, 'docs_oc': [], 'docs_ing': [], 'origen': None}
    if not lote:
        return r
    try:
        ing = InsumoIngreso.query.get(lote.ingreso_id) if lote.ingreso_id else None
        r['ingreso'] = ing
        if ing:
            ocs, docs = _ocs_de_ingresos([ing])
            r['oc'] = ocs.get(ing.id)
            r['docs_oc'] = docs.get(r['oc'].id, []) if r['oc'] else []
            r['docs_ing'] = (InsumoDocumento.query.filter(InsumoDocumento.ingreso_id == ing.id, InsumoDocumento.tipo != 'SALIDA_FIRMADA')
                             .order_by(InsumoDocumento.id).all())
        else:
            r['origen'] = {'INICIAL': 'Saldo anterior (de antes de los lotes)', 'EXCEL': 'Carga Excel del inventario',
                           'DEVOLUCION': 'Devolución'}.get(lote.origen, lote.origen)
    except Exception:      # (sin rollback: se usa también en medio de "Pasar", que todavía no guardó)
        app.logger.exception("No se pudo leer la compra del lote %s", getattr(lote, 'id', None))
    return r


def _herr_por_clasificar():
    """v42 · insumos sin decir si se gastan o son herramientas con código (lo que estaba en la antigua categoría HERRAMIENTAS)."""
    try:
        return Insumo.query.filter(Insumo.control.is_(None)).order_by(Insumo.descripcion).all() if _herr_mig_ok else []
    except Exception:
        db.session.rollback()
        return []


def _herr_sugerir_control(ins):
    """Sugerencia para clasificar: ACTIVO si el nombre suena a equipo (taladro, amoladora...), si no CONSUMO."""
    txt = ' ' + _clave_alfabetica(ins.descripcion or '').upper() + ' '
    return 'ACTIVO' if any(re.search(r'\b' + re.escape(p) + r'\b', txt) for p in HERR_PALABRAS_ACTIVO) else 'CONSUMO'


def _herr_vencida(h, hoy=None):
    """Préstamo con fecha para devolver ya pasada."""
    return bool(h.estado == 'ASIGNADA' and h.devolver_hasta and h.devolver_hasta < (hoy or hora_peru().date()))


app.add_template_global(_herr_vencida, 'herr_vencida')


def _herr_avisos_nav():
    """Número para la pestaña Herramientas: bajas por aprobar (Logística / Gerencia) + insumos por clasificar + préstamos vencidos."""
    try:
        if not _herr_ok:
            return 0
        n = Herramienta.query.filter_by(estado='BAJA_PEDIDA').count() if session.get('role') in ROLES_HERR_BAJA else 0
        if session.get('role') in ROLES_INSUMOS_EDITAN:
            n += Insumo.query.filter(Insumo.control.is_(None)).count() if _herr_mig_ok else 0
            n += len(_herr_pendientes_insumos())          # herramientas con código en stock que faltan codificar
            n += Herramienta.query.filter(Herramienta.estado == 'ASIGNADA', Herramienta.devolver_hasta.isnot(None),
                                          Herramienta.devolver_hasta < hora_peru().date()).count()
        return n
    except Exception:
        db.session.rollback()
        return 0


app.add_template_global(_herr_avisos_nav, 'herr_avisos_nav')


def _herr_bajas_por_aprobar():
    try:
        return Herramienta.query.filter_by(estado='BAJA_PEDIDA').count() if _herr_ok else 0
    except Exception:
        db.session.rollback()
        return 0


app.add_template_global(_herr_bajas_por_aprobar, 'herr_bajas_por_aprobar')


def _herr_ctx():
    return dict(estados=HERR_ESTADOS, condiciones=HERR_CONDICIONES, motivos_baja=HERR_MOTIVOS_BAJA, tipos_mov=HERR_TIPOS_MOV, tipos_asig=HERR_TIPOS_ASIG,
                empresas=EMPRESAS_INSUMOS, puede_editar=session.get('role') in ROLES_INSUMOS_EDITAN,
                puede_baja=session.get('role') in ROLES_HERR_BAJA, seccion='herramientas')


# ---------------------------- LISTA ----------------------------
@app.route('/insumos/herramientas')
@_ruta_herr()
def herramientas_lista():
    estado = request.args.get('estado', 'activas')
    empresa = request.args.get('empresa', 'TODAS')
    q = ' '.join((request.args.get('q') or '').split())
    trabajador_id = request.args.get('trabajador_id', type=int)
    area_id = request.args.get('area_id', type=int)
    vida = request.args.get('vida') == '1'
    todas = Herramienta.query.order_by(Herramienta.codigo).all()
    hoy = hora_peru().date()
    filas = []
    for h in todas:
        if estado == 'activas' and h.estado == 'DE_BAJA':
            continue
        if estado == 'vencidas' and not _herr_vencida(h, hoy):
            continue
        if estado not in ('activas', 'todas', 'vencidas') and h.estado != estado:
            continue
        if empresa in EMPRESAS_INSUMOS and h.empresa != empresa:
            continue
        if trabajador_id and h.asignado_a_id != trabajador_id:
            continue
        if area_id and not (h.estado == 'ASIGNADA' and h.area_id == area_id):
            continue
        if q and not all(p in f'{h.codigo} {h.nombre} {h.marca or ""} {h.modelo or ""} {h.serie or ""} {h.asignado_a.nombre if h.asignado_a else ""} {h.area.nombre if h.area else ""}'.upper()
                         for p in q.upper().split()):
            continue
        v = _herr_vida(h, hoy)
        if vida and not (v and v['cumplida'] and h.estado != 'DE_BAJA'):
            continue
        filas.append({'h': h, 'vida': v, 'vencida': _herr_vencida(h, hoy)})
    activas = [h for h in todas if h.estado != 'DE_BAJA']
    kpi = {'activas': len(activas), 'disponibles': sum(1 for h in activas if h.estado == 'DISPONIBLE'),
           'prestadas': sum(1 for h in activas if h.estado == 'ASIGNADA'), 'reparacion': sum(1 for h in activas if h.estado == 'EN_REPARACION'),
           'malogradas': sum(1 for h in activas if h.estado == 'MALOGRADA'),
           'vencidas': sum(1 for h in activas if _herr_vencida(h, hoy)),
           'bajas_pend': sum(1 for h in activas if h.estado == 'BAJA_PEDIDA'),
           'vida': sum(1 for h in activas if (_herr_vida(h, hoy) or {}).get('cumplida')),
           'valor': sum(h.valor or 0 for h in activas if (h.moneda or 'PEN') == 'PEN'),
           'valor_usd': sum(h.valor or 0 for h in activas if h.moneda == 'USD')}
    sel_trab = InsumoTrabajador.query.get(trabajador_id) if trabajador_id else None
    sel_area = InsumoArea.query.get(area_id) if area_id else None
    return render_template('herramientas_lista.html', filas=filas, kpi=kpi, estado=estado, empresa=empresa, q=q, vida=vida,
                           trabajador_id=trabajador_id, area_id=area_id, sel_trab=sel_trab, sel_area=sel_area,
                           pend_insumos=_herr_pendientes_insumos(), por_clasificar=_herr_por_clasificar(), hoy=hoy,
                           trabajadores=InsumoTrabajador.query.filter_by(activo=True).order_by(InsumoTrabajador.nombre).all(),
                           areas=InsumoArea.query.filter_by(activo=True).order_by(InsumoArea.nombre).all(), **_herr_ctx())


# ---------------------------- CLASIFICAR (v42) ----------------------------
@app.route('/insumos/herramientas/clasificar', methods=['GET', 'POST'])
@_ruta_herr(editar=True)
def herramientas_clasificar():
    """Lo que estaba en la antigua categoría HERRAMIENTAS: decir, de una vez, cuáles SE GASTAN (herramientas menores: cúter, wincha...)
    y cuáles son HERRAMIENTAS CON CÓDIGO (taladro, amoladora...). Viene con una sugerencia marcada: solo se revisa y se guarda."""
    if request.method == 'GET':
        items = _herr_por_clasificar()
        stocks = {}
        for st in InsumoStock.query.filter(InsumoStock.insumo_id.in_([i.id for i in items] or [0])).all():
            if (st.stock_actual or 0) > 1e-9:
                stocks.setdefault(st.insumo_id, {})[st.empresa] = float(st.stock_actual)
        return render_template('herramientas_clasificar.html', items=items, stocks=stocks,
                               sugerencias={i.id: _herr_sugerir_control(i) for i in items}, controles=CONTROLES_INSUMO,
                               cat_consumo=CATEGORIA_HERR_CONSUMO, cat_activo=CATEGORIA_HERR_ACTIVO, **_herr_ctx())
    f = request.form
    n_cons, n_act, con_stock = 0, 0, False
    for ins in _herr_por_clasificar():
        c = f.get(f'c_{ins.id}')
        if c not in CONTROLES_INSUMO:
            continue
        ins.control = c
        if not ins.categoria or ins.categoria.upper() == CATEGORIA_HERR_ANTIGUA:
            ins.categoria = CATEGORIA_HERR_ACTIVO if c == 'ACTIVO' else CATEGORIA_HERR_CONSUMO
        ins.actualizado_por, ins.fecha_actualizacion = session.get('nombre', ''), hora_peru()
        if c == 'ACTIVO':
            n_act += 1
            con_stock = con_stock or any((st.stock_actual or 0) >= 1 for st in ins.stocks)
        else:
            n_cons += 1
    if not (n_cons or n_act):
        flash('No marcaste nada.')
        return redirect(url_for('herramientas_clasificar'))
    registrar_log(f"Clasificó herramientas: {n_cons} se gastan (herramientas menores), {n_act} con código (equipos)", 'bi-tags', 'text-primary')
    db.session.commit()
    _herr_cerrar_categoria_antigua()
    flash(f'✅ Clasificadas: {n_cons} herramienta(s) menor(es) que se gastan (ya salen en la tableta y en las salidas) y '
          f'{n_act} herramienta(s) con código.' + (' Las que tienen stock están en "Por codificar": pásalas al registro.' if con_stock else ''))
    if con_stock:
        return redirect(url_for('herramientas_desde_insumos'))
    return redirect(url_for('herramientas_clasificar') if _herr_por_clasificar() else url_for('herramientas_lista'))


# ---------------------------- ALTA MANUAL ----------------------------
def _herr_leer_datos(f, h=None):
    """Campos comunes de alta / edición. Devuelve (dict, error)."""
    d = {'nombre': ' '.join((f.get('nombre') or '').split()).upper()[:200], 'marca': ' '.join((f.get('marca') or '').split()).upper()[:80] or None,
         'modelo': ' '.join((f.get('modelo') or '').split()).upper()[:80] or None, 'categoria': ' '.join((f.get('categoria') or '').split()).upper()[:100] or None,
         'ubicacion': ' '.join((f.get('ubicacion') or '').split())[:100] or None, 'proveedor': ' '.join((f.get('proveedor') or '').split()).upper()[:200] or None,
         'factura': ' '.join((f.get('factura') or '').split()).upper()[:60] or None, 'observacion': ' '.join((f.get('observacion') or '').split())[:500] or None,
         'moneda': 'USD' if f.get('moneda') == 'USD' else 'PEN'}
    if len(d['nombre']) < 3:
        return None, 'Escribe qué herramienta es (mínimo 3 letras).'
    empresa = (f.get('empresa') or '').upper()
    if empresa not in EMPRESAS_INSUMOS:
        return None, 'Elige de qué empresa es (o General si no se sabe).'
    d['empresa'] = empresa
    v = _num(f.get('valor'))
    if v is not None and v < 0:
        return None, 'El valor no puede ser negativo.'
    d['valor'] = round(v, 2) if v is not None else None
    vu = f.get('vida_util_meses', type=int)
    if vu is not None and not (1 <= vu <= 600):
        return None, 'La vida útil va en meses (de 1 a 600).'
    d['vida_util_meses'] = vu
    for campo in ('fecha_compra', 'garantia_hasta'):
        txt = (f.get(campo) or '').strip()
        if not txt:
            d[campo] = None
            continue
        try:
            d[campo] = datetime.strptime(txt, '%Y-%m-%d').date()
        except ValueError:
            return None, 'Revisa las fechas.'
    if d['fecha_compra'] and d['fecha_compra'] > hora_peru().date():
        return None, 'La fecha de compra no puede ser futura.'
    return d, None


@app.route('/insumos/herramientas/nueva', methods=['GET', 'POST'])
@_ruta_herr(editar=True)
def herramientas_nueva():
    if request.method == 'GET':
        return render_template('herramientas_form.html', h=None, hoy=hora_peru().date(), categorias=_herr_categorias(),
                               almacenes=_catalogo_insumos('INSUMO_ALMACEN'), **_herr_ctx())
    f = request.form
    d, err = _herr_leer_datos(f)
    cantidad = f.get('cantidad', type=int) or 1
    if not err and not (1 <= cantidad <= HERR_MAX_ALTA):
        err = f'La cantidad va de 1 a {HERR_MAX_ALTA}.'
    if err:
        flash(f'⛔ {err}')
        return redirect(url_for('herramientas_nueva'))
    series = [x.strip().upper()[:80] for x in (f.get('series') or '').splitlines() if x.strip()]
    ahora, n = hora_peru(), _herr_siguiente_numero()
    creadas = []
    try:
        for k in range(cantidad):
            h = Herramienta(codigo=f'HER-{n + k:05d}', estado='DISPONIBLE', origen='MANUAL', serie=series[k] if k < len(series) else None,
                            creado_por=session.get('nombre', ''), fecha_creacion=ahora, **d)
            db.session.add(h)
            db.session.flush()
            _herr_mov(h, 'ALTA', ahora, nota='Registrada a mano' + (f" · {EMPRESAS_INSUMOS[h.empresa]['corto']}"))
            creadas.append(h)
        registrar_log(f"Registró {cantidad} herramienta(s) {creadas[0].codigo}{(' a ' + creadas[-1].codigo) if cantidad > 1 else ''}: {d['nombre']}",
                      'bi-tools', 'text-success')
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('⛔ Otro usuario registró herramientas al mismo tiempo: vuelve a intentarlo.')
        return redirect(url_for('herramientas_nueva'))
    flash(f"✅ {cantidad} herramienta(s) registrada(s): {creadas[0].codigo}{(' a ' + creadas[-1].codigo) if cantidad > 1 else ''}.")
    return redirect(url_for('herramientas_ficha', herr_id=creadas[0].id) if cantidad == 1 else url_for('herramientas_lista', q=d['nombre']))


def _herr_categorias():
    nombres = {c for (c,) in db.session.query(Herramienta.categoria).distinct().all() if c}
    return sorted(nombres | {CATEGORIA_HERRAMIENTAS}, key=_clave_alfabetica)


# ---------------------------- PASAR DESDE EL STOCK DE INSUMOS ----------------------------
@app.route('/insumos/herramientas/desde-insumos', methods=['GET', 'POST'])
@_ruta_herr(editar=True)
def herramientas_desde_insumos():
    """Lo que está en el stock de insumos (categoría HERRAMIENTAS, normalmente comprado con OC) pasa al registro:
    sale del stock (PEPS, Kardex "PASÓ A HERRAMIENTAS", no es consumo) y se crea UNA herramienta por unidad, con el precio
    de su lote, la empresa, el proveedor, la factura y la orden de compra de la que vino."""
    if request.method == 'GET':
        pend = _herr_pendientes_insumos()
        # v32: de qué compra(s) sale cada unidad (PEPS): precio, factura, OC y documentos, para revisar antes de pasar
        compras = {(i.id, e): [_herr_compra_de_lote(l) for l in _lotes_activos(i.id, e)] for i, e, _q in pend}
        # v42: al registrar un ingreso con herramientas con código se llega aquí con ese ingreso: sus ítems van primero y resaltados
        ing = InsumoIngreso.query.get(request.args.get('ingreso_id', type=int)) if request.args.get('ingreso_id', type=int) else None
        del_ingreso = {(d.insumo_id, ing.empresa) for d in ing.detalles} if ing else set()
        if del_ingreso:
            pend = sorted(pend, key=lambda x: (0 if (x[0].id, x[1]) in del_ingreso else 1))
        return render_template('herramientas_desde_insumos.html', pend=pend, compras=compras, almacenes=_catalogo_insumos('INSUMO_ALMACEN'),
                               insumo_sel=request.args.get('insumo_id', type=int), empresa_sel=request.args.get('empresa'),
                               ingreso=ing, del_ingreso=del_ingreso, n_clasificar=len(_herr_por_clasificar()), **_herr_ctx())
    f = request.form
    volver = url_for('herramientas_desde_insumos', ingreso_id=f.get('ingreso_id', type=int) or None)
    ins = Insumo.query.get(f.get('insumo_id', type=int)) if f.get('insumo_id', type=int) else None
    empresa = (f.get('empresa') or '').upper()
    cantidad = _num(f.get('cantidad'))
    if not ins or empresa not in EMPRESAS_INSUMOS:
        flash('⛔ Elige el insumo y el inventario.')
        return redirect(volver)
    if not cantidad or cantidad <= 0 or cantidad != int(cantidad) or cantidad > HERR_MAX_ALTA:
        flash(f'⛔ La cantidad son unidades enteras (de 1 a {HERR_MAX_ALTA}): cada una será una herramienta con su código.')
        return redirect(volver)
    cantidad = int(cantidad)
    st = _stock_de(ins.id, empresa, crear=False)
    if not st or float(st.stock_actual or 0) < cantidad - 1e-9:
        flash(f'⛔ Solo hay {_cant_txt(float(st.stock_actual or 0) if st else 0)} de {ins.codigo} en {EMPRESAS_INSUMOS[empresa]["corto"]}.')
        return redirect(volver)
    nombre = ' '.join((f.get('nombre') or ins.descripcion or '').split()).upper()[:200]
    vu = f.get('vida_util_meses', type=int)
    if vu is not None and not (1 <= vu <= 600):
        flash('⛔ La vida útil va en meses (de 1 a 600).')
        return redirect(volver)
    # v42: marca, modelo y series (una por línea, en orden) opcionales: así cada ficha queda identificada desde el inicio
    marca = ' '.join((f.get('marca') or '').split()).upper()[:80] or None
    modelo = ' '.join((f.get('modelo') or '').split()).upper()[:80] or None
    series = [x.strip().upper()[:80] for x in (f.get('series') or '').splitlines() if x.strip()]
    if len(series) > cantidad:
        flash(f'⛔ Pusiste {len(series)} series pero pasas {cantidad} unidad(es).')
        return redirect(volver)
    ahora, n = hora_peru(), _herr_siguiente_numero()
    creadas = []
    try:
        antes, partes = _sacar_de_lotes(st, cantidad)
        unidades = []      # una entrada por unidad: (lote, costo, moneda)
        for lote, c, u, m_ in partes:
            unidades += [(lote, u, m_)] * int(round(c))
            db.session.add(InsumoMovimiento(
                empresa=empresa, insumo_id=ins.id, fecha=ahora, tipo='SALIDA', concepto='A_HERRAMIENTAS', cantidad=c,
                costo_unitario=u or 0, costo_total=round(c * (u or 0), 2), stock_antes=antes, stock_despues=st.stock_actual,
                **_datos_mov_lote(lote), referencia=f'Pasó al registro de herramientas'[:120],
                observacion='No es consumo: queda como herramienta (activo) con su código', user_id=session.get('user_id'), fecha_registro=ahora))
        compra_lote = {}
        for k, (lote, u, m_) in enumerate(unidades):
            if lote.id not in compra_lote:
                compra_lote[lote.id] = _herr_compra_de_lote(lote)
            ing, oc_l = compra_lote[lote.id]['ingreso'], compra_lote[lote.id]['oc']
            cat = ins.categoria if ins.categoria and ins.categoria.upper() not in (CATEGORIA_HERR_ANTIGUA, CATEGORIA_HERR_CONSUMO) else CATEGORIA_HERRAMIENTAS
            h = Herramienta(codigo=f'HER-{n + k:05d}', nombre=nombre, categoria=cat, empresa=empresa, marca=marca, modelo=modelo,
                            serie=series[k] if k < len(series) else None,
                            estado='DISPONIBLE', ubicacion=st.almacen, valor=round(u, 2) if u is not None else None, moneda=m_ or 'PEN',
                            fecha_compra=(lote.fecha.date() if lote.fecha else None), vida_util_meses=vu,
                            proveedor=(lote.proveedor or (ing.razon_social if ing else None)), factura=(ing.numero_factura if ing else None),
                            origen='INSUMOS', orden_compra_id=(oc_l.id if oc_l else (ing.orden_compra_id if ing else None)), insumo_id=ins.id, insumo_lote_id=lote.id,
                            creado_por=session.get('nombre', ''), fecha_creacion=ahora)
            db.session.add(h)
            db.session.flush()
            _herr_mov(h, 'ALTA', ahora, nota=f"Pasó desde el stock de insumos {ins.codigo} ({EMPRESAS_INSUMOS[empresa]['corto']}, lote #{lote.id})")
            creadas.append(h)
        registrar_log(f"Pasó {cantidad} {ins.codigo} del stock de insumos {EMPRESAS_INSUMOS[empresa]['corto']} al registro de herramientas "
                      f"({creadas[0].codigo}{(' a ' + creadas[-1].codigo) if cantidad > 1 else ''})", 'bi-tools', 'text-primary')
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        flash(f'⛔ {e}')
        return redirect(volver)
    except IntegrityError:
        db.session.rollback()
        flash('⛔ Otro usuario registró herramientas al mismo tiempo: vuelve a intentarlo.')
        return redirect(volver)
    flash(f"✅ {cantidad} {ins.codigo} pasaron al registro de herramientas ({creadas[0].codigo}{(' a ' + creadas[-1].codigo) if cantidad > 1 else ''}) "
          f"y salieron del stock de insumos de {EMPRESAS_INSUMOS[empresa]['corto']}.")
    if _herr_pendientes_insumos():      # v42: si quedan otras por codificar, se sigue en la misma pantalla
        return redirect(volver)
    return redirect(url_for('herramientas_ficha', herr_id=creadas[0].id) if cantidad == 1 else url_for('herramientas_lista', q=nombre))


# ---------------------------- FICHA ----------------------------
@app.route('/insumos/herramientas/<int:herr_id>')
@_ruta_herr()
def herramientas_ficha(herr_id):
    h = Herramienta.query.get_or_404(herr_id)
    docs_oc = OrdenCompraDocumento.query.filter_by(orden_id=h.orden_compra_id).order_by(OrdenCompraDocumento.id).all() if h.orden_compra_id else []
    # v32: la compra del stock de insumos de la que salió (ingreso, factura y sus documentos), además de los de la OC
    compra = _herr_compra_de_lote(InsumoLote.query.get(h.insumo_lote_id)) if h.insumo_lote_id else None
    if compra and compra['oc'] and not h.orden_compra_id:      # pasadas antes de v32 desde un ingreso antiguo (no guardaba la OC)
        try:
            h.orden_compra_id = compra['oc'].id
            db.session.commit()
            docs_oc = OrdenCompraDocumento.query.filter_by(orden_id=h.orden_compra_id).order_by(OrdenCompraDocumento.id).all()
        except Exception:
            db.session.rollback()
    movs = h.movimientos.all()
    costo_rep = sum(m.costo or 0 for m in movs if m.tipo == 'REPARADA')      # v42: lo gastado en reparaciones
    return render_template('herramientas_ficha.html', h=h, movs=movs, docs_oc=docs_oc, vida=_herr_vida(h), compra=compra, costo_rep=costo_rep,
                           vencida=_herr_vencida(h),
                           trabajadores=InsumoTrabajador.query.filter_by(activo=True).order_by(InsumoTrabajador.nombre).all(),
                           areas=InsumoArea.query.filter_by(activo=True).order_by(InsumoArea.nombre).all(), categorias=_herr_categorias(),
                           almacenes=_catalogo_insumos('INSUMO_ALMACEN'), tipos_doc=TIPOS_DOC_OC, puede_ver_oc=session.get('role') in ROLES_OC_VEN,
                           hoy=hora_peru().date(), **_herr_ctx())


@app.route('/insumos/herramientas/<int:herr_id>/archivo/<int:mov_id>/<cual>')
@_ruta_herr()
def herramientas_archivo(herr_id, mov_id, cual):
    """Firma o foto de un movimiento (o la foto de la herramienta con mov_id=0)."""
    h = Herramienta.query.get_or_404(herr_id)
    if mov_id == 0:
        key = h.foto_s3_key
    else:
        m = HerramientaMovimiento.query.get_or_404(mov_id)
        if m.herramienta_id != h.id:
            abort(404)
        key = m.firma_s3_key if cual == 'firma' else m.foto_s3_key
    if not key:
        abort(404)
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=key)
    except Exception:
        abort(404)
    ext = key.rsplit('.', 1)[-1].lower()
    mime = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp', 'pdf': 'application/pdf'}.get(ext, 'application/octet-stream')
    resp = send_file(io.BytesIO(obj['Body'].read()), mimetype=mime, download_name=f'{h.codigo}_{cual}.{ext}')
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


@app.route('/insumos/herramientas/<int:herr_id>/documento-oc/<int:doc_id>')
@_ruta_herr()
def herramientas_doc_oc(herr_id, doc_id):
    """Documento de la orden de compra de la herramienta (Almacén puede verlo aunque no entre a Compras)."""
    h = Herramienta.query.get_or_404(herr_id)
    doc = OrdenCompraDocumento.query.get_or_404(doc_id)
    if not h.orden_compra_id or doc.orden_id != h.orden_compra_id:
        abort(404)
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=doc.s3_key)
    except Exception:
        abort(404)
    ext = doc.s3_key.rsplit('.', 1)[-1].lower()
    resp = send_file(io.BytesIO(obj['Body'].read()), mimetype=doc.content_type or 'application/octet-stream',
                     download_name=secure_filename(f"{doc.tipo.lower()}_{h.codigo}_{doc.id}.{ext}"))
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


# ---------------------------- ACCIONES ----------------------------
def _herr_accion(herr_id, permitidos):
    h = Herramienta.query.get_or_404(herr_id)
    if h.estado not in permitidos:
        flash(f'⛔ {h.codigo} está "{HERR_ESTADOS[h.estado]["txt"]}": eso no se puede hacer ahora.')
        return h, redirect(url_for('herramientas_ficha', herr_id=h.id))
    return h, None


def _herr_guardar(h, claves, msg, log=None):
    try:
        h.actualizado_por, h.fecha_actualizacion = session.get('nombre', ''), hora_peru()
        if log:
            registrar_log(log, 'bi-tools', 'text-primary')
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        _borrar_de_s3(claves)
        app.logger.exception('Herramientas: no se pudo guardar')
        flash(f'⛔ No se guardó: {e}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    flash(msg)
    return redirect(url_for('herramientas_ficha', herr_id=h.id))


@app.route('/insumos/herramientas/<int:herr_id>/editar', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_editar(herr_id):
    h = Herramienta.query.get_or_404(herr_id)
    d, err = _herr_leer_datos(request.form, h)
    if err:
        flash(f'⛔ {err}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    d['serie'] = ' '.join((request.form.get('serie') or '').split()).upper()[:80] or None
    cambios = [f"{k}: {getattr(h, k) or '—'} → {v or '—'}" for k, v in d.items() if (getattr(h, k) or None) != (v or None)]
    if not cambios:
        flash('No había nada que cambiar.')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    for k, v in d.items():
        setattr(h, k, v)
    claves = []
    foto, err = _herr_subir_foto(request.files.get('foto'), h, claves)
    if err:
        flash(f'⛔ {err}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    if foto:
        h.foto_s3_key = foto
    _herr_mov(h, 'EDICION', hora_peru(), nota='; '.join(cambios))
    return _herr_guardar(h, claves, '✅ Datos guardados.')


# ---------------------------- ENTREGAR (préstamo / dotación) ----------------------------
def _herr_leer_asignacion(f):
    """Datos de una entrega (una o varias herramientas). Devuelve (dict, error).
    PRÉSTAMO: a una persona (fecha para devolver opcional). DOTACIÓN: a una persona o solo a un área (se queda ahí)."""
    tipo = f.get('tipo') if f.get('tipo') in HERR_TIPOS_ASIG else 'PRESTAMO'
    t, a = _herr_trabajador(f), _herr_area(f)
    if tipo == 'PRESTAMO' and not t:
        return None, 'Elige a quién se presta.'
    if tipo == 'DOTACION' and not t and not a:
        return None, 'Elige la persona o el área que se queda con la herramienta.'
    hasta = None
    txt = (f.get('devolver_hasta') or '').strip()
    if tipo == 'PRESTAMO' and txt:
        try:
            hasta = datetime.strptime(txt, '%Y-%m-%d').date()
        except ValueError:
            return None, 'Revisa la fecha para devolver.'
        if hasta < hora_peru().date():
            return None, 'La fecha para devolver no puede ser pasada.'
    return {'tipo': tipo, 'trabajador': t, 'area': a or (t.area if t else None), 'hasta': hasta,
            'condicion': f.get('condicion') if f.get('condicion') in HERR_CONDICIONES and f.get('condicion') != 'MALOGRADA' else 'BUENA',
            'nota': ' '.join((f.get('nota') or '').split())[:300]}, None


def _herr_quien(h):
    """'Juan Pérez · Producción' / 'Área Producción' / '-'."""
    if h.asignado_a:
        return h.asignado_a.nombre + (f' · {h.area.nombre}' if h.area else '')
    return f'Área {h.area.nombre}' if h.area else '-'


app.add_template_global(_herr_quien, 'herr_quien')


def _herr_aplicar_asignacion(h, d, firma, ahora):
    """Entrega (o traspaso, si ya la tenía otro) con su movimiento."""
    traspaso = h.estado == 'ASIGNADA'
    antes = _herr_quien(h) if traspaso else None
    h.estado, h.asignado_a_id, h.area_id, h.fecha_asignacion = 'ASIGNADA', d['trabajador'].id if d['trabajador'] else None, d['area'].id if d['area'] else None, ahora
    h.asignado_a, h.area = d['trabajador'], d['area']      # (también la relación: si no, se seguiría leyendo al anterior hasta guardar)
    h.tipo_asignacion, h.devolver_hasta = d['tipo'], d['hasta']
    nota = HERR_TIPOS_ASIG[d['tipo']]['txt'] + (f" hasta el {d['hasta'].strftime('%d/%m/%Y')}" if d['hasta'] else '')
    if antes:
        nota = f'Antes la tenía: {antes} · ' + nota
    if d['nota']:
        nota += ' · ' + d['nota']
    _herr_mov(h, 'TRASPASO' if traspaso else 'ASIGNACION', ahora, trabajador=d['trabajador'], area=d['area'], condicion=d['condicion'], nota=nota, firma=firma)


@app.route('/insumos/herramientas/<int:herr_id>/asignar', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_asignar(herr_id):
    h, no = _herr_accion(herr_id, ('DISPONIBLE', 'ASIGNADA'))
    if no:
        return no
    d, err = _herr_leer_asignacion(request.form)
    if err:
        flash(f'⛔ {err}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    if h.estado == 'ASIGNADA' and h.asignado_a_id == (d['trabajador'].id if d['trabajador'] else None) and h.area_id == (d['area'].id if d['area'] else None) \
            and h.tipo_asignacion == d['tipo'] and h.devolver_hasta == d['hasta']:
        flash('Ya la tiene esa misma persona / área.')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    claves, ahora = [], hora_peru()
    try:
        firma = _herr_subir_firma(request.form.get('firma_png') or '', h, claves)
    except ValueError as e:
        flash(f'⛔ {e}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    traspaso = h.estado == 'ASIGNADA'
    _herr_aplicar_asignacion(h, d, firma, ahora)
    quien = _herr_quien(h)
    return _herr_guardar(h, claves, f"✅ {h.codigo} {'pasó a' if traspaso else 'entregada a'} {quien} ({HERR_TIPOS_ASIG[d['tipo']]['txt'].lower()}).",
                         f"{'Pasó' if traspaso else 'Entregó'} la herramienta {h.codigo} ({h.nombre}) a {quien} · {HERR_TIPOS_ASIG[d['tipo']]['txt']}")


@app.route('/insumos/herramientas/entregar-varias', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_entregar_varias():
    """v42 · Entregar VARIAS herramientas en almacén a la misma persona / área con UNA sola firma."""
    f = request.form
    ids = [int(x) for x in f.getlist('herr_id') if str(x).isdigit()]
    hs = [h for h in (Herramienta.query.filter(Herramienta.id.in_(ids)).order_by(Herramienta.codigo).all() if ids else []) if h.estado == 'DISPONIBLE']
    volver = request.referrer or url_for('herramientas_lista')
    if not hs:
        flash('⛔ Marca las herramientas EN ALMACÉN que vas a entregar.')
        return redirect(volver)
    d, err = _herr_leer_asignacion(f)
    if err:
        flash(f'⛔ {err}')
        return redirect(volver)
    claves, ahora = [], hora_peru()
    try:
        firma = _herr_subir_firma(f.get('firma_png') or '', hs[0], claves)
        for h in hs:
            _herr_aplicar_asignacion(h, d, firma, ahora)
            h.actualizado_por, h.fecha_actualizacion = session.get('nombre', ''), ahora
        quien = _herr_quien(hs[0])
        registrar_log(f"Entregó {len(hs)} herramienta(s) a {quien} ({HERR_TIPOS_ASIG[d['tipo']]['txt']}): {', '.join(h.codigo for h in hs[:10])}"[:250],
                      'bi-tools', 'text-primary')
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        flash(f'⛔ {e}')
        return redirect(volver)
    except Exception as e:
        db.session.rollback()
        _borrar_de_s3(claves)
        app.logger.exception('Herramientas: no se pudo entregar varias')
        flash(f'⛔ No se guardó: {e}')
        return redirect(volver)
    flash(f"✅ {len(hs)} herramienta(s) entregada(s) a {quien}. Imprime su constancia de cargo si la necesitas.")
    if d['trabajador']:
        return redirect(url_for('herramientas_lista', trabajador_id=d['trabajador'].id))
    return redirect(url_for('herramientas_lista', area_id=d['area'].id))


# ---------------------------- DEVOLVER ----------------------------
def _herr_aplicar_devolucion(h, cond, nota, firma, ahora, a_reparacion=False, taller=None):
    quien = h.asignado_a
    _herr_mov(h, 'DEVOLUCION', ahora, trabajador=quien, area=h.area, condicion=cond, nota=nota, firma=firma)
    h.asignado_a_id, h.area_id, h.fecha_asignacion, h.tipo_asignacion, h.devolver_hasta = None, None, None, None, None
    h.asignado_a = h.area = None
    if a_reparacion:
        h.estado, h.reparacion_taller, h.fecha_reparacion = 'EN_REPARACION', taller, ahora
        _herr_mov(h, 'REPARACION', ahora, nota='Al devolverla ' + HERR_CONDICIONES[cond].lower(), taller=taller)
    elif cond == 'MALOGRADA':      # v42: queda MALOGRADA (por evaluar): se decide si va a reparación o se da de baja
        h.estado = 'MALOGRADA'
    else:
        h.estado = 'DISPONIBLE'
    return quien


@app.route('/insumos/herramientas/<int:herr_id>/devolver', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_devolver(herr_id):
    h, no = _herr_accion(herr_id, ('ASIGNADA',))
    if no:
        return no
    f = request.form
    cond = f.get('condicion') if f.get('condicion') in HERR_CONDICIONES else 'BUENA'
    claves, ahora = [], hora_peru()
    try:
        firma = _herr_subir_firma(f.get('firma_png') or '', h, claves)
    except ValueError as e:
        flash(f'⛔ {e}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    a_rep = f.get('a_reparacion') == '1'
    taller = ' '.join((f.get('taller') or '').split()).upper()[:150] or None
    quien = _herr_aplicar_devolucion(h, cond, f.get('nota'), firma, ahora, a_reparacion=a_rep, taller=taller)
    extra = {'EN_REPARACION': ' Pasó a reparación.', 'MALOGRADA': ' Quedó como MALOGRADA: mándala a reparar o pide su baja.'}.get(h.estado, '')
    return _herr_guardar(h, claves, f'✅ {h.codigo} devuelta ({HERR_CONDICIONES[cond].lower()}).{extra}',
                         f'Recibió la devolución de la herramienta {h.codigo} de {quien.nombre if quien else "-"} ({HERR_CONDICIONES[cond].lower()})')


@app.route('/insumos/herramientas/recibir-varias', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_recibir_varias():
    """v42 · Recibir VARIAS herramientas en uso que vuelven BIEN, con una sola firma (las que vuelven malogradas se reciben desde su ficha)."""
    f = request.form
    ids = [int(x) for x in f.getlist('herr_id') if str(x).isdigit()]
    hs = [h for h in (Herramienta.query.filter(Herramienta.id.in_(ids)).order_by(Herramienta.codigo).all() if ids else []) if h.estado == 'ASIGNADA']
    volver = request.referrer or url_for('herramientas_lista')
    if not hs:
        flash('⛔ Marca las herramientas EN USO que se están devolviendo.')
        return redirect(volver)
    cond = f.get('condicion') if f.get('condicion') in ('BUENA', 'CON_DESGASTE') else 'BUENA'
    claves, ahora = [], hora_peru()
    try:
        firma = _herr_subir_firma(f.get('firma_png') or '', hs[0], claves)
        quienes = set()
        for h in hs:
            q = _herr_aplicar_devolucion(h, cond, f.get('nota'), firma, ahora)
            quienes.add(q.nombre if q else '-')
            h.actualizado_por, h.fecha_actualizacion = session.get('nombre', ''), ahora
        registrar_log(f"Recibió la devolución de {len(hs)} herramienta(s) de {', '.join(sorted(quienes))}: {', '.join(h.codigo for h in hs[:10])}"[:250],
                      'bi-tools', 'text-success')
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        flash(f'⛔ {e}')
        return redirect(volver)
    except Exception as e:
        db.session.rollback()
        _borrar_de_s3(claves)
        app.logger.exception('Herramientas: no se pudo recibir varias')
        flash(f'⛔ No se guardó: {e}')
        return redirect(volver)
    flash(f'✅ {len(hs)} herramienta(s) devuelta(s) ({HERR_CONDICIONES[cond].lower()}): ya están en almacén.')
    return redirect(volver)


# ---------------------------- MALOGRADA / REPARACIÓN ----------------------------
@app.route('/insumos/herramientas/<int:herr_id>/malograda', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_malograda(herr_id):
    """v42 · 'reportar': la que está en almacén se encontró malograda (queda por evaluar). 'ok': se revisó y está bien (vuelve a almacén)."""
    ok = request.form.get('accion') == 'ok'
    h, no = _herr_accion(herr_id, ('MALOGRADA',) if ok else ('DISPONIBLE',))
    if no:
        return no
    nota = ' '.join((request.form.get('nota') or '').split())[:300]
    claves = []
    if ok:
        h.estado = 'DISPONIBLE'
        _herr_mov(h, 'REVISADA', hora_peru(), nota=nota or None)
        return _herr_guardar(h, claves, f'✅ {h.codigo} revisada: está bien y vuelve a almacén.')
    foto, err = _herr_subir_foto(request.files.get('foto'), h, claves)
    if err:
        flash(f'⛔ {err}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    h.estado = 'MALOGRADA'
    _herr_mov(h, 'MALOGRADA', hora_peru(), condicion='MALOGRADA', nota=nota or None, foto=foto)
    return _herr_guardar(h, claves, f'✅ {h.codigo} marcada como MALOGRADA: mándala a reparar o pide su baja.',
                         f'Reportó malograda la herramienta {h.codigo} ({h.nombre})' + (f': {nota}' if nota else ''))


@app.route('/insumos/herramientas/<int:herr_id>/reparacion', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_reparacion(herr_id):
    """Mandar a reparar (desde almacén o malograda: taller y qué tiene) o recibirla del taller (costo y si quedó bien o no tuvo arreglo)."""
    f = request.form
    vuelve = f.get('vuelve') == '1'
    h, no = _herr_accion(herr_id, ('EN_REPARACION',) if vuelve else ('DISPONIBLE', 'MALOGRADA'))
    if no:
        return no
    ahora, nota = hora_peru(), ' '.join((f.get('nota') or '').split())[:300] or None
    if not vuelve:
        taller = ' '.join((f.get('taller') or '').split()).upper()[:150] or None
        h.estado, h.reparacion_taller, h.fecha_reparacion = 'EN_REPARACION', taller, ahora
        _herr_mov(h, 'REPARACION', ahora, nota=nota, taller=taller)
        return _herr_guardar(h, [], f"✅ {h.codigo} enviada a reparación{(' (' + taller + ')') if taller else ''}.",
                             f"Mandó a reparar la herramienta {h.codigo} ({h.nombre}){(' a ' + taller) if taller else ''}")
    costo = _num(f.get('costo'))
    if costo is not None and costo < 0:
        flash('⛔ El costo no puede ser negativo.')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    sin_arreglo = f.get('resultado') == 'SIN_ARREGLO'
    m = _herr_mov(h, 'REPARADA', ahora, nota=(('NO TUVO ARREGLO' + (f' · {nota}' if nota else '')) if sin_arreglo else nota),
                  taller=h.reparacion_taller, condicion='MALOGRADA' if sin_arreglo else 'BUENA')
    m.costo = round(costo, 2) if costo else None
    h.estado = 'MALOGRADA' if sin_arreglo else 'DISPONIBLE'
    h.reparacion_taller, h.fecha_reparacion = None, None
    msg = (f'{h.codigo} volvió SIN ARREGLO: quedó como malograda, pide su baja.' if sin_arreglo
           else f'✅ {h.codigo} volvió de reparación: está en almacén.')
    return _herr_guardar(h, [], msg, f"Recibió del taller la herramienta {h.codigo} ({'sin arreglo' if sin_arreglo else 'reparada'})"
                                      + (f' · S/ {costo:,.2f}' if costo else ''))


# ---------------------------- BAJA ----------------------------
@app.route('/insumos/herramientas/<int:herr_id>/baja', methods=['POST'])
@_ruta_herr(editar=True)
def herramientas_baja(herr_id):
    """Pedir la baja (Almacén) o darla de una vez si quien la pide es Logística / Gerencia y marca "aprobar ya"."""
    h, no = _herr_accion(herr_id, HERR_ESTADOS_VIVOS)
    if no:
        return no
    f = request.form
    motivo = f.get('motivo')
    detalle = ' '.join((f.get('detalle') or '').split())[:500]
    if motivo not in HERR_MOTIVOS_BAJA:
        flash('⛔ Elige el motivo de la baja.')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    if len(detalle) < 5:
        flash('⛔ Explica qué pasó (mínimo 5 letras).')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    claves, ahora = [], hora_peru()
    foto, err = _herr_subir_foto(request.files.get('foto'), h, claves)
    if err:
        flash(f'⛔ {err}')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    h.estado_antes_baja = h.estado
    h.baja_motivo, h.baja_detalle = motivo, detalle
    h.baja_pedida_por, h.fecha_baja_pedida = session.get('nombre', ''), ahora
    _herr_mov(h, 'BAJA_PEDIDA', ahora, nota=f"{HERR_MOTIVOS_BAJA[motivo]}: {detalle}", foto=foto)
    directo = f.get('aprobar_ya') == '1' and session.get('role') in ROLES_HERR_BAJA
    if directo:
        _herr_dar_baja(h, ahora, 'Aprobada al pedirla')
        return _herr_guardar(h, claves, f'✅ {h.codigo} dada de BAJA ({HERR_MOTIVOS_BAJA[motivo].lower()}).',
                             f'Dio de baja la herramienta {h.codigo} ({h.nombre}): {HERR_MOTIVOS_BAJA[motivo]} · {detalle}')
    h.estado = 'BAJA_PEDIDA'
    try:
        _notif_crear('HERR_BAJA', f'Baja de herramienta por aprobar · {h.codigo}', f'{h.nombre} · {HERR_MOTIVOS_BAJA[motivo]}: {detalle}',
                     url_for('herramientas_ficha', herr_id=h.id), excluir=session.get('user_id'))
    except Exception:
        app.logger.exception('Herramientas: no se pudo avisar la baja')
    return _herr_guardar(h, claves, f'✅ Baja de {h.codigo} pedida: la aprueba Logística o Gerencia.',
                         f'Pidió la baja de la herramienta {h.codigo} ({h.nombre}): {HERR_MOTIVOS_BAJA[motivo]} · {detalle}')


def _herr_dar_baja(h, ahora, nota):
    if h.asignado_a_id or h.area_id:
        h.asignado_a_id, h.area_id, h.fecha_asignacion, h.tipo_asignacion, h.devolver_hasta = None, None, None, None, None
        h.asignado_a = h.area = None
    h.reparacion_taller, h.fecha_reparacion = None, None
    h.estado, h.baja_aprobada_por, h.fecha_baja = 'DE_BAJA', session.get('nombre', ''), ahora
    _herr_mov(h, 'BAJA', ahora, nota=nota)


@app.route('/insumos/herramientas/<int:herr_id>/baja/resolver', methods=['POST'])
@_ruta_herr(baja=True)
def herramientas_baja_resolver(herr_id):
    h, no = _herr_accion(herr_id, ('BAJA_PEDIDA',))
    if no:
        return no
    ahora, nota = hora_peru(), ' '.join((request.form.get('nota') or '').split())[:300]
    if request.form.get('aprobar') == '1':
        _herr_dar_baja(h, ahora, ('Aprobada' + (f': {nota}' if nota else '')))
        return _herr_guardar(h, [], f'✅ {h.codigo} dada de BAJA. Ya no figura entre las activas (su historial queda).',
                             f'Aprobó la baja de la herramienta {h.codigo} ({h.nombre})')
    if len(nota) < 5:
        flash('⛔ Escribe por qué no se da de baja (mínimo 5 letras).')
        return redirect(url_for('herramientas_ficha', herr_id=h.id))
    h.estado = h.estado_antes_baja if h.estado_antes_baja in HERR_ESTADOS_VIVOS else 'DISPONIBLE'
    if h.estado == 'ASIGNADA' and not (h.asignado_a_id or h.area_id):
        h.estado = 'DISPONIBLE'
    _herr_mov(h, 'BAJA_RECHAZADA', ahora, nota=nota)
    h.baja_motivo = h.baja_detalle = None
    return _herr_guardar(h, [], f'Baja rechazada: {h.codigo} vuelve a "{HERR_ESTADOS[h.estado]["txt"]}".')


# ---------------------------- CONSTANCIA DE CARGO (v42) ----------------------------
@app.route('/insumos/herramientas/constancia')
@_ruta_herr()
def herramientas_constancia():
    """Hoja para imprimir y firmar: las herramientas que tiene a su cargo un trabajador (o un área), con lo que se compromete."""
    t = InsumoTrabajador.query.get(request.args.get('trabajador_id', type=int)) if request.args.get('trabajador_id', type=int) else None
    a = InsumoArea.query.get(request.args.get('area_id', type=int)) if request.args.get('area_id', type=int) else None
    if not t and not a:
        flash('⛔ Elige un trabajador (o un área) para su constancia de cargo.')
        return redirect(url_for('herramientas_lista'))
    q = Herramienta.query.filter(Herramienta.estado == 'ASIGNADA')
    q = q.filter(Herramienta.asignado_a_id == t.id) if t else q.filter(Herramienta.area_id == a.id, Herramienta.asignado_a_id.is_(None))
    hs = q.order_by(Herramienta.codigo).all()
    emp_key = t.empresa if t and t.empresa in ('ANCLAJES', 'IMPORTBOLTS') else None
    if not emp_key:
        emps = {h.empresa for h in hs if h.empresa in ('ANCLAJES', 'IMPORTBOLTS')}
        emp_key = emps.pop() if len(emps) == 1 else None
    emp = EMPRESAS_INSUMOS.get(emp_key) if emp_key else EMPRESAS_INSUMOS[EMPRESA_GENERAL]
    entregas = {h.id: h.movimientos.filter(HerramientaMovimiento.tipo.in_(['ASIGNACION', 'TRASPASO'])).first() for h in hs}   # la última entrega
    return render_template('herramientas_constancia.html', t=t, a=a, hs=hs, emp=emp, emp_key=emp_key, ahora=hora_peru(), entregas=entregas,
                           hoy=hora_peru().date(), **_herr_ctx())
