# =====================================================================================
# v44.3 · CUADRE KARDEX ↔ INVENTARIO (solo Gerencia)
# Productos cuyo último saldo del Kardex no es igual a su stock del inventario (p. ej. una salida que no se registró, o
# una carga por Excel que cambió el stock sin movimiento). "Regularizar" crea el movimiento que falta con la diferencia:
# stock_anterior = saldo del Kardex, stock_nuevo = stock del inventario. EL STOCK NO CAMBIA: el que se corrige es el Kardex.
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS) después de cambiar_empresa.py.
# =====================================================================================
from models import Product, ProductImportBolts, ProductMovement, ProductMovementImportBolts, MotivoMovimiento

CUADRE_MODELOS = {'ANCLAJES': (Product, ProductMovement), 'IMPORTBOLTS': (ProductImportBolts, ProductMovementImportBolts)}
CUADRE_TXT = {'ANCLAJES': 'Anclajes', 'IMPORTBOLTS': 'Import Bolts'}
CUADRE_MAX = 300


def _cuadre_descuadrados(emp, q=''):
    """[{'p', 'saldo', 'stock', 'dif', 'ult'}] de una empresa: último movimiento por producto (fecha, id) vs stock."""
    P, M = CUADRE_MODELOS[emp]
    rn = db.func.row_number().over(partition_by=M.product_id, order_by=(M.fecha.desc(), M.id.desc())).label('rn')
    sub = db.session.query(M.id.label('mid'), M.product_id.label('pid'), M.stock_nuevo.label('saldo'), rn).subquery()
    ult = db.session.query(sub.c.pid, sub.c.mid, sub.c.saldo).filter(sub.c.rn == 1).subquery()
    qry = (db.session.query(P, ult.c.mid, ult.c.saldo).outerjoin(ult, ult.c.pid == P.id)
           .filter(db.func.coalesce(ult.c.saldo, 0) != db.func.coalesce(P.stock_actual, 0)))
    if q:
        like = f"%{q.strip()}%"
        qry = qry.filter(db.or_(P.sku.ilike(like), P.nombre.ilike(like)))
    filas = []
    for p, mid, saldo in qry.order_by(P.sku).limit(CUADRE_MAX + 1).all():
        saldo = saldo or 0
        stock = p.stock_actual or 0
        filas.append({'p': p, 'emp': emp, 'saldo': saldo, 'stock': stock, 'dif': stock - saldo,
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
    if session.get('role') != 'admin':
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
    if session.get('role') != 'admin':
        return "Acceso denegado", 403
    volver = request.form.get('volver') or url_for('kardex_cuadre')
    claves = [x for x in request.form.getlist('item') if ':' in x]
    if not claves:
        flash('⛔ Marca al menos un producto.')
        return redirect(volver)
    motivo_id = int(request.form.get('motivo_id')) if (request.form.get('motivo_id') or '').isdigit() else None
    referencia = ' '.join((request.form.get('referencia') or '').split())[:50] or None
    nota = ' '.join((request.form.get('observacion') or '').split())
    quien = session.get('nombre') or session.get('username') or 'Gerencia'
    ahora = hora_peru()
    hechos, saltados = [], []
    try:
        for clave in claves:
            emp, pid = clave.split(':', 1)
            if emp not in CUADRE_MODELOS or not pid.isdigit():
                continue
            P, M = CUADRE_MODELOS[emp]
            p = db.session.get(P, int(pid))
            if not p:
                continue
            ult = M.query.filter_by(product_id=p.id).order_by(M.fecha.desc(), M.id.desc()).first()
            saldo = (ult.stock_nuevo or 0) if ult else 0
            stock = p.stock_actual or 0
            dif = stock - saldo
            if dif == 0:
                saltados.append(p.sku)
                continue
            tipo = 'ENTRADA' if dif > 0 else 'SALIDA'
            m_obj = db.session.get(MotivoMovimiento, motivo_id) if motivo_id else None
            if not m_obj or m_obj.tipo != tipo:                       # en lote, o si el motivo no es de ese tipo
                m_obj = _cuadre_motivo_ajuste(tipo)
            motivo_txt = (m_obj.nombre if m_obj else 'AJUSTE DE INVENTARIO')
            obs = (f"[Cuadre Kardex ↔ Inventario por {quien} el {ahora.strftime('%d/%m/%Y %H:%M')}: Kardex {saldo:,} → "
                   f"inventario {stock:,} ({dif:+,}); el stock no cambió.{(' ' + nota) if nota else ''}]")
            mov = M(product_id=p.id, user_id=session['user_id'], tipo=tipo, cantidad=abs(dif), stock_anterior=saldo,
                    stock_nuevo=stock, motivo=motivo_txt[:200], motivo_id=m_obj.id if m_obj else None,
                    referencia=referencia, fecha=ahora)
            if hasattr(M, 'observacion'):
                mov.observacion = obs[:300]
            db.session.add(mov)
            hechos.append(f"{p.sku} ({CUADRE_TXT[emp]}) {dif:+,}")
        if hechos:
            registrar_log(f"Cuadre Kardex ↔ Inventario: {len(hechos)} producto(s): " + ', '.join(hechos), 'bi-check2-square', 'text-warning')
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Cuadre Kardex: error al regularizar")
        flash(f'⛔ No se pudo regularizar (no se guardó nada): {e}')
        return redirect(volver)
    if hechos:
        flash(f"✅ Kardex regularizado en {len(hechos)} producto(s): {', '.join(hechos[:8])}{' …' if len(hechos) > 8 else ''}. "
              f"El stock del inventario no cambió.")
    if saltados:
        flash(f"ℹ️ Ya cuadraban: {', '.join(saltados[:8])}.")
    return redirect(volver)
