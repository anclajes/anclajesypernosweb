# =====================================================================================
# v44.3 · CUADRE KARDEX ↔ INVENTARIO (Gerencia y Almacén, v44.4)
# v44.5: el saldo del Kardex es el inicial + lo que movió cada movimiento (no el último saldo guardado), y también salen
# los que tienen saldos mal calculados por un movimiento con fecha atrasada: "Regularizar" primero los rehace en orden
# de fecha (_kardex_resaldar) y solo crea movimiento si aún falta. Al registrar un movimiento con fecha atrasada
# (ajustar_stock de las dos empresas) se rehacen solos los saldos desde esa fecha. v44.7: en cualquier guardado (hook).
# Productos cuyo saldo del Kardex no es igual a su stock del inventario (p. ej. una salida que no se registró, o
# una carga por Excel que cambió el stock sin movimiento). "Regularizar" crea el movimiento que falta con la diferencia:
# stock_anterior = saldo del Kardex, stock_nuevo = stock del inventario. EL STOCK NO CAMBIA: el que se corrige es el Kardex.
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS) después de cambiar_empresa.py.
# =====================================================================================
from datetime import timedelta
from models import Product, ProductImportBolts, ProductMovement, ProductMovementImportBolts, MotivoMovimiento

CUADRE_MODELOS = {'ANCLAJES': (Product, ProductMovement), 'IMPORTBOLTS': (ProductImportBolts, ProductMovementImportBolts)}
CUADRE_TXT = {'ANCLAJES': 'Anclajes', 'IMPORTBOLTS': 'Import Bolts'}
CUADRE_MAX = 300
CUADRE_ROLES = ('admin', 'almacen')   # v44.4: también Almacén


def _kardex_delta(m):
    """Cuánto movió el stock ese movimiento según lo que se guardó (stock_nuevo − stock_anterior)."""
    return (m.stock_nuevo or 0) - (m.stock_anterior or 0)


def _kardex_base(M, pid):
    """Stock con que empezó el Kardex del producto: el stock_anterior del PRIMER movimiento que se registró (menor id)."""
    m0 = M.query.filter_by(product_id=pid).order_by(M.id).first()
    return (m0.stock_anterior or 0) if m0 else 0


def _kardex_resaldar(M, pid, desde=None):
    """v44.5 · Rehace el saldo (stock_anterior / stock_nuevo) de los movimientos del producto en el ORDEN DE FECHA en que los
    muestra el Kardex, respetando lo que movió cada uno. Hace falta cuando un movimiento se registró con fecha atrasada:
    su saldo y el de los posteriores se habían calculado en el orden en que se registraron.
    desde=fecha: solo desde ese movimiento en adelante (parte del saldo del anterior). Sin commit. Devuelve cuántos cambió."""
    movs = M.query.filter_by(product_id=pid).order_by(M.fecha, M.id).all()
    if not movs:
        return 0
    i0 = 0
    if desde is not None:
        i0 = next((i for i, m in enumerate(movs) if m.fecha >= desde), len(movs))
    saldo = (movs[i0 - 1].stock_nuevo or 0) if i0 > 0 else _kardex_base(M, pid)
    cambiados = 0
    for m in movs[i0:]:
        d = _kardex_delta(m)
        if m.stock_anterior != saldo or m.stock_nuevo != saldo + d:
            m.stock_anterior, m.stock_nuevo = saldo, saldo + d
            cambiados += 1
        saldo += d
    return cambiados


def _kardex_resaldar_atrasado(M, pid, fecha):
    """Después de guardar un movimiento con fecha elegida: avisa cuántos saldos se rehicieron (el hook de la sesión ya los
    rehizo en el commit; si no alcanzó a hacerlo, se hace aquí)."""
    try:
        from flask import g
        n = (getattr(g, 'kx_resaldo', {}) or {}).get(f"{M.__name__}:{pid}", 0)
        if not n:
            n = _kardex_resaldar(M, pid, desde=fecha)
            if n:
                db.session.commit()
        if n > 1:
            flash(f'🔁 Como tiene fecha atrasada, se recalculó el saldo de {n - 1} movimiento(s) posterior(es) del Kardex.')
    except Exception:
        db.session.rollback()
        app.logger.exception("Kardex: no se pudo rehacer saldos por fecha atrasada")


def _kardex_estado(emp, prod):
    """v44.6 · Cómo está el Kardex de UN producto: 'mostrado' (saldo de la última fila por fecha, lo que se ve), 'real'
    (stock inicial + lo que movió cada movimiento), 'malos' (saldos desordenados por fecha atrasada) y 'dif' (stock − real)."""
    _, M = CUADRE_MODELOS['IMPORTBOLTS' if emp == 'IMPORTBOLTS' else 'ANCLAJES']
    movs = M.query.filter_by(product_id=prod.id).order_by(M.fecha, M.id).all()
    if not movs:
        return {'n': 0, 'mostrado': 0, 'real': 0, 'malos': 0, 'dif': int(prod.stock_actual or 0)}
    saldo, malos = _kardex_base(M, prod.id), 0
    for m in movs:
        saldo += _kardex_delta(m)
        malos += 1 if (m.stock_nuevo or 0) != saldo else 0
    return {'n': len(movs), 'mostrado': int(movs[-1].stock_nuevo or 0), 'real': int(saldo), 'malos': malos,
            'dif': int(prod.stock_actual or 0) - int(saldo)}


# -------------------------------------------------------------------------------------------------------------------
# v44.7 · EL KARDEX SIEMPRE ORDENADO: en CUALQUIER guardado (salidas, ingresos, OC, ventas, eliminación, cambio de empresa,
# verificación, auditoría, cuadre...) si se agregó un movimiento con fecha atrasada o se eliminó uno, al guardar se
# rehacen los saldos de ese producto en orden de fecha. Los movimientos "de ahora" (lo normal) no cuestan nada extra.
# -------------------------------------------------------------------------------------------------------------------
KX_MOV_MODELOS = (ProductMovement, ProductMovementImportBolts)
KX_ATRASADO_MIN = 30          # minutos: un movimiento con fecha anterior a esto cuenta como "con fecha atrasada"


def _kx_after_flush(sess, ctx):
    if sess.info.get('kx_en_curso'):
        return
    pend = sess.info.setdefault('kx_pend', {})
    limite = hora_peru() - timedelta(minutes=KX_ATRASADO_MIN)
    for obj in list(sess.new):
        if isinstance(obj, KX_MOV_MODELOS) and obj.product_id and obj.fecha and obj.fecha < limite:
            k = (type(obj), obj.product_id)
            if k not in pend or (pend[k] is not None and obj.fecha < pend[k]):
                pend[k] = obj.fecha                      # desde esa fecha
    for obj in list(sess.deleted):
        if isinstance(obj, KX_MOV_MODELOS) and obj.product_id:
            pend[(type(obj), obj.product_id)] = None     # eliminación: todo el producto


def _kx_after_flush_postexec(sess, ctx):
    """Después de escribir: rehace los saldos de los productos marcados. Lo que cambia aquí se escribe en el siguiente
    flush (dentro del mismo commit, SQLAlchemy vuelve a hacer flush si quedó algo pendiente)."""
    pend = sess.info.pop('kx_pend', None)
    if not pend or sess.info.get('kx_en_curso'):
        return
    sess.info['kx_en_curso'] = True
    try:
        with sess.no_autoflush:
            for (M, pid), desde in pend.items():
                n = _kardex_resaldar(M, pid, desde=desde)
                if n:
                    try:
                        from flask import g
                        g.kx_resaldo = dict(getattr(g, 'kx_resaldo', {}) or {}, **{f"{M.__name__}:{pid}": n})
                    except Exception:
                        pass
    except Exception:
        app.logger.exception("Kardex: no se pudieron rehacer los saldos")
    finally:
        sess.info.pop('kx_en_curso', None)


def _kx_after_rollback(sess):
    sess.info.pop('kx_pend', None)


if not app.config.get('_KX_EVENTOS'):
    from sqlalchemy import event as _kx_event
    from sqlalchemy.orm import Session as _KxSession
    _kx_event.listen(_KxSession, 'after_flush', _kx_after_flush)
    _kx_event.listen(_KxSession, 'after_flush_postexec', _kx_after_flush_postexec)
    _kx_event.listen(_KxSession, 'after_soft_rollback', lambda s, prev: _kx_after_rollback(s))
    app.config['_KX_EVENTOS'] = True


def _cuadre_descuadrados(emp, q=''):
    """[{'p', 'saldo', 'stock', 'dif', 'malos', 'ult'}] de una empresa. saldo = lo que da el Kardex de verdad: stock inicial
    (stock_anterior del primer movimiento registrado) + lo que movió cada movimiento. Sale si no llega al stock del
    inventario (dif ≠ 0: falta un movimiento) o si hay saldos mal calculados por fechas atrasadas (malos > 0)."""
    P, M = CUADRE_MODELOS[emp]
    delta = db.func.coalesce(M.stock_nuevo, 0) - db.func.coalesce(M.stock_anterior, 0)
    sub = db.session.query(
        M.product_id.label('pid'), M.id.label('mid'), M.stock_nuevo.label('guardado'), delta.label('d'),
        db.func.first_value(db.func.coalesce(M.stock_anterior, 0)).over(partition_by=M.product_id, order_by=M.id).label('base'),
        db.func.sum(delta).over(partition_by=M.product_id, order_by=(M.fecha, M.id), rows=(None, 0)).label('acum'),
        db.func.row_number().over(partition_by=M.product_id, order_by=(M.fecha.desc(), M.id.desc())).label('rn'),
    ).subquery()
    malo = db.case((db.func.coalesce(sub.c.guardado, 0) != sub.c.base + sub.c.acum, 1), else_=0)
    agg = db.session.query(
        sub.c.pid, db.func.max(sub.c.base).label('base'), db.func.sum(sub.c.d).label('total'),
        db.func.sum(malo).label('malos'), db.func.max(db.case((sub.c.rn == 1, sub.c.mid), else_=None)).label('ult'),
    ).group_by(sub.c.pid).subquery()
    saldo = db.func.coalesce(agg.c.base, 0) + db.func.coalesce(agg.c.total, 0)
    qry = (db.session.query(P, saldo, agg.c.malos, agg.c.ult).outerjoin(agg, agg.c.pid == P.id)
           .filter(db.or_(saldo != db.func.coalesce(P.stock_actual, 0), db.func.coalesce(agg.c.malos, 0) > 0)))
    if q:
        like = f"%{q.strip()}%"
        qry = qry.filter(db.or_(P.sku.ilike(like), P.nombre.ilike(like)))
    filas = []
    for p, sal, malos, mid in qry.order_by(P.sku).limit(CUADRE_MAX + 1).all():
        sal, stock = int(sal or 0), int(p.stock_actual or 0)
        filas.append({'p': p, 'emp': emp, 'saldo': sal, 'stock': stock, 'dif': stock - sal, 'malos': int(malos or 0),
                      'ult': db.session.get(M, mid) if mid else None})
    return filas


def _cuadre_motivos(tipo):
    try:
        return MotivoMovimiento.query.filter_by(tipo=tipo, activo=True).order_by(MotivoMovimiento.nombre).all()
    except Exception:
        db.session.rollback()
        return []


def _cuadre_motivo_ajuste(tipo):
    """El motivo 'AJUSTE DE INVENTARIO' de ese tipo (si existe en la tabla de motivos)."""
    for m in _cuadre_motivos(tipo):
        if 'AJUSTE' in (m.nombre or '').upper():
            return m
    return None


@app.route('/kardex/cuadre')
def kardex_cuadre():
    if session.get('role') not in CUADRE_ROLES:
        return "Acceso denegado", 403
    emp = request.args.get('empresa', 'AMBOS')
    q = (request.args.get('q') or '').strip()
    filas = []
    for e in (['ANCLAJES', 'IMPORTBOLTS'] if emp not in CUADRE_MODELOS else [emp]):
        filas += _cuadre_descuadrados(e, q)
    return render_template('kardex_cuadre.html', filas=filas[:CUADRE_MAX], hay_mas=len(filas) > CUADRE_MAX,
                           empresa=emp, q=q, txt=CUADRE_TXT,
                           motivos={'SALIDA': _cuadre_motivos('SALIDA'), 'ENTRADA': _cuadre_motivos('ENTRADA')},
                           ajuste={'SALIDA': _cuadre_motivo_ajuste('SALIDA'), 'ENTRADA': _cuadre_motivo_ajuste('ENTRADA')})


@app.route('/kardex/cuadre/regularizar', methods=['POST'])
def kardex_cuadre_regularizar():
    """Crea el movimiento que falta para que el Kardex termine en el stock del inventario (el stock NO cambia)."""
    if session.get('role') not in CUADRE_ROLES:
        return "Acceso denegado", 403
    volver = request.form.get('volver') or url_for('kardex_cuadre')
    claves = [x for x in request.form.getlist('item') if ':' in x]
    if not claves:
        flash('⛔ Marca al menos un producto.')
        return redirect(volver)
    motivo_id = int(request.form.get('motivo_id')) if (request.form.get('motivo_id') or '').isdigit() else None
    referencia = ' '.join((request.form.get('referencia') or '').split())[:50] or None
    nota = ' '.join((request.form.get('observacion') or '').split())
    # v45: cantidad libre (solo de a uno): el Kardex termina en saldo ± cantidad y el INVENTARIO se ajusta a ese mismo número
    cant_libre = (request.form.get('cantidad') or '').replace(',', '').strip()
    tipo_libre = request.form.get('tipo') if request.form.get('tipo') in ('ENTRADA', 'SALIDA') else None
    cant_libre = int(cant_libre) if cant_libre.isdigit() and len(claves) == 1 and tipo_libre else None
    # v45.1: "el Kardex está bien" → el inventario pasa a ser el saldo del Kardex, sin crear movimiento (solo de a uno)
    al_kardex = request.form.get('modo') == 'inventario_al_kardex' and len(claves) == 1
    if cant_libre == 0 and not al_kardex:
        flash('⛔ La cantidad debe ser mayor que 0.')
        return redirect(volver)
    quien = session.get('nombre') or session.get('username') or 'Gerencia'
    ahora = hora_peru()
    hechos, saltados, resaldados = [], [], []
    try:
        for clave in claves:
            emp, pid = clave.split(':', 1)
            if emp not in CUADRE_MODELOS or not pid.isdigit():
                continue
            P, M = CUADRE_MODELOS[emp]
            p = db.session.get(P, int(pid))
            if not p:
                continue
            n_resaldo = _kardex_resaldar(M, p.id)              # primero, saldos en orden de fecha
            db.session.flush()
            ult = M.query.filter_by(product_id=p.id).order_by(M.fecha.desc(), M.id.desc()).first()
            saldo = (ult.stock_nuevo or 0) if ult else 0
            stock = p.stock_actual or 0
            dif = stock - saldo
            if al_kardex:
                if stock == saldo:
                    (resaldados if n_resaldo else saltados).append(f"{p.sku} ({n_resaldo})" if n_resaldo else p.sku)
                    continue
                if saldo < 0:
                    db.session.rollback()
                    flash(f'⛔ El Kardex de {p.sku} termina en {saldo:,}: el inventario no puede quedar negativo. Regulariza el Kardex.')
                    return redirect(volver)
                p.stock_actual = saldo
                if hasattr(p, 'fecha_actualizacion'):
                    p.fecha_actualizacion, p.actualizado_por = ahora, quien
                hechos.append(f"{p.sku} ({CUADRE_TXT[emp]}) inventario {stock:,} → {saldo:,} igual al Kardex, sin movimiento"
                              + (f" · {nota}" if nota else ''))
                continue
            if cant_libre is not None:                         # v45: cantidad elegida
                nuevo = saldo + (cant_libre if tipo_libre == 'ENTRADA' else -cant_libre)
                if nuevo < 0:
                    db.session.rollback()
                    flash(f'⛔ Con una SALIDA de {cant_libre:,} el Kardex de {p.sku} quedaría en {nuevo:,}.')
                    return redirect(volver)
                dif = nuevo - saldo
            if dif == 0:
                (resaldados if n_resaldo else saltados).append(f"{p.sku} ({n_resaldo})" if n_resaldo else p.sku)
                continue
            tipo = 'ENTRADA' if dif > 0 else 'SALIDA'
            stock_final = saldo + dif                           # = stock, salvo con cantidad elegida
            m_obj = db.session.get(MotivoMovimiento, motivo_id) if motivo_id else None
            if not m_obj or m_obj.tipo != tipo:                       # en lote, o si el motivo no es de ese tipo
                m_obj = _cuadre_motivo_ajuste(tipo)
            motivo_txt = (m_obj.nombre if m_obj else 'AJUSTE DE INVENTARIO')
            cambio = (f"el inventario pasó de {stock:,} a {stock_final:,}" if stock_final != stock else "el stock no cambió")
            obs = (f"[Cuadre Kardex ↔ Inventario por {quien} el {ahora.strftime('%d/%m/%Y %H:%M')}: Kardex {saldo:,} → "
                   f"{stock_final:,} ({dif:+,}); {cambio}.{(' ' + nota) if nota else ''}]")
            if stock_final != stock:
                p.stock_actual = stock_final
                if hasattr(p, 'fecha_actualizacion'):
                    p.fecha_actualizacion, p.actualizado_por = ahora, quien
            mov = M(product_id=p.id, user_id=session['user_id'], tipo=tipo, cantidad=abs(dif), stock_anterior=saldo,
                    stock_nuevo=stock_final, motivo=motivo_txt[:200], motivo_id=m_obj.id if m_obj else None,
                    referencia=referencia, fecha=ahora)
            if hasattr(M, 'observacion'):
                mov.observacion = obs[:300]
            db.session.add(mov)
            hechos.append(f"{p.sku} ({CUADRE_TXT[emp]}) {dif:+,}" + (f" (inventario {stock:,} → {stock_final:,})" if stock_final != stock else ''))
        if hechos or resaldados:
            registrar_log(f"Cuadre Kardex ↔ Inventario: " + ', '.join(hechos + [f"{x} saldos rehechos" for x in resaldados]),
                          'bi-check2-square', 'text-warning')
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Cuadre Kardex: error al regularizar")
        flash(f'⛔ No se pudo regularizar (no se guardó nada): {e}')
        return redirect(volver)
    if hechos:
        flash(f"✅ Kardex regularizado en {len(hechos)} producto(s): {', '.join(hechos[:8])}{' …' if len(hechos) > 8 else ''}."
              + ('' if any('inventario' in h for h in hechos) else ' El stock del inventario no cambió.'))
    if al_kardex and hechos and '_pal_mapa' in globals():
        flash('ℹ️ Si el producto tiene paletas, revisa que sumen el nuevo stock («ver / corregir paletas» en el inventario).', 'info')
    if resaldados:
        flash(f"✅ Saldos del Kardex rehechos en orden de fecha (sin movimiento nuevo): {', '.join(resaldados[:8])}"
              f"{' …' if len(resaldados) > 8 else ''}. El stock no cambió.")
    if saltados:
        flash(f"ℹ️ Ya cuadraban: {', '.join(saltados[:8])}.")
    return redirect(volver)
