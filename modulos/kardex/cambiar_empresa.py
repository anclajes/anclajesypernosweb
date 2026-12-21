# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# KARDEX · CAMBIAR DE EMPRESA UN MOVIMIENTO (v44)
# Para cuando un movimiento se registró en la empresa equivocada (p. ej. una SALIDA hecha en Anclajes que en realidad era
# material de Import Bolts). En UN solo paso:
#   1) en la empresa de origen el movimiento se quita como en "Eliminar" (eliminar.py): su stock se REVIERTE (la salida vuelve,
#      la entrada se descuenta), se corrige el saldo de los posteriores y queda la copia en "Movimientos eliminados";
#   2) en la otra empresa se crea el MISMO movimiento (misma fecha, tipo, cantidad, motivo, cliente/proveedor, factura,
#      observación y documentos adjuntos) sobre el producto con el MISMO código, con SU propio stock: el saldo se calcula en
#      esa fecha y se corrige el de sus movimientos posteriores.
# Mismas reglas que "Eliminar": Gerencia cualquiera; Jefe de Almacén los registrados en los últimos 7 días; no se cambian
# los de OC, proceso por OC, Orden de Servicio, pedidos (NP-), inter-empresa, saldo inicial ni auditorías.
# Si la otra empresa no tiene el código o no le alcanza el stock, no cambia nada.
# Este archivo NO se importa: app.py lo carga después de modulos/kardex/eliminar.py (MODULOS_EN_ARCHIVOS). Ver MAPA.md.
# =====================================================================================

EMPRESA_KARDEX_TXT = {'ANCLAJES': 'Anclajes', 'IMPORTBOLTS': 'Import Bolts'}


def _otra_empresa_kardex(origen):
    return 'ANCLAJES' if origen == 'IMPORTBOLTS' else 'IMPORTBOLTS'


app.add_template_global(_otra_empresa_kardex, 'otra_empresa_kardex')
app.add_template_global(EMPRESA_KARDEX_TXT, 'empresa_kardex_txt')


def _plan_cambio_empresa(origen, m, permitir_negativo=False):
    """Qué pasará (sin guardar nada). Devuelve (plan, error). plan: origen (delta, actual, nuevo, posteriores), destino
    (producto, delta, saldo_antes, saldo_despues, stock_actual, stock_nuevo, posteriores)."""
    destino = _otra_empresa_kardex(origen)
    _ModO, ProdO = _modelos_kardex(origen)
    ModD, ProdD = _modelos_kardex(destino)
    prod_o = ProdO.query.get(m.product_id)
    if not prod_o:
        return None, 'El producto ya no existe.'
    q = ProdD.query.filter(func.upper(ProdD.sku) == (prod_o.sku or '').upper())
    if destino == 'ANCLAJES':
        q = q.filter(Product.es_shadow_importbolts.isnot(True))
    prod_d = q.first()
    if not prod_d:
        return None, (f'El código {prod_o.sku} no existe en {EMPRESA_KARDEX_TXT[destino]}. '
                      f'Créalo primero en el Maestro para esa empresa.')
    if not prod_d.activo:
        return None, f'El código {prod_o.sku} está desactivado en {EMPRESA_KARDEX_TXT[destino]}. Actívalo primero.'
    # 1) origen: igual que eliminar
    delta_o, actual_o, nuevo_o, post_o, err = _plan_eliminar_mov(origen, m)
    if err:
        return None, err.replace('No se puede:', f'No se puede quitar de {EMPRESA_KARDEX_TXT[origen]}:')
    # 2) destino: el movimiento entra en SU fecha; los de fecha posterior corrigen su saldo
    delta_d = -(m.cantidad or 0) if m.tipo == 'SALIDA' else (m.cantidad or 0)
    post_d = (ModD.query.filter(ModD.product_id == prod_d.id, ModD.fecha > m.fecha)
              .order_by(ModD.fecha, ModD.id).all()) if m.fecha else []
    stock_d = int(prod_d.stock_actual or 0)
    if post_d and post_d[0].stock_anterior is not None:
        saldo_antes = int(post_d[0].stock_anterior)
    else:
        neto_post = sum((p.cantidad or 0) if p.tipo == 'ENTRADA' else -(p.cantidad or 0) for p in post_d)
        saldo_antes = stock_d - neto_post
    saldo_despues = saldo_antes + delta_d
    stock_d_nuevo = stock_d + delta_d
    nombre_d = EMPRESA_KARDEX_TXT[destino]
    if stock_d_nuevo < 0:
        return None, (f'No se puede: {nombre_d} tiene hoy {stock_d:,} de {prod_d.sku} y la {m.tipo.lower()} es de {m.cantidad:,} '
                      f'(quedaría en {stock_d_nuevo:,}). Revisa primero el stock de {nombre_d}.')
    # v44.2: ¿el historial del destino queda negativo en alguna fecha? (p. ej. la venta es de antes de que llegara la
    # importación de esa empresa). Hoy el stock queda bien. Solo Gerencia puede pasarlo igual, confirmándolo.
    negativos = []
    if saldo_despues < 0:
        negativos.append((m.fecha, saldo_despues))
    recupera = None
    for p in post_d:
        if p.stock_nuevo is None:
            continue
        nuevo_saldo = p.stock_nuevo + delta_d
        if nuevo_saldo < 0:
            negativos.append((p.fecha, nuevo_saldo))
            recupera = None
        elif negativos and recupera is None:
            recupera = p
    negativo = None
    if negativos:
        f_ini, f_fin = negativos[0][0], negativos[-1][0]
        negativo = {'min': min(v for _, v in negativos), 'n': len(negativos),
                    'desde': f_ini.strftime('%d/%m/%Y %H:%M') if f_ini else '',
                    'hasta': f_fin.strftime('%d/%m/%Y %H:%M') if f_fin else '',
                    'regulariza': (f"{recupera.fecha.strftime('%d/%m/%Y %H:%M')} · {recupera.tipo} {recupera.cantidad or 0:,}"
                                   f"{(' · ' + recupera.motivo) if recupera.motivo else ''}") if recupera and recupera.fecha else ''}
        if not permitir_negativo:
            if session.get('role') != 'admin':
                return None, (f'No se puede: en {nombre_d} el saldo quedaría negativo en el historial '
                              f'(desde el {negativo["desde"]}, mínimo {negativo["min"]:,}). Solo Gerencia puede pasarlo igual.')
    return {'negativo': negativo, 'destino': destino, 'prod_o': prod_o, 'prod_d': prod_d,
            'origen': (delta_o, actual_o, nuevo_o, post_o),
            'delta_d': delta_d, 'saldo_antes': saldo_antes, 'saldo_despues': saldo_despues,
            'stock_d': stock_d, 'stock_d_nuevo': stock_d_nuevo, 'post_d': post_d}, None


@app.route('/kardex/<origen>/movimiento/<int:mov_id>/cambiar_empresa/previa')
def kardex_cambiar_empresa_previa(origen, mov_id):
    origen = 'IMPORTBOLTS' if origen.upper() == 'IMPORTBOLTS' else 'ANCLAJES'
    if session.get('role') not in ROLES_ELIMINAN_KARDEX:
        return {'status': 'error', 'msg': 'No autorizado'}, 403
    Modelo, _ = _modelos_kardex(origen)
    m = Modelo.query.get_or_404(mov_id)
    bloqueo = _bloqueo_eliminar_mov(origen, m)
    if bloqueo:
        return {'status': 'error', 'msg': bloqueo.replace('eliminar', 'cambiar de empresa').replace('se elimina', 'se cambia')}
    plan, err = _plan_cambio_empresa(origen, m)
    if err:
        return {'status': 'error', 'msg': err}
    delta_o, actual_o, nuevo_o, post_o = plan['origen']
    return {'status': 'success', 'sku': plan['prod_o'].sku, 'producto': plan['prod_o'].nombre, 'tipo': m.tipo, 'cantidad': m.cantidad,
            'fecha': m.fecha.strftime('%d/%m/%Y %H:%M') if m.fecha else '', 'motivo': m.motivo or '', 'referencia': m.referencia or '',
            'cliente': (m.cliente_razon or m.razon_social_proveedor or ''),
            'origen': EMPRESA_KARDEX_TXT[origen], 'destino': EMPRESA_KARDEX_TXT[plan['destino']],
            'o_actual': actual_o, 'o_nuevo': nuevo_o, 'o_post': len(post_o),
            'd_actual': plan['stock_d'], 'd_nuevo': plan['stock_d_nuevo'], 'd_post': len(plan['post_d']),
            'd_saldo_antes': plan['saldo_antes'], 'd_saldo_despues': plan['saldo_despues'],
            'negativo': plan['negativo']}


@app.route('/kardex/<origen>/movimiento/<int:mov_id>/cambiar_empresa', methods=['POST'])
def kardex_cambiar_empresa(origen, mov_id):
    origen = 'IMPORTBOLTS' if origen.upper() == 'IMPORTBOLTS' else 'ANCLAJES'
    volver = request.form.get('volver') or request.referrer or url_for('ver_kardex_importbolts' if origen == 'IMPORTBOLTS' else 'ver_kardex')
    if session.get('role') not in ROLES_ELIMINAN_KARDEX:
        flash('⛔ Solo Gerencia y el Jefe de Almacén pueden cambiar un movimiento de empresa.')
        return redirect(volver)
    ModO, _ = _modelos_kardex(origen)
    m = ModO.query.get_or_404(mov_id)
    motivo = ' '.join((request.form.get('motivo') or '').split())[:250]
    if len(motivo) < 10:
        flash('⛔ Escribe el motivo del cambio (mínimo 10 letras): queda en la auditoría.')
        return redirect(volver)
    bloqueo = _bloqueo_eliminar_mov(origen, m)
    if bloqueo:
        flash(f'⛔ {bloqueo}')
        return redirect(volver)
    permitir = request.form.get('permitir_negativo') == '1' and session.get('role') == 'admin'
    plan, err = _plan_cambio_empresa(origen, m, permitir_negativo=permitir)
    if err:
        flash(f'⛔ {err}')
        return redirect(volver)
    if plan['negativo'] and not permitir:
        flash('⛔ El historial quedaría negativo: vuelve a intentarlo y confirma que estás de acuerdo.')
        return redirect(volver)
    destino, prod_o, prod_d = plan['destino'], plan['prod_o'], plan['prod_d']
    neg = plan['negativo']
    rango = (f"el {neg['desde']}" if neg and neg['desde'] == neg['hasta'] else f"del {neg['desde']} al {neg['hasta']}") if neg else ''
    nota_neg = (f" Quedó negativo en el historial de {EMPRESA_KARDEX_TXT[destino]} {rango} "
                f"(mín. {neg['min']:,}){(', se regulariza con ' + neg['regulariza']) if neg['regulariza'] else ''}; lo aceptó "
                f"{session.get('nombre', '') or session.get('username', '')}.") if neg else ''
    ModD, _ = _modelos_kardex(destino)
    txt_o, txt_d = EMPRESA_KARDEX_TXT[origen], EMPRESA_KARDEX_TXT[destino]
    quien = session.get('nombre', '') or session.get('username', '')
    try:
        # 1) el MISMO movimiento en la otra empresa (mismas columnas; producto y saldos de esa empresa)
        nuevo = ModD()
        for col in m.__table__.columns:
            if col.name in ('id', 'product_id', 'stock_anterior', 'stock_nuevo'):
                continue
            if col.name in ModD.__table__.columns:
                setattr(nuevo, col.name, getattr(m, col.name))
        nuevo.product_id = prod_d.id
        nuevo.stock_anterior, nuevo.stock_nuevo = plan['saldo_antes'], plan['saldo_despues']
        nuevo._kx_listo = True                       # v45.3: ya va ubicado en su fecha (el hook de cuadre.py no lo toca)
        nota = f"[Pasado desde Kardex {txt_o} (mov. #{m.id}) por {quien} el {hora_peru().strftime('%d/%m/%Y %H:%M')}: {motivo}.{nota_neg}]"
        nuevo.observacion = (f"{nota} {m.observacion}" if m.observacion else nota)[:300]
        db.session.add(nuevo)
        db.session.flush()
        for p in plan['post_d']:                     # saldos posteriores de la otra empresa
            if p.stock_anterior is not None:
                p.stock_anterior += plan['delta_d']
            if p.stock_nuevo is not None:
                p.stock_nuevo += plan['delta_d']
        prod_d.stock_actual = plan['stock_d_nuevo']
        # 2) los documentos adjuntos se pasan al movimiento nuevo (no se pierden ni se duplican)
        col_o = MovimientoDocumento.movimiento_ib_id if origen == 'IMPORTBOLTS' else MovimientoDocumento.movimiento_id
        for d in MovimientoDocumento.query.filter(col_o == m.id).all():
            if destino == 'IMPORTBOLTS':
                d.movimiento_ib_id, d.movimiento_id = nuevo.id, None
            else:
                d.movimiento_id, d.movimiento_ib_id = nuevo.id, None
            d.origen = destino
        db.session.flush()
        # 3) en la empresa de origen se quita como "Eliminar": stock revertido, saldos corregidos, copia en la auditoría
        delta_o, actual_o, nuevo_o, n_post_o, _p = _eliminar_mov_auditado(
            origen, m, f"CAMBIO DE EMPRESA → {txt_d} (mov. #{nuevo.id} del Kardex {txt_d}): {motivo}", plan=plan['origen'])
        registrar_log(f"Cambió de empresa el movimiento #{mov_id} ({m.tipo} {m.cantidad} de {prod_o.sku}, "
                      f"{m.fecha.strftime('%d/%m/%Y') if m.fecha else ''}): {txt_o} {actual_o}→{nuevo_o}, "
                      f"{txt_d} {plan['stock_d']}→{plan['stock_d_nuevo']}. Motivo: {motivo}.{nota_neg}", 'bi-arrow-left-right', 'text-warning')
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("No se pudo cambiar de empresa el movimiento del Kardex")
        flash(f'⛔ No se pudo cambiar de empresa (no se cambió nada): {e}')
        return redirect(volver)
    flash(f"✅ {m.tipo.capitalize()} de {m.cantidad:,} de {prod_o.sku} pasada de {txt_o} a {txt_d}. "
          f"Stock {txt_o}: {actual_o:,} → {nuevo_o:,} · Stock {txt_d}: {plan['stock_d']:,} → {plan['stock_d_nuevo']:,}. "
          f"Queda en el Kardex de {txt_d} con su fecha y en \"Movimientos eliminados\" de {txt_o}."
          + (f" ⚠ En {txt_d} el saldo queda negativo {rango} (mín. {neg['min']:,})"
             f"{(', se regulariza con ' + neg['regulariza']) if neg['regulariza'] else ''}." if neg else ''))
    return redirect(volver)
