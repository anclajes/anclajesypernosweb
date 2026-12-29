# =====================================================================================
# v48.1 · ¿QUÉ LE FALTA AL INVENTARIO? Fotos sin repetir, qué dato no pasó de cada bulto y "Completar lo que faltó".
# Se carga después de paletas.py. Lo usan verif_actualizar, _verif_inv_por_bulto y verif_campana (base.py).
# =====================================================================================
import time as _vc_time
from concurrent.futures import ThreadPoolExecutor as _VcPool

VERIF_FALTA_TXT = {'STOCK': 'stock', 'UBICACION': 'ubicación', 'FOTOS': 'fotos'}


# ------------------------------------------------ huella de cada foto (para saber si ya está en la galería) ------------------------------------------------
def _verif_huellas(claves, buscar=True, tope=200):
    """{s3_key: huella}. La huella (ETag de S3) es igual en la foto del bulto y en su copia de la galería. Las que no se
    conocen se piden a S3 una sola vez y quedan guardadas en VerifFotoHuella. '' = el archivo ya no existe."""
    claves = [k for k in dict.fromkeys(claves) if k]
    res = {}
    for i in range(0, len(claves), 500):
        for x in VerifFotoHuella.query.filter(VerifFotoHuella.s3_key.in_(claves[i:i + 500])).all():
            res[x.s3_key] = x.huella or ''
    faltan = [k for k in claves if k not in res][:tope]
    if not buscar or not faltan:
        return res

    def pedir(k):
        try:
            return k, (s3_client.head_object(Bucket=S3_BUCKET_NAME, Key=k).get('ETag') or '').strip('"') or None
        except Exception as e:
            codigo = str((getattr(e, 'response', None) or {}).get('Error', {}).get('Code', ''))
            return k, ('' if codigo in ('404', 'NoSuchKey', 'NotFound') else None)      # None = no se pudo saber: se reintenta
    with _VcPool(max_workers=8) as pool:
        nuevas = list(pool.map(pedir, faltan))
    try:
        with db.session.begin_nested():
            for k, h in nuevas:
                if h is not None:
                    db.session.add(VerifFotoHuella(s3_key=k, huella=h))
                    res[k] = h
    except Exception:                                    # otra petición las guardó a la vez: no pasa nada
        for k, h in nuevas:
            if h is not None:
                res[k] = h
    return res


def _verif_copiar_foto(key_origen, carpeta):
    """Copia la foto y anota la misma huella en las dos, para no volver a pasarla."""
    h = _verif_huellas([key_origen]).get(key_origen)
    nueva = _verif_copiar_s3(key_origen, carpeta)
    if not h:
        h = 'k:' + uuid.uuid5(uuid.NAMESPACE_URL, key_origen).hex
        fila = db.session.get(VerifFotoHuella, key_origen)
        if fila:
            fila.huella = h
        else:
            db.session.add(VerifFotoHuella(s3_key=key_origen, huella=h))
    db.session.add(VerifFotoHuella(s3_key=nueva, huella=h))
    return nueva


def _verif_fotos_estado(fotos_bultos, fotos_prod):
    """{'pasadas': ids de VerifFoto que ya están en la galería, 'repetidas': [ProductImage] de más, 'sugeridas': ids a marcar}.
    Se sugieren solo las que faltan, repartidas: primero una de cada bulto que aún no tiene ninguna en la galería."""
    hs = _verif_huellas([f.s3_key for f in fotos_bultos] + [f.s3_key for f in fotos_prod])
    vistas, repetidas = set(), []
    for f in fotos_prod:
        h = hs.get(f.s3_key)
        if h and h in vistas:
            repetidas.append(f)
        elif h:
            vistas.add(h)
    pasadas = {f.id for f in fotos_bultos if hs.get(f.s3_key) and hs[f.s3_key] in vistas}
    por_bulto = {}
    for f in fotos_bultos:
        d = por_bulto.setdefault(f.bulto_id, {'ya': 0, 'faltan': []})
        if f.id in pasadas:
            d['ya'] += 1
        elif hs.get(f.s3_key) != '':                    # '' = el archivo ya no existe en S3
            d['faltan'].append(f)
    cola = sorted(((d['ya'] + n, k, f.id) for k, d in por_bulto.items() for n, f in enumerate(d['faltan'])))
    libres = max(VERIF_MAX_FOTOS_PRODUCTO - len(fotos_prod) + len(repetidas), 0)
    return {'pasadas': pasadas, 'repetidas': repetidas, 'sugeridas': {fid for _n, _k, fid in cola[:libres]},
            'faltan': len(cola)}


def _verif_pasar_fotos(emp, prod, c, reg, fotos, quitar_repetidas=False):
    """Copia a la galería del producto las fotos dadas que todavía no están (máx. 5). Sin commit. Devuelve
    {'copiadas', 'quitadas', 'avisos', 'borrar': claves de S3 que se borran DESPUÉS del commit}."""
    r = {'copiadas': 0, 'quitadas': 0, 'avisos': [], 'borrar': []}
    galeria = _verif_fotos_producto(emp, prod.id)
    est = _verif_fotos_estado(fotos, galeria)
    antes = len(galeria)
    if quitar_repetidas:
        for img in est['repetidas']:
            r['borrar'].append(img.s3_key)
            db.session.delete(img)
            r['quitadas'] += 1
    ya, bultos = antes - r['quitadas'], []
    carpeta = f"{'productos/importbolts' if emp == 'IMPORTBOLTS' else 'productos/anclajes'}/{prod.sku}"
    pendientes = [f for f in fotos if f.id not in est['pasadas']]
    for foto in pendientes:
        if ya >= VERIF_MAX_FOTOS_PRODUCTO:
            r['avisos'].append(f"la galería ya tiene {VERIF_MAX_FOTOS_PRODUCTO} fotos: {len(pendientes) - r['copiadas']} no entraron "
                               f"(borra alguna vieja y vuelve a pasarlas)")
            break
        try:
            key = _verif_copiar_foto(foto.s3_key, carpeta)
        except Exception:
            app.logger.exception("Verificación: no se pudo copiar la foto %s", foto.id)
            r['avisos'].append(f'una foto de {foto.bulto.numero} NO se pudo copiar')
            continue
        img = ProductImage(origen_inventario=emp, url_s3=f"s3://{S3_BUCKET_NAME}/{key}", s3_key=key, subido_por_id=foto.subido_por_id)
        if emp == 'IMPORTBOLTS':
            img.product_importbolts_id = prod.id
        else:
            img.product_id = prod.id
        db.session.add(img)
        ya += 1
        r['copiadas'] += 1
        if foto.bulto not in bultos:
            bultos.append(foto.bulto)
    if r['copiadas'] or r['quitadas']:
        det = [f"+{r['copiadas']} foto(s) de los bultos"] if r['copiadas'] else []
        if r['quitadas']:
            det.append(f"se quitaron {r['quitadas']} repetida(s)")
        _verif_cambio(emp, prod, c, reg, 'FOTOS', f"{antes} en la galería", f"{ya} en la galería", '; '.join(det), bultos)
    return r


def _verif_borrar_s3(claves):
    for k in claves:
        try:
            s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=k)
        except Exception:
            app.logger.exception("Verificación: no se pudo borrar de S3 la foto repetida %s", k)


# ------------------------------------------------ qué dato de cada bulto NO está en el inventario ------------------------------------------------
def _verif_falta_por_bulto(c, bultos, cambios_de, reg_de):
    """{bulto_id: ['STOCK', 'UBICACION', 'FOTOS']}: lo que se registró en el bulto y no está en la ficha del producto.
    cambios_de / reg_de: {bulto_id: ...} ya filtrados por SU producto."""
    clave = lambda b: (b.empresa, b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id)
    pids = {'ANCLAJES': set(), 'IMPORTBOLTS': set()}
    for b in bultos:
        pids[b.empresa].add(clave(b)[1])
    prods, galeria, totales, desde, regs_total = {}, {}, {}, {}, {}
    for emp, ids in pids.items():
        if not ids:
            continue
        M, ib = _verif_modelo(emp), emp == 'IMPORTBOLTS'
        col_b = VerifBulto.product_importbolts_id if ib else VerifBulto.product_id
        col_f = ProductImage.product_importbolts_id if ib else ProductImage.product_id
        prods.update({(emp, p.id): p for p in M.query.filter(M.id.in_(ids)).all()})
        for f in ProductImage.query.filter(ProductImage.origen_inventario == emp, col_f.in_(ids)).order_by(ProductImage.id).all():
            galeria.setdefault((emp, f.product_importbolts_id if ib else f.product_id), []).append(f.s3_key)
        for x in VerifBulto.query.filter(VerifBulto.campana_id == c.id, VerifBulto.anulado.is_(False), VerifBulto.empresa == emp, col_b.in_(ids)).all():
            totales[clave(x)] = totales.get(clave(x), 0) + (x.cantidad_total or 0)
            if x.fecha:
                desde[clave(x)] = min(desde.get(clave(x), x.fecha), x.fecha)
            if x.registro_auditoria_id:
                regs_total[x.registro_auditoria_id] = regs_total.get(x.registro_auditoria_id, 0) + (x.cantidad_total or 0)
    fotos = {}
    for f in VerifFoto.query.filter(VerifFoto.bulto_id.in_([b.id for b in bultos])).all():
        fotos.setdefault(f.bulto_id, []).append(f.s3_key)
    hs = _verif_huellas([k for ks in fotos.values() for k in ks] + [k for ks in galeria.values() for k in ks], buscar=False)
    stock_ok, res = {}, {}
    for b in bultos:
        k, falta = clave(b), []
        p, cambios, reg = prods.get(k), cambios_de.get(b.id, []), reg_de.get(b.id)
        res[b.id] = falta
        if not p:
            continue
        campos = {x.campo for x in cambios}
        aplicado = bool(reg and reg.estado_registro == 'APLICADO')
        if aplicado and b.fecha_edicion and reg.fecha_aplicacion and b.fecha_edicion > reg.fecha_aplicacion \
                and regs_total.get(reg.id) != reg.cantidad_total:
            falta.append('STOCK')                         # se corrigió la cantidad después de aplicarla
        elif not aplicado and 'STOCK' not in campos:
            if k not in stock_ok:                         # nadie lo aplicó, pero puede que ya coincida
                st = p.stock_actual or 0
                stock_ok[k] = st == totales.get(k, 0) or st == max(totales.get(k, 0) + _verif_mov_desde(k[0], k[1], desde.get(k))['neto'], 0)
            if not stock_ok[k]:
                falta.append('STOCK')
        ubic = _verif_ubic(p).upper()
        if not ubic:
            if (p.stock_actual or 0) > 0 or 'UBICACION' not in campos:
                falta.append('UBICACION')
        elif 'UBICACION' not in campos and b.paletas and not any(re.search(r'#' + re.escape(n) + r'(?!\d)', ubic) for n in b.paletas):
            falta.append('UBICACION')
        if fotos.get(b.id):
            suyas, gal = [hs.get(x) for x in fotos[b.id]], [hs.get(x) for x in galeria.get(k, [])]
            vivas = [h for h in suyas if h != '']
            if None in suyas or None in gal:              # todavía no se sabe: vale lo que diga el historial
                pasada = 'FOTOS' in campos and bool(gal)
            else:
                pasada = not vivas or any(h in gal for h in vivas)
            llena = len(gal) >= VERIF_MAX_FOTOS_PRODUCTO and (None in gal or len(set(gal)) == len(gal))
            if not pasada and not llena:
                falta.append('FOTOS')
    return res


def _verif_preparar_huellas(c, tope=60):
    """Averigua de a pocos las huellas que faltan de las fotos de la verificación y de las galerías de sus productos."""
    try:
        claves = [k for (k,) in db.session.query(VerifFoto.s3_key).join(VerifBulto, VerifBulto.id == VerifFoto.bulto_id)
                  .filter(VerifBulto.campana_id == c.id, VerifBulto.anulado.is_(False)).all()]
        for emp, col_f, col_b in (('ANCLAJES', ProductImage.product_id, VerifBulto.product_id),
                                  ('IMPORTBOLTS', ProductImage.product_importbolts_id, VerifBulto.product_importbolts_id)):
            ids = [i for (i,) in db.session.query(col_b).filter(VerifBulto.campana_id == c.id, VerifBulto.empresa == emp,
                                                                VerifBulto.anulado.is_(False), col_b.isnot(None)).distinct().all()]
            if ids:
                claves += [k for (k,) in db.session.query(ProductImage.s3_key).filter(ProductImage.origen_inventario == emp, col_f.in_(ids)).all()]
        _verif_huellas(claves, tope=tope)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Verificación: no se pudieron comparar las fotos con S3")


# ------------------------------------------------ Completar lo que faltó (todos los productos de una vez) ------------------------------------------------
def _verif_por_completar(c):
    """[{'emp', 'prod', 'bultos', 'falta', 'nunca', 'ubic', 'ubic_prop', 'fotos', ...}] de los productos con algo que no pasó al inventario."""
    vigentes = (VerifBulto.query.filter_by(campana_id=c.id, anulado=False).filter(VerifBulto.empresa != 'NINGUNO')
                .order_by(VerifBulto.id).all())
    inv = _verif_inv_por_bulto(c, vigentes)
    grupos = {}
    for b in vigentes:
        pid = b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id
        if pid:
            grupos.setdefault((b.empresa, pid), []).append(b)
    filas = []
    for (emp, pid), bs in grupos.items():
        falta = [k for k in VERIF_FALTA_TXT if any(k in (inv[b.id].get('falta') or []) for b in bs)]
        fotos = [f for b in bs for f in b.fotos]
        fe = _verif_fotos_estado(fotos, _verif_fotos_producto(emp, pid)) if fotos else None
        repetidas = len(fe['repetidas']) if fe else 0
        prod = _verif_producto(emp, pid) if falta or repetidas else None
        if not prod:
            continue
        estados = {inv[b.id]['estado'] for b in bs}
        total = sum(b.cantidad_total or 0 for b in bs)
        mov = _verif_mov_desde(emp, pid, min((b.fecha for b in bs if b.fecha), default=None)) if 'STOCK' in falta else {'neto': 0}
        filas.append({'emp': emp, 'prod': prod, 'bultos': bs, 'falta': falta, 'nunca': estados <= {'PENDIENTE'},
                      'revision': 'REVISION' in estados, 'total': total, 'sugerido': max(total + mov['neto'], 0),
                      'ubic': _verif_ubic(prod), 'ubic_prop': _verif_ubicacion_propuesta(bs),
                      'fotos': [f for f in fotos if f.id in fe['sugeridas']] if 'FOTOS' in falta or repetidas else [], 'repetidas': repetidas})
    filas.sort(key=lambda r: (r['emp'], r['prod'].sku or ''))
    return filas


@app.route('/verificacion/<int:cid>/completar', methods=['GET', 'POST'])
def verif_completar(cid):
    """Gerencia pasa de una vez la UBICACIÓN y las FOTOS que quedaron sin pasar. El STOCK no: va uno por uno en Comparar."""
    if not _verif_puede(VERIF_ROLES_GESTION):
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    es_gerencia = _verif_rol() == 'admin'
    destino = url_for('verif_completar', cid=c.id)
    if request.method == 'GET':
        _verif_preparar_huellas(c, tope=300)
        return render_template('verif_completar.html', c=c, filas=_verif_por_completar(c), es_gerencia=es_gerencia,
                               falta_txt=VERIF_FALTA_TXT, empresas=VERIF_EMPRESAS)
    if not es_gerencia:
        flash('Solo Gerencia puede actualizar el inventario.', 'error')
        return redirect(destino)
    pedidas = {k: {v for v in request.form.getlist(k) if re.match(r'^(ANCLAJES|IMPORTBOLTS):\d+$', v)} for k in ('ubic', 'fotos')}
    claves = sorted(pedidas['ubic'] | pedidas['fotos'])
    if not claves:
        flash('No marcaste nada para completar.', 'error')
        return redirect(destino)
    limite, listos, n_ubic, n_fotos, avisos, sin_tiempo = _vc_time.time() + 20, 0, 0, 0, [], 0
    for clave in claves:
        if _vc_time.time() > limite:                      # el servidor corta a los 30 s: lo que falte, en la siguiente vuelta
            sin_tiempo += 1
            continue
        emp, pid = clave.split(':')
        sku = clave
        try:
            prod, bultos = _verif_producto(emp, int(pid)), _verif_bultos_producto(c.id, emp, int(pid))
            if not prod or not bultos:
                continue
            sku, hechos, borrar = prod.sku, [], []
            if clave in pedidas['ubic']:
                nueva, antes = _verif_ubicacion_propuesta(bultos), prod.ubicacion or ''
                vista = ' '.join((request.form.get(f'hoy_{clave}') or '').split()).upper()
                if vista != ' '.join(antes.split()).upper():
                    avisos.append(f'{sku}: su ubicación cambió mientras mirabas la lista (no se tocó)')
                elif nueva and nueva != vista:
                    prod.ubicacion = nueva
                    _verif_cambio(emp, prod, c, None, 'UBICACION', antes or '—', nueva, 'Completado después', bultos)
                    hechos.append('ubicación')
                    n_ubic += 1
            if clave in pedidas['fotos']:
                fotos = [f for b in bultos for f in b.fotos]
                fe = _verif_fotos_estado(fotos, _verif_fotos_producto(emp, prod.id))
                r = _verif_pasar_fotos(emp, prod, c, None, [f for f in fotos if f.id in fe['sugeridas']], quitar_repetidas=bool(fe['repetidas']))
                borrar = r['borrar']
                avisos += [f'{sku}: {a}' for a in r['avisos']]
                if r['copiadas'] or r['quitadas']:
                    hechos.append(f"{r['copiadas']} foto(s)" + (f", {r['quitadas']} repetida(s) quitadas" if r['quitadas'] else ''))
                    n_fotos += r['copiadas']
            if hechos:
                if _verif_packing_historial(c, emp, prod, bultos):
                    hechos.append('packing list')
                for b in bultos:
                    b.anotar(session.get('nombre'), 'INVENTARIO COMPLETADO', ', '.join(hechos))
                registrar_log(f"Completó en el inventario {VERIF_EMPRESAS[emp]} de {sku} (verificación «{c.nombre}»): " + ', '.join(hechos),
                              'bi-arrow-repeat', 'text-success')
                db.session.commit()
                _verif_borrar_s3(borrar)
                listos += 1
            else:
                db.session.rollback()
        except Exception as e:
            db.session.rollback()
            app.logger.exception("Verificación: no se pudo completar %s", clave)
            avisos.append(f'{sku}: no se pudo ({e})')
    if listos:
        flash(f"Completados {listos} producto(s): {n_ubic} ubicación(es) y {n_fotos} foto(s).", 'success')
    if sin_tiempo:
        flash(f"Quedaron {sin_tiempo} producto(s) por completar: vuelve a presionar el botón.", 'warning')
    if avisos:
        flash('No todo pasó: ' + ' · '.join(avisos[:8]) + (' …' if len(avisos) > 8 else ''), 'error')
    if not (listos or avisos or sin_tiempo):
        flash('No había nada que cambiar: ya estaba igual.', 'info')
    return redirect(destino)


# ------------------------------------------------ v48.2 · un solo toque: todo lo del producto ------------------------------------------------
def _verif_paquete(c, emp, prod, bultos):
    """Lo que "Comparar y actualizar" trae marcado de entrada, listo para enviarlo con UN botón desde el bulto:
    {'campos': [(nombre, valor)...] del formulario de verif_actualizar, 'textos': [lo que va a cambiar]}. Vacío = no hay nada."""
    comp = _verif_comparacion(c, emp, prod, bultos)
    campos, textos = [], []
    if comp['envio']['estado'] != 'APLICADO' and comp['sugerido'] != comp['stock']:
        campos += [('ap_stock', '1'), ('stock', comp['sugerido'])]
        textos.append(f"Stock: {comp['stock']:,} → {comp['sugerido']:,} ({comp['sugerido'] - comp['stock']:+,}, queda en el Kardex)")
    if comp['ubic_prop'] and comp['ubic_prop'].upper() != comp['ubic_actual'].upper():
        campos += [('ap_ubicacion', '1'), ('ubicacion', comp['ubic_prop'])]
        textos.append(f"Ubicación: {comp['ubic_actual'] or 'vacía'} → {comp['ubic_prop']}")
    fe = comp['fotos_estado']
    if fe['sugeridas']:
        campos += [('foto', i) for i in sorted(fe['sugeridas'])]
        textos.append(f"Fotos: +{len(fe['sugeridas'])} a la galería del producto")
    if fe['repetidas']:
        campos.append(('quitar_repetidas', '1'))
        textos.append(f"Fotos: se quitan {len(fe['repetidas'])} repetida(s)")
    if comp['imp_verif'] and not comp['imp_actual']:
        campos += [('ap_importacion', '1'), ('importacion', '1')]
        textos.append('Importación: se marca')
    docs = [d for d in comp['docs'] if d.id not in comp['docs_hechos']]
    if docs:
        campos += [('doc', d.id) for d in docs]
        textos.append('Packing list: ' + ', '.join(('Nº ' + d.numero_importacion) if d.numero_importacion else (d.titulo or d.nombre or '') for d in docs))
    visto = _verif_hashlib.sha1(repr((comp['stock'], comp['total'], [b.id for b in bultos], campos)).encode()).hexdigest()
    return {'campos': campos, 'textos': textos, 'visto': visto}


def _verif_packing_historial(c, emp, prod, bultos):
    """Deja en el historial del producto los packing list de sus bultos que aún no estaban. Devuelve cuántos."""
    hechos = set()
    for (det,) in db.session.query(VerifCambio.detalle).filter_by(empresa=emp, product_id=prod.id, campo='PACKING').all():
        m = re.search(r'verificación #(\d+)$', det or '')
        if m:
            hechos.add(int(m.group(1)))
    n = 0
    for d in {b.packing_doc.id: b.packing_doc for b in bultos if b.packing_doc}.values():
        if d.id not in hechos:
            _verif_cambio(emp, prod, c, None, 'PACKING', None, d.titulo or d.nombre,
                          f"Guardado en el historial del producto. Documento de la verificación #{d.id}", bultos)
            n += 1
    return n


def _verif_falta_productos():
    """{(empresa, product_id): {'falta': ['ubicación', 'fotos'], 'cid': verificación donde falta}} de todos los productos con
    bultos vigentes (en g). 'falta' vacía = todo lo verificado ya está en la ficha."""
    if 'verif_falta_prod' not in g:
        res = {}
        try:
            if _asegurar_verif():
                por_c = {}
                for b in (VerifBulto.query.filter(VerifBulto.anulado.is_(False), VerifBulto.empresa.in_(('ANCLAJES', 'IMPORTBOLTS')))
                          .order_by(VerifBulto.id).all()):
                    por_c.setdefault(b.campana_id, []).append(b)
                for bs in por_c.values():
                    inv = _verif_inv_por_bulto(bs[0].campana, bs)
                    for b in bs:
                        pid = b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id
                        if not pid:
                            continue
                        it = res.setdefault((b.empresa, pid), {'falta': [], 'cid': b.campana_id, 'revision': False})
                        it['revision'] = it['revision'] or inv[b.id]['estado'] == 'REVISION'
                        for k in inv[b.id].get('falta') or []:
                            if VERIF_FALTA_TXT[k] not in it['falta']:
                                it['falta'].append(VERIF_FALTA_TXT[k])
                                it['cid'] = b.campana_id
        except Exception:
            db.session.rollback()
            app.logger.exception("Verificación: no se pudo ver qué falta pasar al inventario")
            res = {}
        g.verif_falta_prod = res
    return g.verif_falta_prod


def verif_al_dia(origen, pid):
    """Para los inventarios: None (sin bultos vigentes) o {'falta': [...], 'url': comparar y actualizar (si su rol puede)}."""
    try:
        emp = 'IMPORTBOLTS' if str(origen).upper() == 'IMPORTBOLTS' else 'ANCLAJES'
        it = _verif_falta_productos().get((emp, int(pid)))
    except (TypeError, ValueError):
        return None
    if not it:
        return None
    return {**it, 'url': url_for('verif_actualizar', cid=it['cid'], emp=emp, pid=int(pid)) if _verif_rol() in VERIF_ROLES_GESTION else None}


app.add_template_global(verif_al_dia, 'verif_al_dia')
