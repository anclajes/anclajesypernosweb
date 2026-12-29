# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v37 · TABLETA DE ALMACÉN: los trabajadores piden lo que van a sacar (insumos) y Almacén lo entrega.
#   · Usuario del sistema con rol 'tableta' (Usuarios → Rol "Tableta de almacén"): queda conectado siempre (no se cierra por
#     inactividad ni al cerrar el navegador) y SOLO puede abrir la pantalla de la tableta (/tableta).
#   · En la tableta: el trabajador toca su nombre (bloques grandes) → PIN de 4 dígitos (si no tiene uno propio, los 4 primeros
#     dígitos de su DNI / código) → elige los materiales con + / − → para qué y el área → "Enviar". NO descuenta stock.
#   · Almacén / Logística / Gerencia: globito abajo a la izquierda con los pedidos pendientes (sin sonido). "Entregar" crea la
#     salida normal (lotes PEPS, costo, una por inventario, el inventario recomendado: primero General) en un toque;
#     "Revisar" abre la Nueva salida con todo cargado (para cambiar cantidades, inventario o firmar); "Rechazar" con motivo.
# Este archivo NO se importa: app.py lo carga (lista MODULOS_EN_ARCHIVOS), después de insumos/revertir.py. Ver MAPA.md.
# =====================================================================================
from werkzeug.datastructures import MultiDict
from werkzeug.security import check_password_hash, generate_password_hash
from models import InsumoPedido, InsumoPedidoItem

ROL_TABLETA = 'tableta'
ROLES_ATIENDEN_PEDIDOS = ['admin', 'almacen', 'logistica']
PIN_MAX_FALLOS = 5
PIN_BLOQUEO_MIN = 10
TABLETA_MINUTOS_PEDIDO = 10            # después de poner el PIN, tiene 10 min para enviar el pedido
TABLETA_MAX_ITEMS = 30
RUTAS_TABLETA = {'tableta', 'tableta_datos', 'tableta_entrar', 'tableta_pedido', 'tableta_salir', 'tableta_cancelar', 'logout', 'login', 'static'}
COLORES_AVATAR = ['#0B3D91', '#0f766e', '#b45309', '#7c3aed', '#be123c', '#0369a1', '#15803d', '#a21caf', '#c2410c', '#334155']
ESTADOS_PEDIDO = {'PENDIENTE': ('Pendiente', '#b45309'), 'ENTREGADO': ('Entregado', '#15803d'), 'RECHAZADO': ('Rechazado', '#b91c1c'),
                  'CANCELADO': ('Cancelado', '#64748b')}

app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=400)     # solo cuenta para la sesión "permanente" de la tableta
_ped_ok = False


def _asegurar_pedidos():
    global _ped_ok
    if _ped_ok:
        return
    try:
        InsumoPedido.__table__.create(bind=db.engine, checkfirst=True)
        InsumoPedidoItem.__table__.create(bind=db.engine, checkfirst=True)
        _agregar_columnas_si_faltan('insumo_pedido', [('firma_s3_key', 'VARCHAR(300)')])      # v37.4
        _ped_ok = True
    except Exception as e:
        print(f"Aviso: no se pudo preparar los pedidos de la tableta: {e}")


with app.app_context():
    _asegurar_pedidos()


@app.before_request
def _restringir_tableta():
    """El usuario de la tableta solo ve la pantalla de la tableta (y queda siempre conectado)."""
    if session.get('role') != ROL_TABLETA:
        return
    session.permanent = True
    if request.endpoint is None or request.endpoint in RUTAS_TABLETA:
        return
    return redirect(url_for('tableta'))


# ------------------------------------------------ PIN ------------------------------------------------
FIRMA_TABLETA_OPCIONES = {'OBLIGATORIA': 'Obligatoria: no puede enviar sin firmar', 'OPCIONAL': 'Opcional: puede firmar o no', 'NO': 'No pedir firma'}
CLAVE_FIRMA_TABLETA = 'insumos_tableta_firma'


def _firma_tableta():
    """Si la tableta pide la firma del trabajador: OBLIGATORIA / OPCIONAL / NO (se cambia en Insumos → Configuración → Tableta)."""
    try:
        c = SystemConfig.query.get(CLAVE_FIRMA_TABLETA)
        return c.value if c and c.value in FIRMA_TABLETA_OPCIONES else 'OBLIGATORIA'
    except Exception:
        db.session.rollback()
        return 'OBLIGATORIA'


def _guardar_firma_pedido(data_url, pedido, claves):
    """Firma dibujada en la tableta (data:image/png;base64,...) -> S3. Devuelve la clave o lanza ValueError."""
    if not (data_url or '').startswith('data:image/png;base64,'):
        raise ValueError('Firma no válida.')
    datos = base64.b64decode(data_url.split(',', 1)[1], validate=True)
    if not datos.startswith(b'\x89PNG\r\n\x1a\n') or len(datos) > 400 * 1024:
        raise ValueError('Firma no válida o demasiado grande.')
    key = f"insumos/pedidos/firmas/pedido_{pedido.id}_{uuid.uuid4().hex[:8]}.png"
    s3_client.upload_fileobj(io.BytesIO(datos), S3_BUCKET_NAME, key, ExtraArgs={'ContentType': 'image/png'})
    claves.append(key)
    return key


def _pin_por_defecto(t):
    """Los 4 primeros dígitos de su DNI / código (si tiene al menos 4). El mismo PIN sirve en el portal de permisos (v40)."""
    dig = re.sub(r'\D', '', t.codigo or getattr(t, 'dni', None) or '')   # v40: o el DNI puesto en Personal
    return dig[:4] if len(dig) >= 4 else None


def _pin_tipo(t):
    return 'PROPIO' if t.pin_hash else ('DNI' if _pin_por_defecto(t) else None)


def _pin_correcto(t, pin):
    if t.pin_hash:
        return check_password_hash(t.pin_hash, pin)
    por_def = _pin_por_defecto(t)
    return bool(por_def) and pin == por_def


def _poner_pin(t, pin):
    """pin '' / None → vuelve al de su DNI. Devuelve mensaje de error o None."""
    pin = (pin or '').strip()
    if not pin:
        t.pin_hash = None
    elif not re.fullmatch(r'\d{4}', pin):
        return 'El PIN debe tener exactamente 4 números.'
    else:
        t.pin_hash = generate_password_hash(pin)
    t.pin_fallos, t.pin_bloqueo_hasta = 0, None
    return None


def _iniciales(nombre):
    p = [x for x in (nombre or '').split() if x]
    return ((p[0][0] if p else '?') + (p[1][0] if len(p) > 1 else '')).upper()


def _trabajador_de_la_tableta():
    """El trabajador que puso su PIN hace menos de TABLETA_MINUTOS_PEDIDO minutos en esta tableta, o None."""
    d = session.get('tab_t') or {}
    try:
        cuando = datetime.fromisoformat(d.get('h'))
    except (TypeError, ValueError):
        return None
    if hora_peru() - cuando > timedelta(minutes=TABLETA_MINUTOS_PEDIDO):
        session.pop('tab_t', None)
        return None
    t = InsumoTrabajador.query.get(d.get('id'))
    return t if t and t.activo else None


def _stock_total_insumos():
    tot = {}
    for s in InsumoStock.query.all():
        if s.empresa in EMPRESAS_INSUMOS:
            tot[s.insumo_id] = tot.get(s.insumo_id, 0) + float(s.stock_actual or 0)
    return tot


def _insumos_frecuentes(trabajador_id=None, dias=60, n=12):
    """v37.2 · Los materiales que más salen (o los que más saca ese trabajador): para el atajo "Más pedidos" de la tableta.
    Cuenta salidas registradas y pedidos de la tableta de los últimos `dias` días. Devuelve ids de insumo, el más pedido primero."""
    desde = hora_peru() - timedelta(days=dias)
    cuenta = {}
    try:
        q = (db.session.query(InsumoSalidaDetalle.insumo_id, db.func.count(InsumoSalidaDetalle.id))
             .join(InsumoSalida, InsumoSalida.id == InsumoSalidaDetalle.salida_id)
             .filter(InsumoSalida.fecha >= desde, InsumoSalida.estado == 'REGISTRADA'))
        if trabajador_id:
            q = q.filter(or_(InsumoSalida.solicitado_por_id == trabajador_id, InsumoSalida.recibido_por_id == trabajador_id))
        for iid, c in q.group_by(InsumoSalidaDetalle.insumo_id).all():
            cuenta[iid] = cuenta.get(iid, 0) + c
        q = (db.session.query(InsumoPedidoItem.insumo_id, db.func.count(InsumoPedidoItem.id))
             .join(InsumoPedido, InsumoPedido.id == InsumoPedidoItem.pedido_id)
             .filter(InsumoPedido.fecha >= desde, InsumoPedido.estado.in_(['PENDIENTE', 'ENTREGADO'])))
        if trabajador_id:
            q = q.filter(InsumoPedido.trabajador_id == trabajador_id)
        for iid, c in q.group_by(InsumoPedidoItem.insumo_id).all():
            cuenta[iid] = cuenta.get(iid, 0) + c
    except Exception:
        db.session.rollback()
        app.logger.exception("No se pudieron contar los insumos más pedidos")
        return []
    return [iid for iid, _c in sorted(cuenta.items(), key=lambda x: -x[1])[:n]]


def _pedido_json(p, con_bolsas=False):
    d = {'id': p.id, 'estado': p.estado, 'estado_txt': ESTADOS_PEDIDO.get(p.estado, (p.estado,))[0],
         'fecha': p.fecha.isoformat(timespec='seconds') if p.fecha else None, 'hora': p.fecha.strftime('%d/%m %H:%M') if p.fecha else '',
         'trabajador': p.trabajador.nombre if p.trabajador else '', 'trabajador_id': p.trabajador_id,
         'area': p.area.nombre if p.area else '', 'area_id': p.area_id, 'motivo': p.motivo or '', 'nota': p.nota or '',
         'motivo_rechazo': p.motivo_rechazo or '', 'atendido_por': p.atendido_por or '', 'firmo': bool(p.firma_s3_key),
         'items': [{'id': it.id, 'insumo_id': it.insumo_id, 'codigo': it.insumo.codigo if it.insumo else '', 'descripcion': it.insumo.descripcion if it.insumo else '',
                    'unidad': (it.insumo.unidad or '') if it.insumo else '', 'cantidad': it.cantidad, 'entregada': it.cantidad_entregada} for it in p.items]}
    if con_bolsas:
        ocs = _oc_en_camino_insumos([it['insumo_id'] for it in d['items']])
        for it in d['items']:
            b = _bolsa_para(it['insumo_id'], it['cantidad'], ocs.get(it['insumo_id']))
            it.update(bolsa=b['bolsa'], bolsa_txt=EMPRESAS_INSUMOS[b['bolsa']]['corto'], stocks=b['stocks'], pendiente=b['pendiente'],
                      pend_txt=_bolsa_pend_txt(b['pend_emp']) if b['pendiente'] else '', oc_txt=b['oc_txt'])
        d['con_pendiente'] = any(it['pendiente'] for it in d['items'])
        # v39: ya no se frena por falta de stock (lo que falta queda PENDIENTE y se descuenta solo al ingresar)
        d['entrega_rapida'] = bool(p.area_id) and bool(p.motivo)
        d['por_que_no'] = None if d['entrega_rapida'] else ('Falta el área' if not p.area_id else 'Falta el motivo')
    return d


def _bolsa_para(insumo_id, cantidad, oc=None):
    """Inventario recomendado para entregar `cantidad` (como en la Nueva salida): primero General si alcanza; si no, la empresa
    con más stock que alcance. v39 · Si NO alcanza en ninguna: la empresa de la OC en camino (si hay), si no la que más tiene
    (o General), y lo que falta queda PENDIENTE (se descuenta de la bolsa de la OC, o de la primera en la que ingrese).
    Devuelve {'bolsa', 'pendiente', 'pend_emp', 'stocks': {empresa: stock}, 'oc_txt'}."""
    stocks = {}
    for e in EMPRESAS_INSUMOS:
        st = _stock_de(insumo_id, e, crear=False)
        stocks[e] = round(float(st.stock_actual or 0), 3) if st else 0
    r = {'stocks': stocks, 'pendiente': 0, 'pend_emp': None, 'oc_txt': _oc_codigo(oc) if oc is not None else ''}
    if stocks.get(EMPRESA_GENERAL, 0) + 1e-9 >= cantidad:
        return dict(r, bolsa=EMPRESA_GENERAL)
    con = sorted([e for e in EMPRESAS_INSUMOS if e != EMPRESA_GENERAL and stocks[e] + 1e-9 >= cantidad], key=lambda e: -stocks[e])
    if con:
        return dict(r, bolsa=con[0])
    pend_emp = _bolsa_pendiente(oc)
    if oc is not None:
        bolsa = pend_emp
    else:
        mas = sorted([e for e in EMPRESAS_INSUMOS if stocks[e] > 1e-9], key=lambda e: -stocks[e])
        bolsa = mas[0] if mas else (EMPRESA_GENERAL if not _general_cerrado() else 'ANCLAJES')
    return dict(r, bolsa=bolsa, pend_emp=pend_emp, pendiente=round(cantidad - min(cantidad, stocks.get(bolsa, 0)), 3))


def _pedido_marcar_entregado(p, hechas, items):
    """Dentro de la transacción de la salida: el pedido queda ENTREGADO con lo despachado de cada insumo."""
    entregado = {}
    for it in items:
        entregado[it['ins'].id] = entregado.get(it['ins'].id, 0) + float(it['cd'])
    for it in p.items:
        it.cantidad_entregada = round(entregado.pop(it.insumo_id, 0), 3)
    p.estado, p.fecha_atencion = 'ENTREGADO', hora_peru()
    p.atendido_por, p.atendido_user_id = session.get('nombre') or session.get('username'), session.get('user_id')
    p.salida_ids = ','.join(str(s.id) for s in hechas)[:120]
    # v37.4: la firma que puso el trabajador en la tableta pasa a cada salida (copia propia: si luego se vuelve a firmar
    # la salida, se borra su copia y no la del pedido). Si en "Revisar" firmaron ahí, se respeta esa.
    if p.firma_s3_key:
        for sal in hechas:
            if sal.firma_s3_key:
                continue
            try:
                nueva = f"insumos/{sal.empresa.lower()}/firmas/salida_{sal.id}_{uuid.uuid4().hex[:8]}.png"
                s3_client.copy_object(Bucket=S3_BUCKET_NAME, Key=nueva, CopySource={'Bucket': S3_BUCKET_NAME, 'Key': p.firma_s3_key},
                                      ContentType='image/png', MetadataDirective='REPLACE')
                sal.firma_s3_key, sal.firma_fecha = nueva, p.fecha
                sal.firma_por = p.trabajador.nombre if p.trabajador else ''
            except Exception:
                app.logger.exception("No se pudo pasar la firma del pedido %s a la salida %s", p.id, sal.id)


# ------------------------------------------------ pantalla de la tableta ------------------------------------------------
def _puede_tableta():
    return session.get('user_id') and session.get('role') in [ROL_TABLETA] + ROLES_ATIENDEN_PEDIDOS


@app.route('/tableta')
def tableta():
    if not session.get('user_id'):
        return redirect(url_for('login'))
    if not _puede_tableta():
        return "Acceso denegado", 403
    _asegurar_insumos()
    _asegurar_pedidos()
    return render_template('insumos_tableta.html', es_tableta=session.get('role') == ROL_TABLETA, minutos=TABLETA_MINUTOS_PEDIDO)


@app.route('/tableta/api/datos')
def tableta_datos():
    if not _puede_tableta():
        return {'status': 'error'}, 403
    _asegurar_insumos()
    tot = _stock_total_insumos()
    por_emp = {}                    # v39: stock por inventario (para que el trabajador vea cuánto hay en Anclajes / Import Bolts / General)
    for st in InsumoStock.query.all():
        if st.empresa in EMPRESAS_INSUMOS and (st.stock_actual or 0) > 1e-9:
            por_emp.setdefault(st.insumo_id, {})[st.empresa] = round(float(st.stock_actual), 3)
    trab = InsumoTrabajador.query.filter_by(activo=True).order_by(InsumoTrabajador.nombre).all()
    return {'status': 'ok', 'empresas': [{'k': k, 'corto': e['corto'], 'color': e.get('color', '#334155')} for k, e in EMPRESAS_INSUMOS.items()], 'ahora': hora_peru().isoformat(timespec='seconds'),
            'trabajadores': [{'id': t.id, 'nombre': t.nombre, 'area': t.area.nombre if t.area else '', 'area_id': t.area_id, 'cargo': t.cargo or '',
                              'ini': _iniciales(t.nombre), 'color': COLORES_AVATAR[t.id % len(COLORES_AVATAR)], 'pin': bool(_pin_tipo(t))} for t in trab],
            'areas': [{'id': a.id, 'nombre': a.nombre} for a in InsumoArea.query.filter_by(activo=True).order_by(InsumoArea.nombre).all()],
            'motivos': [m.valor for m in _catalogo_insumos('INSUMO_MOTIVO')],
            'insumos': [{'id': i.id, 'codigo': i.codigo, 'descripcion': i.descripcion, 'unidad': i.unidad or '', 'categoria': i.categoria or 'OTROS',
                         'hay': round(tot.get(i.id, 0), 3), 'por': por_emp.get(i.id, {})}
                        for i in Insumo.query.filter_by(activo=True).order_by(Insumo.descripcion).all()
                        if i.control != 'ACTIVO' and (i.categoria or '').upper() != CATEGORIA_HERR_ANTIGUA],   # v42: las herramientas menores SÍ (se gastan)
            'top': _insumos_frecuentes(), 'firma': _firma_tableta()}


@app.route('/tableta/api/entrar', methods=['POST'])
def tableta_entrar():
    if not _puede_tableta():
        return {'status': 'error', 'msg': 'No autorizado'}, 403
    d = request.get_json(silent=True) or {}
    t = InsumoTrabajador.query.get(int(d.get('trabajador_id') or 0))
    if not t or not t.activo:
        return {'status': 'error', 'msg': 'Trabajador no encontrado.'}
    ahora = hora_peru()
    if t.pin_bloqueo_hasta and t.pin_bloqueo_hasta > ahora:
        mins = max(1, int((t.pin_bloqueo_hasta - ahora).total_seconds() // 60) + 1)
        return {'status': 'error', 'msg': f'Demasiados intentos. Espera {mins} min o acércate a Almacén.', 'bloqueado': True}
    if not _pin_tipo(t):
        return {'status': 'error', 'msg': 'Todavía no tienes clave: acércate a Almacén.'}
    if not _pin_correcto(t, str(d.get('pin') or '')):
        t.pin_fallos = (t.pin_fallos or 0) + 1
        quedan = PIN_MAX_FALLOS - t.pin_fallos
        if quedan <= 0:
            t.pin_fallos, t.pin_bloqueo_hasta = 0, ahora + timedelta(minutes=PIN_BLOQUEO_MIN)
            registrar_log(f"Tableta de almacén: PIN de {t.nombre} bloqueado {PIN_BLOQUEO_MIN} min por intentos fallidos", 'bi-shield-lock', 'text-danger')
        db.session.commit()
        return {'status': 'error', 'msg': 'Clave incorrecta.' + (f' Te quedan {quedan} intento(s).' if quedan > 0 else f' Bloqueado {PIN_BLOQUEO_MIN} minutos.')}
    t.pin_fallos, t.pin_bloqueo_hasta = 0, None
    db.session.commit()
    session['tab_t'] = {'id': t.id, 'h': ahora.isoformat()}
    mios = InsumoPedido.query.filter(InsumoPedido.trabajador_id == t.id).order_by(InsumoPedido.id.desc()).limit(5).all()
    return {'status': 'ok', 'trabajador': {'id': t.id, 'nombre': t.nombre, 'area_id': t.area_id, 'area': t.area.nombre if t.area else ''},
            'mis_pedidos': [_pedido_json(p) for p in mios], 'frecuentes': _insumos_frecuentes(t.id, dias=120)}


@app.route('/tableta/api/salir', methods=['POST'])
def tableta_salir():
    session.pop('tab_t', None)
    return {'status': 'ok'}


@app.route('/tableta/api/pedido', methods=['POST'])
def tableta_pedido():
    if not _puede_tableta():
        return {'status': 'error', 'msg': 'No autorizado'}, 403
    t = _trabajador_de_la_tableta()
    if not t:
        return {'status': 'error', 'msg': 'Se acabó el tiempo: vuelve a elegir tu nombre y poner tu clave.', 'reiniciar': True}
    d = request.get_json(silent=True) or {}
    area = InsumoArea.query.get(int(d.get('area_id') or 0)) if d.get('area_id') else t.area
    motivo = (d.get('motivo') or '').strip()
    if not area or not area.activo:
        return {'status': 'error', 'msg': 'Elige el área.'}
    if motivo not in {v.valor for v in _catalogo_insumos('INSUMO_MOTIVO')}:
        return {'status': 'error', 'msg': 'Elige para qué es.'}
    lineas, vistos = [], set()
    for it in (d.get('items') or [])[:TABLETA_MAX_ITEMS]:
        try:
            iid, cant = int(it.get('insumo_id')), float(it.get('cantidad'))
        except (TypeError, ValueError):
            continue
        ins = Insumo.query.get(iid)
        if not ins or not ins.activo or not (0 < cant <= 100000) or iid in vistos:
            continue
        vistos.add(iid)
        lineas.append((ins, round(cant, 3)))
    if not lineas:
        return {'status': 'error', 'msg': 'Elige al menos un material.'}
    ahora = hora_peru()
    p = InsumoPedido(trabajador_id=t.id, area_id=area.id, motivo=motivo[:100], nota=' '.join((d.get('nota') or '').split())[:300] or None,
                     estado='PENDIENTE', fecha=ahora, dispositivo_user_id=session.get('user_id'))
    modo_firma, firma_png = _firma_tableta(), d.get('firma_png') or ''
    if modo_firma == 'OBLIGATORIA' and not firma_png:
        return {'status': 'error', 'msg': 'Falta tu firma.'}
    db.session.add(p)
    db.session.flush()
    for ins, cant in lineas:
        db.session.add(InsumoPedidoItem(pedido_id=p.id, insumo_id=ins.id, cantidad=cant))
    claves = []
    try:
        if firma_png and modo_firma != 'NO':
            p.firma_s3_key = _guardar_firma_pedido(firma_png, p, claves)
        registrar_log(f"Tableta: {t.nombre} pidió {len(lineas)} material(es) (pedido N° {p.id}, {area.nombre})", 'bi-tablet', 'text-primary')
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        return {'status': 'error', 'msg': str(e)}
    except Exception:
        db.session.rollback()
        _borrar_de_s3(claves)
        app.logger.exception("No se pudo guardar el pedido de la tableta")
        return {'status': 'error', 'msg': 'No se pudo enviar el pedido. Inténtalo otra vez.'}
    session.pop('tab_t', None)
    return {'status': 'ok', 'numero': p.id, 'items': len(lineas)}


@app.route('/tableta/api/cancelar/<int:pedido_id>', methods=['POST'])
def tableta_cancelar(pedido_id):
    """El mismo trabajador (con su PIN recién puesto) cancela su pedido mientras siga pendiente."""
    t = _trabajador_de_la_tableta()
    p = InsumoPedido.query.get_or_404(pedido_id)
    if not t or p.trabajador_id != t.id:
        return {'status': 'error', 'msg': 'Vuelve a poner tu clave.'}
    if p.estado != 'PENDIENTE':
        return {'status': 'error', 'msg': 'Ese pedido ya fue atendido.'}
    p.estado, p.fecha_atencion, p.motivo_rechazo = 'CANCELADO', hora_peru(), 'Lo canceló el trabajador'
    db.session.commit()
    return {'status': 'ok'}


# ------------------------------------------------ Almacén: atender los pedidos ------------------------------------------------
@app.context_processor
def _ctx_pedidos_tableta():
    return {'pedidos_tableta_widget': bool(session.get('user_id')) and session.get('role') in ROLES_ATIENDEN_PEDIDOS,
            'n_pedidos_tableta': _n_pedidos_pendientes}


def _n_pedidos_pendientes():
    if 'n_ped_tab' not in g:
        try:
            g.n_ped_tab = InsumoPedido.query.filter(InsumoPedido.estado == 'PENDIENTE').count() if _ped_ok else 0
        except Exception:
            db.session.rollback()
            g.n_ped_tab = 0
    return g.n_ped_tab


@app.route('/api/insumos/pedidos/pendientes')
def insumos_pedidos_pendientes_api():
    if session.get('role') not in ROLES_ATIENDEN_PEDIDOS:
        return {'status': 'error'}, 403
    try:
        _asegurar_pedidos()
        pend = InsumoPedido.query.filter(InsumoPedido.estado == 'PENDIENTE').order_by(InsumoPedido.fecha.asc()).limit(40).all()
        return {'status': 'ok', 'ahora': hora_peru().isoformat(timespec='seconds'), 'pedidos': [_pedido_json(p, con_bolsas=True) for p in pend]}
    except Exception:
        db.session.rollback()
        app.logger.exception("No se pudieron leer los pedidos de la tableta")
        return {'status': 'error'}, 500


@app.route('/insumos/pedidos/<int:pedido_id>/entregar', methods=['POST'])
@_ruta_insumos(editar=True, como_json=True)
def insumos_pedido_entregar(pedido_id):
    """Entrega rápida: crea la salida con lo pedido, del inventario recomendado de cada material."""
    p = InsumoPedido.query.get_or_404(pedido_id)
    if session.get('role') not in ROLES_ATIENDEN_PEDIDOS:
        return {'status': 'error', 'msg': 'No autorizado'}, 403
    if p.estado != 'PENDIENTE':
        return {'status': 'error', 'msg': f'Ese pedido ya está {ESTADOS_PEDIDO.get(p.estado, (p.estado,))[0].lower()}.'}
    pj = _pedido_json(p, con_bolsas=True)
    if not pj['entrega_rapida']:
        return {'status': 'error', 'msg': pj['por_que_no'], 'revisar': url_for('insumos_salida_nueva', pedido=p.id)}
    f = MultiDict([('solicitado_por_id', str(p.trabajador_id)), ('recibido_por_id', str(p.trabajador_id)), ('area_id', str(p.area_id)),
                   ('motivo', p.motivo), ('motivo_detalle', (f'Pedido N° {p.id} desde la tableta' + (f' · {p.nota}' if p.nota else ''))[:300]), ('fecha', '')])
    for it in pj['items']:
        f.add('insumo_id[]', str(it['insumo_id']))
        f.add('cantidad_solicitada[]', str(it['cantidad']))
        f.add('cantidad_despachada[]', str(it['cantidad']))
        f.add('empresa_linea[]', it['bolsa'])
    f.add('permitir_pendiente', '1')          # v39: lo que no hay queda pendiente (ya se avisó al confirmar)
    hechas, area, err = _salida_insumos_crear(f, antes_de_commit=lambda hs, its: _pedido_marcar_entregado(p, hs, its))
    if err:
        return {'status': 'error', 'msg': err, 'revisar': url_for('insumos_salida_nueva', pedido=p.id)}
    return {'status': 'success', 'msg': 'Entregado: ' + ' · '.join(f"{EMPRESAS_INSUMOS[s.empresa]['corto']} N° {s.numero:06d}" for s in hechas),
            'salidas': [{'url': url_for('insumos_salida_detalle', salida_id=s.id), 'pdf': url_for('insumos_salida_pdf', salida_id=s.id),
                         'txt': f"{EMPRESAS_INSUMOS[s.empresa]['corto']} N° {s.numero:06d}"} for s in hechas]}


@app.route('/insumos/pedidos/<int:pedido_id>/rechazar', methods=['POST'])
@_ruta_insumos(editar=True, como_json=True)
def insumos_pedido_rechazar(pedido_id):
    p = InsumoPedido.query.get_or_404(pedido_id)
    if session.get('role') not in ROLES_ATIENDEN_PEDIDOS:
        return {'status': 'error', 'msg': 'No autorizado'}, 403
    if p.estado != 'PENDIENTE':
        return {'status': 'error', 'msg': 'Ese pedido ya fue atendido.'}
    motivo = ' '.join((request.form.get('motivo') or '').split())[:255]
    if len(motivo) < 3:
        return {'status': 'error', 'msg': 'Escribe por qué se rechaza.'}
    p.estado, p.motivo_rechazo, p.fecha_atencion = 'RECHAZADO', motivo, hora_peru()
    p.atendido_por, p.atendido_user_id = session.get('nombre') or session.get('username'), session.get('user_id')
    registrar_log(f"Rechazó el pedido de la tableta N° {p.id} de {p.trabajador.nombre if p.trabajador else '-'}: {motivo}", 'bi-x-circle', 'text-danger')
    db.session.commit()
    return {'status': 'success'}


@app.route('/insumos/pedidos')
@_ruta_insumos()
def insumos_pedidos():
    _asegurar_pedidos()
    estado = request.args.get('estado', 'PENDIENTE')
    estado = estado if estado in ESTADOS_PEDIDO or estado == 'TODOS' else 'PENDIENTE'
    q = InsumoPedido.query
    if estado != 'TODOS':
        q = q.filter(InsumoPedido.estado == estado)
    pedidos = q.order_by(InsumoPedido.id.desc()).limit(200).all()
    conteo = dict(db.session.query(InsumoPedido.estado, db.func.count(InsumoPedido.id)).group_by(InsumoPedido.estado).all())
    salidas = {}
    ids = {int(x) for p in pedidos for x in (p.salida_ids or '').split(',') if x.strip().isdigit()}
    if ids:
        salidas = {s.id: s for s in InsumoSalida.query.filter(InsumoSalida.id.in_(ids)).all()}
    return render_template('insumos_pedidos.html', pedidos=pedidos, estado=estado, estados=ESTADOS_PEDIDO, conteo=conteo, salidas=salidas,
                           empresas=EMPRESAS_INSUMOS, seccion='pedidos', puede_atender=session.get('role') in ROLES_ATIENDEN_PEDIDOS,
                           hay_tableta=User.query.filter_by(role=ROL_TABLETA).count() > 0)


@app.route('/insumos/pedidos/<int:pedido_id>/firma')
@_ruta_insumos()
def insumos_pedido_firma(pedido_id):
    p = InsumoPedido.query.get_or_404(pedido_id)
    if not p.firma_s3_key:
        return "Este pedido no tiene firma", 404
    obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=p.firma_s3_key)
    return send_file(io.BytesIO(obj['Body'].read()), mimetype='image/png', download_name=f'firma_pedido_{p.id}.png')


@app.route('/insumos/config/tableta', methods=['POST'])
@_ruta_insumos(editar=True, como_json=True)
def insumos_config_tableta():
    """Firma del trabajador en la tableta: obligatoria / opcional / no pedir."""
    valor = (request.form.get('firma') or '').upper()
    if valor not in FIRMA_TABLETA_OPCIONES:
        return {'status': 'error', 'msg': 'Opción no válida.'}
    c = SystemConfig.query.get(CLAVE_FIRMA_TABLETA)
    if c:
        c.value, c.updated_by = valor, session.get('username', '')
    else:
        db.session.add(SystemConfig(key=CLAVE_FIRMA_TABLETA, value=valor, updated_by=session.get('username', '')))
    registrar_log(f"Tableta de almacén: firma del trabajador → {FIRMA_TABLETA_OPCIONES[valor]}", 'bi-pen', 'text-info')
    db.session.commit()
    return {'status': 'success'}
