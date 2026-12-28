# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# COMPRAS · v46 COMPARATIVO DE COTIZACIONES (/ordenes/comparador)
# Logística sube 2 o más cotizaciones en PDF; el sistema las lee (lector_cotizaciones.py), junta los productos iguales y arma el
# cuadro: precio por ítem de cada proveedor, el mejor en verde y el más caro en rojo, totales, alertas, Excel, PDF y la OC.
# REGLAS (para que la comparación sea justa):
#   - Todo se compara SIN IGV y en UNA moneda (tipo de cambio del comparativo). Unidades distintas se convierten con el peso o el largo
#     (precio por kilo <-> por plancha, por ciento <-> por unidad...). Si no se puede convertir, esa oferta no compite y se avisa.
#   - Si la medida es igual pero cambia la CALIDAD, el acabado o el largo (SAE 1045 / A36), van en la misma fila pero "POR CONFIRMAR":
#     no se elige ganador ni suma ahorro hasta que el usuario diga que son equivalentes (o las separe).
#   - Tasa mensual (opcional): trae el precio a crédito a su valor al contado, para comparar contado contra crédito.
# Este archivo NO se importa: app.py lo carga (lista MODULOS_EN_ARCHIVOS). Ver MAPA.md.
# =====================================================================================
import hashlib as _cmpq_hashlib
from functools import lru_cache as _cmpq_lru

from models import OCComparativo, OCComparativoProv, OCComparativoFila, OCComparativoItem

CMPQ_MAX_PROV = 6
CMPQ_MESES_HISTORIAL = 24
CMPQ_WEBS_GENERICAS = ('gmail.com', 'hotmail.com', 'outlook.com', 'yahoo.com', 'yahoo.es', 'live.com', 'icloud.com')
_cmpq_ok = False


def _asegurar_comparativos():
    global _cmpq_ok
    if _cmpq_ok:
        return
    for modelo in (OCComparativo, OCComparativoProv, OCComparativoFila, OCComparativoItem):
        modelo.__table__.create(bind=db.engine, checkfirst=True)
    _cmpq_ok = True


try:
    with app.app_context():
        _asegurar_comparativos()
except Exception as _e_cmpq:
    print(f"Aviso: no se pudieron preparar las tablas del comparativo de cotizaciones: {_e_cmpq}")


@_cmpq_lru(maxsize=8000)
def _cmpq_prod(descripcion):
    """_cq_producto con memoria (el historial de compras repite mucho las mismas descripciones). Solo lectura."""
    return _cq_producto(descripcion)


def _cmpq_codigo(c):
    return f"CC-{(c.fecha or hora_peru()).year}-{c.id:04d}"


app.add_template_global(_cmpq_codigo, 'cmpq_codigo')


def _cmpq_nombre(prov):
    return prov.razon_social or f"Cotización {prov.numero or prov.id}"


def _cmpq_nombre_corto(prov):
    n = re.sub(r'\b(CORPORACION|CORPORACIÓN|S\.? ?A\.? ?C\.?|S\.? ?R\.? ?L\.?|E\.? ?I\.? ?R\.? ?L\.?|S\.? ?A\.? ?A\.?|S\.? ?A\.?)(?=\s|$)\.?', ' ', _cmpq_nombre(prov).upper())
    return ' '.join(n.split()).strip(' .,') or _cmpq_nombre(prov)


# ---------------------------- UNIDADES: llevar un precio a la unidad de la fila ----------------------------
def _cmpq_en_un(clase, peso, largo_m):
    """Cuántas piezas (UN) hay en UNA unidad de esa clase; None si no se puede saber."""
    if clase in ('UN', 'CTO', 'MIL', 'DOC', 'PAR'):
        return {'UN': 1, 'CTO': 100, 'MIL': 1000, 'DOC': 12, 'PAR': 2}[clase]
    if clase in ('KG', 'TN'):
        return ({'KG': 1, 'TN': 1000}[clase] / peso) if peso else None
    if clase == 'MT':
        return (1 / largo_m) if largo_m else None
    return None


def _cmpq_factor(um, um_ref, peso, largo_m):
    """precio por `um` x factor = precio por `um_ref` (None = no se puede comparar)."""
    a, b = _cq_um(um) or 'UN', _cq_um(um_ref) or 'UN'
    if a == b:
        return 1.0
    kilos = {'KG': 1.0, 'TN': 1000.0}
    if a in kilos and b in kilos:
        return kilos[b] / kilos[a]
    ua, ub = _cmpq_en_un(a, peso, largo_m), _cmpq_en_un(b, peso, largo_m)
    return ub / ua if ua and ub else None


# ---------------------------- EL CÁLCULO DEL CUADRO ----------------------------
def _cmpq_historial(empresa=None):
    """Lo ya comprado en los últimos meses (órdenes aprobadas), para decir a cuánto se pagó la última vez."""
    desde = hora_peru().date() - timedelta(days=round(30.44 * CMPQ_MESES_HISTORIAL))
    res = []
    for i, o in (db.session.query(OrdenCompraItem, OrdenCompra).join(OrdenCompra, OrdenCompra.id == OrdenCompraItem.orden_id)
                 .filter(OrdenCompra.tipo == 'OC', OrdenCompra.estado.in_(['APROBADA', 'RECIBIDA', 'CONFORME']), OrdenCompra.fecha >= desde)
                 .order_by(OrdenCompra.fecha.desc(), OrdenCompra.id.desc()).all()):
        if o.es_contable or not i.precio_unitario or not i.cantidad:
            continue
        desc, cal = i.descripcion or '', (i.calidad or '').strip()
        if cal and cal.upper() not in desc.upper():
            desc = f'{desc} {cal}'
        res.append({'p': _cmpq_prod(desc), 'item': i, 'orden': o})
    return res


def _cmpq_a_base(c, monto, moneda, base, tc):
    if (moneda or 'PEN') == base:
        return monto
    if not tc:
        return None
    return monto * tc if base == 'PEN' else monto / tc


def _cmpq_calcular(c, con_historial=True):
    """Todo lo que necesitan la pantalla, el Excel y el PDF: filas con sus ofertas, resumen por proveedor, escenarios y alertas."""
    provs = list(c.proveedores)
    base = c.moneda if c.moneda in MONEDAS_OC else ((provs[0].moneda if provs else None) or 'PEN')
    tc = c.tipo_cambio
    if not tc:
        con_tc = [p for p in provs if p.tipo_cambio]
        tc = max(con_tc, key=lambda p: (p.fecha or date.min, p.id)).tipo_cambio if con_tc else None
    tasa, por_kilo = (c.tasa_mensual or 0), c.modo == 'KG'
    historial = _cmpq_historial() if con_historial and c.filas else []
    filas = []
    for f in c.filas:
        items = sorted(f.items, key=lambda i: i.prov_id)
        if not items:
            continue
        prods = {i.id: _cmpq_prod(i.descripcion) for i in items}
        pesos = {i.id: (i.peso_unitario if i.peso_unitario and _cq_um(i.um) not in ('KG', 'TN') else None) for i in items}
        teorico = next((t for t in (_cq_peso_teorico(p) for p in prods.values()) if t), None)
        peso_ref = next((x for x in pesos.values() if x), None) or teorico
        largo = next((p['largo'] / 1000 for p in prods.values() if p['largo']), None)
        ref = next((i for i in items if _cq_um(i.um) in ('UN', '')), None) or items[0]
        um_ref = (ref.um or 'UN').upper()
        # cantidad: la que se quiere comprar; si no se indicó, la mayor de las cotizadas (llevada a la unidad de la fila)
        cotizadas = []
        for i in items:
            fac = _cmpq_factor(i.um, um_ref, pesos[i.id] or peso_ref, largo)
            if fac:
                cotizadas.append(round((i.cantidad or 0) / fac, 3))
        cantidad = f.cantidad if f.cantidad else (max(cotizadas) if cotizadas else (ref.cantidad or 1))
        # diferencias entre los productos juntados
        difs = []
        for i in items:
            if i.id != ref.id:
                difs += [d for d in _cq_comparar_productos(prods[ref.id], prods[i.id])[1] if d not in difs]
        ofertas = {}
        for i in items:
            p = i.prov
            sin_igv = i.precio_unitario / (1 + IGV_OC) if p.incluye_igv else i.precio_unitario
            en_base = _cmpq_a_base(c, sin_igv, p.moneda, base, tc)
            peso = pesos[i.id] or peso_ref
            fac = _cmpq_factor(i.um, um_ref, peso, largo)
            precio = en_base * fac if en_base is not None and fac else None
            kg_un = _cmpq_en_un(_cq_um(um_ref) or 'UN', peso, largo)
            peso_um = peso * kg_un if peso and kg_un else None                       # kg de una unidad de la fila
            contado = precio / (1 + tasa / 100) ** (p.dias_pago / 30) if precio is not None and tasa and p.dias_pago else precio
            por_kg = precio / peso_um if precio is not None and peso_um else None
            por_kg_contado = contado / peso_um if contado is not None and peso_um else None
            ofertas[p.id] = {'item': i, 'prov': p, 'precio': precio, 'contado': contado, 'por_kg': por_kg, 'peso_um': peso_um,
                             'valor': por_kg_contado if por_kilo else contado, 'total': round(precio * cantidad, 2) if precio is not None else None,
                             'convertido': _cq_um(i.um or 'UN') != _cq_um(um_ref), 'sin_igv': sin_igv,
                             'motivo': '' if precio is not None else ('Falta el tipo de cambio' if en_base is None else f"No se puede pasar de {i.um or '?'} a {um_ref}: falta el peso o el largo")}
        compiten = sorted([o for o in ofertas.values() if o['valor'] is not None], key=lambda o: (o['valor'], o['prov'].id))
        revisar = bool(difs) and not f.equivalentes and len(items) > 1
        for n, o in enumerate(compiten):
            o['puesto'] = n + 1
            o['pct'] = round(100 * (o['valor'] - compiten[0]['valor']) / compiten[0]['valor'], 1) if compiten[0]['valor'] else 0
        mejor = compiten[0] if compiten else None
        peor = compiten[-1] if len(compiten) > 1 and compiten[-1]['pct'] > 0.05 else None
        elegido = None
        if f.elegido_item_id:
            elegido = next((o for o in ofertas.values() if o['item'].id == f.elegido_item_id and o['precio'] is not None), None)
        a_mano = elegido is not None
        if not elegido and not f.excluida and mejor and not revisar and not (len(items) > 1 and len(compiten) < 2):
            elegido = mejor
        if f.excluida:
            elegido = None
        estado = 'EXCLUIDA' if f.excluida else ('REVISAR' if revisar else ('UNICA' if len(items) < 2 else ('NOCOMP' if len(compiten) < 2 else 'OK')))
        # última compra del mismo producto (misma medida, calidad y acabado)
        ultima, prod_ref = None, prods[ref.id]
        if prod_ref['medidas'] or prod_ref['tipo']:
            for h in historial:
                puntaje, dh = _cq_comparar_productos(prod_ref, h['p'])
                if puntaje >= 60 and not dh:
                    fac = _cmpq_factor(h['item'].um, um_ref, h['item'].peso_unitario or peso_ref, largo)
                    pb = _cmpq_a_base(c, h['item'].precio_unitario, h['orden'].moneda, base, tc)
                    if fac and pb is not None:
                        v = pb * fac
                        ultima = {'precio': v, 'orden': h['orden'], 'item': h['item'],
                                  'pct': round(100 * ((elegido or mejor)['precio'] - v) / v, 1) if (elegido or mejor) and v else None}
                        break
        filas.append({'fila': f, 'n': len(filas) + 1, 'descripcion': ref.descripcion, 'prod': prod_ref, 'um': um_ref, 'cantidad': cantidad, 'cotizadas': cotizadas,
                      'cant_distinta': len({round(x, 2) for x in cotizadas}) > 1, 'peso': peso_ref, 'teorico': teorico, 'ofertas': ofertas, 'mejor': mejor,
                      'peor': peor, 'elegido': elegido, 'a_mano': a_mano, 'difs': difs, 'revisar': revisar, 'estado': estado, 'ultima': ultima,
                      'ahorro': round((peor['precio'] - mejor['precio']) * cantidad, 2) if peor and estado == 'OK' else 0})
    # ---- resumen por proveedor y escenarios ----
    activas = [x for x in filas if x['estado'] != 'EXCLUIDA']
    comparables = [x for x in activas if x['estado'] == 'OK']
    comunes = [x for x in comparables if all(p.id in x['ofertas'] and x['ofertas'][p.id]['total'] is not None for p in provs)]
    resumen = []
    for p in provs:
        ofs = [x['ofertas'][p.id] for x in activas if p.id in x['ofertas'] and x['ofertas'][p.id]['total'] is not None]
        eleg = [x for x in activas if x['elegido'] and x['elegido']['prov'].id == p.id]
        resumen.append({'prov': p, 'nombre': _cmpq_nombre(p), 'corto': _cmpq_nombre_corto(p), 'cotiza': len(ofs), 'total': round(sum(o['total'] for o in ofs), 2),
                        'n_mejor': sum(1 for x in comparables if x['mejor']['prov'].id == p.id),
                        'n_comparables': sum(1 for x in comparables if p.id in x['ofertas']),
                        'total_comun': round(sum(x['ofertas'][p.id]['total'] for x in comunes), 2) if comunes else None,
                        'cubre_todo': bool(activas) and len(ofs) == len(activas),
                        'n_elegidos': len(eleg), 'total_elegido': round(sum(x['elegido']['total'] for x in eleg), 2),
                        'kg_elegido': round(sum((x['elegido']['peso_um'] or 0) * x['cantidad'] for x in eleg), 1),
                        'orden': OrdenCompra.query.get(p.orden_id) if p.orden_id else None, 'avisos': _cmpq_avisos_prov(c, p, filas)})
    con_comun = [r for r in resumen if r['total_comun'] is not None]
    if con_comun and len(con_comun) > 1:
        menor = min(r['total_comun'] for r in con_comun)
        for r in con_comun:
            r['mejor_comun'] = r['total_comun'] == menor
            r['pct_comun'] = round(100 * (r['total_comun'] - menor) / menor, 1) if menor else 0
    elegidas = [x for x in activas if x['elegido']]
    completos = [r for r in resumen if r['cubre_todo']]
    unico = min(completos, key=lambda r: r['total']) if completos else None
    total_elegido = round(sum(x['elegido']['total'] for x in elegidas), 2)
    res = {'filas': filas, 'provs': resumen, 'base': base, 'simbolo': MONEDAS_OC[base]['simbolo'], 'tc': tc, 'tasa': tasa, 'por_kilo': por_kilo,
           'n': len(activas), 'n_comparables': len(comparables), 'n_revisar': sum(1 for x in activas if x['estado'] == 'REVISAR'),
           'n_nocomp': sum(1 for x in activas if x['estado'] == 'NOCOMP'), 'n_unicas': sum(1 for x in activas if x['estado'] == 'UNICA'), 'n_excluidas': len(filas) - len(activas), 'n_comunes': len(comunes),
           'ahorro': round(sum(x['ahorro'] for x in comparables), 2), 'total_elegido': total_elegido, 'n_elegidas': len(elegidas),
           'por_decidir': len(activas) - len(elegidas), 'unico': unico, 'kg_elegido': round(sum(r['kg_elegido'] for r in resumen), 1),
           'dif_unico': round(unico['total'] - total_elegido, 2) if unico and len(elegidas) == len(activas) else None,
           'falta_tc': not tc and any((p.moneda or 'PEN') != base for p in provs)}
    res['conclusiones'] = _cmpq_conclusiones(res)
    return res


def _cmpq_dinero(simbolo, v):
    return f"{simbolo} {v:,.2f}"


def _cmpq_px(v):
    """Precio unitario: 2 decimales, o hasta 4 en lo barato (pernos, tuercas) para que no se pierda la diferencia."""
    if v is None:
        return '-'
    if abs(v) >= 10 or abs(round(v, 2) - v) < 0.00005:
        return f'{v:,.2f}'
    t = f'{v:,.4f}'.rstrip('0')
    return t if len(t.split('.')[1]) >= 2 else f'{v:,.2f}'


app.add_template_global(_cmpq_px, 'cmpq_px')


def _cmpq_conclusiones(r):
    """Qué hacer, en frases cortas: [(tipo, texto)] con tipo ok / alerta / info."""
    s, out = r['simbolo'], []
    items = lambda n: '1 ítem' if n == 1 else f'{n} ítems'
    if len(r['provs']) < 2:
        return [('info', 'Sube al menos otra cotización para poder comparar.')]
    if r['falta_tc']:
        out.append(('alerta', 'Hay cotizaciones en soles y en dólares: escribe el tipo de cambio para compararlas.'))
    if r['n_comparables']:
        ganadores = [x for x in r['provs'] if x['n_mejor']]
        out.append(('ok', f"Mejor precio en {'el ítem' if r['n_comparables'] == 1 else 'los ' + items(r['n_comparables'])} que se puede{'' if r['n_comparables'] == 1 else 'n'} comparar: "
                    + ', '.join(g['corto'] + ('' if r['n_comparables'] == 1 else f" en {g['n_mejor']}") for g in sorted(ganadores, key=lambda g: -g['n_mejor']))
                    + f". Entre la oferta más cara y la más barata hay {_cmpq_dinero(s, r['ahorro'])} (sin IGV)."))
    if r['unico'] and r['dif_unico'] is not None and len([x for x in r['provs'] if x['n_elegidos']]) > 1 and r['dif_unico'] > 0:
        out.append(('info', f"Comprar todo a {r['unico']['corto']} (cotiza todos los ítems) cuesta {_cmpq_dinero(s, r['unico']['total'])}: {_cmpq_dinero(s, r['dif_unico'])} más que repartir "
                            f"la compra. Si el flete de una segunda entrega cuesta más que eso, conviene un solo proveedor."))
    if r['n_revisar']:
        out.append(('alerta', f"En {items(r['n_revisar'])} coincide la medida pero cambia la calidad, el acabado o el largo. Confirma si te sirven igual; mientras tanto no se elige ganador ni se cuenta el ahorro."))
    if r['n_nocomp'] and not r['falta_tc']:
        out.append(('alerta', f"{items(r['n_nocomp'])} en unidades que no se pueden convertir (falta el peso o el largo): complétalo con \"Corregir\"."))
    if r['n_unicas']:
        out.append(('info', f"{items(r['n_unicas'])} con un solo proveedor: no hay con qué comparar. Pide otra cotización antes de decidir."))
    if r['tasa']:
        out.append(('info', f"Los precios a crédito se compararon a su valor al contado con una tasa de {r['tasa']:g}% mensual."))
    return out


def _cmpq_empresa_de(cliente):
    """A cuál de nuestras empresas está dirigida la cotización (por el nombre del cliente); None si es a nombre de otro."""
    t = _cq_norm(cliente or '')
    return next((e for e in EMPRESAS_OC if t and re.search(rf"\b{re.escape(_cq_norm(_oc_cfg(e)['razon_social']).split(' ')[0])}\b", t)), None)


def _cmpq_avisos_prov(c, p, filas):
    """Lo que hay que revisar de una cotización: [(tipo, texto)]."""
    hoy, out = hora_peru().date(), []
    dirigida = _cmpq_empresa_de(p.cliente)
    if p.valido_hasta and p.valido_hasta < hoy:
        out.append(('alerta', f"Venció el {p.valido_hasta.strftime('%d/%m/%Y')}: confirma que mantiene los precios"))
    elif p.valido_hasta:
        out.append(('info', f"Válida hasta el {p.valido_hasta.strftime('%d/%m/%Y')}"))
    if p.cliente and dirigida and dirigida != c.empresa:
        out.append(('alerta', f"Está a nombre de {EMPRESAS_OC[dirigida]['corto']} y este comparativo es de {EMPRESAS_OC[c.empresa]['corto']}"))
    elif p.cliente and not dirigida:
        out.append(('alerta', f"Está a nombre de {p.cliente}, no de nuestra empresa"))
    if p.incluye_igv:
        out.append(('info', 'Sus precios incluyen IGV: aquí se muestran sin IGV'))
    for x in (json.loads(p.avisos) if p.avisos else []):
        out.append(('alerta', x))
    for x in filas:
        o = x['ofertas'].get(p.id)
        if o and x['teorico'] and o['item'].peso_unitario and _cq_um(o['item'].um) not in ('KG', 'TN'):
            t = _cq_peso_teorico(_cmpq_prod(o['item'].descripcion))
            if t and abs(o['item'].peso_unitario - t) / t > 0.04:
                out.append(('alerta', f"Ítem {x['n']}: declara {o['item'].peso_unitario:,.2f} kg por pieza y por medida deberían ser {t:,.2f} kg"))
    fechas = [q.fecha for q in c.proveedores if q.fecha]
    if p.fecha and fechas and (max(fechas) - p.fecha).days > 7:
        out.append(('alerta', f"Es {(max(fechas) - p.fecha).days} días más antigua que la última cotización: el precio pudo cambiar"))
    return out


# ---------------------------- LEER Y AGRUPAR ----------------------------
def _cmpq_identificar(d):
    """Completa el proveedor (RUC, razón social, id en la lista de órdenes): por RUC, por el dominio de su correo o por el nombre."""
    prov = None
    if d['ruc']:
        prov = OCProveedor.query.filter(OCProveedor.ruc == d['ruc']).first()
    web = '.'.join((d['web'] or '').split('.')[-3 if (d['web'] or '').endswith('.pe') and '.com.' in (d['web'] or '') else -2:])
    d['web'] = '' if web in CMPQ_WEBS_GENERICAS else web[:80]
    if not prov and not d['ruc'] and d['web']:
        antes = (OCComparativoProv.query.filter(OCComparativoProv.web == d['web'], OCComparativoProv.ruc.isnot(None), OCComparativoProv.ruc != '')
                 .order_by(OCComparativoProv.id.desc()).first())
        if antes:
            d['ruc'], d['razon_social'] = antes.ruc, antes.razon_social
            prov = OCProveedor.query.filter(OCProveedor.ruc == antes.ruc).first()
    if not prov and not d['ruc'] and d['razon_social']:
        limpio = lambda t: re.sub(r'[^A-Z0-9]', '', re.sub(r'\b(S\.? ?A\.? ?[AC]?|S\.? ?R\.? ?L|E\.? ?I\.? ?R\.? ?L|SOCIEDAD ANONIMA( CERRADA| ABIERTA)?)\b\.?', '', _cq_norm(t)))
        clave = limpio(d['razon_social'])
        if len(clave) >= 6:
            prov = next((p for p in OCProveedor.query.all() if limpio(p.razon_social) == clave), None)
    if prov:
        d['ruc'], d['razon_social'] = prov.ruc or d['ruc'], prov.razon_social
    elif d['ruc']:
        datos, _ = _sunat_consulta_externa(d['ruc'])
        if datos:
            d['razon_social'] = datos['razon_social']
    return prov


def _cmpq_agrupar(c, prov):
    """Pone cada línea nueva de `prov` en la fila del mismo producto (primero lo idéntico; después misma medida con diferencias) o crea su fila."""
    nuevos = [i for i in prov.items if not i.fila_id]
    parejas = []
    for f in c.filas:
        otros = [i for i in f.items if i.prov_id != prov.id]
        if not otros or any(i.prov_id == prov.id for i in f.items):
            continue
        for i in nuevos:
            puntaje, difs = max((_cq_comparar_productos(_cmpq_prod(o.descripcion), _cmpq_prod(i.descripcion)) for o in otros), key=lambda x: (not x[1], x[0]))
            if puntaje >= 40:
                parejas.append((bool(difs), -puntaje, f.orden or 0, i.id, f, i))
    filas_ok, items_ok = set(), set()
    for distintos, _, _, _, f, i in sorted(parejas, key=lambda x: x[:4]):
        if f.id in filas_ok or i.id in items_ok:
            continue
        i.fila_id = f.id
        if distintos:
            f.equivalentes = False                     # llega algo distinto a lo ya confirmado: hay que volver a confirmarlo
        filas_ok.add(f.id)
        items_ok.add(i.id)
    orden = max([f.orden or 0 for f in c.filas] or [0])
    for i in nuevos:
        if i.id not in items_ok:
            orden += 1
            f = OCComparativoFila(comparativo_id=c.id, orden=orden)
            db.session.add(f)
            db.session.flush()
            i.fila_id = f.id
    db.session.flush()


def _cmpq_limpiar_filas(c):
    db.session.flush()
    usadas = {i for (i,) in db.session.query(OCComparativoItem.fila_id).join(OCComparativoProv).filter(OCComparativoProv.comparativo_id == c.id).all()}
    for f in OCComparativoFila.query.filter_by(comparativo_id=c.id).all():
        if f.id not in usadas:
            db.session.delete(f)
        elif f.elegido_item_id and not any(i.id == f.elegido_item_id for i in f.items):
            f.elegido_item_id = None


def _cmpq_tocar(c):
    c.actualizado_por, c.fecha_actualizacion = session.get('nombre', ''), hora_peru()


def _cmpq_error(msg, codigo=400):
    db.session.rollback()
    return {'status': 'error', 'msg': msg}, codigo


# ---------------------------- PANTALLAS ----------------------------
@app.route('/ordenes/comparador')
@_ruta_oc('ver')
def oc_comparador():
    _asegurar_comparativos()
    q = ' '.join((request.args.get('q') or '').split())[:80]
    lista = OCComparativo.query.filter(OCComparativo.proveedores.any()).order_by(OCComparativo.id.desc()).limit(300).all()
    if q:
        ts = _cq_norm(q).split()
        lista = [c for c in lista if all(t in _cq_norm(f"{_cmpq_codigo(c)} {c.titulo or ''} " + ' '.join(f"{p.razon_social} {p.ruc or ''} {p.numero or ''} " + ' '.join(i.descripcion for i in p.items)
                                                                                                    for p in c.proveedores)) for t in ts)]
    lista = lista[:60]
    return render_template('oc_comparador.html', seccion='comparador', lista=lista, q=q, empresas_oc=EMPRESAS_OC, max_prov=CMPQ_MAX_PROV,
                           puede=session.get('role') in ROLES_OC_EDITAN, max_mb=MAX_BYTES_DOCUMENTO // 1048576,
                           empresa_def=session.get('oc_empresa', 'ANCLAJES'))


@app.route('/ordenes/comparador/nuevo', methods=['POST'])
@_ruta_oc('editar', como_json=True)
def oc_comparador_nuevo():
    _asegurar_comparativos()
    emp = (request.form.get('empresa') or 'ANCLAJES').upper()
    # si este usuario dejó uno vacío (ninguna cotización se pudo leer), se reutiliza en vez de acumular vacíos
    c = OCComparativo.query.filter(OCComparativo.creado_por_id == session.get('user_id'), ~OCComparativo.proveedores.any()).first() or OCComparativo(creado_por_id=session.get('user_id'))
    c.titulo, c.empresa, c.fecha = _limpio(request.form.get('titulo'), 150) or None, emp if emp in EMPRESAS_OC else 'ANCLAJES', hora_peru()
    db.session.add(c)
    db.session.commit()
    return {'status': 'success', 'id': c.id, 'url': url_for('oc_comparador_ver', comp_id=c.id)}


@app.route('/ordenes/comparador/<int:comp_id>')
@_ruta_oc('ver')
def oc_comparador_ver(comp_id):
    _asegurar_comparativos()
    c = OCComparativo.query.get_or_404(comp_id)
    r = _cmpq_calcular(c)
    # datos para la ventana "Corregir cotización" (y para escribir una a mano sobre los mismos ítems)
    edicion = {p.id: {'datos': {'razon_social': p.razon_social or '', 'ruc': p.ruc or '', 'numero': p.numero or '', 'moneda': p.moneda or 'PEN',
                                'fecha': p.fecha.isoformat() if p.fecha else '', 'valido_hasta': p.valido_hasta.isoformat() if p.valido_hasta else '',
                                'incluye_igv': bool(p.incluye_igv), 'condicion_pago': p.condicion_pago or '', 'dias_pago': p.dias_pago if p.dias_pago is not None else '',
                                'entrega': p.entrega or '', 'contacto': p.contacto or '', 'telefono': p.telefono or '', 'email': p.email or ''},
                      'items': [{'id': i.id, 'fila_id': i.fila_id, 'codigo': i.codigo or '', 'descripcion': i.descripcion, 'um': i.um or '', 'cantidad': i.cantidad,
                                 'precio': i.precio_unitario, 'peso': i.peso_unitario if i.peso_unitario is not None else ''} for i in p.items]} for p in c.proveedores}
    filas_js = [{'id': x['fila'].id, 'n': x['n'], 'descripcion': x['descripcion'], 'um': x['um'], 'cantidad': x['cantidad'], 'provs': list(x['ofertas'])} for x in r['filas']]
    return render_template('oc_comparador_ver.html', seccion='comparador', c=c, r=r, monedas=MONEDAS_OC, empresas_oc=EMPRESAS_OC, edicion=edicion, filas_js=filas_js,
                           puede=session.get('role') in ROLES_OC_EDITAN, max_prov=CMPQ_MAX_PROV, max_mb=MAX_BYTES_DOCUMENTO // 1048576,
                           puede_borrar=session.get('role') == 'admin' or c.creado_por_id == session.get('user_id'))


@app.route('/ordenes/comparador/<int:comp_id>/pdf', methods=['POST'])
@_ruta_oc('editar', como_json=True)
def oc_comparador_subir(comp_id):
    """Sube y lee UNA cotización (la página manda los PDF de uno en uno: así no choca con el límite de 5 MB por envío)."""
    c = OCComparativo.query.get_or_404(comp_id)
    a = request.files.get('archivo')
    ok, info = _validar_documento_kardex(a)
    if not ok:
        return _cmpq_error(info)
    if info[0] != 'pdf':
        return _cmpq_error(f'"{a.filename}": solo se leen cotizaciones en PDF. Si te la mandaron en foto, usa "Escribir a mano".')
    if len(c.proveedores) >= CMPQ_MAX_PROV:
        return _cmpq_error(f'Máximo {CMPQ_MAX_PROV} cotizaciones por comparativo.')
    a.stream.seek(0)
    contenido = a.stream.read()
    huella = _cmpq_hashlib.sha1(contenido).hexdigest()
    if any(p.huella == huella for p in c.proveedores):
        return _cmpq_error(f'"{a.filename}" ya está en este comparativo.')
    try:
        leido = _cq_leer_pdf(contenido, [_oc_cfg(e)['ruc'] for e in EMPRESAS_OC], [_oc_cfg(e)['razon_social'] for e in EMPRESAS_OC])
    except CotizacionIlegible as e:
        return _cmpq_error(f'"{a.filename}": {e}')
    except Exception:
        app.logger.exception('Comparador: no se pudo leer %s', a.filename)
        return _cmpq_error(f'"{a.filename}": no se pudo leer. Usa "Escribir a mano" para esta cotización.')
    if not leido['items']:
        return _cmpq_error(f'"{a.filename}": no se encontró la tabla de productos. Usa "Escribir a mano" para esta cotización.')
    d = leido['datos']
    oc_prov = _cmpq_identificar(d)
    s3_key = f"comparativos/{c.id}/{uuid.uuid4().hex}.pdf"
    avisos = list(leido['avisos'])
    if not d['moneda']:
        avisos.append('El PDF no dice la moneda: se asumió soles')
    if not d['razon_social']:
        avisos.append('No se reconoció el nombre del proveedor: complétalo')
    try:
        s3_client.upload_fileobj(io.BytesIO(contenido), S3_BUCKET_NAME, s3_key, ExtraArgs={'ContentType': 'application/pdf'})
    except Exception:
        app.logger.exception('Comparador: no se pudo guardar el PDF en S3')
        s3_key = None
        avisos.append('Los precios se leyeron, pero el PDF original no se pudo guardar')
    try:
        p = OCComparativoProv(comparativo_id=c.id, oc_proveedor_id=oc_prov.id if oc_prov else None, ruc=d['ruc'][:20], razon_social=d['razon_social'][:200], numero=d['numero'][:60],
                              fecha=d['fecha'], valido_hasta=d['valido_hasta'], moneda=d['moneda'] or 'PEN', tipo_cambio=d['tipo_cambio'], incluye_igv=d['incluye_igv'],
                              condicion_pago=d['condicion_pago'][:120], dias_pago=d['dias_pago'], entrega=d['entrega'][:120], contacto=d['vendedor'][:120],
                              telefono=d['telefono'][:40], email=d['email'][:120], web=d['web'], cliente=d['cliente'][:200], total_pdf=d['total'],
                              avisos=json.dumps(avisos, ensure_ascii=False) if avisos else None, s3_key=s3_key, nombre_archivo=secure_filename(a.filename)[:200],
                              huella=huella, creado_por=session.get('nombre', ''), fecha_registro=hora_peru())
        db.session.add(p)
        db.session.flush()
        for i in leido['items']:
            db.session.add(OCComparativoItem(prov_id=p.id, codigo=i['codigo'][:60], descripcion=i['descripcion'][:400], um=(i['um'] or 'UN').upper()[:30],
                                             cantidad=i['cantidad'] or 1, precio_unitario=i['precio_unitario'], peso_unitario=i['peso_unitario']))
        db.session.flush()
        db.session.refresh(p)
        db.session.refresh(c)
        _cmpq_agrupar(c, p)
        dirigida = _cmpq_empresa_de(p.cliente)         # la 1.ª cotización dirigida a una de nuestras empresas dice quién compra
        if dirigida and not any(_cmpq_empresa_de(q.cliente) for q in c.proveedores if q.id != p.id):
            c.empresa = dirigida
        _cmpq_tocar(c)
        registrar_log(f"Comparativo {_cmpq_codigo(c)}: subió la cotización {d['numero'] or ''} de {d['razon_social'] or a.filename} ({len(leido['items'])} ítems)", 'bi-columns-gap', 'text-primary')
        db.session.commit()
    except Exception:
        db.session.rollback()
        if s3_key:
            _borrar_de_s3([s3_key])
        app.logger.exception('Comparador: no se pudo guardar la cotización')
        return _cmpq_error('No se pudo guardar la cotización. Intenta otra vez.', 500)
    return {'status': 'success', 'proveedor': d['razon_social'] or a.filename, 'items': len(leido['items'])}


@app.route('/ordenes/comparador/<int:comp_id>/config', methods=['POST'])
@_ruta_oc('editar', como_json=True)
def oc_comparador_config(comp_id):
    c = OCComparativo.query.get_or_404(comp_id)
    f = request.form
    if 'titulo' in f:
        c.titulo = _limpio(f.get('titulo'), 150) or None
    if 'nota' in f:
        c.nota = (f.get('nota') or '').strip()[:1000] or None
    if f.get('empresa') in EMPRESAS_OC:
        c.empresa = f['empresa']
    if f.get('moneda') in MONEDAS_OC:
        c.moneda = f['moneda']
    if f.get('modo') in ('UN', 'KG'):
        c.modo = f['modo']
    if 'tipo_cambio' in f:
        v = _num(f['tipo_cambio']) if f['tipo_cambio'].strip() else None
        if f['tipo_cambio'].strip() and (v is None or not 1 <= v <= 10):
            return _cmpq_error('El tipo de cambio no es válido (ej. 3.42).')
        c.tipo_cambio = v
    if 'tasa_mensual' in f:
        v = _num(f['tasa_mensual']) if f['tasa_mensual'].strip() else 0
        if v is None or not 0 <= v <= 20:
            return _cmpq_error('La tasa mensual debe estar entre 0 y 20%.')
        c.tasa_mensual = v
    _cmpq_tocar(c)
    db.session.commit()
    return {'status': 'success'}


@app.route('/ordenes/comparador/<int:comp_id>/proveedor', methods=['POST'])
@_ruta_oc('editar', como_json=True)
def oc_comparador_prov(comp_id):
    """Guarda (o crea, si no hay id) una cotización corregida o escrita a mano: {id, datos, items}."""
    c = OCComparativo.query.get_or_404(comp_id)
    j = request.get_json(silent=True) or {}
    d, lineas = j.get('datos') or {}, j.get('items') or []
    p = OCComparativoProv.query.filter_by(id=j.get('id'), comparativo_id=c.id).first() if j.get('id') else None
    if j.get('id') and not p:
        return _cmpq_error('Esa cotización ya no existe: recarga la página.', 404)
    razon = _limpio(d.get('razon_social'), 200).upper()
    if len(razon) < 3:
        return _cmpq_error('Escribe el nombre del proveedor.')
    ruc = re.sub(r'\D', '', d.get('ruc') or '')
    if ruc and len(ruc) != 11:
        return _cmpq_error('El RUC debe tener 11 dígitos (o déjalo vacío).')
    if not p and len(c.proveedores) >= CMPQ_MAX_PROV:
        return _cmpq_error(f'Máximo {CMPQ_MAX_PROV} cotizaciones por comparativo.')
    limpias = []
    for n, i in enumerate(lineas[:CQ_MAX_ITEMS], start=1):
        desc, precio = _limpio(i.get('descripcion'), 400).upper(), str(i.get('precio') if i.get('precio') is not None else '').strip()
        if not precio:
            continue                                   # sin precio = este proveedor no cotiza ese ítem
        pu, cant, peso = _num(precio), _num(i.get('cantidad')), _num(i.get('peso'))
        if pu is None or pu <= 0:
            return _cmpq_error(f'Línea {n}: el precio no es válido.')
        if len(desc) < 2:
            return _cmpq_error(f'Línea {n}: escribe la descripción.')
        if cant is None or cant <= 0:
            return _cmpq_error(f'Línea {n}: la cantidad debe ser mayor a 0.')
        limpias.append((i, desc, pu, cant, peso if peso and peso > 0 else None))
    if not limpias:
        return _cmpq_error('Escribe el precio de al menos un ítem.')
    if not p:
        p = OCComparativoProv(comparativo_id=c.id, creado_por=session.get('nombre', ''), fecha_registro=hora_peru())
        db.session.add(p)
    moneda = d.get('moneda') if d.get('moneda') in MONEDAS_OC else 'PEN'
    dias = d.get('dias_pago')
    cambio_datos = (p.ruc or '') != ruc
    p.razon_social, p.ruc, p.numero, p.moneda, p.incluye_igv = razon, ruc, _limpio(d.get('numero'), 60).upper(), moneda, bool(d.get('incluye_igv'))
    p.fecha, p.valido_hasta = _cq_fecha(d.get('fecha') or ''), _cq_fecha(d.get('valido_hasta') or '')
    p.condicion_pago, p.entrega = _limpio(d.get('condicion_pago'), 120).upper(), _limpio(d.get('entrega'), 120)
    p.dias_pago = int(dias) if str(dias if dias is not None else '').strip().isdigit() else _cq_dias_pago(p.condicion_pago)
    p.contacto, p.telefono, p.email = _limpio(d.get('contacto'), 120), _limpio(d.get('telefono'), 40), _limpio(d.get('email'), 120).lower()
    if cambio_datos or not p.oc_proveedor_id:
        op = OCProveedor.query.filter(OCProveedor.ruc == ruc).first() if ruc else None
        p.oc_proveedor_id = op.id if op else None
    p.avisos = None                                    # ya lo revisó una persona
    db.session.flush()
    actuales, vistos, filas_c = {i.id: i for i in p.items}, set(), {f.id: f for f in c.filas}
    for i, desc, pu, cant, peso in limpias:
        it = actuales.get(i.get('id'))
        if not it:
            it = OCComparativoItem(prov_id=p.id, descripcion=desc, precio_unitario=pu)
            fid = i.get('fila_id')
            if fid in filas_c and not any(x.prov_id == p.id for x in filas_c[fid].items):
                it.fila_id = fid
            db.session.add(it)
        else:
            vistos.add(it.id)
        if it.fila_id and it.descripcion != desc or it.id is None and it.fila_id:
            filas_c[it.fila_id].equivalentes = False   # cambió el producto (o entra otro a la fila): se confirma otra vez
        it.codigo, it.descripcion, it.um = _limpio(i.get('codigo'), 60), desc, (_limpio(i.get('um'), 30) or 'UN').upper()
        it.cantidad, it.precio_unitario, it.peso_unitario = cant, pu, peso
        db.session.flush()
    for iid, it in actuales.items():
        if iid not in vistos:
            db.session.delete(it)
    db.session.flush()
    db.session.expire_all()
    c, p = OCComparativo.query.get(comp_id), OCComparativoProv.query.get(p.id)
    _cmpq_agrupar(c, p)
    db.session.expire_all()
    c = OCComparativo.query.get(comp_id)
    _cmpq_limpiar_filas(c)
    _cmpq_tocar(c)
    db.session.commit()
    return {'status': 'success'}


@app.route('/ordenes/comparador/proveedor/<int:prov_id>/quitar', methods=['POST'])
@_ruta_oc('editar', como_json=True)
def oc_comparador_prov_quitar(prov_id):
    p = OCComparativoProv.query.get_or_404(prov_id)
    if p.orden_id and OrdenCompra.query.get(p.orden_id):
        return _cmpq_error('De esta cotización ya salió una orden de compra: no se puede quitar.')
    c, clave = p.comparativo, p.s3_key
    db.session.delete(p)
    db.session.flush()
    db.session.expire_all()
    c = OCComparativo.query.get(c.id)
    _cmpq_limpiar_filas(c)
    _cmpq_tocar(c)
    db.session.commit()
    if clave:
        _borrar_de_s3([clave])
    return {'status': 'success'}


@app.route('/ordenes/comparador/fila/<int:fila_id>', methods=['POST'])
@_ruta_oc('editar', como_json=True)
def oc_comparador_fila(fila_id):
    """Acciones de una fila: cantidad / elegir / automatico / equivalentes / excluir / mover (una oferta a otra fila, o a una nueva)."""
    f = OCComparativoFila.query.get_or_404(fila_id)
    c, accion, valor = f.comparativo, request.form.get('accion'), (request.form.get('valor') or '').strip()
    if accion == 'cantidad':
        v = _num(valor) if valor else None
        if valor and (v is None or v <= 0):
            return _cmpq_error('La cantidad debe ser mayor a 0.')
        f.cantidad = v
    elif accion == 'elegir':
        it = next((i for i in f.items if str(i.id) == valor), None)
        if not it:
            return _cmpq_error('Esa oferta ya no está en la fila: recarga la página.')
        f.elegido_item_id, f.excluida = it.id, False
    elif accion == 'automatico':
        f.elegido_item_id = None
    elif accion == 'equivalentes':
        f.equivalentes = valor == '1'
        if not f.equivalentes:
            f.elegido_item_id = None
    elif accion == 'excluir':
        f.excluida = valor == '1'
        if f.excluida:
            f.elegido_item_id = None
    elif accion == 'mover':
        it = next((i for i in f.items if str(i.id) == valor), None)
        destino = request.form.get('destino', type=int)
        if not it:
            return _cmpq_error('Esa oferta ya no está en la fila: recarga la página.')
        if destino:
            g_ = OCComparativoFila.query.filter_by(id=destino, comparativo_id=c.id).first()
            if not g_:
                return _cmpq_error('El ítem de destino ya no existe: recarga la página.')
            if any(i.prov_id == it.prov_id for i in g_.items):
                return _cmpq_error(f'{_cmpq_nombre_corto(it.prov)} ya tiene un precio en ese ítem: sepáralo primero.')
        else:
            if len(f.items) < 2:
                return _cmpq_error('Ya está en su propia fila.')
            for otra in c.filas:                        # la fila nueva queda justo debajo
                if (otra.orden or 0) > (f.orden or 0):
                    otra.orden = (otra.orden or 0) + 1
            g_ = OCComparativoFila(comparativo_id=c.id, orden=(f.orden or 0) + 1)
            db.session.add(g_)
            db.session.flush()
        it.fila_id = g_.id
        f.equivalentes = g_.equivalentes = False
        f.elegido_item_id = None
        db.session.flush()
        db.session.expire_all()
        c = OCComparativo.query.get(c.id)
        _cmpq_limpiar_filas(c)
    else:
        return _cmpq_error('Acción no válida.')
    _cmpq_tocar(c)
    db.session.commit()
    return {'status': 'success'}


@app.route('/ordenes/comparador/<int:comp_id>/borrar', methods=['POST'])
@_ruta_oc('editar')
def oc_comparador_borrar(comp_id):
    c = OCComparativo.query.get_or_404(comp_id)
    if session.get('role') != 'admin' and c.creado_por_id != session.get('user_id'):
        flash('⛔ Solo Gerencia o quien lo creó puede borrar este comparativo.')
        return redirect(url_for('oc_comparador_ver', comp_id=c.id))
    if any(p.orden_id and OrdenCompra.query.get(p.orden_id) for p in c.proveedores):
        flash('⛔ De este comparativo ya salió una orden de compra: se conserva como sustento.')
        return redirect(url_for('oc_comparador_ver', comp_id=c.id))
    claves, codigo = [p.s3_key for p in c.proveedores if p.s3_key], _cmpq_codigo(c)
    for p in c.proveedores:
        for i in p.items:
            i.fila_id = None
    db.session.flush()
    db.session.delete(c)
    registrar_log(f'Borró el comparativo de cotizaciones {codigo}', 'bi-trash', 'text-danger')
    db.session.commit()
    _borrar_de_s3(claves)
    flash(f'Comparativo {codigo} borrado.')
    return redirect(url_for('oc_comparador'))


@app.route('/ordenes/comparador/proveedor/<int:prov_id>/original')
@_ruta_oc('ver')
def oc_comparador_original(prov_id):
    p = OCComparativoProv.query.get_or_404(prov_id)
    if not p.s3_key:
        return "Esta cotización se escribió a mano o su PDF no se pudo guardar.", 404
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=p.s3_key)
    except Exception:
        app.logger.exception('Comparador: no se pudo abrir el PDF original')
        return "No se pudo recuperar el PDF.", 404
    resp = send_file(io.BytesIO(obj['Body'].read()), mimetype='application/pdf', download_name=p.nombre_archivo or f'cotizacion_{p.id}.pdf')
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


# ---------------------------- DEL COMPARATIVO A LA ORDEN DE COMPRA ----------------------------
def _cmpq_previo_oc(prov):
    """Datos para precargar el formulario de la OC con lo elegido a este proveedor (precios y moneda de SU cotización)."""
    c = prov.comparativo
    r = _cmpq_calcular(c)
    ums = {v.valor.upper(): v.valor for v in _oc_catalogo('OC_UM')}
    conds = {_txt_sin_tildes(v.valor): v.valor for v in _oc_catalogo('OC_CONDICION_PAGO')}
    cond = conds.get(_txt_sin_tildes(prov.condicion_pago or ''))
    if not cond and prov.dias_pago is not None and prov.condicion_pago:
        cond = conds.get('CONTADO') if prov.dias_pago == 0 else next((v for k, v in conds.items() if re.fullmatch(rf'CREDITO {prov.dias_pago} DIAS', k)), None)
    items = []
    for x in r['filas']:
        if not x['elegido'] or x['elegido']['prov'].id != prov.id:
            continue
        i = x['elegido']['item']
        fac = _cmpq_factor(i.um, x['um'], i.peso_unitario or x['peso'], (x['prod']['largo'] or 0) / 1000)
        um = (i.um or 'UN').upper()
        d = {'descripcion': i.descripcion.upper(), 'cantidad': round(x['cantidad'] * (fac or 1), 3), 'um': ums.get(um) or ums.get(_cq_um(um)) or '',
             'precio_unitario': round(i.precio_unitario, 6), 'detalle': (f"Cotizado como: {i.descripcion}" + (f" (cód. proveedor {i.codigo})" if i.codigo else ''))[:500],
             'peso_modo': 'U', 'peso_valor': i.peso_unitario or ''}
        u = x['ultima']['item'] if x['ultima'] else None           # si ya se compró este mismo producto, se propone su código del inventario
        if u is not None and u.codigo and u.origen == c.empresa:
            d.update(descripcion=u.descripcion, codigo=u.codigo, origen=u.origen, familia=u.familia or '', calidad=u.calidad or '', estado=u.estado_producto or '')
        items.append(d)
    _stock_actual_items(items, c.empresa)
    op = OCProveedor.query.get(prov.oc_proveedor_id) if prov.oc_proveedor_id else (OCProveedor.query.filter(OCProveedor.ruc == prov.ruc).first() if prov.ruc else None)
    obs = f"Según comparativo {_cmpq_codigo(c)}." + (f" Condición cotizada: {prov.condicion_pago}." if prov.condicion_pago and not cond else '') + (f" Entrega: {prov.entrega}." if prov.entrega else '')
    return {'tipo': 'OC', 'empresa': c.empresa, 'destino': 'GENERAL', 'fecha': hora_peru().date().isoformat(), 'oc_proveedor_id': op.id if op else None,
            'ruc': (op.ruc if op else prov.ruc) or '', 'razon_social': (op.razon_social if op else prov.razon_social) or '', 'direccion': (op.direccion if op else '') or '',
            'contacto': '' if op else (prov.contacto or ''), 'telefono': '' if op else (prov.telefono or ''), 'email': '' if op else (prov.email or ''),
            'cotizacion': prov.numero or '', 'moneda': prov.moneda or 'PEN', 'condicion_pago': cond or '', 'precios_con_igv': bool(prov.incluye_igv),
            'observaciones': obs[:500], 'items': items, 'comparativo_prov': prov.id, 'comparativo_txt': _cmpq_codigo(c)}


def _cmpq_vincular_desde_form(orden, f):
    """Al guardar la OC que salió de un comparativo: queda enlazada y se le adjunta el PDF de la cotización ganadora."""
    prov = OCComparativoProv.query.get(f.get('comparativo_prov', type=int)) if f.get('comparativo_prov', type=int) else None
    if not prov or (prov.orden_id and prov.orden_id != orden.id and OrdenCompra.query.get(prov.orden_id)):
        return None
    if (prov.ruc or '') and prov.ruc != (orden.ruc or ''):
        return None                                    # cambiaron de proveedor en el formulario: ya no es la orden de esa cotización
    prov.orden_id = orden.id
    if not prov.ruc:
        prov.ruc = orden.ruc                           # el PDF no traía RUC: se aprende (la próxima cotización de ese dominio ya lo trae)
        prov.oc_proveedor_id, prov.razon_social = orden.oc_proveedor_id, orden.razon_social
    _oc_evento(orden, 'COMPARATIVO', f"Sale del comparativo {_cmpq_codigo(prov.comparativo)} ({len(prov.comparativo.proveedores)} cotizaciones comparadas)")
    if prov.s3_key and not OrdenCompraDocumento.query.filter_by(orden_id=orden.id, tipo='COTIZACION').first():
        nueva = f"ordenes/{(orden.empresa or 'ANCLAJES').lower()}/{orden.tipo.lower()}_{_oc_numero_txt(orden)}/cotizacion_{uuid.uuid4().hex}.pdf"
        try:
            s3_client.copy_object(Bucket=S3_BUCKET_NAME, Key=nueva, CopySource={'Bucket': S3_BUCKET_NAME, 'Key': prov.s3_key})
            db.session.add(OrdenCompraDocumento(orden_id=orden.id, tipo='COTIZACION', s3_key=nueva, nombre_original=prov.nombre_archivo or 'cotizacion.pdf',
                                                content_type='application/pdf', subido_por=session.get('nombre', ''), fecha=hora_peru()))
        except Exception:
            app.logger.exception('Comparador: no se pudo adjuntar la cotización a la orden')
    return prov


def _cmpq_de_orden(orden):
    """Para el detalle de la OC (Gerencia lo ve al aprobar): el comparativo del que salió y su resumen."""
    try:
        prov = OCComparativoProv.query.filter_by(orden_id=orden.id).first()
        if not prov:
            return None
        r = _cmpq_calcular(prov.comparativo, con_historial=False)
        return {'c': prov.comparativo, 'r': r, 'prov': next(x for x in r['provs'] if x['prov'].id == prov.id)}
    except Exception:
        app.logger.exception('No se pudo leer el comparativo de la orden')
        return None


app.add_template_global(_cmpq_de_orden, 'oc_comparativo_de')


# ---------------------------- EXCEL Y PDF ----------------------------
def _cmpq_archivo(c, ext):
    return f"comparativo_{_cmpq_codigo(c)}_{hora_peru().strftime('%Y%m%d')}.{ext}"


CMPQ_ESTADO_TXT = {'OK': '', 'REVISAR': 'POR CONFIRMAR', 'UNICA': 'Una sola oferta', 'NOCOMP': 'Unidades o moneda no comparables', 'EXCLUIDA': 'No se compra'}


def _cmpq_decision_txt(x):
    if x['estado'] == 'EXCLUIDA':
        return 'No se compra'
    if not x['elegido']:
        return 'Por confirmar' if x['revisar'] else 'Sin definir'
    return _cmpq_nombre_corto(x['elegido']['prov'])


@app.route('/ordenes/comparador/<int:comp_id>/excel')
@_ruta_oc('ver')
def oc_comparador_excel(comp_id):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter as L
    c = OCComparativo.query.get_or_404(comp_id)
    r = _cmpq_calcular(c)
    emp, s = EMPRESAS_OC[c.empresa if c.empresa in EMPRESAS_OC else 'ANCLAJES'], r['simbolo']
    azul, gris, verde, rojo, ambar = (PatternFill('solid', fgColor=x) for x in ('0B3D91', 'F1F5F9', 'DCFCE7', 'FEE2E2', 'FEF3C7'))
    fino = Side(style='thin', color='CBD5E1')
    borde = Border(left=fino, right=fino, top=fino, bottom=fino)
    centro = Alignment(horizontal='center', vertical='center', wrap_text=True)
    arriba = Alignment(vertical='center', wrap_text=True)
    wb = Workbook()
    ws = wb.active
    ws.title = 'Comparativo'
    np_ = len(r['provs'])
    fijas = ['N°', 'Producto', 'Cant.', 'U.M.', 'Kg por unid.']
    c0 = len(fijas) + 1
    fin = c0 + np_ * 3
    cols_fin = ['Mejor precio', 'Dif. entre ofertas', 'Se elige', 'Total elegido', 'Última compra', 'Observación']
    ws['A1'] = f"COMPARATIVO DE COTIZACIONES  {_cmpq_codigo(c)}"
    ws['A1'].font = Font(bold=True, size=16, color='0B3D91')
    ws['A2'] = f"{emp['nombre']}{' · ' + c.titulo if c.titulo else ''}"
    ws['A2'].font = Font(bold=True, size=11)
    ws['A3'] = (f"Precios SIN IGV en {MONEDAS_OC[r['base']]['nombre'].lower()} ({s})" + (f" · tipo de cambio {r['tc']:.3f}" if r['tc'] else '')
                + (f" · créditos llevados a contado con {r['tasa']:g}% mensual para elegir el mejor" if r['tasa'] else '') + (' · mejor precio según precio por kilo' if r['por_kilo'] else '')
                + f" · {hora_peru().strftime('%d/%m/%Y %H:%M')} · {session.get('nombre', '')}")
    ws['A3'].font = Font(italic=True, size=9, color='64748B')

    def celda(f_, col, v, fmt=None, bold=False, fill=None, al=None, color=None, size=10):
        x = ws.cell(row=f_, column=col, value=v)
        x.font, x.border = Font(bold=bold, color=color, size=size), borde
        x.alignment = al or Alignment(vertical='center')
        if fill:
            x.fill = fill
        if fmt:
            x.number_format = fmt
        return x
    # cabecera de dos pisos
    for j, t in enumerate(fijas, start=1):
        celda(5, j, t, bold=True, fill=azul, al=centro, color='FFFFFF')
        celda(6, j, None, fill=azul)
        ws.merge_cells(start_row=5, start_column=j, end_row=6, end_column=j)
    for n, p in enumerate(r['provs']):
        k = c0 + n * 3
        for m in range(3):
            celda(5, k + m, p['nombre'] if m == 0 else None, bold=True, fill=azul, al=centro, color='FFFFFF')
            celda(6, k + m, ['P. unit.', 'Por kg', 'Total'][m], bold=True, fill=gris, al=centro, size=9)
        ws.merge_cells(start_row=5, start_column=k, end_row=5, end_column=k + 2)
    for j, t in enumerate(cols_fin, start=fin):
        celda(5, j, t, bold=True, fill=azul, al=centro, color='FFFFFF')
        celda(6, j, None, fill=azul)
        ws.merge_cells(start_row=5, start_column=j, end_row=6, end_column=j)
    ws.row_dimensions[5].height = 32
    f_ = 7
    m2, m4 = '#,##0.00', '#,##0.00##'
    for x in r['filas']:
        apagada = '94A3B8' if x['estado'] == 'EXCLUIDA' else None
        celda(f_, 1, x['n'], al=centro)
        celda(f_, 2, x['descripcion'], bold=True, al=arriba, color=apagada)
        celda(f_, 3, x['cantidad'], '#,##0.##', al=centro)
        celda(f_, 4, x['um'], al=centro)
        celda(f_, 5, round(x['peso'], 3) if x['peso'] else None, '#,##0.00')
        for n, p in enumerate(r['provs']):
            o, k = x['ofertas'].get(p['prov'].id), c0 + n * 3
            fill = None
            if o and o['precio'] is not None and x['estado'] in ('OK', 'REVISAR') and x['peor']:
                fill = (ambar if x['revisar'] else verde) if o is x['mejor'] else (rojo if o is x['peor'] and not x['revisar'] else None)
            celda(f_, k, round(o['precio'], 4) if o and o['precio'] is not None else ('no comparable' if o else 'no cotiza'), m4, bold=bool(o and o is x['mejor']), fill=fill, color=None if o else '94A3B8', al=None if o and o['precio'] is not None else centro)
            celda(f_, k + 1, round(o['por_kg'], 4) if o and o['por_kg'] is not None else None, '#,##0.000', fill=fill)
            celda(f_, k + 2, o['total'] if o else None, m2, fill=fill)
        celda(f_, fin, round(x['mejor']['precio'], 4) if x['mejor'] else None, m4, bold=True)
        celda(f_, fin + 1, x['peor']['pct'] / 100 if x['peor'] else None, '0.0%', al=centro)
        celda(f_, fin + 2, _cmpq_decision_txt(x), bold=True, al=arriba, fill=ambar if x['revisar'] else None)
        celda(f_, fin + 3, x['elegido']['total'] if x['elegido'] else None, m2, bold=True)
        celda(f_, fin + 4, round(x['ultima']['precio'], 4) if x['ultima'] else None, m4)
        obs = '; '.join([CMPQ_ESTADO_TXT[x['estado']]] * bool(CMPQ_ESTADO_TXT[x['estado']]) + x['difs'] + ([f"Cotizaron cantidades distintas: {' / '.join(_cant_txt(q) for q in x['cotizadas'])}"] if x['cant_distinta'] else [])
                        + ([f"Última compra: {_oc_codigo(x['ultima']['orden'])}, {x['ultima']['orden'].razon_social}, {x['ultima']['orden'].fecha.strftime('%d/%m/%Y')}"] if x['ultima'] else [])
                        + ([x['fila'].nota] if x['fila'].nota else []))
        celda(f_, fin + 5, obs, al=arriba, size=9)
        f_ += 1
    # totales
    celda(f_, 2, 'Total de lo que cotiza (sin IGV)', bold=True, fill=gris)
    for n, p in enumerate(r['provs']):
        celda(f_, c0 + n * 3, f"{p['cotiza']} de {r['n']} ítems", fill=gris, size=9)
        celda(f_, c0 + n * 3 + 1, None, fill=gris)
        celda(f_, c0 + n * 3 + 2, p['total'], m2, bold=True, fill=gris)
    celda(f_, fin + 2, 'Total elegido', bold=True, fill=gris)
    celda(f_, fin + 3, r['total_elegido'], m2, bold=True, fill=verde)
    for j, w in enumerate([5, 46, 9, 7, 10] + [12, 9, 14] * np_ + [12, 11, 22, 14, 12, 52], start=1):
        ws.column_dimensions[L(j)].width = w
    ws.freeze_panes = 'C7'
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 'landscape', 9, 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = '5:6'
    f_ += 2
    ws.cell(row=f_, column=2, value='CONCLUSIONES').font = Font(bold=True, color='0B3D91', size=12)
    for _, t in r['conclusiones'] + ([('info', 'Sustento: ' + c.nota)] if c.nota else []):
        f_ += 1
        x = ws.cell(row=f_, column=2, value='• ' + t)
        x.alignment = Alignment(wrap_text=True, vertical='top')
        ws.merge_cells(start_row=f_, start_column=2, end_row=f_, end_column=min(fin + 3, 16))
        ws.row_dimensions[f_].height = 30
    # ---- condiciones ----
    condiciones = [('RUC', lambda p: p['prov'].ruc or 'no figura'), ('N° de cotización', lambda p: p['prov'].numero), ('Fecha', lambda p: p['prov'].fecha),
                   ('Válida hasta', lambda p: p['prov'].valido_hasta), ('Moneda original', lambda p: MONEDAS_OC[p['prov'].moneda or 'PEN']['nombre']),
                   ('Precios del PDF', lambda p: 'con IGV' if p['prov'].incluye_igv else 'sin IGV'), ('Condición de pago', lambda p: p['prov'].condicion_pago),
                   ('Días de crédito', lambda p: p['prov'].dias_pago), ('Entrega', lambda p: p['prov'].entrega), ('Contacto', lambda p: p['prov'].contacto),
                   ('Teléfono', lambda p: p['prov'].telefono), ('Correo', lambda p: p['prov'].email), ('Ítems que cotiza', lambda p: p['cotiza']),
                   ('Ítems con el mejor precio', lambda p: p['n_mejor']), (f'Total cotizado {s} (sin IGV)', lambda p: p['total']),
                   (f'Total elegido {s} (sin IGV)', lambda p: p['total_elegido']), (f'Total elegido {s} (con IGV)', lambda p: round(p['total_elegido'] * (1 + IGV_OC), 2)),
                   ('Por revisar', lambda p: '\n'.join(t for tp, t in p['avisos'] if tp == 'alerta') or 'Nada')]
    w2 = wb.create_sheet('Condiciones')
    for j, t in enumerate(['Dato'] + [p['nombre'] for p in r['provs']], start=1):
        x = w2.cell(row=1, column=j, value=t)
        x.font, x.fill, x.alignment, x.border = Font(bold=True, color='FFFFFF'), azul, centro, borde
        w2.column_dimensions[L(j)].width = 30 if j == 1 else 42
    for i, (t, fn) in enumerate(condiciones, start=2):
        a_ = w2.cell(row=i, column=1, value=t)
        a_.font, a_.fill, a_.border = Font(bold=True), gris, borde
        for j, p in enumerate(r['provs'], start=2):
            v = fn(p)
            x = w2.cell(row=i, column=j, value=v if v not in ('', None) else '-')
            x.alignment, x.border = Alignment(horizontal='left', vertical='top', wrap_text=True), borde
            if isinstance(v, date):
                x.number_format = 'dd/mm/yyyy'
            elif isinstance(v, float):
                x.number_format = m2
    w2.freeze_panes = 'B2'
    # ---- lo leído de cada PDF ----
    _xlsx_hoja(wb, 'Lo que dice cada PDF', ['Ítem del cuadro', 'Proveedor', 'N° cotización', 'Cód. proveedor', 'Descripción del proveedor', 'Cantidad', 'U.M.', 'Moneda', 'Precio del PDF', 'Con IGV', 'Kg por unid.', 'Total'],
               [[x['n'], _cmpq_nombre(o['prov']), o['prov'].numero, o['item'].codigo, o['item'].descripcion, o['item'].cantidad, o['item'].um, o['prov'].moneda, o['item'].precio_unitario,
                 'Sí' if o['prov'].incluye_igv else 'No', o['item'].peso_unitario, round((o['item'].cantidad or 0) * o['item'].precio_unitario, 2)] for x in r['filas'] for o in x['ofertas'].values()],
               formatos={5: '#,##0.##', 8: m4, 10: '#,##0.00', 11: m2})
    for hoja in (w2, wb.worksheets[-1]):
        hoja.page_setup.orientation, hoja.page_setup.paperSize, hoja.page_setup.fitToWidth, hoja.page_setup.fitToHeight = 'landscape', 9, 1, 0
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
    registrar_log(f'Exportó a Excel el comparativo {_cmpq_codigo(c)}', 'bi-file-earmark-excel', 'text-success')
    db.session.commit()
    return _xlsx_respuesta(wb, _cmpq_archivo(c, 'xlsx'))


@app.route('/ordenes/comparador/<int:comp_id>/reporte.pdf')
@_ruta_oc('ver')
def oc_comparador_pdf(comp_id):
    c = OCComparativo.query.get_or_404(comp_id)
    datos = _cmpq_pdf_bytes(c, _cmpq_calcular(c))
    return send_file(io.BytesIO(datos), mimetype='application/pdf', download_name=_cmpq_archivo(c, 'pdf'), as_attachment=request.args.get('download') == '1')


def _cmpq_pdf_bytes(c, r):
    """A4 horizontal: cuadro con el mejor precio en verde y el más caro en rojo, condiciones, conclusiones y firmas."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, KeepTogether
    emp_k = c.empresa if c.empresa in EMPRESAS_OC else 'ANCLAJES'
    emp, cfg, s = EMPRESAS_OC[emp_k], _oc_cfg(emp_k), r['simbolo']
    azul = colors.HexColor(emp['color'])
    linea, gris = colors.HexColor('#cbd5e1'), colors.HexColor('#f1f5f9')
    verde, rojo, ambar = colors.HexColor('#dcfce7'), colors.HexColor('#fee2e2'), colors.HexColor('#fef3c7')
    np_ = len(r['provs'])
    chico = 7.4 if np_ <= 3 else (6.6 if np_ == 4 else 5.8)
    est = lambda n, **k: ParagraphStyle(n, fontName=k.pop('fontName', 'Helvetica'), fontSize=k.pop('fontSize', chico), leading=k.pop('leading', chico + 1.8), **k)
    N, B, R_, C_ = est('n'), est('b', fontName='Helvetica-Bold'), est('r', alignment=2), est('c', alignment=1)
    H = est('h', fontName='Helvetica-Bold', textColor=colors.white, alignment=1)
    e = lambda t: html.escape(str(t if t not in (None, '') else '-'))
    ancho = landscape(A4)[0] - 48
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=22, bottomMargin=30,
                            title=f'Comparativo de cotizaciones {_cmpq_codigo(c)}', author=emp['nombre'])
    partes = []
    # --- membrete
    logo = ''
    try:
        from PIL import Image as _Img
        im = _Img.open(os.path.join(app.root_path, 'static', 'img', emp['logo'])).convert('RGBA')
        im.thumbnail((520, 260))                      # el original pesa más de 1 MB: así el PDF se puede mandar por correo o WhatsApp
        w_, h_ = im.size
        alto, png = min(44, 130 * h_ / w_), io.BytesIO()
        im.save(png, 'PNG', optimize=True)
        png.seek(0)
        logo = Image(png, width=alto * w_ / h_, height=alto)
    except Exception:
        app.logger.exception('Comparador: no se pudo poner el logo en el PDF')
    partes.append(Table([[logo, [Paragraph('COMPARATIVO DE COTIZACIONES', est('t', fontName='Helvetica-Bold', fontSize=14, leading=17, textColor=azul)),
                                 Paragraph(f"{e(cfg['razon_social'])} · RUC {e(cfg['ruc'])}{' · ' + e(c.titulo) if c.titulo else ''}", est('t2', fontSize=8.5, leading=11))],
                          [Paragraph(_cmpq_codigo(c), est('t3', fontName='Helvetica-Bold', fontSize=12, leading=15, alignment=2)),
                           Paragraph(f"{(c.fecha or hora_peru()).strftime('%d/%m/%Y')} · {e(c.creado_por.nombre_completo if c.creado_por else '')}", est('t4', fontSize=8, leading=10, alignment=2))]]],
                        colWidths=[140, ancho - 340, 200], style=[('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LINEBELOW', (0, 0), (-1, 0), 1.2, azul), ('BOTTOMPADDING', (0, 0), (-1, 0), 6), ('LEFTPADDING', (0, 0), (0, 0), 0)]))
    partes.append(Spacer(1, 5))
    partes.append(Paragraph(f"Precios <b>sin IGV</b> en {MONEDAS_OC[r['base']]['nombre'].lower()} ({s})" + (f" · tipo de cambio {r['tc']:.3f}" if r['tc'] else '')
                            + (f" · créditos llevados a contado con {r['tasa']:g}% mensual para elegir el mejor" if r['tasa'] else '') + (' · mejor precio según precio por kilo' if r['por_kilo'] else '')
                            + ' · Verde: mejor precio · Rojo: más caro · Amarillo: por confirmar', est('s', fontSize=7.6, leading=10, textColor=colors.HexColor('#475569'))))
    partes.append(Spacer(1, 4))
    # --- conclusiones (primero: es lo que lee Gerencia)
    cuerpo = est('p', fontSize=8.2, leading=11)
    concl = [Paragraph('Conclusiones', est('ct', fontName='Helvetica-Bold', fontSize=9.5, leading=13, textColor=azul))]
    concl += [Paragraph('• ' + e(t), cuerpo) for _, t in r['conclusiones']]
    if c.nota:
        concl.append(Paragraph('<b>Sustento de la decisión:</b> ' + e(c.nota).replace('\n', '<br/>'), cuerpo))
    partes += concl + [Spacer(1, 6)]
    # --- cuadro
    cab1 = [Paragraph(t, H) for t in ('N°', 'Producto', 'Cant.')] + [x for p in r['provs'] for x in (Paragraph(e(p['nombre'][:60]), H), '')] + [Paragraph('Se elige', H)]
    cab2 = ['', '', ''] + [x for _ in r['provs'] for x in (Paragraph('<b>P. unit.</b>', C_), Paragraph('<b>Total</b>', C_))] + ['']
    filas, estilo = [cab1, cab2], [('GRID', (0, 0), (-1, -1), 0.4, linea), ('BACKGROUND', (0, 0), (-1, 0), azul), ('BACKGROUND', (0, 1), (-1, 1), gris), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                   ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (1, 1)), ('SPAN', (2, 0), (2, 1)), ('SPAN', (-1, 0), (-1, 1)), ('BACKGROUND', (0, 0), (2, 1), azul), ('BACKGROUND', (-1, 0), (-1, 1), azul),
                                   ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3), ('TOPPADDING', (0, 0), (-1, -1), 2.2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2.6)]
    for n in range(np_):
        estilo.append(('SPAN', (3 + n * 2, 0), (4 + n * 2, 0)))
    for x in r['filas']:
        y = len(filas)
        nota = '<br/>'.join(e(t) for t in ([CMPQ_ESTADO_TXT[x['estado']]] if x['estado'] == 'EXCLUIDA' else []) + (x['difs'] if len(x['ofertas']) > 1 else []))
        fila = [Paragraph(str(x['n']), C_), Paragraph(f"<b>{e(x['descripcion'])}</b>" + (f"<br/><font size='{chico - 1}' color='#92400e'>{nota}</font>" if nota else ''), N), Paragraph(f"{_cant_txt(x['cantidad'])}<br/>{e(x['um'])}", C_)]
        for n, p in enumerate(r['provs']):
            o = x['ofertas'].get(p['prov'].id)
            if not o or o['precio'] is None:
                fila += [Paragraph(f"<font color='#94a3b8'>{'no comparable' if o else 'no cotiza'}</font>", C_), '']
                estilo.append(('SPAN', (3 + n * 2, y), (4 + n * 2, y)))
                continue
            pct = f"<br/><font size='{chico - 1}' color='#b91c1c'>+{o['pct']:g}%</font>" if o.get('pct') else ''
            kg = f"<br/><font size='{chico - 1}' color='#475569'>{o['por_kg']:,.3f}/kg</font>" if o['por_kg'] else ''
            fila += [Paragraph(f"<b>{_cmpq_px(o['precio'])}</b>{kg}", R_), Paragraph(f"{o['total']:,.2f}{pct}", R_)]
            if x['estado'] in ('OK', 'REVISAR') and x['peor']:
                fondo = (ambar if x['revisar'] else verde) if o is x['mejor'] else (rojo if o is x['peor'] and not x['revisar'] else None)
                if fondo:
                    estilo.append(('BACKGROUND', (3 + n * 2, y), (4 + n * 2, y), fondo))
        fila.append(Paragraph(f"<b>{e(_cmpq_decision_txt(x))}</b>" + (f"<br/>{x['elegido']['total']:,.2f}" if x['elegido'] else ''), C_))
        filas.append(fila)
    y = len(filas)
    filas.append(['', Paragraph('<b>Total de lo que cotiza</b>', N), ''] + [z for p in r['provs'] for z in (Paragraph(f"{p['cotiza']} de {r['n']} ítems", C_), Paragraph(f"<b>{p['total']:,.2f}</b>", R_))]
                 + [Paragraph(f"<b>{s} {r['total_elegido']:,.2f}</b>", C_)])
    estilo.append(('BACKGROUND', (0, y), (-1, y), gris))
    w_p = min(130, (ancho - 20 - 190 - 40 - 84) / max(np_, 1))
    w_desc = ancho - 20 - 40 - 84 - w_p * np_
    partes.append(Table(filas, colWidths=[20, w_desc, 40] + [w_p * 0.48, w_p * 0.52] * np_ + [84], repeatRows=2, style=TableStyle(estilo)))
    partes.append(Spacer(1, 8))
    # --- condiciones de cada proveedor
    f_txt = lambda v: v.strftime('%d/%m/%Y') if v else '-'
    cond = [[Paragraph('Condiciones', H)] + [Paragraph(e(p['corto'][:40]), H) for p in r['provs']]]
    for t, fn in (('Cotización y fecha', lambda p: f"{p['prov'].numero or 'sin número'} · {f_txt(p['prov'].fecha)}"), ('Válida hasta', lambda p: f_txt(p['prov'].valido_hasta)),
                  ('Moneda original', lambda p: MONEDAS_OC[p['prov'].moneda or 'PEN']['nombre'] + (' (con IGV)' if p['prov'].incluye_igv else ' (sin IGV)')),
                  ('Pago', lambda p: p['prov'].condicion_pago), ('Entrega', lambda p: p['prov'].entrega),
                  ('Se le compra', lambda p: f"{p['n_elegidos']} {'ítem' if p['n_elegidos'] == 1 else 'ítems'}: {s} {p['total_elegido']:,.2f} + IGV" if p['n_elegidos'] else 'Nada'),
                  ('Por revisar', lambda p: '; '.join(z for tp, z in p['avisos'] if tp == 'alerta'))):
        if any(fn(p) for p in r['provs']):
            cond.append([Paragraph(f'<b>{t}</b>', N)] + [Paragraph(e(fn(p)), N) for p in r['provs']])
    partes.append(KeepTogether([Table(cond, colWidths=[90] + [(ancho - 90) / max(np_, 1)] * np_, style=TableStyle([('GRID', (0, 0), (-1, -1), 0.4, linea), ('BACKGROUND', (0, 0), (-1, 0), azul), ('BACKGROUND', (0, 1), (0, -1), gris),
                                                                                                         ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2.6)]))]))
    firma = Table([[Paragraph('_' * 34 + '<br/>Elaborado por Logística', C_), Paragraph('_' * 34 + '<br/>V°B° Gerencia', C_)]], colWidths=[ancho / 2] * 2)
    partes.append(KeepTogether([Spacer(1, 22), firma]))

    def pie(canv, d_):
        canv.saveState()
        canv.setFont('Helvetica', 7)
        canv.setFillColor(colors.HexColor('#64748b'))
        canv.drawString(24, 16, f"{_cmpq_codigo(c)} · generado el {hora_peru().strftime('%d/%m/%Y %H:%M')} por {session.get('nombre', '')}")
        canv.drawRightString(landscape(A4)[0] - 24, 16, f'Página {d_.page}')
        canv.restoreState()
    doc.build(partes, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()
