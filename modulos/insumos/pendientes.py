# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# INSUMOS INTERNOS · v39 SALIDAS PENDIENTES (entregar SIN stock en el sistema)
# Caso: el material ya llegó (la OC espera la factura, o todavía no se registra el ingreso) y lo van a usar, pero en el sistema
# no hay stock. La salida se registra igual: lo que hay se descuenta y LO QUE FALTA queda PENDIENTE en la línea
# (InsumoSalidaDetalle.cantidad_pendiente, sin Kardex ni costo todavía). Cuando ese insumo INGRESA (ingreso manual, desde OC
# o carga Excel), _regularizar_pendientes lo descuenta solo, de la más antigua a la más nueva, con el costo del lote que entró.
#   · ¿De qué inventario? pendiente_empresa = la empresa de la OC en camino con ese insumo; si no hay OC, GENERAL = "la primera
#     bolsa en la que ingrese" (si después se hace una OC de Anclajes o Import Bolts, se descuenta de esa).
#   · Si se descuenta en la MISMA bolsa de la salida: se completa esa misma línea (mismo N° de consumo).
#     Si es OTRA bolsa: se crea ahí una salida que la "regulariza" (mismo trabajador, área y motivo; mismo grupo).
#   · Página "Salidas pendientes": qué se debe, a quién, OC en camino, stock de hoy · cambiar bolsa / descontar ya / cancelar.
# Este archivo NO se importa: app.py lo carga (MODULOS_EN_ARCHIVOS). Ver MAPA.md.
# =====================================================================================

ESTADOS_OC_EN_CAMINO_INSUMOS = ('APROBADA', 'RECIBIDA', 'CONFORME')


def _oc_en_camino_insumos(insumo_ids):
    """{insumo_id: OrdenCompra} de las OC (aprobada / recibida / conforme) para Insumos que todavía no se ingresan,
    la más antigua primero. Sirve para saber de qué empresa va a llegar el material."""
    ids = list({int(i) for i in insumo_ids if i})
    if not ids:
        return {}
    try:
        filas = (db.session.query(OrdenCompraItem.insumo_id, OrdenCompra)
                 .join(OrdenCompra, OrdenCompraItem.orden_id == OrdenCompra.id)
                 .filter(OrdenCompraItem.insumo_id.in_(ids), OrdenCompra.estado.in_(ESTADOS_OC_EN_CAMINO_INSUMOS),
                         OrdenCompra.destino == 'INSUMOS', OrdenCompra.insumo_ingreso_id.is_(None))
                 .order_by(OrdenCompra.id).all())
    except Exception:
        db.session.rollback()
        app.logger.exception('No se pudieron buscar las OC en camino de insumos')
        return {}
    r = {}
    for iid, o in filas:
        if iid not in r and not o.es_contable and not o.devuelta_almacen and (o.tipo or 'OC') == 'OC':
            r[iid] = o
    return r


def _bolsa_pendiente(oc):
    """De qué inventario se descontará lo pendiente: el de la OC en camino; si no hay, GENERAL (= la primera que ingrese)."""
    if oc is not None:
        emp = oc.empresa or 'ANCLAJES'
        if emp in EMPRESAS_INSUMOS:
            return emp
    return EMPRESA_GENERAL


def _bolsa_pend_txt(emp):
    if not emp or emp == EMPRESA_GENERAL:
        return 'la primera que ingrese'
    return EMPRESAS_INSUMOS.get(emp, {}).get('corto', emp)


def _nota_pendiente(d, txt):
    d.pendiente_nota = ((d.pendiente_nota + ' · ') if d.pendiente_nota else '') + txt
    d.pendiente_nota = d.pendiente_nota[-255:]


def _regularizar_pendientes(insumo_id, empresa, fecha, ref, ahora=None, solo_detalle=None):
    """Después de que entra stock de `insumo_id` a la bolsa `empresa`: descuenta lo PENDIENTE de las salidas (primero las que
    esperan ESA bolsa, luego las que esperan "la primera que ingrese"), de la más antigua a la más nueva, mientras haya stock.
    `solo_detalle`: solo esa línea (botón "Descontar ya"). NO hace commit. Devuelve [textos de lo que se descontó]."""
    ahora = ahora or hora_peru()
    st = _stock_de(insumo_id, empresa, crear=False)
    if not st or float(st.stock_actual or 0) <= 1e-9:
        return []
    q = (InsumoSalidaDetalle.query.join(InsumoSalida, InsumoSalidaDetalle.salida_id == InsumoSalida.id)
         .filter(InsumoSalidaDetalle.insumo_id == insumo_id, InsumoSalidaDetalle.cantidad_pendiente > 1e-9, InsumoSalida.estado == 'REGISTRADA'))
    if solo_detalle is not None:
        q = q.filter(InsumoSalidaDetalle.id == solo_detalle.id)
    dets = q.order_by(InsumoSalida.fecha, InsumoSalidaDetalle.id).all()
    if solo_detalle is None:
        propios = [d for d in dets if (d.pendiente_empresa or EMPRESA_GENERAL) == empresa]
        flexibles = [d for d in dets if (d.pendiente_empresa or EMPRESA_GENERAL) == EMPRESA_GENERAL and empresa != EMPRESA_GENERAL]
        dets = propios + flexibles
    hechos, nuevas, nums_afect = [], {}, []
    for d in dets:
        disp = float(st.stock_actual or 0)
        if disp <= 1e-9:
            break
        toma = round(min(float(d.cantidad_pendiente or 0), disp), 6)
        if toma <= 1e-9:
            continue
        sal_o = d.salida
        f_mov = max(fecha, sal_o.fecha) if sal_o.fecha else fecha        # nunca antes de la entrega (si el ingreso se registró con fecha anterior)
        if sal_o.empresa == empresa:
            sal, det = sal_o, d
        else:
            # se descuenta de OTRA bolsa: una salida ahí que regulariza esta línea (con los mismos datos y el mismo grupo)
            sal = nuevas.get(sal_o.id)
            if sal is None:
                if not sal_o.grupo:
                    sal_o.grupo = f"SAL-{ahora.strftime('%y%m%d%H%M')}-{uuid.uuid4().hex[:5]}"
                sal = InsumoSalida(
                    empresa=empresa, numero=_siguiente_numero_salida(empresa), fecha=f_mov, area_id=sal_o.area_id,
                    solicitado_por_id=sal_o.solicitado_por_id, recibido_por_id=sal_o.recibido_por_id,
                    autorizado_por_id=sal_o.autorizado_por_id, a_cuenta_de_id=sal_o.a_cuenta_de_id, motivo=sal_o.motivo,
                    motivo_detalle=(f"Regulariza lo entregado PENDIENTE en la salida {EMPRESAS_INSUMOS[sal_o.empresa]['corto']} N° {sal_o.numero:06d} "
                                    f"del {sal_o.fecha.strftime('%d/%m/%Y')}")[:300],
                    estado='REGISTRADA', grupo=sal_o.grupo, user_id=session.get('user_id'), fecha_registro=ahora)
                db.session.add(sal)
                db.session.flush()
                nuevas[sal_o.id] = sal
            det = InsumoSalidaDetalle(salida=sal, insumo_id=insumo_id, cantidad_solicitada=toma, cantidad_despachada=0, unidad=d.unidad,
                                      ubicacion=st.almacen, stock_antes=disp, cantidad_pendiente=0, regulariza_detalle_id=d.id)
            db.session.add(det)
            db.session.flush()
        antes, partes = _sacar_de_lotes(st, toma)
        st.ultima_salida = f_mov
        area_txt = sal.area.nombre if sal.area else ''
        for lote, c, u, m_ in partes:
            db.session.add(InsumoSalidaLote(salida_id=sal.id, salida_detalle_id=det.id, lote_id=lote.id, cantidad=c, costo_unitario=u, moneda=m_))
            db.session.add(InsumoMovimiento(
                empresa=empresa, insumo_id=insumo_id, fecha=f_mov, tipo='SALIDA', concepto='CONSUMO', cantidad=c,
                costo_unitario=u or 0, costo_total=round(c * (u or 0), 2), stock_antes=antes, stock_despues=st.stock_actual,
                **_datos_mov_lote(lote), referencia=f'Consumo N° {sal.numero:06d} · {area_txt} (pendiente)'[:120],
                observacion=(f'Salida PENDIENTE descontada al ingresar ({ref})' + (' · sin precio: se recalcula al ponerle el precio' if u is None else ''))[:255],
                salida_id=sal.id, area_id=sal.area_id, user_id=session.get('user_id'), fecha_registro=ahora))
        if det is d:
            d.cantidad_despachada = round(float(d.cantidad_despachada or 0) + toma, 6)
        else:
            det.cantidad_despachada = round(toma, 6)
        det.stock_despues = st.stock_actual
        d.cantidad_pendiente = round(float(d.cantidad_pendiente or 0) - toma, 6)
        if d.cantidad_pendiente <= 1e-6:
            d.cantidad_pendiente = 0
        _nota_pendiente(d, f"{ahora.strftime('%d/%m %H:%M')}: {_cant_txt(toma)} descontado de {EMPRESAS_INSUMOS[empresa]['corto']} ({ref})"
                           + ('' if det is d else f" en la salida N° {sal.numero:06d}"))
        _recalcular_salida(sal)
        nums_afect.append(sal.numero)
        hechos.append(f"{_cant_txt(toma)} {d.unidad or ''} de {d.insumo.codigo if d.insumo else insumo_id} → salida "
                      f"{EMPRESAS_INSUMOS[sal.empresa]['corto']} N° {sal.numero:06d}" + (' (nueva, regulariza)' if det is not d else ''))
    if hechos:
        # v39.1: resumido (antes se listaba cada salida y pasaba de 255 letras → fallaba el ingreso)
        ins = Insumo.query.get(insumo_id)
        nums = sorted(set(nums_afect))
        registrar_log(f"Salidas pendientes descontadas al ingresar ({ref}): {len(hechos)} línea(s) de "
                      f"{ins.codigo if ins else insumo_id} en {EMPRESAS_INSUMOS[empresa]['corto']} · salidas N° "
                      + ', '.join(f'{n:06d}' for n in nums), 'bi-arrow-repeat', 'text-success')
    return hechos


def _regularizadas_de(sal):
    """{detalle_id original: [(detalle que lo regulariza, su salida)]} de las líneas de esta salida."""
    ids = [d.id for d in sal.detalles]
    if not ids:
        return {}
    r = {}
    for d in InsumoSalidaDetalle.query.filter(InsumoSalidaDetalle.regulariza_detalle_id.in_(ids)).all():
        if d.salida and d.salida.estado == 'REGISTRADA':
            r.setdefault(d.regulariza_detalle_id, []).append((d, d.salida))
    return r


def _entregado_det(d, regs):
    """Lo que se ENTREGÓ físicamente en esa línea: lo descontado aquí + lo pendiente + lo que se descontó en otra bolsa."""
    return round(float(d.cantidad_despachada or 0) + float(d.cantidad_pendiente or 0)
                 + sum(float(x.cantidad_despachada or 0) for x, _s in regs.get(d.id, [])), 6)


app.add_template_global(_regularizadas_de, 'insumos_regularizadas_de')
app.add_template_global(_entregado_det, 'insumos_entregado_det')
app.add_template_global(_bolsa_pend_txt, 'insumos_bolsa_pend_txt')


def _q_pendientes():
    return (InsumoSalidaDetalle.query.join(InsumoSalida, InsumoSalidaDetalle.salida_id == InsumoSalida.id)
            .filter(InsumoSalidaDetalle.cantidad_pendiente > 1e-9, InsumoSalida.estado == 'REGISTRADA'))


def _n_salidas_pendientes():
    try:
        return _q_pendientes().count() if _insumos_ok else 0
    except Exception:
        db.session.rollback()
        return 0


app.add_template_global(_n_salidas_pendientes, 'n_salidas_pendientes')


@app.route('/insumos/salidas/pendientes')
@_ruta_insumos()
def insumos_salidas_pendientes():
    dets = _q_pendientes().order_by(InsumoSalida.fecha, InsumoSalidaDetalle.id).all()
    ocs = _oc_en_camino_insumos([d.insumo_id for d in dets])
    stocks = {}
    for d in dets:
        if d.insumo_id not in stocks:
            stocks[d.insumo_id] = {}
            for e in EMPRESAS_INSUMOS:
                st = _stock_de(d.insumo_id, e, crear=False)
                stocks[d.insumo_id][e] = round(float(st.stock_actual or 0), 3) if st else 0
    filas = []
    for d in dets:
        oc = ocs.get(d.insumo_id)
        filas.append({'d': d, 'sal': d.salida, 'oc': oc, 'oc_txt': _oc_codigo(oc) if oc else '', 'stocks': stocks.get(d.insumo_id, {}),
                      'bolsa': d.pendiente_empresa or EMPRESA_GENERAL,
                      'hay_ya': [e for e, q in stocks.get(d.insumo_id, {}).items() if q > 1e-9]})
    return render_template('insumos_salidas_pendientes.html', filas=filas, empresas=EMPRESAS_INSUMOS, empresa_general=EMPRESA_GENERAL,
                           puede=session.get('role') in ROLES_INSUMOS_REVIERTEN, seccion='pendientes')


def _det_pendiente_o_error(det_id):
    d = InsumoSalidaDetalle.query.get(det_id)
    if not d or not d.salida or d.salida.estado != 'REGISTRADA' or float(d.cantidad_pendiente or 0) <= 1e-9:
        return None, 'Esa línea ya no tiene nada pendiente.'
    if session.get('role') not in ROLES_INSUMOS_REVIERTEN:
        return None, 'No tienes permiso para cambiar salidas pendientes.'
    return d, None


@app.route('/insumos/salidas/pendientes/<int:det_id>/bolsa', methods=['POST'])
@_ruta_insumos(editar=True)
def insumos_pendiente_bolsa(det_id):
    """Cambia de qué inventario se descontará; si esa bolsa YA tiene stock, se descuenta ahora mismo."""
    d, err = _det_pendiente_o_error(det_id)
    volver = url_for('insumos_salidas_pendientes')
    if err:
        flash(f'⛔ {err}')
        return redirect(volver)
    emp = (request.form.get('empresa') or '').upper()
    if emp not in EMPRESAS_INSUMOS:
        flash('⛔ Elige el inventario.')
        return redirect(volver)
    ahora = hora_peru()
    try:
        if emp != (d.pendiente_empresa or EMPRESA_GENERAL):
            _nota_pendiente(d, f"{ahora.strftime('%d/%m %H:%M')}: {session.get('nombre', '')} cambió la bolsa a {_bolsa_pend_txt(emp)}")
        d.pendiente_empresa = emp
        hechos = []
        for e in ([emp] if emp != EMPRESA_GENERAL else [EMPRESA_GENERAL] + [x for x in EMPRESAS_INSUMOS if x != EMPRESA_GENERAL]):
            if float(d.cantidad_pendiente or 0) <= 1e-9:
                break
            hechos += _regularizar_pendientes(d.insumo_id, e, ahora, f"descontado a mano por {session.get('nombre', '')}", ahora, solo_detalle=d)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception('No se pudo cambiar la salida pendiente %s', det_id)
        flash(f'⛔ No se pudo: {e}')
        return redirect(volver)
    if hechos:
        flash('✅ Descontado: ' + '; '.join(hechos) + ('.' if float(d.cantidad_pendiente or 0) <= 1e-9 else f'. Sigue pendiente {_cant_txt(d.cantidad_pendiente)}.'))
    else:
        flash(f'✅ Lo pendiente se descontará de {_bolsa_pend_txt(emp)} cuando ingrese (hoy no hay stock ahí).')
    return redirect(volver)


@app.route('/insumos/salidas/pendientes/<int:det_id>/cancelar', methods=['POST'])
@_ruta_insumos(editar=True)
def insumos_pendiente_cancelar(det_id):
    """Ya no se descontará (se devolvió el material, no se usó, se anotó de más...). Lo ya descontado no cambia."""
    d, err = _det_pendiente_o_error(det_id)
    volver = url_for('insumos_salidas_pendientes')
    if err:
        flash(f'⛔ {err}')
        return redirect(volver)
    motivo = ' '.join((request.form.get('motivo') or '').split())[:150]
    if len(motivo) < 5:
        flash('⛔ Escribe por qué se cancela lo pendiente (mín. 5 letras).')
        return redirect(volver)
    ahora, cant = hora_peru(), float(d.cantidad_pendiente or 0)
    _nota_pendiente(d, f"{ahora.strftime('%d/%m %H:%M')}: {session.get('nombre', '')} canceló {_cant_txt(cant)} pendiente: {motivo}")
    d.cantidad_pendiente = 0
    registrar_log(f"Canceló lo pendiente ({_cant_txt(cant)} {d.unidad or ''} de {d.insumo.codigo if d.insumo else ''}) de la salida "
                  f"{EMPRESAS_INSUMOS[d.salida.empresa]['corto']} N° {d.salida.numero:06d}: {motivo}", 'bi-x-circle', 'text-danger')
    db.session.commit()
    flash(f'✅ Se canceló lo pendiente ({_cant_txt(cant)}). Ya no se descontará.')
    return redirect(volver)
