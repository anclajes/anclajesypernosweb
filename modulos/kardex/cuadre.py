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


def _kardex_cadena_ok(movs):
    """¿Cada movimiento empieza donde terminó el anterior (en ese orden)?"""
    return all((b.stock_anterior or 0) == (a.stock_nuevo or 0) for a, b in zip(movs, movs[1:]))


def _kardex_base(M, pid, movs=None):
    """v45.3 · Stock con que empezó el Kardex. Si sus saldos ya están en orden de FECHA (encadenados), es el stock_anterior
    del primero por fecha; si no (Kardex antiguo, calculado en el orden en que se registró), el del primero que se registró
    (menor id). Antes se usaba siempre el de menor id, y fallaba cuando ese ya se había reordenado por fecha."""
    movs = movs if movs is not None else M.query.filter_by(product_id=pid).order_by(M.fecha, M.id).all()
    if not movs:
        return 0
    if _kardex_cadena_ok(movs):
        return movs[0].stock_anterior or 0
    m0 = min(movs, key=lambda x: x.id)
    return m0.stock_anterior or 0


def _kardex_resaldar(M, pid, desde=None):
    """v44.5 · Rehace el saldo (stock_anterior / stock_nuevo) de los movimientos del producto en el ORDEN DE FECHA en que los
    muestra el Kardex, respetando lo que movió cada uno (stock_nuevo − stock_anterior). Lo usa el Cuadre ("Rehacer saldos").
    desde=fecha: solo desde ese movimiento en adelante (parte del saldo del anterior). Sin commit. Devuelve cuántos cambió."""
    movs = M.query.filter_by(product_id=pid).order_by(M.fecha, M.id).all()
    if not movs:
        return 0
    i0 = 0
    if desde is not None:
        i0 = next((i for i, m in enumerate(movs) if m.fecha >= desde), len(movs))
    saldo = (movs[i0 - 1].stock_nuevo or 0) if i0 > 0 else _kardex_base(M, pid, movs)
    cambiados = 0
    for m in movs[i0:]:
        d = _kardex_delta(m)
        if m.stock_anterior != saldo or m.stock_nuevo != saldo + d:
            m.stock_anterior, m.stock_nuevo = saldo, saldo + d
            cambiados += 1
        saldo += d
    return cambiados


def _kardex_ubicar(M, x, ignorar=()):
    """v45.3 · Un movimiento NUEVO con fecha atrasada: su saldo parte del que había en esa fecha y a los que vienen después
    (por fecha) se les suma lo que movió. Igual que hace "Eliminar movimiento" al revés: el saldo final cambia exactamente
    en lo que movió este. Devuelve cuántos movimientos tocó."""
    d = _kardex_delta(x)
    otros = [m for m in M.query.filter(M.product_id == x.product_id, M.id != x.id).order_by(M.fecha, M.id).all()
             if m.id not in ignorar]        # los nuevos que aún no se ubican (varios en el mismo guardado)
    clave = (x.fecha, x.id)
    antes = [m for m in otros if (m.fecha, m.id) < clave]
    despues = [m for m in otros if (m.fecha, m.id) > clave]
    if not despues:
        return 0                                   # es el último: ya quedó bien
    inicio = (antes[-1].stock_nuevo or 0) if antes else (despues[0].stock_anterior or 0)
    x.stock_anterior, x.stock_nuevo = inicio, inicio + d
    for m in despues:
        m.stock_anterior = (m.stock_anterior or 0) + d
        m.stock_nuevo = (m.stock_nuevo or 0) + d
    return 1 + len(despues)


def _kardex_resaldar_atrasado(M, pid, fecha):
    """Después de guardar un movimiento con fecha elegida: avisa cuántos saldos se corrigieron (lo hace el hook al guardar)."""
    try:
        from flask import g
        n = (getattr(g, 'kx_resaldo', {}) or {}).get(f"{M.__name__}:{pid}", 0)
        if n > 1:
            flash(f'🔁 Como tiene fecha atrasada, se recalculó el saldo de {n - 1} movimiento(s) posterior(es) del Kardex.')
    except Exception:
        pass


def _kardex_estado(emp, prod):
    """v44.6 · Cómo está el Kardex de UN producto: 'mostrado' (saldo de la última fila por fecha, lo que se ve), 'real'
    (stock inicial + lo que movió cada movimiento), 'malos' (saldos desordenados por fecha atrasada) y 'dif' (stock − real)."""
    _, M = CUADRE_MODELOS['IMPORTBOLTS' if emp == 'IMPORTBOLTS' else 'ANCLAJES']
    movs = M.query.filter_by(product_id=prod.id).order_by(M.fecha, M.id).all()
    if not movs:
        return {'n': 0, 'mostrado': 0, 'real': 0, 'malos': 0, 'dif': int(prod.stock_actual or 0)}
    saldo, malos = _kardex_base(M, prod.id, movs), 0
    for m in movs:
        saldo += _kardex_delta(m)
        malos += 1 if (m.stock_nuevo or 0) != saldo else 0
    return {'n': len(movs), 'mostrado': int(movs[-1].stock_nuevo or 0), 'real': int(saldo), 'malos': malos,
            'dif': int(prod.stock_actual or 0) - int(saldo)}


# -------------------------------------------------------------------------------------------------------------------
# v44.7 / v45.3 · EL KARDEX SIEMPRE ORDENADO: en CUALQUIER guardado, un movimiento NUEVO con fecha atrasada se ubica en su
# fecha (su saldo parte del de esa fecha y los posteriores se corren en lo que movió). Eliminar movimiento corrige los
# posteriores POR FECHA (eliminar.py). Los movimientos "de ahora" (lo normal) no cuestan nada extra.
# -------------------------------------------------------------------------------------------------------------------
KX_MOV_MODELOS = (ProductMovement, ProductMovementImportBolts)
KX_ATRASADO_MIN = 30          # minutos: un movimiento con fecha anterior a esto cuenta como "con fecha atrasada"


def _kx_after_flush(sess, ctx):
    """Anota los movimientos NUEVOS con fecha atrasada (los que se registran "ahora" no necesitan nada). Las eliminaciones
    las corrige "Eliminar movimiento" (eliminar.py, por fecha) y "Pasar a la otra empresa" ubica el suyo (marca _kx_listo)."""
    if sess.info.get('kx_en_curso'):
        return
    limite = hora_peru() - timedelta(minutes=KX_ATRASADO_MIN)
    for obj in list(sess.new):
        if (isinstance(obj, KX_MOV_MODELOS) and obj.product_id and obj.fecha and obj.fecha < limite
                and not getattr(obj, '_kx_listo', False)):
            sess.info.setdefault('kx_pend', []).append((type(obj), obj.id, obj.fecha))


def _kx_after_flush_postexec(sess, ctx):
    """Después de escribir: ubica cada movimiento atrasado en su fecha. Lo que cambia aquí se escribe en el siguiente flush
    (dentro del mismo commit, SQLAlchemy vuelve a hacer flush si quedó algo pendiente)."""
    pend = sess.info.pop('kx_pend', None)
    if not pend or sess.info.get('kx_en_curso'):
        return
    sess.info['kx_en_curso'] = True
    try:
        with sess.no_autoflush:
            pend = sorted(pend, key=lambda t: t[1])            # en el orden en que se registraron
            for k, (M, mid, _f) in enumerate(pend):
                x = sess.get(M, mid)
                if not x:
                    continue
                x._kx_listo = True
                n = _kardex_ubicar(M, x, ignorar={t[1] for t in pend[k + 1:] if t[0] is M})
                if n:
                    try:
                        from flask import g
                        g.kx_resaldo = dict(getattr(g, 'kx_resaldo', {}) or {}, **{f"{M.__name__}:{x.product_id}": n})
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
    por_fecha = dict(partition_by=M.product_id, order_by=(M.fecha, M.id))
    sub = db.session.query(
        M.product_id.label('pid'), M.id.label('mid'), M.stock_nuevo.label('guardado'), M.stock_anterior.label('ant'), delta.label('d'),
        db.func.first_value(db.func.coalesce(M.stock_anterior, 0)).over(partition_by=M.product_id, order_by=M.id).label('base_i'),
        db.func.first_value(db.func.coalesce(M.stock_anterior, 0)).over(**por_fecha).label('base_f'),
        db.func.lag(M.stock_nuevo).over(**por_fecha).label('prev'),
        db.func.sum(delta).over(rows=(None, 0), **por_fecha).label('acum'),
        db.func.row_number().over(partition_by=M.product_id, order_by=(M.fecha.desc(), M.id.desc())).label('rn'),
    ).subquery()
    # v45.3: si los saldos ya están encadenados por FECHA, el inicio es el del primero por fecha; si no (Kardex antiguo), el
    # del primero que se registró, y los que no calzan con ese inicio + lo movido son los "desordenados".
    roto = db.case((db.and_(sub.c.prev.isnot(None), db.func.coalesce(sub.c.ant, 0) != sub.c.prev), 1), else_=0)
    malo = db.case((db.func.coalesce(sub.c.guardado, 0) != sub.c.base_i + sub.c.acum, 1), else_=0)
    agg = db.session.query(
        sub.c.pid, db.func.max(sub.c.base_i).label('base_i'), db.func.max(sub.c.base_f).label('base_f'),
        db.func.sum(sub.c.d).label('total'), db.func.sum(roto).label('roto'), db.func.sum(malo).label('malos_i'),
        db.func.max(db.case((sub.c.rn == 1, sub.c.mid), else_=None)).label('ult'),
    ).group_by(sub.c.pid).subquery()
    encadenado = db.func.coalesce(agg.c.roto, 0) == 0
    base = db.case((encadenado, agg.c.base_f), else_=agg.c.base_i)
    malos = db.case((encadenado, 0), else_=agg.c.malos_i)
    saldo = db.func.coalesce(base, 0) + db.func.coalesce(agg.c.total, 0)
    qry = (db.session.query(P, saldo, malos, agg.c.ult, db.func.coalesce(base, 0)).outerjoin(agg, agg.c.pid == P.id)
           .filter(db.or_(saldo != db.func.coalesce(P.stock_actual, 0), db.func.coalesce(malos, 0) > 0)))
    if q:
        like = f"%{q.strip()}%"
        qry = qry.filter(db.or_(P.sku.ilike(like), P.nombre.ilike(like)))
    filas = []
    for p, sal, malos, mid, ini in qry.order_by(P.sku).limit(CUADRE_MAX + 1).all():
        sal, stock = int(sal or 0), int(p.stock_actual or 0)
        filas.append({'p': p, 'emp': emp, 'saldo': sal, 'stock': stock, 'dif': stock - sal, 'malos': int(malos or 0), 'inicio': int(ini or 0),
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
                           empresa=emp, q=q, txt=CUADRE_TXT, hoy=hora_peru().strftime('%Y-%m-%d'),
                           motivos={'SALIDA': _cuadre_motivos('SALIDA'), 'ENTRADA': _cuadre_motivos('ENTRADA')},
                           ajuste={'SALIDA': _cuadre_motivo_ajuste('SALIDA'), 'ENTRADA': _cuadre_motivo_ajuste('ENTRADA')})


@app.route('/kardex/cuadre/faltante', methods=['POST'])
def kardex_cuadre_faltante():
    """v45.4 · (Solo Gerencia) Agrega al Kardex un movimiento que faltó, EN SU FECHA, SIN cambiar el stock: el inventario ya lo
    refleja. Los saldos de antes de esa fecha se corren en lo que movió y desde ahí sigue igual, así el Kardex termina en el
    mismo stock. Caso: una salida eliminada antes del arreglo (el Kardex quedó empezando en -35) que hay que volver a poner
    el día correcto, sin ajustes de entrada y salida."""
    from datetime import datetime as _dt
    volver = request.form.get('volver') or url_for('kardex_cuadre')
    if session.get('role') != 'admin':
        flash('⛔ Solo Gerencia puede agregar un movimiento que faltó.')
        return redirect(volver)
    f = request.form
    emp = f.get('empresa') if f.get('empresa') in CUADRE_MODELOS else 'ANCLAJES'
    P, M = CUADRE_MODELOS[emp]
    sku = ' '.join((f.get('sku') or '').split()).upper()
    p = P.query.filter(db.func.upper(P.sku) == sku).first() if sku else None
    tipo = f.get('tipo') if f.get('tipo') in ('ENTRADA', 'SALIDA') else None
    cant = (f.get('cantidad') or '').replace(',', '').strip()
    ahora = hora_peru()
    try:
        dia = _dt.strptime((f.get('fecha') or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        dia = None
    error = (None if p else f'⛔ No existe el código «{sku}» en {CUADRE_TXT[emp]}.') or (None if tipo else '⛔ Elige si es ENTRADA o SALIDA.') \
        or (None if cant.isdigit() and int(cant) > 0 else '⛔ Escribe la cantidad.') or (None if dia else '⛔ Elige la fecha del movimiento.') \
        or (None if dia <= ahora.date() else '⛔ La fecha no puede ser futura.')
    if error:
        flash(error)
        return redirect(volver)
    cant = int(cant)
    d = cant if tipo == 'ENTRADA' else -cant
    hora = (f.get('hora') or '').strip()
    try:
        fecha = _dt.combine(dia, _dt.strptime(hora, '%H:%M').time()) if hora else _dt.combine(dia, ahora.time())
    except ValueError:
        fecha = _dt.combine(dia, ahora.time())
    m_id = f.get('motivo_id') or ''
    m_obj = db.session.get(MotivoMovimiento, int(m_id)) if m_id.isdigit() else None
    if not m_obj or m_obj.tipo != tipo:
        m_obj = _cuadre_motivo_ajuste(tipo)
    referencia = ' '.join((f.get('referencia') or '').split())[:50] or None
    nota = ' '.join((f.get('observacion') or '').split())
    quien = session.get('nombre') or session.get('username') or 'Gerencia'
    # v45.5: cliente (salida) o proveedor (entrada) VALIDADO como en el formulario normal: RUC/DNI buscado → proveedor_id
    prov = None
    prov_id = (f.get('proveedor_id') or '').strip()
    ruc_txt = ''.join((f.get('ruc') or '').split())
    if prov_id or ruc_txt:
        from models import Proveedor as _Prov
        prov = db.session.get(_Prov, int(prov_id)) if prov_id.isdigit() else None
        if not prov or (ruc_txt and (prov.documento or '') != ruc_txt):
            flash('⛔ El RUC/DNI no está validado: usa «Buscar» (o elige uno de la lista) antes de agregar.')
            return redirect(volver)
    precio = (f.get('precio_unitario') or '').replace(',', '').strip()
    try:
        precio = float(precio) if precio else None
    except ValueError:
        flash('⛔ El precio unitario no es válido.')
        return redirect(volver)
    try:
        _kardex_resaldar(M, p.id)                     # que esté encadenado por fecha antes de insertar
        db.session.flush()
        movs = M.query.filter_by(product_id=p.id).order_by(M.fecha, M.id).all()
        antes = [m for m in movs if m.fecha <= fecha]
        despues = [m for m in movs if m.fecha > fecha]
        stock = int(p.stock_actual or 0)
        fin_antes = (antes[-1].stock_nuevo or 0) if antes else ((despues[0].stock_anterior or 0) if despues else stock)
        for m in antes:                                # lo de antes se corre en lo que movió el que faltaba
            m.stock_anterior = (m.stock_anterior or 0) - d
            m.stock_nuevo = (m.stock_nuevo or 0) - d
        obs = (f"[Movimiento que faltó, agregado en su fecha por {quien} el {ahora.strftime('%d/%m/%Y %H:%M')}; el stock no "
               f"cambió.{(' ' + nota) if nota else ''}]")
        x = M(product_id=p.id, user_id=session['user_id'], tipo=tipo, cantidad=cant, stock_anterior=fin_antes - d,
              stock_nuevo=fin_antes, motivo=(m_obj.nombre if m_obj else 'AJUSTE DE INVENTARIO')[:200],
              motivo_id=m_obj.id if m_obj else None, referencia=referencia, fecha=fecha)
        if hasattr(M, 'observacion'):
            x.observacion = obs[:300]
        if prov:
            x.proveedor_id, x.tipo_proveedor = prov.id, prov.tipo_proveedor or 'NACIONAL'
            x.ruc_proveedor, x.razon_social_proveedor = prov.documento, prov.razon_social
        if precio is not None:
            x.precio_unitario = precio
        presentacion = ' '.join((f.get('presentacion') or '').split()).upper()[:50]
        if presentacion and hasattr(M, 'presentacion'):
            x.presentacion = presentacion
        x._kx_listo = True                             # ya va ubicado (el hook no lo toca)
        db.session.add(x)
        db.session.flush()
        ult = M.query.filter_by(product_id=p.id).order_by(M.fecha.desc(), M.id.desc()).first()
        registrar_log(f"Kardex {CUADRE_TXT[emp]} {p.sku}: agregó {tipo} {cant:,} del {fecha.strftime('%d/%m/%Y')} que faltaba "
                      f"(el stock no cambió; inicio del Kardex {d:+,} al revés){(' · ' + nota) if nota else ''}", 'bi-journal-plus', 'text-warning')
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Cuadre: no se pudo agregar el movimiento que faltó")
        flash(f'⛔ No se pudo agregar (no se guardó nada): {e}')
        return redirect(volver)
    fin = ult.stock_nuevo if ult else stock
    flash(f"✅ {p.sku}: se agregó la {tipo} de {cant:,} del {fecha.strftime('%d/%m/%Y')} en su lugar. El Kardex termina en {fin:,}"
          + (" igual que el inventario." if fin == stock else f" y el inventario tiene {stock:,}: revisa en el Cuadre.")
          + " El stock no cambió.")
    return redirect(volver)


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
    # v45.4: "el INICIO del Kardex está mal" (solo Gerencia): se corren TODOS sus saldos en la diferencia, sin movimiento
    correr = request.form.get('modo') == 'correr_inicio' and len(claves) == 1
    if correr and session.get('role') != 'admin':
        flash('⛔ Solo Gerencia puede corregir el inicio del Kardex.')
        return redirect(volver)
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
            if correr:
                if dif == 0:
                    (resaldados if n_resaldo else saltados).append(f"{p.sku} ({n_resaldo})" if n_resaldo else p.sku)
                    continue
                movs = M.query.filter_by(product_id=p.id).order_by(M.fecha, M.id).all()
                inicio = (movs[0].stock_anterior or 0) if movs else 0
                for m in movs:
                    m.stock_anterior = (m.stock_anterior or 0) + dif
                    m.stock_nuevo = (m.stock_nuevo or 0) + dif
                hechos.append(f"{p.sku} ({CUADRE_TXT[emp]}) inicio del Kardex {inicio:,} → {inicio + dif:,}: todos sus saldos "
                              f"{dif:+,}, termina en {stock:,} como el inventario, sin movimiento" + (f" · {nota}" if nota else ''))
                continue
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
