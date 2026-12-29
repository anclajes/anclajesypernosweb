# =====================================================================================
# v43 · VERIFICACIÓN POR BULTO (ver MAPA.md, "## Verificación por bulto")
# Conteo DIRECTO de un almacén abierto (paletas y bultos sueltos, p. ej. ALMACÉN 2): quien verifica busca el producto,
# ve lo que dice el sistema en Anclajes y en Import Bolts (stock, ubicación, última auditoría, lo ya verificado y los
# productos parecidos), cuenta (cajas × piezas + sueltas) y pega una ETIQUETA adhesiva A4 con número único V-00001 y QR.
# El packing list es OPCIONAL (referencia + cantidad esperada, y los PDF adjuntos a la verificación para consultarlos).
# NO cambia el stock: las diferencias se ven en el Resumen por producto y las corrige Gerencia con lo de siempre.
# Usan: Auditor de stock, Almacén y Gerencia (admin). Crean / cierran verificaciones: Almacén y Gerencia.
# Este archivo NO se importa: app.py lo carga con exec (MODULOS_EN_ARCHIVOS) y comparte sus nombres.
# =====================================================================================
import difflib
import unicodedata
from models import VerifCampana, VerifBulto, VerifFoto, VerifDoc, VerifImportacion, VerifCambio, VerifHoja, VerifFotoHuella, Proveedor

VERIF_ROLES = ('admin', 'almacen', 'auditor_stock')            # verifican
VERIF_ROLES_GESTION = ('admin', 'almacen')                      # crean / cierran verificaciones, anulan cualquier bulto
VERIF_ROLES_VER = VERIF_ROLES + ('logistica', 'administracion')  # pueden abrir la ficha de un bulto (QR de la etiqueta)
VERIF_EMPRESAS = {'ANCLAJES': 'Anclajes', 'IMPORTBOLTS': 'Import Bolts', 'NINGUNO': 'No registrado'}
VERIF_ETIQUETA_EMPRESA = {'ANCLAJES': 'ANCLAJES', 'IMPORTBOLTS': 'IMPORT BOLTS', 'NINGUNO': 'NO REGISTRADO'}
VERIF_MAX_FOTOS = 3
VERIF_MAX_ETIQUETAS = 300
VERIF_DOC_EXT = {'pdf': 'application/pdf', 'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                 'xls': 'application/vnd.ms-excel', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
                 'webp': 'image/webp'}

NOMBRES_PAGINA.update({
    'verif_lista': ('Auditoría', 'Verificación por bulto'),
    'verif_campana': ('Auditoría', 'Verificación (bultos)'),
    'verif_bulto_nuevo': ('Auditoría', 'Verificar bulto'),
    'verif_bulto_editar': ('Auditoría', 'Editar bulto verificado'),
    'verif_bulto': ('Auditoría', 'Bulto verificado'),
    'verif_resumen': ('Auditoría', 'Verificación: resumen por producto'),
})

_verif_listo = False


VERIF_EMPRESAS_PROPIAS = ('ANCLAJES Y PERNOS', 'ANCLAJES & PERNOS', 'IMPORT BOLTS', 'IMPORTBOLTS', 'ARGENTINA BOLTS')


def _verif_leer_titulo(titulo):
    """Saca de un nombre como "ANCLAJES Y PERNOS -NINGBO GANGTONG ZHELI -20-03-2026 Nº20" el proveedor, la fecha y el Nº.
    Es solo una sugerencia: los datos se pueden corregir a mano."""
    from datetime import date as _date
    t = ' '.join((titulo or '').split())
    res = {'proveedor': None, 'fecha': None, 'numero': None}
    m = re.search(r'\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})\b', t)
    if m:
        d, mth, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            res['fecha'] = _date(y, mth, d)
        except ValueError:
            pass
    n = re.search(r'N\s*[º°o.]?\s*[º°]?\s*(\d+[A-Z0-9-]*)\s*$', t, re.I) or re.search(r'\bN\s*[º°]\s*(\d+[A-Z0-9-]*)', t, re.I)
    if n:
        res['numero'] = n.group(1)
    partes = [x.strip(' -') for x in re.split(r'\s+-\s*|\s*-\s+|·|\|', t)]
    if len(partes) > 1:
        for parte in partes:
            parte = re.sub(r'\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b|\bN\s*[º°o.]?\s*[º°]?\s*\d+\S*$|\bOC\s*\S*\d\S*', '', parte, flags=re.I)
            parte = re.sub(r'^(PL|PACKING(\s+LIST)?)\b\s*', '', parte.strip(), flags=re.I).strip(' -.,')
            if len(parte) < 3 or parte.upper() in VERIF_EMPRESAS_PROPIAS or not re.search(r'[A-Za-z]{3}', parte):
                continue
            res['proveedor'] = parte.upper()[:200]
            break
    return res


def _verif_doc_completar(d):
    """Llena lo que falte (proveedor / fecha / Nº) leyendo el nombre del packing list."""
    x = _verif_leer_titulo(d.titulo)
    if not d.proveedor and x['proveedor']:
        d.proveedor = x['proveedor']
    if not d.fecha_llegada and x['fecha']:
        d.fecha_llegada = x['fecha']
    if not d.numero_importacion and x['numero']:
        d.numero_importacion = x['numero']


def _verif_doc_datos_form(d, form):
    """Toma proveedor / fecha de llegada / Nº del formulario (vacíos = se sugieren del nombre)."""
    from datetime import datetime as _dt
    d.proveedor = ' '.join((form.get('proveedor') or '').split()).upper()[:200] or None
    d.numero_importacion = ' '.join((form.get('numero_importacion') or '').split()).upper().lstrip('Nº°').strip()[:50] or None
    f = (form.get('fecha_llegada') or '').strip()
    try:
        d.fecha_llegada = _dt.strptime(f, '%Y-%m-%d').date() if f else None
    except ValueError:
        d.fecha_llegada = None
    if form.get('sugerir', '1') == '1':
        _verif_doc_completar(d)


def _verif_proveedores_imp():
    """Sugerencias para el campo Proveedor: los ya usados en packing lists + los proveedores INTERNACIONALES."""
    nombres = set()
    try:
        nombres |= {x for (x,) in db.session.query(VerifDoc.proveedor).filter(VerifDoc.proveedor.isnot(None)).distinct()}
        nombres |= {(x or '').upper() for (x,) in db.session.query(Proveedor.razon_social)
                    .filter(Proveedor.tipo_proveedor == 'INTERNACIONAL').all()}
    except Exception:
        db.session.rollback()
    return sorted(n for n in nombres if n)


VERIF_ESTADOS_PALETA = {'SELLADA': 'Sellada', 'ABIERTA': 'Abierta', 'FONDO': 'Fondo / restos'}


def _verif_num_paleta(txt):
    """'#7', 'paleta 7', ' 7# ' → '7'. Admite letras ('7A')."""
    t = re.sub(r'(?i)\bpaleta\b|N[º°o]\.?', ' ', str(txt or '')).replace('#', ' ')
    t = ' '.join(t.split()).upper()
    return t[:20]


def _verif_separar_paleta(texto):
    """Separa lo que antes se escribía todo junto: '#4 #5 (ambos salieron)' → ('4', ['5'], None, 'ambos salieron');
    '#2 #3(sellado)' → ('2', ['3'], 'SELLADA', None); '#8 (abierto)' → ('8', [], 'ABIERTA', None).
    Si no hay ningún número, devuelve (None, ...) y no se toca."""
    t = ' '.join(str(texto or '').split())
    notas = re.findall(r'\(([^)]*)\)', t)
    fuera = re.sub(r'\([^)]*\)', ' ', t)
    nums = []
    for n in re.findall(r'\d+[A-Z]?\b', fuera.upper()):
        if n not in nums:
            nums.append(n)
    if not nums:
        return None, [], None, None
    estado = None
    resto = []
    for x in notas + [re.sub(r'#?\s*\d+[A-Za-z]?\b|#|\bpaletas?\b', ' ', fuera, flags=re.I)]:
        x = ' '.join(x.split()).strip(' ,;-')
        if not x:
            continue
        if re.fullmatch(r'(?i)sellad[ao]s?', x):
            estado = 'SELLADA'
        elif re.fullmatch(r'(?i)abiert[ao]s?', x):
            estado = 'ABIERTA'
        elif re.fullmatch(r'(?i)(fondo|restos?)', x):
            estado = 'FONDO'
        else:
            resto.append(x)
    return nums[0], nums[1:], estado, ('; '.join(resto)[:200] or None)


def _verif_en_paleta(b, num):
    return num in b.paletas


def _verif_bultos_paleta(cid, num, doc_id, excluir=None):
    """Bultos vigentes de la verificación que están en la paleta N° num DEL MISMO PACKING LIST / PICKING (doc_id; None =
    sin packing). v43.13: el N° se repite entre embarques (la #3 de HEBEI no es la #3 de la Importación Nº 20), así que la
    paleta física es N° + packing list. Incluye los lotes que la cubren."""
    num = _verif_num_paleta(num)
    if not num:
        return []
    q = VerifBulto.query.filter(VerifBulto.campana_id == cid, VerifBulto.anulado.is_(False), VerifBulto.tipo == 'PALETA')
    q = q.filter(VerifBulto.packing_doc_id.is_(None) if not doc_id else VerifBulto.packing_doc_id == doc_id)
    return [x for x in q.order_by(VerifBulto.id).all() if num in x.paletas and x.id != excluir]


def verif_doc_corto(d):
    return _verif_doc_corto(d)


def _verif_doc_corto(d):
    """'Imp. Nº 20 · NINGBO GANGTONG ZHELI' / 'HEBEI CHENGYI · llegó 16/12/2026' / 'sin packing list'."""
    if not d:
        return 'sin packing list'
    partes = [('Imp. Nº ' + d.numero_importacion) if d.numero_importacion else None, d.proveedor,
              None if d.numero_importacion else (('llegó ' + d.fecha_llegada.strftime('%d/%m/%Y')) if d.fecha_llegada else None)]
    partes = [p for p in partes if p]
    return ' · '.join(partes) if partes else (d.titulo or d.nombre or f'packing #{d.id}')


def _asegurar_verif():
    """Crea las tablas del módulo si faltan (una sola vez). No toca ninguna tabla existente."""
    global _verif_listo
    if _verif_listo:
        return True
    try:
        for modelo in (VerifCampana, VerifBulto, VerifFoto, VerifDoc, VerifImportacion, VerifCambio, VerifHoja, VerifFotoHuella):
            modelo.__table__.create(bind=db.engine, checkfirst=True)
        # v43.1: packing list con nombre y relacionado a cada bulto
        _agregar_columnas_si_faltan('verif_doc', [('titulo', 'VARCHAR(150)')])
        _agregar_columnas_si_faltan('verif_bulto', [('packing_doc_id', 'INTEGER')])
        # v43.2: enviar a Revisión de Conteos / aplicar al inventario
        _agregar_columnas_si_faltan('verif_campana', [('periodo_id', 'INTEGER')])
        _agregar_columnas_si_faltan('verif_bulto', [('registro_auditoria_id', 'INTEGER')])
        _agregar_columnas_si_faltan('verif_bulto', [('es_importacion', 'BOOLEAN')])     # v43.6
        # v43.12: la paleta en datos separados; al crearse se separa lo ya escrito ("#2 #3(sellado)" → 2, lote 3, sellada)
        from sqlalchemy import inspect as _sa_insp2
        paleta_nueva = 'estado_paleta' not in {c['name'] for c in _sa_insp2(db.engine).get_columns('verif_bulto')}
        _agregar_columnas_si_faltan('verif_bulto', [('lote_con', 'VARCHAR(60)'), ('estado_paleta', 'VARCHAR(12)'),
                                                    ('nota_paleta', 'VARCHAR(200)')])
        if paleta_nueva:
            for b in VerifBulto.query.filter(VerifBulto.tipo == 'PALETA').all():
                antes = b.ref_bulto or ''
                num, lote, estado, nota = _verif_separar_paleta(antes)
                if num and (num != antes.strip() or lote or estado or nota):
                    b.ref_bulto, b.lote_con, b.estado_paleta, b.nota_paleta = num, ','.join(lote) or None, estado, nota
                    b.anotar('Sistema', 'PALETA SEPARADA', f"«{antes}» → paleta {b.paleta_txt}"
                                                           f"{(' · ' + b.estado_paleta_txt) if estado else ''}{(' · ' + nota) if nota else ''}")
            db.session.commit()
        # v43.10: proveedor, fecha de llegada y Nº de importación del packing list (al crearse se llenan leyendo el nombre)
        from sqlalchemy import inspect as _sa_inspect
        nuevas = 'numero_importacion' not in {c['name'] for c in _sa_inspect(db.engine).get_columns('verif_doc')}
        _agregar_columnas_si_faltan('verif_doc', [('proveedor', 'VARCHAR(200)'), ('fecha_llegada', 'DATE'),
                                                  ('numero_importacion', 'VARCHAR(50)')])
        if nuevas:
            for d in VerifDoc.query.all():
                _verif_doc_completar(d)
            db.session.commit()
        _verif_listo = True
    except Exception as e:
        db.session.rollback()
        print(f"Aviso: no se pudo preparar el módulo de Verificación por bulto: {e}")
    return _verif_listo


with app.app_context():
    _asegurar_verif()


# ------------------------------------------------ utilidades ------------------------------------------------
def _verif_importados():
    """{'ANCLAJES': {ids}, 'IMPORTBOLTS': {ids}} marcados como IMPORTACIÓN (se lee una vez por página)."""
    if 'verif_importados' not in g:
        res = {'ANCLAJES': set(), 'IMPORTBOLTS': set()}
        try:
            if _asegurar_verif():
                for emp, pid in db.session.query(VerifImportacion.empresa, VerifImportacion.product_id).all():
                    res.setdefault(emp, set()).add(pid)
        except Exception:
            db.session.rollback()
        g.verif_importados = res
    return g.verif_importados


def es_importacion(origen, pid):
    """Para los inventarios: ¿el producto está marcado como IMPORTACIÓN? (origen ANCLAJES / IMPORTBOLTS)."""
    try:
        return int(pid) in _verif_importados().get('IMPORTBOLTS' if str(origen).upper() == 'IMPORTBOLTS' else 'ANCLAJES', set())
    except (TypeError, ValueError):
        return False


app.add_template_global(es_importacion, 'es_importacion')


def _verif_marcar_importacion(empresa, prod, marcar, bulto=None):
    """Pone o quita la marca IMPORTACIÓN del producto. Devuelve True si cambió algo."""
    fila = VerifImportacion.query.filter_by(empresa=empresa, product_id=prod.id).first()
    if marcar and not fila:
        db.session.add(VerifImportacion(empresa=empresa, product_id=prod.id, sku=prod.sku, bulto_id=bulto.id if bulto else None,
                                        marcado_por_id=session.get('user_id')))
        registrar_log(f"Marcó {prod.sku} como IMPORTACIÓN en {VERIF_EMPRESAS[empresa]}"
                      + (f" (bulto {bulto.numero})" if bulto else ''), 'bi-box-seam', 'text-primary')
    elif not marcar and fila:
        db.session.delete(fila)
        registrar_log(f"Quitó la marca IMPORTACIÓN de {prod.sku} en {VERIF_EMPRESAS[empresa]}"
                      + (f" (bulto {bulto.numero})" if bulto else ''), 'bi-box-seam', 'text-secondary')
    else:
        return False
    g.pop('verif_importados', None)
    return True


def _verif_rol():
    return session.get('role')


def _verif_puede(roles=VERIF_ROLES):
    return bool(session.get('user_id')) and _verif_rol() in roles


def _verif_denegado():
    if not session.get('user_id'):
        return redirect(url_for('login'))
    if _quiere_json():
        return {'ok': False, 'msg': 'No autorizado'}, 403
    return "Acceso denegado", 403


def _verif_norm(texto):
    """Mayúsculas, sin tildes y con espacios simples (para comparar textos escritos a mano)."""
    t = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode('ascii')
    return ' '.join(t.upper().split())


def _verif_int(valor, defecto=0):
    try:
        v = int(str(valor).replace(',', '').strip())
        return v
    except (TypeError, ValueError):
        return defecto


def _verif_modelo(empresa):
    return ProductImportBolts if empresa == 'IMPORTBOLTS' else Product


def _verif_producto(empresa, pid):
    if empresa not in ('ANCLAJES', 'IMPORTBOLTS') or not pid:
        return None
    return _verif_modelo(empresa).query.get(pid)


def _verif_q_productos(empresa):
    M = _verif_modelo(empresa)
    q = M.query.filter(M.activo.is_(True))
    if empresa == 'ANCLAJES':
        q = q.filter(Product.es_shadow_importbolts.isnot(True))
    return q


def _verif_otro(empresa, sku):
    """El mismo código en la OTRA empresa (o None)."""
    if not sku or empresa not in ('ANCLAJES', 'IMPORTBOLTS'):
        return None
    otra = 'IMPORTBOLTS' if empresa == 'ANCLAJES' else 'ANCLAJES'
    M = _verif_modelo(otra)
    return _verif_q_productos(otra).filter(func.upper(M.sku) == sku.upper()).first()


def _verif_ubic(p):
    return ' '.join((getattr(p, 'ubicacion', '') or '').split())


def _verif_prod_dict(p, empresa):
    if not p:
        return None
    return {'empresa': empresa, 'empresa_txt': VERIF_EMPRESAS.get(empresa, empresa), 'id': p.id, 'sku': p.sku,
            'nombre': p.nombre, 'familia': p.categoria or '', 'calidad': p.calidad or '', 'stock': p.stock_actual or 0,
            'ubicacion': _verif_ubic(p), 'estado': _verif_estado(p.estado), 'activo': bool(p.activo),
            'importacion': es_importacion(empresa, p.id)}


def _verif_estado(valor):
    """Estado del producto (OXIDADO, RETOCAR...); vacío = buen estado. Igual que el resto del sistema."""
    if '_normalizar_estado_producto' in globals():
        return _normalizar_estado_producto(valor)
    v = ' '.join((valor or '').split()).upper()
    return '' if v in ('', 'OK', 'BUEN ESTADO (OK)') else v


def _verif_estados_productos():
    """Estados que tienen hoy los productos activos de las dos empresas (para el filtro del paso 2)."""
    est = set()
    for emp in ('ANCLAJES', 'IMPORTBOLTS'):
        M = _verif_modelo(emp)
        for (v,) in db.session.query(M.estado).filter(M.activo.is_(True)).distinct().all():
            e = _verif_estado(v)
            if e:
                est.add(e)
    return sorted(est)


def _verif_usuario_nombre(u):
    return (u.nombre_completo or u.username) if u else '-'


def _verif_patron_almacen(almacen):
    """Regex para encontrar el almacén dentro de una ubicación escrita a mano ('Almacén 2 - fila B' → ALMACEN 2)."""
    tokens = _verif_norm(almacen).split()
    if not tokens:
        return None
    return re.compile(r'\b' + r'\s*'.join(re.escape(t) for t in tokens) + r'\b')


def _verif_campana_o_404(cid):
    _asegurar_verif()
    return VerifCampana.query.get_or_404(cid)


def _verif_puede_editar(b):
    """El que lo verificó o Almacén / Gerencia, y solo con la verificación abierta y el bulto vigente."""
    if b.anulado or not b.campana.abierta:
        return False
    return _verif_rol() in VERIF_ROLES_GESTION or (b.verificado_por_id == session.get('user_id') and _verif_rol() in VERIF_ROLES)


def _verif_tokens(nombre):
    """Palabras de una descripción (sin tildes, en mayúsculas): 'TUERCA', '2H', '1', '1/4"-8', 'GALV.', '(OXIDADO)'..."""
    return [t.strip('()[],;') for t in _verif_norm(nombre).split() if t.strip('()[],;')]


def _verif_diferencia(nombre_a, nombre_b):
    """Palabras que tiene A y no B, y las que tiene B y no A (para avisar qué distingue a dos productos parecidos)."""
    ta, tb = _verif_tokens(nombre_a), _verif_tokens(nombre_b)
    sa, sb = set(ta), set(tb)
    return [t for t in ta if t not in sb], [t for t in tb if t not in sa]


VERIF_UMBRAL_PARECIDO = 0.85


def _verif_marcar_parecidos(resultados):
    """A cada resultado le agrega 'parecidos': otros resultados de la MISMA familia con descripción casi igual (misma medida
    con un estado agregado en la descripción, otra rosca, otro acabado...) y en qué se diferencian."""
    norm = [' '.join(_verif_tokens(r['nombre'])) for r in resultados]
    for i, r in enumerate(resultados):
        par = []
        for j, o in enumerate(resultados):
            if i == j or o['sku'].upper() == r['sku'].upper() or r['familia'].upper() != o['familia'].upper():
                continue
            ratio = difflib.SequenceMatcher(None, norm[i], norm[j]).ratio()
            if ratio < VERIF_UMBRAL_PARECIDO:
                continue
            propio, otro = _verif_diferencia(r['nombre'], o['nombre'])
            par.append({'empresa': o['empresa'], 'id': o['id'], 'sku': o['sku'], 'propio': propio, 'otro': otro,
                        'estado': o['estado'], 'calidad': o['calidad'], 'ratio': round(ratio, 2)})
        par.sort(key=lambda x: -x['ratio'])
        unicos = {}
        for x in par:                     # el mismo código en las dos empresas cuenta una vez
            if x['sku'].upper() in unicos:
                unicos[x['sku'].upper()]['empresas'].append(x['empresa'])
            else:
                x['empresas'] = [x['empresa']]
                unicos[x['sku'].upper()] = x
        r['parecidos'] = list(unicos.values())[:4]
    return resultados


def _verif_familias():
    """{familia: [calidades]} de los productos activos de las DOS empresas (para los filtros del paso 2)."""
    mapa = {}
    for emp in ('ANCLAJES', 'IMPORTBOLTS'):
        M = _verif_modelo(emp)
        q = db.session.query(M.categoria, M.calidad).filter(M.activo.is_(True))
        if emp == 'ANCLAJES':
            q = q.filter(Product.es_shadow_importbolts.isnot(True))
        for fam, cal in q.distinct().all():
            fam = ' '.join((fam or '').split())
            if not fam:
                continue
            cals = mapa.setdefault(fam, set())
            if (cal or '').strip():
                cals.add(' '.join(cal.split()))
    return {f: sorted(c) for f, c in sorted(mapa.items(), key=lambda t: t[0].upper())}


def _verif_relacionados(p, empresa, limite=8):
    """Productos parecidos de la misma familia (otro acabado, otra rosca, otro largo, con estado) en las dos empresas,
    con las palabras que los diferencian del elegido."""
    if not p or not p.categoria:
        return []
    base = ' '.join(_verif_tokens(p.nombre))
    candidatos = []
    for emp in ('ANCLAJES', 'IMPORTBOLTS'):
        M = _verif_modelo(emp)
        for x in _verif_q_productos(emp).filter(M.categoria == p.categoria).limit(800).all():
            if (x.sku or '').upper() == (p.sku or '').upper():
                continue
            r = difflib.SequenceMatcher(None, base, ' '.join(_verif_tokens(x.nombre))).ratio()
            if r >= 0.72:
                candidatos.append((r, emp, x))
    candidatos.sort(key=lambda t: -t[0])
    vistos, salida = set(), []
    for r, emp, x in candidatos:
        clave = (emp, x.id)
        if clave in vistos:
            continue
        vistos.add(clave)
        ya_esta = next((s_ for s_ in salida if s_['sku'].upper() == (x.sku or '').upper()), None)
        if ya_esta:                       # mismo código en la otra empresa: va en la misma tarjeta
            ya_esta['empresas'].append({'empresa': emp, 'id': x.id, 'stock': x.stock_actual or 0})
            continue
        d = _verif_prod_dict(x, emp)
        d['propio'], d['otro'] = _verif_diferencia(p.nombre, x.nombre)   # propio = lo que tiene el ELEGIDO y este no
        d['muy_parecido'] = r >= VERIF_UMBRAL_PARECIDO
        d['empresas'] = [{'empresa': emp, 'id': x.id, 'stock': x.stock_actual or 0}]
        salida.append(d)
    return salida[:limite]


def _verif_ya_verificado(campana_id, empresa, pid, excluir_id=None):
    if not campana_id or empresa not in ('ANCLAJES', 'IMPORTBOLTS') or not pid:
        return []
    campo = VerifBulto.product_importbolts_id if empresa == 'IMPORTBOLTS' else VerifBulto.product_id
    q = VerifBulto.query.filter(VerifBulto.campana_id == campana_id, VerifBulto.empresa == empresa, campo == pid,
                                VerifBulto.anulado.is_(False))
    if excluir_id:
        q = q.filter(VerifBulto.id != excluir_id)
    return q.order_by(VerifBulto.id).all()


def _verif_bulto_mini(b):
    return {'id': b.id, 'numero': b.numero, 'tipo': b.tipo, 'ref': b.paleta_txt or '', 'cantidad': b.cantidad_total,
            'detalle': b.detalle_conteo, 'ubicacion': b.ubicacion or '', 'fecha': b.fecha.strftime('%d/%m/%Y %H:%M') if b.fecha else '',
            'por': _verif_usuario_nombre(b.verificado_por), 'url': url_for('verif_bulto', bid=b.id)}


def _verif_ficha(empresa, pid, campana_id=None, excluir_id=None):
    """Todo lo que el sistema sabe del producto elegido (para verlo mientras se cuenta)."""
    p = _verif_producto(empresa, pid)
    if not p:
        return None
    otro = _verif_otro(empresa, p.sku)
    otra_emp = 'IMPORTBOLTS' if empresa == 'ANCLAJES' else 'ANCLAJES'
    auditorias = {}
    try:
        ult = _ultimas_auditorias_aplicadas([p.sku]).get((p.sku or '').upper())
        for origen, (reg, fecha) in (ult['por_origen'].items() if ult else []):
            a = _auditoria_para_etiqueta(reg, fecha)
            auditorias[origen] = f"{a['fecha']} · {a['auditor']} · {a['periodo']}"
    except Exception:
        app.logger.exception("Verificación: no se pudo leer la última auditoría de %s", p.sku)
    ya = _verif_ya_verificado(campana_id, empresa, p.id, excluir_id)
    return {
        'prod': _verif_prod_dict(p, empresa),
        'otra': _verif_prod_dict(otro, otra_emp),
        'otra_empresa_txt': VERIF_EMPRESAS[otra_emp],
        'auditoria': auditorias,
        'ya_verificado': [_verif_bulto_mini(b) for b in ya],
        'ya_total': sum(b.cantidad_total or 0 for b in ya),
        'relacionados': _verif_relacionados(p, empresa),
        'url_info': url_for('producto_info', sku=p.sku) if 'producto_info' in app.view_functions else '',
    }


def _verif_estados_fisicos():
    try:
        vals = CatalogoValor.query.filter_by(tipo='ESTADO_FISICO', activo=True).all()
        return sorted({v.valor for v in vals})
    except Exception:
        return []


# ------------------------------------------------ verificaciones (campañas) ------------------------------------------------
@app.route('/verificacion')
def verif_lista():
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    campanas = VerifCampana.query.order_by(VerifCampana.estado.asc(), VerifCampana.fecha_creacion.desc()).all()
    conteos = dict(db.session.query(VerifBulto.campana_id, func.count(VerifBulto.id))
                   .filter(VerifBulto.anulado.is_(False)).group_by(VerifBulto.campana_id).all())
    piezas = dict(db.session.query(VerifBulto.campana_id, func.sum(VerifBulto.cantidad_total))
                  .filter(VerifBulto.anulado.is_(False)).group_by(VerifBulto.campana_id).all())
    return render_template('verif_lista.html', campanas=campanas, conteos=conteos, piezas=piezas,
                           gestion=_verif_rol() in VERIF_ROLES_GESTION)


@app.route('/verificacion/nueva', methods=['POST'])
def verif_nueva():
    if not _verif_puede(VERIF_ROLES_GESTION):
        return _verif_denegado()
    _asegurar_verif()
    nombre = ' '.join((request.form.get('nombre') or '').split())[:150]
    almacen = ' '.join((request.form.get('almacen') or '').split()).upper()[:100] or 'ALMACEN 2'
    if len(nombre) < 3:
        flash('Ponle un nombre a la verificación (por ejemplo "Almacén 2 · diciembre 2026").', 'error')
        return redirect(url_for('verif_lista'))
    c = VerifCampana(nombre=nombre, almacen=almacen, nota=(request.form.get('nota') or '').strip() or None,
                     creado_por_id=session.get('user_id'), estado='ABIERTA')
    db.session.add(c)
    registrar_log(f"Abrió la verificación por bulto «{nombre}» ({almacen})", 'bi-upc-scan', 'text-primary')
    db.session.commit()
    flash(f'Verificación «{nombre}» creada. Ya pueden empezar a verificar bultos.', 'success')
    return redirect(url_for('verif_campana', cid=c.id))


@app.route('/verificacion/<int:cid>/estado', methods=['POST'])
def verif_estado(cid):
    if not _verif_puede(VERIF_ROLES_GESTION):
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    accion = request.form.get('accion')
    if accion == 'cerrar' and c.abierta:
        c.estado, c.cerrado_por_id, c.fecha_cierre = 'CERRADA', session.get('user_id'), hora_peru()
        registrar_log(f"Cerró la verificación por bulto «{c.nombre}»", 'bi-lock', 'text-secondary')
        flash('Verificación cerrada: ya no se pueden agregar ni editar bultos (sí ver, imprimir y exportar).', 'success')
    elif accion == 'reabrir' and not c.abierta:
        c.estado, c.cerrado_por_id, c.fecha_cierre = 'ABIERTA', None, None
        registrar_log(f"Reabrió la verificación por bulto «{c.nombre}»", 'bi-unlock', 'text-primary')
        flash('Verificación reabierta.', 'success')
    elif accion == 'editar':
        nombre = ' '.join((request.form.get('nombre') or '').split())[:150]
        almacen = ' '.join((request.form.get('almacen') or '').split()).upper()[:100]
        if len(nombre) >= 3:
            c.nombre = nombre
        if almacen:
            c.almacen = almacen
        c.nota = (request.form.get('nota') or '').strip() or None
        flash('Datos de la verificación actualizados.', 'success')
    db.session.commit()
    return redirect(url_for('verif_campana', cid=c.id))


def _verif_filtrar(c, args):
    q = VerifBulto.query.filter(VerifBulto.campana_id == c.id)
    if args.get('anulados') != '1':
        q = q.filter(VerifBulto.anulado.is_(False))
    texto = (args.get('q') or '').strip()
    if texto:
        m = re.match(r'^\s*V?-?0*(\d+)\s*$', texto, re.I)
        if m and texto.upper().startswith('V'):
            q = q.filter(VerifBulto.id == int(m.group(1)))
        else:
            filtro = _filtro_busqueda_flexible(texto, VerifBulto.sku, VerifBulto.descripcion, VerifBulto.ref_bulto,
                                               VerifBulto.packing_ref, VerifBulto.ubicacion, VerifBulto.familia,
                                               VerifBulto.calidad)
            docs_ids = [d.id for d in VerifDoc.query.filter(VerifDoc.campana_id == c.id,
                                                            _filtro_busqueda_flexible(texto, VerifDoc.titulo)).all()]
            if docs_ids:
                filtro = or_(filtro, VerifBulto.packing_doc_id.in_(docs_ids))
            if m:
                filtro = or_(filtro, VerifBulto.id == int(m.group(1)))
            q = q.filter(filtro)
    if args.get('empresa') in VERIF_EMPRESAS:
        q = q.filter(VerifBulto.empresa == args['empresa'])
    if args.get('tipo') in ('PALETA', 'SUELTO'):
        q = q.filter(VerifBulto.tipo == args['tipo'])
    if (args.get('por') or '').isdigit():
        q = q.filter(VerifBulto.verificado_por_id == int(args['por']))
    imp = args.get('imp')
    if imp == 'sin':
        q = q.filter(or_(VerifBulto.impresiones.is_(None), VerifBulto.impresiones == 0))
    elif imp == 'si':
        q = q.filter(VerifBulto.impresiones > 0)
    if (args.get('doc') or '').isdigit():
        q = q.filter(VerifBulto.packing_doc_id == int(args['doc']))
    if args.get('dif') == '1':
        q = q.filter(VerifBulto.cantidad_packing.isnot(None), VerifBulto.cantidad_packing != VerifBulto.cantidad_total)
    return q


@app.route('/verificacion/<int:cid>')
def verif_campana(cid):
    if not _verif_puede():
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    vigentes = VerifBulto.query.filter_by(campana_id=c.id, anulado=False).all()
    refs_paleta = {p for b in vigentes if b.tipo == 'PALETA' for p in b.paletas}     # v43.12: cuenta las paletas físicas (lotes incluidos)
    kpi = {
        'bultos': len(vigentes),
        'paletas': len(refs_paleta),
        'paletas_sin_ref': sum(1 for b in vigentes if b.tipo == 'PALETA' and not (b.ref_bulto or '').strip()),
        'sueltos': sum(1 for b in vigentes if b.tipo == 'SUELTO'),
        'piezas': sum(b.cantidad_total or 0 for b in vigentes),
        'anclajes': sum(1 for b in vigentes if b.empresa == 'ANCLAJES'),
        'importbolts': sum(1 for b in vigentes if b.empresa == 'IMPORTBOLTS'),
        'ninguno': sum(1 for b in vigentes if b.empresa == 'NINGUNO'),
        'sin_imprimir': sum(1 for b in vigentes if not b.impresiones),
        'reimprimir': sum(1 for b in vigentes if b.reimprimir),
        'dif_packing': sum(1 for b in vigentes if b.dif_packing not in (None, 0)),
        'anulados': VerifBulto.query.filter_by(campana_id=c.id, anulado=True).count(),
    }
    ids_ver = {b.verificado_por_id for b in vigentes if b.verificado_por_id}
    verificadores = User.query.filter(User.id.in_(ids_ver)).all() if ids_ver else []
    bultos = _verif_filtrar(c, request.args).order_by(VerifBulto.id.desc()).limit(2000).all()
    # v43.15: ¿ya se pasó al inventario? y qué cambió
    _verif_preparar_huellas(c)                                            # v48.1: qué fotos ya están en la galería
    inv = _verif_inv_por_bulto(c, vigentes + [b for b in bultos if b.anulado])
    for k in ('ACTUALIZADO', 'INCOMPLETO', 'REVISION', 'PENDIENTE'):
        kpi['inv_' + k.lower()] = sum(1 for b in vigentes if inv.get(b.id, {}).get('estado') == k)
    if request.args.get('inv') in ('ACTUALIZADO', 'INCOMPLETO', 'REVISION', 'PENDIENTE'):
        bultos = [b for b in bultos if inv.get(b.id, {}).get('estado') == request.args.get('inv')]
    ids_sin_imprimir = [b.id for b in vigentes if not b.impresiones or b.reimprimir]
    return render_template('verif_campana.html', c=c, kpi=kpi, bultos=bultos, verificadores=verificadores,
                           ids_sin_imprimir=ids_sin_imprimir, gestion=_verif_rol() in VERIF_ROLES_GESTION, inv=inv,
                           campos_txt=VERIF_CAMPOS_TXT,
                           args=request.args, empresas=VERIF_EMPRESAS, docs=[d for d in c.docs if d.activo],
                           proveedores_imp=_verif_proveedores_imp(),
                           bultos_por_doc=dict(db.session.query(VerifBulto.packing_doc_id, func.count(VerifBulto.id))
                                               .filter(VerifBulto.campana_id == c.id, VerifBulto.anulado.is_(False),
                                                       VerifBulto.packing_doc_id.isnot(None))
                                               .group_by(VerifBulto.packing_doc_id).all()),
                           puede_editar=_verif_puede_editar, formatos=VERIF_FORMATOS_ETIQUETA)


# ------------------------------------------------ productos: búsqueda y ficha ------------------------------------------------
@app.route('/verificacion/api/buscar')
def verif_api_buscar():
    if not _verif_puede():
        return {'ok': False, 'msg': 'No autorizado'}, 403
    texto = (request.args.get('q') or '').strip()
    familia = ' '.join((request.args.get('familia') or '').split())
    calidad = ' '.join((request.args.get('calidad') or '').split())
    estado = (request.args.get('estado') or '').strip().upper()      # '' = todos, 'OK' = sin estado (buen estado)
    cid = _verif_int(request.args.get('cid'))
    if len(texto) < 2 and not familia and not calidad and not estado:
        return {'ok': True, 'resultados': []}
    tope = 120 if (familia or calidad or estado) else 50
    # estados conocidos (del catálogo y de los productos): para detectar los que se escribieron DENTRO de la descripción
    estados_conocidos = set(_verif_estados_productos()) | {e for e in (_verif_estado(x) for x in _verif_estados_fisicos()) if e}
    patrones_estado = [(e, re.compile(r'(?<![A-Z0-9])' + re.escape(e) + r'(?![A-Z0-9])')) for e in estados_conocidos]
    resultados = []
    for emp in ('ANCLAJES', 'IMPORTBOLTS'):
        M = _verif_modelo(emp)
        q = _verif_q_productos(emp)
        if texto:
            q = q.filter(_filtro_busqueda_flexible(texto, M.sku, M.nombre, M.categoria, M.calidad))
        if familia:
            q = q.filter(func.upper(func.trim(M.categoria)) == familia.upper())
        if calidad:
            q = q.filter(func.upper(func.trim(M.calidad)) == calidad.upper())
        for p in q.order_by(M.sku).limit(tope if not estado else 2000).all():
            d = _verif_prod_dict(p, emp)
            nombre_n = _verif_norm(d['nombre'])
            d['estado_desc'] = [e for e, pat in patrones_estado if e != d['estado'] and pat.search(nombre_n)]
            if estado == 'OK' and (d['estado'] or d['estado_desc']):
                continue
            if estado and estado != 'OK' and d['estado'] != estado and estado not in d['estado_desc']:
                continue
            resultados.append(d)
    # Cuánto ya se verificó de cada uno en esta verificación
    if cid and resultados:
        for emp, campo in (('ANCLAJES', VerifBulto.product_id), ('IMPORTBOLTS', VerifBulto.product_importbolts_id)):
            ids = [r['id'] for r in resultados if r['empresa'] == emp]
            if not ids:
                continue
            filas = (db.session.query(campo, func.count(VerifBulto.id), func.sum(VerifBulto.cantidad_total))
                     .filter(VerifBulto.campana_id == cid, VerifBulto.empresa == emp, VerifBulto.anulado.is_(False),
                             campo.in_(ids)).group_by(campo).all())
            ya = {pid: (n, tot) for pid, n, tot in filas}
            for r in resultados:
                if r['empresa'] == emp and r['id'] in ya:
                    r['ya_bultos'], r['ya_total'] = ya[r['id']][0], int(ya[r['id']][1] or 0)
    codigos = _verif_agrupar_codigos(resultados, cid)
    t = texto.upper()
    # como en todo el sistema: por CÓDIGO (dentro de una familia el código sigue la medida); el código exacto va primero
    codigos.sort(key=lambda r: (0 if t and r['sku'].upper() == t else 1 if t and r['sku'].upper().startswith(t) else 2,
                                r['sku'].upper()))
    total = len(codigos)
    codigos = _verif_marcar_parecidos(codigos[:150])
    return {'ok': True, 'resultados': codigos, 'total': total, 'mas': total > 150,
            'en_anclajes': sum(1 for r in codigos if 'ANCLAJES' in r['empresas']),
            'en_importbolts': sum(1 for r in codigos if 'IMPORTBOLTS' in r['empresas'])}


def _verif_agrupar_codigos(filas, cid=None):
    """UNA fila por código (el código es el mismo en las dos empresas: viene del Maestro), con lo de cada empresa adentro:
    {sku, nombre, familia, calidad, estado, empresa (la preferida), id, empresas: {ANCLAJES: {...}, IMPORTBOLTS: {...}}}.
    Si un código salió solo en una empresa (p. ej. por el filtro), se trae igual lo de la otra."""
    codigos = {}
    for r in filas:
        g_ = codigos.setdefault(r['sku'].upper(), {'sku': r['sku'], 'nombre': r['nombre'], 'familia': r['familia'],
                                                   'calidad': r['calidad'], 'empresas': {}})
        g_['empresas'][r['empresa']] = {k: r.get(k) for k in ('id', 'stock', 'ubicacion', 'estado', 'nombre', 'ya_bultos', 'ya_total', 'importacion')}
        g_.setdefault('estado_desc', set()).update(r.get('estado_desc') or [])
    for emp in ('ANCLAJES', 'IMPORTBOLTS'):
        faltan = [k for k, g_ in codigos.items() if emp not in g_['empresas']]
        if not faltan:
            continue
        M = _verif_modelo(emp)
        for i in range(0, len(faltan), 500):
            for p in _verif_q_productos(emp).filter(func.upper(M.sku).in_(faltan[i:i + 500])).all():
                g_ = codigos.get((p.sku or '').upper())
                if g_ is not None:
                    d = _verif_prod_dict(p, emp)
                    g_['empresas'][emp] = {k: d.get(k) for k in ('id', 'stock', 'ubicacion', 'estado', 'nombre', 'importacion')}
                    if cid:
                        campo = VerifBulto.product_importbolts_id if emp == 'IMPORTBOLTS' else VerifBulto.product_id
                        n, tot = (db.session.query(func.count(VerifBulto.id), func.sum(VerifBulto.cantidad_total))
                                  .filter(VerifBulto.campana_id == cid, VerifBulto.empresa == emp,
                                          VerifBulto.anulado.is_(False), campo == p.id).one())
                        if n:
                            g_['empresas'][emp].update(ya_bultos=n, ya_total=int(tot or 0))
    salida = []
    for g_ in codigos.values():
        pref = 'ANCLAJES' if 'ANCLAJES' in g_['empresas'] else 'IMPORTBOLTS'
        g_['empresa'], g_['id'] = pref, g_['empresas'][pref]['id']
        estados = sorted({e['estado'] for e in g_['empresas'].values() if e.get('estado')})
        g_['estado'] = ' / '.join(estados)
        g_['estado_desc'] = sorted(set(g_.get('estado_desc') or []) - set(estados))
        salida.append(g_)
    return salida


@app.route('/verificacion/api/ficha')
def verif_api_ficha():
    if not _verif_puede():
        return {'ok': False, 'msg': 'No autorizado'}, 403
    ficha = _verif_ficha(request.args.get('emp'), _verif_int(request.args.get('id')),
                         _verif_int(request.args.get('cid')), _verif_int(request.args.get('excluir')) or None)
    if not ficha:
        return {'ok': False, 'msg': 'No se encontró el producto.'}, 404
    return {'ok': True, **ficha}


# ------------------------------------------------ verificar un bulto ------------------------------------------------
def _verif_form_ctx(c, b=None):
    ficha = None
    if b and b.empresa in ('ANCLAJES', 'IMPORTBOLTS'):
        pid = b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id
        ficha = _verif_ficha(b.empresa, pid, c.id, b.id)
    previo = {}
    if not b:
        # "Otro producto en esta misma paleta": vuelve con el mismo tipo, referencia, ubicación y packing
        previo = {k: (request.args.get(k) or '').strip() for k in ('tipo', 'ref', 'ubicacion', 'packing', 'estado')}
        previo['doc'] = _verif_int(request.args.get('doc')) or None
    docs = [d for d in c.docs if d.activo]
    return dict(c=c, b=b, ficha=ficha, previo=previo, estados=_verif_estados_fisicos(), max_fotos=VERIF_MAX_FOTOS,
                estados_paleta=VERIF_ESTADOS_PALETA,
                docs=docs, familias=_verif_familias(),
                estados_prod=sorted(set(_verif_estados_productos()) | {e for e in map(_verif_estado, _verif_estados_fisicos()) if e}))


@app.route('/verificacion/<int:cid>/bulto/nuevo')
def verif_bulto_nuevo(cid):
    if not _verif_puede():
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    if not c.abierta:
        flash('Esta verificación está cerrada.', 'error')
        return redirect(url_for('verif_campana', cid=c.id))
    return render_template('verif_bulto_form.html', **_verif_form_ctx(c))


@app.route('/verificacion/bulto/<int:bid>/editar')
def verif_bulto_editar(bid):
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    b = VerifBulto.query.get_or_404(bid)
    if not _verif_puede_editar(b):
        flash('Este bulto ya no se puede editar (verificación cerrada, bulto anulado o no lo verificaste tú).', 'error')
        return redirect(url_for('verif_bulto', bid=b.id))
    return render_template('verif_bulto_form.html', **_verif_form_ctx(b.campana, b))


def _verif_subir_foto(b, archivo):
    ok, resultado = _validar_archivo_imagen(archivo)
    if not ok:
        return resultado
    try:
        s3_key = f"verificacion/{b.campana_id}/{b.id}/{uuid.uuid4().hex}.{resultado}"
        s3_client.upload_fileobj(archivo, S3_BUCKET_NAME, s3_key, ExtraArgs={'ContentType': archivo.content_type})
        db.session.add(VerifFoto(bulto_id=b.id, s3_key=s3_key, subido_por_id=session.get('user_id')))
        return None
    except Exception as e:
        return f'No se pudo subir "{archivo.filename}": {e}'


@app.route('/verificacion/<int:cid>/bulto/guardar', methods=['POST'])
def verif_bulto_guardar(cid):
    if not _verif_puede():
        return {'ok': False, 'msg': 'No autorizado'}, 403
    c = _verif_campana_o_404(cid)
    if not c.abierta:
        return {'ok': False, 'msg': 'La verificación está cerrada: ya no se pueden registrar bultos.'}
    f = request.form
    bid = _verif_int(f.get('bulto_id'))
    b = None
    if bid:
        b = VerifBulto.query.get(bid)
        if not b or b.campana_id != c.id:
            return {'ok': False, 'msg': 'El bulto no existe.'}
        if not _verif_puede_editar(b):
            return {'ok': False, 'msg': 'Este bulto ya no se puede editar.'}

    tipo = f.get('tipo') if f.get('tipo') in ('PALETA', 'SUELTO') else 'PALETA'
    ref = ' '.join((f.get('ref_bulto') or '').split())[:100]
    lote, estado_pal, nota_pal = [], None, None
    if tipo == 'PALETA':                                                  # v43.12: N° de paleta + lote + estado + nota
        n_, lote_, est_, nota_ = _verif_separar_paleta(ref)      # si escribieron "#4 #5 (sellado)" en el N°, se separa
        ref = n_ or _verif_num_paleta(ref)
        for x in lote_ + re.split(r'[,;/+ ]+|\by\b', (f.get('lote_con') or '').replace('#', ' ')):
            x = _verif_num_paleta(x)
            if x and x != ref and x not in lote:
                lote.append(x)
        estado_pal = f.get('estado_paleta') if f.get('estado_paleta') in VERIF_ESTADOS_PALETA else est_
        nota_pal = ' '.join((f.get('nota_paleta') or '').split())[:200] or nota_
        if not ref:
            return {'ok': False, 'msg': 'Escribe el N° de la paleta (solo el número, por ejemplo 7). '
                                        'Así el sistema junta las medidas de una misma paleta en su hoja A4.'}
    ubic = ' '.join((f.get('ubicacion') or '').split())[:200] or c.almacen
    packing_ref = ' '.join((f.get('packing_ref') or '').split())[:150] or None
    packing_doc = None
    if _verif_int(f.get('packing_doc_id')):
        packing_doc = VerifDoc.query.get(_verif_int(f.get('packing_doc_id')))
        if not packing_doc or packing_doc.campana_id != c.id or not packing_doc.activo:
            return {'ok': False, 'msg': 'El packing list elegido ya no está disponible. Vuelve a elegirlo.'}
    cant_packing = f.get('cantidad_packing')
    cant_packing = _verif_int(cant_packing, None) if (cant_packing or '').strip() else None
    if cant_packing is not None and cant_packing < 0:
        return {'ok': False, 'msg': 'La cantidad según packing no puede ser negativa.'}

    empresa = f.get('empresa')
    errores = []
    prod = None
    descripcion = ''
    if empresa in ('ANCLAJES', 'IMPORTBOLTS'):
        prod = _verif_producto(empresa, _verif_int(f.get('producto_id')))
        if not prod:
            errores.append('Elige el producto.')
    elif empresa == 'NINGUNO':
        descripcion = ' '.join((f.get('descripcion_libre') or '').split())[:500]
        if len(descripcion) < 4:
            errores.append('Describe el material que no está en el sistema (medida, calidad, acabado).')
    else:
        errores.append('Elige el producto o marca "No está en el sistema".')

    cajas = max(_verif_int(f.get('num_cajas')), 0)
    pzas = max(_verif_int(f.get('pzas_por_caja')), 0)
    sueltas = max(_verif_int(f.get('sueltas')), 0)
    if cajas and pzas:
        total = cajas * pzas + sueltas
    else:
        total = max(_verif_int(f.get('cantidad_total')), 0) or sueltas
        if not total and cajas and not pzas:
            errores.append('Indica cuántas piezas trae cada caja (o escribe el total).')
    if total <= 0 and not errores:
        errores.append('La cantidad contada debe ser mayor que cero.')
    if total > 50_000_000:
        errores.append('Revisa la cantidad: es demasiado grande.')

    archivos = [a for a in request.files.getlist('fotos') if a and a.filename]
    ya_fotos = len(b.fotos) if b else 0
    if ya_fotos + len(archivos) > VERIF_MAX_FOTOS:
        errores.append(f'Máximo {VERIF_MAX_FOTOS} fotos por bulto.')
    if errores:
        return {'ok': False, 'msg': ' '.join(errores)}

    nuevo = b is None
    antes, aviso_producto = None, None
    if nuevo:
        b = VerifBulto(campana_id=c.id, verificado_por_id=session.get('user_id'), fecha=hora_peru())
        db.session.add(b)
    else:
        antes = {'producto': f"{b.sku or ''} {b.descripcion or ''}".strip(), 'cantidad': b.cantidad_total,
                 'ref': b.lugar_txt, 'ubicacion': b.ubicacion or '',
                 'packing': f"{b.packing_txt} {b.cantidad_packing if b.cantidad_packing is not None else ''}".strip()}
        era = (b.empresa, b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id, b.sku)

    b.tipo, b.ref_bulto, b.ubicacion = tipo, ref or None, ubic
    b.lote_con, b.estado_paleta, b.nota_paleta = (','.join(lote) or None), estado_pal, nota_pal
    b.packing_ref, b.cantidad_packing = packing_ref, cant_packing
    b.packing_doc_id = packing_doc.id if packing_doc else None
    b.packing_doc = packing_doc
    b.empresa = empresa
    if prod:
        b.product_id = prod.id if empresa == 'ANCLAJES' else None
        b.product_importbolts_id = prod.id if empresa == 'IMPORTBOLTS' else None
        b.sku, b.descripcion, b.familia, b.calidad = prod.sku, prod.nombre, prod.categoria, prod.calidad
        b.stock_sistema, b.ubicacion_sistema = prod.stock_actual, _verif_ubic(prod)[:200] or None
        otro = _verif_otro(empresa, prod.sku)
        b.stock_otra = otro.stock_actual if otro else None
    else:
        b.product_id = b.product_importbolts_id = None
        b.sku, b.descripcion, b.familia, b.calidad = None, descripcion, None, None
        b.stock_sistema = b.stock_otra = b.ubicacion_sistema = None
    b.num_cajas, b.pzas_por_caja, b.sueltas, b.cantidad_total = cajas, pzas, sueltas, total
    b.es_importacion = bool(prod) and f.get('es_importacion') == '1'
    b.estado_fisico = (f.get('estado_fisico') or '').strip()[:100] or None
    b.observaciones = (f.get('observaciones') or '').strip() or None
    usuario = session.get('nombre') or session.get('username')
    db.session.flush()

    if nuevo:
        b.anotar(usuario, 'VERIFICADO', f"{b.cantidad_total:,} pzas · {b.lugar_txt}".strip())
    else:
        despues = {'producto': f"{b.sku or ''} {b.descripcion or ''}".strip(), 'cantidad': b.cantidad_total,
                   'ref': b.lugar_txt, 'ubicacion': b.ubicacion or '',
                   'packing': f"{b.packing_txt} {b.cantidad_packing if b.cantidad_packing is not None else ''}".strip()}
        cambios = [f"{k}: {antes[k]} → {despues[k]}" for k in antes if str(antes[k]) != str(despues[k])]
        b.editado_por_id, b.fecha_edicion = session.get('user_id'), hora_peru()
        b.anotar(usuario, 'EDITADO', '; '.join(cambios) or 'sin cambios en producto, cantidad ni ubicación')
        if era[1] and era[:2] != (empresa, prod.id if prod else None):     # v48.1: otro producto → el conteo de antes no es suyo
            pasado = [x for x in VerifCambio.query.filter_by(campana_id=c.id, empresa=era[0], product_id=era[1]).all()
                      if b.numero in [n.strip() for n in (x.bultos or '').split(',')]]
            if pasado or b.registro_auditoria_id:
                aviso_producto = (f"Ojo: {b.numero} ya se había pasado al inventario como {era[2]}. Ese producto conserva el stock, la "
                                  f"ubicación y las fotos de este bulto: corrígelo a mano, y actualiza el inventario del producto nuevo.")
            b.registro_auditoria_id = None

    if prod and f.get('importacion_campo') == '1':          # el check estaba en pantalla: se aplica al producto
        if _verif_marcar_importacion(empresa, prod, b.es_importacion, b):
            b.anotar(usuario, 'IMPORTACIÓN', ('marcó' if b.es_importacion else 'quitó') + f" la marca IMPORTACIÓN de {prod.sku} en {VERIF_EMPRESAS[empresa]}")

    for a in archivos:
        error = _verif_subir_foto(b, a)
        if error:
            db.session.rollback()
            return {'ok': False, 'msg': error}

    registrar_log(f"{'Verificó' if nuevo else 'Editó'} el bulto {b.numero}: {b.sku or 'NO REGISTRADO'} "
                  f"{b.cantidad_total:,} pzas ({c.nombre})", 'bi-upc-scan', 'text-primary')
    db.session.commit()
    if aviso_producto:
        flash(aviso_producto, 'warning')
    return {'ok': True, 'id': b.id, 'numero': b.numero,
            'url': url_for('verif_bulto', bid=b.id, nuevo=1 if nuevo else None, editado=None if nuevo else 1)}


@app.route('/verificacion/bulto/<int:bid>')
def verif_bulto(bid):
    if not _verif_puede(VERIF_ROLES_VER):
        return _verif_denegado()
    _asegurar_verif()
    b = VerifBulto.query.get_or_404(bid)
    ficha = None
    if b.empresa in ('ANCLAJES', 'IMPORTBOLTS'):
        pid = b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id
        ficha = _verif_ficha(b.empresa, pid, b.campana_id, b.id)
        if ficha is not None and b.fecha:                                  # v43.12: lo que se movió desde el conteo
            try:
                ficha['mov_desde'] = _verif_mov_desde(b.empresa, pid, b.fecha)
            except Exception:
                db.session.rollback()
    # v48.2: un solo botón para pasar TODO al inventario, y qué otros productos de la verificación faltan
    paquete, faltan_otros = None, []
    if not b.anulado and b.producto and _verif_rol() in VERIF_ROLES_GESTION:
        emp_, pid_ = b.empresa, b.producto.id
        paquete = _verif_paquete(b.campana, emp_, b.producto, _verif_bultos_producto(b.campana_id, emp_, pid_))
        db.session.commit()                                                # guarda las huellas de las fotos
        faltan_otros = [k for k, v in _verif_falta_productos().items() if v['falta'] and v['cid'] == b.campana_id and k != (emp_, pid_)]
    misma_paleta = []
    for num in b.paletas:                                                 # v43.12: también los lotes que cubren la paleta
        for x in _verif_bultos_paleta(b.campana_id, num, b.packing_doc_id, excluir=b.id):
            if x not in misma_paleta:
                misma_paleta.append(x)
    de_paleta = {(x.empresa, x.product_importbolts_id if x.empresa == 'IMPORTBOLTS' else x.product_id): x.sku for x in misma_paleta}
    return render_template('verif_bulto.html', paquete=paquete, faltan_otros=len(faltan_otros),
                           faltan_paleta=[de_paleta[k] for k in faltan_otros if k in de_paleta], b=b, c=b.campana, ficha=ficha, misma_paleta=misma_paleta,
                           puede_editar=_verif_puede_editar(b), puede_verificar=_verif_puede(),
                           inv_b=_verif_inv_por_bulto(b.campana, [b]).get(b.id), campos_txt=VERIF_CAMPOS_TXT,
                           pal_otros_picking=_verif_pal_otros_picking(b),
                           gestion=_verif_rol() in VERIF_ROLES_GESTION, formatos=VERIF_FORMATOS_ETIQUETA,
                           empresas=VERIF_EMPRESAS)


@app.route('/verificacion/bulto/<int:bid>/anular', methods=['POST'])
def verif_bulto_anular(bid):
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    b = VerifBulto.query.get_or_404(bid)
    if not _verif_puede_editar(b):
        flash('Este bulto no se puede anular.', 'error')
        return redirect(url_for('verif_bulto', bid=b.id))
    motivo = ' '.join((request.form.get('motivo') or '').split())
    if len(motivo) < 5:
        flash('Escribe el motivo para anular (mínimo 5 letras).', 'error')
        return redirect(url_for('verif_bulto', bid=b.id))
    b.anulado, b.anulado_por_id, b.fecha_anulacion, b.motivo_anulacion = True, session.get('user_id'), hora_peru(), motivo
    b.anotar(session.get('nombre'), 'ANULADO', motivo)
    registrar_log(f"Anuló el bulto verificado {b.numero} ({b.sku or 'NO REGISTRADO'}): {motivo}", 'bi-x-circle', 'text-danger')
    db.session.commit()
    flash(f'Bulto {b.numero} anulado. Retira su etiqueta del bulto.', 'success')
    return redirect(url_for('verif_campana', cid=b.campana_id))


@app.route('/verificacion/bulto/<int:bid>/cantidad', methods=['POST'])
def verif_bulto_cantidad(bid):
    """Corregir SOLO la cantidad de un bulto (recontaron, sacaron o agregaron cajas). Mismo número V-: queda marcado para
    reimprimir su etiqueta y el cambio queda en su historial con el motivo."""
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    b = VerifBulto.query.get_or_404(bid)
    if not _verif_puede_editar(b):
        flash('Este bulto ya no se puede corregir (verificación cerrada, bulto anulado o no lo verificaste tú).', 'error')
        return redirect(url_for('verif_bulto', bid=b.id))
    f = request.form
    motivo = ' '.join((f.get('motivo') or '').split())
    cajas, pzas, sueltas = (max(_verif_int(f.get(k)), 0) for k in ('num_cajas', 'pzas_por_caja', 'sueltas'))
    total = cajas * pzas + sueltas if (cajas and pzas) else (max(_verif_int(f.get('cantidad_total')), 0) or sueltas)
    if len(motivo) < 5:
        flash('Escribe el motivo del cambio (mínimo 5 letras): "se recontó", "salieron 2 cajas"...', 'error')
    elif cajas and not pzas and not _verif_int(f.get('cantidad_total')):
        flash('Indica cuántas piezas trae cada caja, o escribe el total.', 'error')
    elif total <= 0:
        flash('La cantidad debe ser mayor que cero. Si el bulto ya no está, anúlalo.', 'error')
    else:
        antes = f"{b.cantidad_total:,}" + (f" ({b.detalle_conteo})" if b.detalle_conteo else '')
        b.num_cajas, b.pzas_por_caja, b.sueltas, b.cantidad_total = cajas, pzas if cajas else 0, sueltas, total
        despues = f"{b.cantidad_total:,}" + (f" ({b.detalle_conteo})" if b.detalle_conteo else '')
        b.editado_por_id, b.fecha_edicion = session.get('user_id'), hora_peru()
        b.anotar(session.get('nombre'), 'CANTIDAD CORREGIDA', f"{antes} → {despues} · {motivo}")
        registrar_log(f"Corrigió la cantidad del bulto {b.numero}: {antes} → {despues} ({motivo})", 'bi-pencil', 'text-warning')
        db.session.commit()
        return redirect(url_for('verif_bulto', bid=b.id, editado=1))
    return redirect(url_for('verif_bulto', bid=b.id))


@app.route('/verificacion/foto/<int:fid>')
def verif_foto(fid):
    if not _verif_puede(VERIF_ROLES_VER):
        return _verif_denegado()
    _asegurar_verif()
    foto = VerifFoto.query.get_or_404(fid)
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=foto.s3_key)
        ext = foto.s3_key.rsplit('.', 1)[-1].lower()
        return send_file(io.BytesIO(obj['Body'].read()), mimetype=VERIF_DOC_EXT.get(ext, 'application/octet-stream'),
                         as_attachment=request.args.get('download') == '1',
                         download_name=f"bulto_{foto.bulto_id}_foto_{foto.id}.{ext}")
    except Exception as e:
        return f"<h3>No se pudo abrir la foto</h3><p>{html.escape(str(e))}</p>", 404


@app.route('/verificacion/foto/<int:fid>/quitar', methods=['POST'])
def verif_foto_quitar(fid):
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    foto = VerifFoto.query.get_or_404(fid)
    b = foto.bulto
    if not _verif_puede_editar(b):
        if _quiere_json():
            return {'ok': False, 'msg': 'No se puede quitar la foto de este bulto.'}
        flash('No se puede quitar la foto de este bulto.', 'error')
        return redirect(url_for('verif_bulto', bid=b.id))
    try:
        s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=foto.s3_key)
    except Exception:
        app.logger.exception("Verificación: no se pudo borrar la foto %s de S3", foto.s3_key)
    db.session.delete(foto)
    b.anotar(session.get('nombre'), 'FOTO QUITADA', '')
    db.session.commit()
    if _quiere_json():
        return {'ok': True}
    return redirect(request.referrer or url_for('verif_bulto', bid=b.id))


# ------------------------------------------------ packing lists (opcional) ------------------------------------------------
@app.route('/verificacion/<int:cid>/docs/subir', methods=['POST'])
def verif_doc_subir(cid):
    """Sube UN packing list con su nombre. Responde JSON si lo pide el formulario del bulto (para elegirlo al toque)."""
    if not _verif_puede():
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    quiere_json = _quiere_json()

    def _error(msg):
        if quiere_json:
            return {'ok': False, 'msg': msg}
        flash(msg, 'error')
        return redirect(url_for('verif_campana', cid=c.id) + '#docs')

    titulo = ' '.join((request.form.get('titulo') or '').split())[:150]
    a = request.files.get('doc')
    if not a or not a.filename:
        return _error('Elige el archivo del packing list.')
    if len(titulo) < 3:
        return _error('Ponle un nombre al packing list para saber cuál es (por ejemplo "PL Hebei julio · OC 2026-00037").')
    if VerifDoc.query.filter(VerifDoc.campana_id == c.id, VerifDoc.activo.is_(True),
                             func.upper(VerifDoc.titulo) == titulo.upper()).first():
        return _error(f'Ya hay un packing list llamado «{titulo}» en esta verificación. Usa otro nombre.')
    ext = a.filename.rsplit('.', 1)[-1].lower() if '.' in a.filename else ''
    if ext not in VERIF_DOC_EXT:
        return _error(f'"{a.filename}": formato no permitido (PDF, Excel o imagen).')
    a.stream.seek(0, 2)
    tam = a.stream.tell()
    a.stream.seek(0)
    if tam > 20 * 1024 * 1024:
        return _error(f'"{a.filename}" pesa más de 20 MB.')
    s3_key = f"verificacion/{c.id}/docs/{uuid.uuid4().hex}.{ext}"
    try:
        s3_client.upload_fileobj(a, S3_BUCKET_NAME, s3_key, ExtraArgs={'ContentType': VERIF_DOC_EXT[ext]})
    except Exception as e:
        return _error(f'No se pudo subir "{a.filename}": {e}')
    d = VerifDoc(campana_id=c.id, titulo=titulo, nombre=secure_filename(a.filename) or f'documento.{ext}',
                 s3_key=s3_key, mime=VERIF_DOC_EXT[ext], subido_por_id=session.get('user_id'))
    _verif_doc_datos_form(d, request.form)
    db.session.add(d)
    registrar_log(f"Adjuntó el packing list «{titulo}» a la verificación «{c.nombre}»", 'bi-paperclip', 'text-primary')
    db.session.commit()
    if quiere_json:
        return {'ok': True, 'id': d.id, 'titulo': d.titulo, 'url': url_for('verif_doc', did=d.id),
                'proveedor': d.proveedor, 'numero': d.numero_importacion,
                'fecha': d.fecha_llegada.strftime('%d/%m/%Y') if d.fecha_llegada else None}
    flash(f'Packing list «{titulo}» adjuntado.', 'success')
    return redirect(url_for('verif_campana', cid=c.id) + '#docs')


@app.route('/verificacion/doc/<int:did>/renombrar', methods=['POST'])
def verif_doc_renombrar(did):
    if not _verif_puede():
        return _verif_denegado()
    _asegurar_verif()
    d = VerifDoc.query.get_or_404(did)
    if _verif_rol() not in VERIF_ROLES_GESTION and d.subido_por_id != session.get('user_id'):
        flash('Solo quien lo subió, Almacén o Gerencia pueden cambiarle el nombre.', 'error')
        return redirect(url_for('verif_campana', cid=d.campana_id) + '#docs')
    titulo = ' '.join((request.form.get('titulo') or '').split())[:150]
    if len(titulo) < 3:
        flash('El nombre debe tener al menos 3 letras.', 'error')
    else:
        d.titulo = titulo
        _verif_doc_datos_form(d, request.form)   # v43.10: proveedor, fecha de llegada, Nº de importación
        g.pop('verif_imp_info', None)
        registrar_log(f"Editó el packing list «{titulo}»: {d.proveedor or '-'} · llegada "
                      f"{d.fecha_llegada.strftime('%d/%m/%Y') if d.fecha_llegada else '-'} · Nº {d.numero_importacion or '-'}",
                      'bi-paperclip', 'text-primary')
        db.session.commit()
        flash('Datos del packing list actualizados (las etiquetas nuevas salen con este nombre).', 'success')
    return redirect(request.form.get('volver') or (url_for('verif_campana', cid=d.campana_id) + '#docs'))


@app.route('/verificacion/doc/<int:did>')
def verif_doc(did):
    if not _verif_puede(VERIF_ROLES_VER):
        return _verif_denegado()
    _asegurar_verif()
    d = VerifDoc.query.get_or_404(did)
    if not d.s3_key:                              # v47: importación creada desde la OC, todavía sin PDF
        return f"<h3>{html.escape(d.info_corta or d.titulo or 'Importación')}</h3><p>Todavía no se adjuntó el PDF. Se sube en la orden de compra, en «Packing y paletas».</p>"
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=d.s3_key)
        return send_file(io.BytesIO(obj['Body'].read()), mimetype=d.mime or 'application/octet-stream',
                         as_attachment=request.args.get('download') == '1', download_name=d.nombre_descarga)
    except Exception as e:
        return f"<h3>No se pudo abrir el documento</h3><p>{html.escape(str(e))}</p>", 404


@app.route('/verificacion/doc/<int:did>/quitar', methods=['POST'])
def verif_doc_quitar(did):
    if not _verif_puede(VERIF_ROLES_GESTION):
        return _verif_denegado()
    _asegurar_verif()
    d = VerifDoc.query.get_or_404(did)
    d.activo = False   # no se borra de S3: solo deja de mostrarse
    db.session.commit()
    flash('Documento quitado de la lista.', 'success')
    return redirect(url_for('verif_campana', cid=d.campana_id) + '#docs')


# ------------------------------------------------ resumen por producto y Excel ------------------------------------------------
def _verif_resumen(c):
    """Por producto: lo verificado (suma de sus bultos) frente a lo que dice el sistema HOY, y lo que el sistema ubica en el
    almacén de la verificación pero nadie verificó."""
    vigentes = VerifBulto.query.filter_by(campana_id=c.id, anulado=False).order_by(VerifBulto.id).all()
    grupos = {}
    for b in vigentes:
        if b.empresa == 'NINGUNO':
            clave = ('NINGUNO', _verif_norm(b.descripcion))
        else:
            clave = (b.empresa, b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id)
        g_ = grupos.setdefault(clave, {'clave': f"{clave[0]}:{clave[1]}" if b.empresa != 'NINGUNO' else '',
                                       'empresa': b.empresa, 'sku': b.sku or '', 'descripcion': b.descripcion or '',
                                       'familia': b.familia or '', 'calidad': b.calidad or '', 'bultos': [], 'total': 0,
                                       'packing': 0, 'con_packing': 0, 'pid': clave[1] if b.empresa != 'NINGUNO' else None})
        g_['bultos'].append(b)
        g_['total'] += b.cantidad_total or 0
        if b.cantidad_packing is not None:
            g_['packing'] += b.cantidad_packing
            g_['con_packing'] += 1
    filas = []
    verificados = {'ANCLAJES': set(), 'IMPORTBOLTS': set()}
    for g_ in grupos.values():
        p = _verif_producto(g_['empresa'], g_['pid']) if g_['pid'] else None
        if p:
            verificados[g_['empresa']].add(p.id)
            otro = _verif_otro(g_['empresa'], p.sku)
            g_.update(stock=p.stock_actual or 0, ubicacion=_verif_ubic(p), dif=g_['total'] - (p.stock_actual or 0),
                      stock_otra=(otro.stock_actual if otro else None), descripcion=p.nombre, sku=p.sku)
            desde = min(x.fecha for x in g_['bultos'] if x.fecha) if any(x.fecha for x in g_['bultos']) else None
            g_['mov'] = _verif_mov_desde(g_['empresa'], p.id, desde)
            g_['sugerido'] = max(g_['total'] + g_['mov']['neto'], 0)
            g_['dif_sugerido'] = g_['sugerido'] - (p.stock_actual or 0)
        else:
            g_.update(stock=None, ubicacion='', dif=None, stock_otra=None, mov=None, sugerido=None, dif_sugerido=None)
        g_['envio'] = _verif_estado_envio(g_['bultos'], g_['total'])
        g_['refs'] = ', '.join(sorted({(x.paleta_txt if x.ref_bulto else ('suelto' if x.tipo == 'SUELTO' else 'paleta s/ref'))
                                       for x in g_['bultos']}, key=lambda s: _verif_norm(s)))
        filas.append(g_)
    orden_emp = {'ANCLAJES': 0, 'IMPORTBOLTS': 1, 'NINGUNO': 2}
    filas.sort(key=lambda g_: (orden_emp.get(g_['empresa'], 3), (g_['familia'] or '').upper(), (g_['sku'] or g_['descripcion']).upper()))

    pendientes = []
    patron = _verif_patron_almacen(c.almacen)
    if patron:
        for emp in ('ANCLAJES', 'IMPORTBOLTS'):
            M = _verif_modelo(emp)
            for p in _verif_q_productos(emp).filter(M.ubicacion.isnot(None), M.ubicacion != '').all():
                if p.id in verificados[emp] or not patron.search(_verif_norm(p.ubicacion)):
                    continue
                pendientes.append(_verif_prod_dict(p, emp))
    pendientes.sort(key=lambda d: (-(1 if d['stock'] > 0 else 0), orden_emp[d['empresa']], d['familia'].upper(), d['sku']))
    return filas, pendientes


def _verif_mov_desde(empresa, pid, desde):
    """Entradas y salidas del Kardex de ese producto DESPUÉS de que se contó (sin los ajustes por conteo físico): si se vendió
    algo de la paleta después de verificarla, el stock a registrar es lo contado menos esa salida."""
    vacio = {'entradas': 0, 'salidas': 0, 'neto': 0, 'n': 0, 'desde': desde}
    if not desde or not pid:
        return vacio
    M = ProductMovementImportBolts if empresa == 'IMPORTBOLTS' else ProductMovement
    filas = (M.query.filter(M.product_id == pid, M.fecha > desde)
             .filter(or_(M.motivo.is_(None), ~M.motivo.ilike('%Conteo F%sico%'))).all())
    ent = sum(m.cantidad or 0 for m in filas if (m.tipo or '').upper() == 'ENTRADA')
    sal = sum(m.cantidad or 0 for m in filas if (m.tipo or '').upper() == 'SALIDA')
    return {'entradas': ent, 'salidas': sal, 'neto': ent - sal, 'n': len(filas), 'desde': desde}


def _verif_reg_es_de(reg, b):
    """¿El conteo de Revisión es del mismo producto que el bulto HOY? (al bulto se le pudo corregir el producto)."""
    if b.empresa == 'IMPORTBOLTS':
        return reg.origen_inventario == 'IMPORTBOLTS' and reg.product_importbolts_id == b.product_importbolts_id
    return reg.origen_inventario == b.empresa and reg.product_id == b.product_id


def _verif_estado_envio(bultos, total):
    """En qué está el producto respecto de Revisión de Conteos: SIN_ENVIAR, PENDIENTE (#id), APLICADO, RECHAZADO o CAMBIO
    (se editó, agregó o anuló un bulto después de enviarlo: hay que reenviar)."""
    ids = {b.registro_auditoria_id for b in bultos}
    if ids == {None}:
        return {'estado': 'SIN_ENVIAR'}
    reg = RegistroAuditoria.query.get(next(iter(i for i in ids if i))) if len(ids) == 1 else None
    if not reg:
        return {'estado': 'CAMBIO', 'reg': None}
    if not _verif_reg_es_de(reg, bultos[0]):                              # v48.1: se corrigió el producto del bulto después de enviarlo
        return {'estado': 'SIN_ENVIAR'}
    estado = reg.estado_registro
    if reg.cantidad_total != total:
        estado = 'CAMBIO'
    return {'estado': estado, 'reg': reg}


def _verif_periodo(c, eleccion):
    """El período de auditoría donde caen los conteos de esta verificación: uno abierto elegido, o uno propio con el
    nombre de la verificación (se crea una sola vez y queda recordado en la verificación)."""
    if (eleccion or '').isdigit():
        per = PeriodoAuditoria.query.get(int(eleccion))
        if not per:
            return None, 'El período elegido no existe.'
        if _verificar_cierre_automatico_periodo(per) or not per.esta_abierto:
            return None, f'El período «{per.nombre}» ya está cerrado. Elige otro o crea uno nuevo.'
    else:
        per = PeriodoAuditoria.query.get(c.periodo_id) if c.periodo_id else None
        if not per or not per.esta_abierto:
            nombre = f"Verificación · {c.nombre}"[:150]
            per = PeriodoAuditoria.query.filter_by(nombre=nombre, estado='ABIERTO').first()
            if not per:
                per = PeriodoAuditoria(nombre=nombre, descripcion=f"Conteos de la verificación por bulto «{c.nombre}» ({c.almacen})",
                                       estado='ABIERTO', creado_por_id=session.get('user_id'))
                db.session.add(per)
                db.session.flush()
    c.periodo_id = per.id
    return per, None


def _verif_aplicar_registro(reg, prod, nuevo_stock, c, n_bultos):
    """Aplica un conteo al inventario igual que "Aplicar" de Revisión de Conteos, pero SOLO el stock (no toca ubicación,
    precios ni estado): foto de antes, stock nuevo y movimiento "Ajuste por Conteo Físico" en el Kardex si cambia."""
    origen = reg.origen_inventario
    ModeloMov = ProductMovementImportBolts if origen == 'IMPORTBOLTS' else ProductMovement
    ahora = hora_peru()
    stock_antes = prod.stock_actual or 0
    diferencia = nuevo_stock - stock_antes
    reg.snapshot_antes_ubicacion = prod.ubicacion
    reg.snapshot_antes_stock = prod.stock_actual
    reg.snapshot_antes_stock_minimo = prod.stock_minimo
    reg.snapshot_antes_peso_kg = prod.peso_kg
    reg.snapshot_antes_precio_unidad = prod.precio_unidad
    reg.snapshot_antes_precio_caja = prod.precio_caja
    reg.snapshot_antes_estado = prod.estado
    reg.snapshot_antes_activo = prod.activo
    reg.snapshot_antes_fecha = ahora
    prod.stock_actual = nuevo_stock
    prod.fecha_actualizacion = ahora
    prod.actualizado_por = session.get('nombre')
    prod.ultimo_ajuste_auditoria_fecha = ahora
    prod.ultimo_ajuste_auditoria_por = session.get('nombre')
    prod.ultimo_ajuste_auditoria_conteo_por = reg.trabajador.nombre_completo if reg.trabajador else None
    reg._mov_creado = None
    if diferencia != 0:
        reg._mov_creado = ModeloMov(
            product_id=prod.id, user_id=session['user_id'], tipo='ENTRADA' if diferencia > 0 else 'SALIDA',
            cantidad=abs(diferencia), stock_anterior=stock_antes, stock_nuevo=nuevo_stock,
            motivo=f"Ajuste por Conteo Físico #{reg.id} (Verificación por bulto «{c.nombre}», {n_bultos} bulto(s))"[:200],
            observacion=f"Período: {reg.periodo.nombre if reg.periodo else '-'}. Aplicado desde la verificación por bulto."[:300])
        db.session.add(reg._mov_creado)
    reg.estado_registro = 'APLICADO'
    reg.aplicado_por_id = reg.revisado_por_id = session['user_id']
    reg.fecha_aplicacion = reg.fecha_revision = ahora
    reg.bloqueado = True
    registrar_log_auditoria(reg, 'APLICADO', f"{session.get('nombre')} lo aplicó desde la verificación por bulto «{c.nombre}»: "
                                             f"stock {stock_antes:,} → {nuevo_stock:,} (dif {diferencia:+,}). Solo cambia el stock.")
    return stock_antes, diferencia


@app.route('/verificacion/<int:cid>/enviar', methods=['POST'])
def verif_enviar(cid):
    """Envía a Revisión de Conteos los productos marcados del Resumen (un conteo por producto con la suma de sus bultos).
    Con accion=aplicar (solo Gerencia) además los aplica al inventario con el stock confirmado en la ventana."""
    if not _verif_puede(VERIF_ROLES_GESTION):
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    aplicar = request.form.get('accion') == 'aplicar'
    if aplicar and _verif_rol() != 'admin':
        flash('Solo Gerencia puede aplicar directo al inventario. Envíalo a Revisión de Conteos.', 'error')
        return redirect(url_for('verif_resumen', cid=c.id))
    claves = [k for k in request.form.getlist('clave') if re.match(r'^(ANCLAJES|IMPORTBOLTS):\d+$', k)]
    if not claves:
        flash('Marca al menos un producto.', 'error')
        return redirect(url_for('verif_resumen', cid=c.id))
    if aplicar and request.form.get('confirmo') != '1':
        flash('Confirma que revisaste las cantidades antes de aplicar.', 'error')
        return redirect(url_for('verif_resumen', cid=c.id))
    per, error = _verif_periodo(c, request.form.get('periodo'))
    if error:
        flash(error, 'error')
        return redirect(url_for('verif_resumen', cid=c.id))

    enviados, aplicados, saltados, lineas = 0, 0, [], []
    for clave in claves:
        emp, pid = clave.split(':')
        pid = int(pid)
        prod = _verif_producto(emp, pid)
        campo = VerifBulto.product_importbolts_id if emp == 'IMPORTBOLTS' else VerifBulto.product_id
        bultos = VerifBulto.query.filter(VerifBulto.campana_id == c.id, VerifBulto.empresa == emp, campo == pid,
                                         VerifBulto.anulado.is_(False)).order_by(VerifBulto.id).all()
        if not prod or not bultos:
            saltados.append(f"{clave}: ya no tiene bultos vigentes")
            continue
        total = sum(b.cantidad_total or 0 for b in bultos)
        envio = _verif_estado_envio(bultos, total)
        reg = envio.get('reg')
        if envio['estado'] == 'APLICADO':
            saltados.append(f"{prod.sku}: ya estaba aplicado (conteo #{reg.id})")
            continue
        reg = _verif_registro_para(c, emp, prod, bultos, per)
        enviados += 1
        if aplicar:
            valor = (request.form.get(f'stock_{clave}') or '').replace(',', '').strip()
            if not valor.isdigit():
                saltados.append(f"{prod.sku}: falta el stock a registrar (quedó enviado, sin aplicar)")
                continue
            antes, dif = _verif_aplicar_registro(reg, prod, int(valor), c, len(bultos))
            aplicados += 1
            lineas.append(f"{prod.sku}: {antes:,} → {int(valor):,} ({dif:+,})")
            for b in bultos:
                b.anotar(session.get('nombre'), 'APLICADO AL INVENTARIO', f"conteo #{reg.id}: stock {antes:,} → {int(valor):,}")
    registrar_log(f"Verificación «{c.nombre}»: {enviados} producto(s) enviados a Revisión de Conteos"
                  + (f", {aplicados} aplicados al inventario" if aplicar else ''), 'bi-send-check', 'text-primary')
    db.session.commit()
    if aplicar:
        flash(f"Aplicados al inventario: {aplicados} producto(s). " + ' · '.join(lineas[:12]) + (' …' if len(lineas) > 12 else ''), 'success')
    elif enviados:
        flash(f"{enviados} producto(s) enviados a Revisión de Conteos (período «{per.nombre}»). Ahí se revisan y se aplican.", 'success')
    if saltados:
        flash('No se procesaron: ' + ' · '.join(saltados), 'error')
    return redirect(url_for('verif_resumen', cid=c.id))


@app.route('/verificacion/<int:cid>/resumen')
def verif_resumen(cid):
    if not _verif_puede():
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    filas, pendientes = _verif_resumen(c)
    periodos = PeriodoAuditoria.query.filter_by(estado='ABIERTO').order_by(PeriodoAuditoria.fecha_creacion.desc()).all()
    return render_template('verif_resumen.html', c=c, filas=filas, pendientes=pendientes, empresas=VERIF_EMPRESAS,
                           con_stock=sum(1 for p in pendientes if p['stock'] > 0), periodos=periodos,
                           gestion=_verif_rol() in VERIF_ROLES_GESTION, es_gerencia=_verif_rol() == 'admin')


@app.route('/verificacion/<int:cid>/excel')
def verif_excel(cid):
    if not _verif_puede():
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    cab_fill, cab_font = PatternFill('solid', fgColor='1F2937'), Font(bold=True, color='FFFFFF')

    def hoja(ws, titulo, cabeceras, filas, anchos):
        ws.append([titulo])
        ws['A1'].font = Font(bold=True, size=13)
        ws.append([f"{c.almacen} · {'abierta' if c.abierta else 'cerrada'} · generado {hora_peru().strftime('%d/%m/%Y %H:%M')}"])
        ws.append([])
        ws.append(cabeceras)
        for i in range(1, len(cabeceras) + 1):
            cel = ws.cell(row=4, column=i)
            cel.fill, cel.font = cab_fill, cab_font
            cel.alignment = Alignment(wrap_text=True, vertical='center')
        for f_ in filas:
            ws.append(f_)
        for i, w in enumerate(anchos, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = 'A5'
        ws.auto_filter.ref = f"A4:{get_column_letter(len(cabeceras))}{max(ws.max_row, 4)}"

    ws = wb.active
    ws.title = 'Bultos'
    bultos = VerifBulto.query.filter_by(campana_id=c.id).order_by(VerifBulto.id).all()
    hoja(ws, f"Verificación por bulto · {c.nombre}",
         ['N° etiqueta', 'Fecha', 'Verificó', 'Tipo', 'Paleta / ref.', 'Ubicación', 'Empresa', 'Código', 'Descripción',
          'Familia', 'Calidad', 'Cajas', 'Pzas/caja', 'Sueltas', 'Total contado', 'Packing list', 'Según packing',
          'Dif. packing', 'Stock sistema al verificar', 'Stock otra empresa', 'Ubicación en sistema', 'Estado físico',
          'Observaciones', 'Etiquetas impresas', 'Estado'],
         [[b.numero, b.fecha.strftime('%d/%m/%Y %H:%M') if b.fecha else '', _verif_usuario_nombre(b.verificado_por), b.tipo,
           (b.paleta_txt + (f" ({b.estado_paleta_txt})" if b.estado_paleta_txt else '') + (f" · {b.nota_paleta}" if b.nota_paleta else '')).strip(),
           b.ubicacion or '', VERIF_EMPRESAS.get(b.empresa, b.empresa), b.sku or '', b.descripcion or '',
           b.familia or '', b.calidad or '', b.num_cajas or None, b.pzas_por_caja or None, b.sueltas or None, b.cantidad_total,
           b.packing_txt, b.cantidad_packing, b.dif_packing, b.stock_sistema, b.stock_otra, b.ubicacion_sistema or '',
           b.estado_fisico or '', b.observaciones or '', b.impresiones or 0,
           f"ANULADO: {b.motivo_anulacion or ''}" if b.anulado else 'Vigente'] for b in bultos],
         [11, 16, 20, 9, 16, 22, 14, 16, 42, 22, 12, 8, 9, 9, 12, 20, 12, 11, 13, 13, 22, 14, 30, 10, 18])

    filas, pendientes = _verif_resumen(c)
    ws2 = wb.create_sheet('Resumen por producto')
    hoja(ws2, 'Resumen por producto (lo verificado frente al stock del sistema HOY)',
         ['Empresa', 'Código', 'Descripción', 'Familia', 'Calidad', 'N° bultos', 'Paletas / ref.', 'Total verificado',
          'Stock sistema hoy', 'Diferencia (verificado − sistema)', 'Según packing (suma)', 'Stock otra empresa',
          'Ubicación en sistema'],
         [[VERIF_EMPRESAS.get(g_['empresa'], g_['empresa']), g_['sku'], g_['descripcion'], g_['familia'], g_['calidad'],
           len(g_['bultos']), g_['refs'], g_['total'], g_['stock'], g_['dif'],
           g_['packing'] if g_['con_packing'] else None, g_['stock_otra'], g_['ubicacion']] for g_ in filas],
         [14, 16, 44, 22, 12, 9, 22, 13, 13, 14, 13, 13, 26])
    ws2.append([])
    ws2.append(['Ojo: el stock del sistema es el TOTAL del producto (todos los almacenes). La diferencia solo indica un faltante '
                'o sobrante real si el producto está únicamente en este almacén.'])

    ws3 = wb.create_sheet('Sin verificar')
    hoja(ws3, f"En el sistema con ubicación «{c.almacen}» y sin ningún bulto verificado",
         ['Empresa', 'Código', 'Descripción', 'Familia', 'Calidad', 'Stock sistema', 'Ubicación en sistema'],
         [[VERIF_EMPRESAS[p['empresa']], p['sku'], p['nombre'], p['familia'], p['calidad'], p['stock'], p['ubicacion']]
          for p in pendientes],
         [14, 16, 44, 22, 12, 13, 30])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    nombre = re.sub(r'[^A-Za-z0-9]+', '_', _verif_norm(c.nombre)).strip('_') or 'verificacion'
    return send_file(buf, as_attachment=True, download_name=f"verificacion_{nombre}_{hora_peru().strftime('%Y%m%d_%H%M')}.xlsx",
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')



# =====================================================================================
# v43.9 · COMPARAR Y ACTUALIZAR EL INVENTARIO (un producto): lo que dice el sistema frente a lo verificado, y Gerencia elige
# qué aplicar: STOCK (conteo físico + Kardex), UBICACIÓN (almacén + paleta), FOTOS (a la galería del producto),
# IMPORTACIÓN (marca) y PACKING LIST (al movimiento del Kardex). Cada cambio queda en VerifCambio (historial del producto).
# =====================================================================================
TIPOS_DOCUMENTO_MOV.setdefault('PACKING_LIST', 'Packing list')
VERIF_MAX_FOTOS_PRODUCTO = 5
VERIF_CAMPOS_TXT = {'STOCK': 'Stock', 'UBICACION': 'Ubicación', 'FOTOS': 'Fotos', 'IMPORTACION': 'Importación', 'PACKING': 'Packing list', 'KARDEX': 'Kardex'}


def _verif_bultos_producto(cid, emp, pid):
    campo = VerifBulto.product_importbolts_id if emp == 'IMPORTBOLTS' else VerifBulto.product_id
    return (VerifBulto.query.filter(VerifBulto.campana_id == cid, VerifBulto.empresa == emp, campo == pid,
                                    VerifBulto.anulado.is_(False)).order_by(VerifBulto.id).all())


def _verif_ubicacion_propuesta(bultos):
    """Ubicación del producto armada con sus bultos, agrupada por ubicación (v43.14):
    'ALMACEN 2 · PALETAS #1, #3, #6, #7, #8' · 'ALMACEN 2 · PALETA #4 + SUELTO' · 'ALMACEN 1 · PALETA #2 + ALMACEN 2 · PALETA #9'."""
    grupos = {}
    for b in sorted(bultos, key=lambda x: x.id):
        u = ' '.join((b.ubicacion or '').split()).upper()
        gr = grupos.setdefault(u, {'pal': [], 'suelto': False})
        if b.tipo == 'PALETA' and b.paletas:
            # v43.17: el N° se repite entre importaciones → cada paleta lleva la llegada de su packing: "#15 (28-10)"
            llegada = (b.packing_doc.fecha_llegada if b.packing_doc else None)
            for p in b.paletas:
                item = (p, b.paleta_tag, llegada)
                if item not in gr['pal']:
                    gr['pal'].append(item)
        else:
            gr['suelto'] = True

    def orden(it):
        p, _tag, llegada = it
        return ((0, int(p)) if p.isdigit() else (1, p), llegada.toordinal() if llegada else 0, _tag)
    partes = []
    for u, gr in grupos.items():
        pal = sorted(gr['pal'], key=orden)
        trozos = []
        if pal:
            trozos.append(('PALETAS ' if len(pal) > 1 else 'PALETA ')
                          + ', '.join('#' + p + (f' ({t})' if t else '') for p, t, _l in pal))
        if gr['suelto']:
            trozos.append('SUELTO')
        partes.append(' · '.join(x for x in [u, ' + '.join(trozos)] if x))
    return ' + '.join(partes)[:200]


def _verif_fotos_producto(emp, pid):
    filtro = {'product_importbolts_id': pid} if emp == 'IMPORTBOLTS' else {'product_id': pid}
    return ProductImage.query.filter_by(origen_inventario=emp, **filtro).order_by(ProductImage.id).all()


def _verif_registro_para(c, emp, prod, bultos, per):
    """El conteo de Revisión de Conteos con la suma de los bultos (lo crea, o actualiza el que sigue PENDIENTE)."""
    total = sum(b.cantidad_total or 0 for b in bultos)
    envio = _verif_estado_envio(bultos, total)
    reg = envio.get('reg')
    if not (reg and reg.estado_registro == 'PENDIENTE'):
        reg = None
    conteo_por = {}
    for b in bultos:
        conteo_por[b.verificado_por_id] = conteo_por.get(b.verificado_por_id, 0) + 1
    trabajador_id = max(conteo_por, key=conteo_por.get) or session['user_id']
    obs = (f"VERIFICACIÓN POR BULTO «{c.nombre}» ({c.almacen}). " +
           '; '.join(f"{b.numero} {'paleta ' + (b.paleta_txt or 's/ref') if b.tipo == 'PALETA' else 'suelto'}"
                     f"{(' ' + b.ubicacion) if b.ubicacion else ''}: {b.cantidad_total:,}"
                     f"{(' (' + b.detalle_conteo + ')') if b.detalle_conteo else ''} — {_verif_usuario_nombre(b.verificado_por)}"
                     for b in bultos))
    estados = [b.estado_fisico for b in bultos if b.estado_fisico]
    if not reg:
        reg = RegistroAuditoria(origen_inventario=emp, trabajador_id=trabajador_id, periodo_id=per.id,
                                estado_registro='PENDIENTE', bloqueado=True, unidad_medida='UN')
        if emp == 'IMPORTBOLTS':
            reg.product_importbolts_id = prod.id
        else:
            reg.product_id = prod.id
        db.session.add(reg)
        accion_log = 'CREADO'
    else:
        accion_log = 'EDITADO_POR_AUDITOR'
    reg.periodo_id = per.id
    reg.sku_snapshot, reg.nombre_snapshot, reg.familia, reg.calidad = prod.sku, prod.nombre, prod.categoria, prod.calidad
    reg.num_cajas = sum(b.num_cajas or 0 for b in bultos)
    reg.num_bolsas = 0
    reg.cantidad_total = total
    reg.estado_fisico = estados[0] if estados else None
    reg.observaciones = obs
    reg.stock_sistema_snapshot = prod.stock_actual
    db.session.flush()
    registrar_log_auditoria(reg, accion_log, f"{session.get('nombre')} lo envió desde la verificación por bulto «{c.nombre}»: "
                                             f"{len(bultos)} bulto(s), {total:,} pzas (período {per.nombre})")
    for b in bultos:
        if b.registro_auditoria_id != reg.id:
            b.registro_auditoria_id = reg.id
            b.anotar(session.get('nombre'), 'ENVIADO A REVISIÓN', f"conteo #{reg.id} ({per.nombre})")
    return reg


def _verif_cambio(emp, prod, c, reg, campo, antes, despues, detalle, bultos):
    db.session.add(VerifCambio(empresa=emp, product_id=prod.id, sku=prod.sku, campana_id=c.id if c else None,
                               registro_auditoria_id=reg.id if reg else None, campo=campo,
                               antes=None if antes is None else str(antes), despues=None if despues is None else str(despues),
                               detalle=detalle, bultos=', '.join(b.numero for b in bultos)[:300],
                               usuario_id=session.get('user_id'), usuario=session.get('nombre') or session.get('username')))


def _verif_copiar_s3(key_origen, carpeta):
    ext = key_origen.rsplit('.', 1)[-1].lower() if '.' in key_origen else 'bin'
    nueva = f"{carpeta}/{uuid.uuid4().hex}.{ext}"
    s3_client.copy_object(Bucket=S3_BUCKET_NAME, CopySource={'Bucket': S3_BUCKET_NAME, 'Key': key_origen}, Key=nueva)
    return nueva


def _verif_comparacion(c, emp, prod, bultos):
    total = sum(b.cantidad_total or 0 for b in bultos)
    desde = min((b.fecha for b in bultos if b.fecha), default=None)
    mov = _verif_mov_desde(emp, prod.id, desde)
    sugerido = max(total + mov['neto'], 0)
    fotos_bultos = [f for b in bultos for f in b.fotos]
    fotos_prod = _verif_fotos_producto(emp, prod.id)
    docs, vistos = [], set()
    for b in bultos:
        if b.packing_doc and b.packing_doc.id not in vistos:
            vistos.add(b.packing_doc.id)
            docs.append(b.packing_doc)
    ubic_prop = _verif_ubicacion_propuesta(bultos)
    fe = _verif_fotos_estado(fotos_bultos, fotos_prod)                     # v48.1: cuáles ya pasaron y cuáles faltan
    imp_actual = es_importacion(emp, prod.id)
    imp_verif = any(b.es_importacion for b in bultos)
    docs_hechos = set()
    for (det,) in db.session.query(VerifCambio.detalle).filter_by(empresa=emp, product_id=prod.id, campo='PACKING').all():
        m = re.search(r'verificación #(\d+)$', det or '')
        if m:
            docs_hechos.add(int(m.group(1)))
    return {'docs_hechos': docs_hechos, 'total': total, 'mov': mov, 'sugerido': sugerido, 'stock': prod.stock_actual or 0,
            'ubic_actual': _verif_ubic(prod), 'ubic_prop': ubic_prop,
            'imp_actual': imp_actual, 'imp_verif': imp_verif,
            'fotos_bultos': fotos_bultos, 'fotos_prod': fotos_prod,
            'libres': max(VERIF_MAX_FOTOS_PRODUCTO - len(fotos_prod), 0),
            'fotos_estado': fe, 'docs': docs, 'envio': _verif_estado_envio(bultos, total)}


@app.route('/verificacion/<int:cid>/actualizar/<emp>/<int:pid>', methods=['GET', 'POST'])
def verif_actualizar(cid, emp, pid):
    """Comparar lo verificado con el sistema y actualizar el inventario (Gerencia aplica; Almacén puede enviarlo a revisión)."""
    if not _verif_puede(VERIF_ROLES_GESTION):
        return _verif_denegado()
    c = _verif_campana_o_404(cid)
    emp = 'IMPORTBOLTS' if emp.upper() == 'IMPORTBOLTS' else 'ANCLAJES'
    prod = _verif_producto(emp, pid)
    if not prod:
        flash('El producto ya no existe.', 'error')
        return redirect(url_for('verif_resumen', cid=c.id))
    bultos = _verif_bultos_producto(c.id, emp, pid)
    if not bultos:
        flash('Este producto no tiene bultos vigentes en la verificación.', 'error')
        return redirect(url_for('verif_resumen', cid=c.id))
    comp = _verif_comparacion(c, emp, prod, bultos)
    es_gerencia = _verif_rol() == 'admin'

    if request.method == 'GET':
        periodos = PeriodoAuditoria.query.filter_by(estado='ABIERTO').order_by(PeriodoAuditoria.fecha_creacion.desc()).all()
        cambios = (VerifCambio.query.filter_by(empresa=emp, product_id=prod.id).order_by(VerifCambio.id.desc()).limit(30).all())
        db.session.commit()                                                # guarda las huellas de las fotos
        inv = _verif_inv_por_bulto(c, bultos)
        falta = [t for k, t in VERIF_FALTA_TXT.items() if any(k in (inv[b.id].get('falta') or []) for b in bultos)]
        return render_template('verif_actualizar.html', falta=falta, inv=inv, c=c, emp=emp, prod=prod, bultos=bultos, comp=comp, periodos=periodos,
                               es_gerencia=es_gerencia, cambios=cambios, empresas=VERIF_EMPRESAS, campos_txt=VERIF_CAMPOS_TXT,
                               volver=request.args.get('volver') or '', kx=_kardex_estado(emp, prod))

    f = request.form
    accion = f.get('accion')
    destino = url_for('verif_actualizar', cid=c.id, emp=emp, pid=pid)
    if (f.get('desde_bulto') or '').isdigit() and int(f['desde_bulto']) in {b.id for b in bultos}:      # v48.2: el botón del bulto
        destino = url_for('verif_bulto', bid=int(f['desde_bulto']))
        # La página pudo quedar abierta: si mientras tanto hubo una venta, otro bulto o una corrección, no se guarda lo viejo
        if accion == 'aplicar' and es_gerencia and f.get('visto') != _verif_paquete(c, emp, prod, bultos)['visto']:
            db.session.commit()
            flash('No se cambió nada: el stock o los datos del producto cambiaron mientras tenías la página abierta. Ya están al día aquí; revisa y vuelve a presionar.', 'warning')
            return redirect(destino)
    if accion == 'enviar':
        per, error = _verif_periodo(c, f.get('periodo'))
        if error:
            flash(error, 'error')
            return redirect(destino)
        reg = _verif_registro_para(c, emp, prod, bultos, per)
        db.session.commit()
        flash(f'Enviado a Revisión de Conteos (conteo #{reg.id}). Ahí Gerencia lo revisa y lo aplica.', 'success')
        return redirect(destino)
    if accion != 'aplicar' or not es_gerencia:
        flash('Solo Gerencia puede actualizar el inventario desde aquí.', 'error')
        return redirect(destino)
    if f.get('confirmo') != '1':
        flash('Marca "Revisé los datos" antes de actualizar el inventario.', 'error')
        return redirect(destino)

    hechos, avisos, borrar = [], [], []
    try:
        reg = None
        # 1) STOCK: conteo físico aplicado (Kardex "Ajuste por Conteo Físico")
        if f.get('ap_stock') == '1':
            valor = (f.get('stock') or '').replace(',', '').strip()
            if not valor.isdigit():
                flash('Escribe el stock a registrar.', 'error')
                return redirect(destino)
            if comp['envio']['estado'] == 'APLICADO':
                avisos.append('el stock de estos bultos ya estaba aplicado (no se volvió a aplicar)')
            else:
                per, error = _verif_periodo(c, f.get('periodo'))
                if error:
                    flash(error, 'error')
                    return redirect(destino)
                reg = _verif_registro_para(c, emp, prod, bultos, per)
                antes, dif = _verif_aplicar_registro(reg, prod, int(valor), c, len(bultos))
                _verif_cambio(emp, prod, c, reg, 'STOCK', f"{antes:,}", f"{int(valor):,}",
                              f"Ajuste por Conteo Físico #{reg.id} ({dif:+,}). Verificado {comp['total']:,}"
                              + (f"; Kardex después del conteo {comp['mov']['neto']:+,}" if comp['mov']['n'] else ''), bultos)
                hechos.append(f"stock {antes:,} → {int(valor):,}")
                for b in bultos:
                    b.anotar(session.get('nombre'), 'APLICADO AL INVENTARIO', f"conteo #{reg.id}: stock {antes:,} → {int(valor):,}")
        # 2) UBICACIÓN (almacén + paleta)
        if f.get('ap_ubicacion') == '1':
            nueva = ' '.join((f.get('ubicacion') or '').split()).upper()[:200]
            antes = prod.ubicacion or ''
            if nueva and nueva != ' '.join(antes.split()).upper():
                prod.ubicacion = nueva
                _verif_cambio(emp, prod, c, reg, 'UBICACION', antes or '—', nueva, None, bultos)
                hechos.append('ubicación')
        # 3) FOTOS de los bultos → galería del producto (copia independiente en S3; máx. 5; las que ya están no se repiten)
        ids = {int(x) for x in f.getlist('foto') if x.isdigit()}
        quitar_rep = f.get('quitar_repetidas') == '1'
        if ids or quitar_rep:
            r = _verif_pasar_fotos(emp, prod, c, reg, [x for x in comp['fotos_bultos'] if x.id in ids], quitar_repetidas=quitar_rep)
            borrar = r['borrar']
            avisos += r['avisos']
            if r['quitadas']:
                hechos.append(f"{r['quitadas']} foto(s) repetida(s) quitadas")
            if r['copiadas']:
                hechos.append(f"{r['copiadas']} foto(s)")
        # 4) IMPORTACIÓN
        if f.get('ap_importacion') == '1':
            marcar = f.get('importacion') == '1'
            antes = es_importacion(emp, prod.id)
            if _verif_marcar_importacion(emp, prod, marcar, bultos[0]):
                _verif_cambio(emp, prod, c, reg, 'IMPORTACION', 'Sí' if antes else 'No', 'Sí' if marcar else 'No', None, bultos)
                hechos.append('importación ' + ('marcada' if marcar else 'quitada'))
        # 5) PACKING LIST(S): al movimiento del Kardex del ajuste (si hubo) y al historial del producto
        docs_ids = {int(x) for x in f.getlist('doc') if x.isdigit()}
        mov = getattr(reg, '_mov_creado', None) if reg else None
        for d in comp['docs']:
            if d.id not in docs_ids or (d.id in comp['docs_hechos'] and mov is None):
                continue
            detalle = 'Guardado en el historial del producto'
            if mov is not None:
                db.session.flush()
                try:
                    key = _verif_copiar_s3(d.s3_key, f"kardex/{'importbolts' if emp == 'IMPORTBOLTS' else 'anclajes'}/packing")
                except Exception:
                    app.logger.exception("Verificación: no se pudo copiar el packing list %s", d.id)
                    avisos.append(f'el packing list «{d.titulo or d.nombre}» no se pudo adjuntar al Kardex')
                    continue
                doc_mov = MovimientoDocumento(origen=emp, tipo_documento='PACKING_LIST', s3_key=key,
                                              nombre_original=(d.titulo or d.nombre or 'packing list')[:190] + ('.' + d.s3_key.rsplit('.', 1)[-1] if '.' in d.s3_key else ''),
                                              content_type=(d.mime or '')[:50] or None, subido_por_id=session.get('user_id'))
                if emp == 'IMPORTBOLTS':
                    doc_mov.movimiento_ib_id = mov.id
                else:
                    doc_mov.movimiento_id = mov.id
                db.session.add(doc_mov)
                detalle = f'Adjuntado al movimiento del Kardex del ajuste (#{mov.id})'
            _verif_cambio(emp, prod, c, reg, 'PACKING', None, d.titulo or d.nombre, f"{detalle}. Documento de la verificación #{d.id}", bultos)
            hechos.append('packing list')
        # v45: lo contado en esta verificación queda como stock de cada paleta
        if f.get('ap_stock') == '1' and '_pal_desde_verificacion' in globals():
            if _pal_desde_verificacion(emp, prod.id, c.id):
                hechos.append('paletas al día con lo contado')
        # v44.6: el Kardex queda con sus saldos en orden de fecha (movimientos con fecha atrasada); el stock no cambia
        db.session.flush()
        n_kx = _kardex_resaldar(ProductMovementImportBolts if emp == 'IMPORTBOLTS' else ProductMovement, prod.id)
        if n_kx:
            hechos.append(f"saldos del Kardex ordenados por fecha ({n_kx} mov.)")
            _verif_cambio(emp, prod, c, reg, 'KARDEX', None, f"{n_kx} saldo(s) rehechos en orden de fecha",
                          "Movimientos registrados con fecha atrasada; el stock no cambió", bultos)
        if not hechos:
            db.session.rollback()
            flash('NO se actualizó el inventario: ' + ('; '.join(avisos) if avisos else 'no marcaste nada (o ya estaba igual)') + '.', 'error')
            return redirect(destino)
        registrar_log(f"Actualizó el inventario {VERIF_EMPRESAS[emp]} de {prod.sku} desde la verificación «{c.nombre}»: "
                      + ', '.join(hechos), 'bi-arrow-repeat', 'text-success')
        for b in bultos:
            b.anotar(session.get('nombre'), 'INVENTARIO ACTUALIZADO', ', '.join(hechos))
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Verificación: no se pudo actualizar el inventario")
        flash(f'No se pudo actualizar (no se cambió nada): {e}', 'error')
        return redirect(destino)
    _verif_borrar_s3(borrar)
    flash(f"Inventario {VERIF_EMPRESAS[emp]} de {prod.sku} actualizado: " + ', '.join(hechos) + '.', 'success')
    if avisos:
        flash('Pero no todo pasó: ' + '; '.join(avisos) + '.', 'warning')
    return redirect(destino)


# ------------------------------------------------ historial del producto (botón "Verificación" de los inventarios) ------------------------------------------------
def _verif_con_historial():
    if 'verif_con_hist' not in g:
        res = {'ANCLAJES': set(), 'IMPORTBOLTS': set()}
        try:
            if _asegurar_verif():
                for emp, pid in db.session.query(VerifCambio.empresa, VerifCambio.product_id).distinct().all():
                    res.setdefault(emp, set()).add(pid)
                for emp, a, i in db.session.query(VerifBulto.empresa, VerifBulto.product_id, VerifBulto.product_importbolts_id) \
                        .filter(VerifBulto.anulado.is_(False)).distinct().all():
                    pid = i if emp == 'IMPORTBOLTS' else a
                    if pid:
                        res.setdefault(emp, set()).add(pid)
        except Exception:
            db.session.rollback()
        g.verif_con_hist = res
    return g.verif_con_hist


def verif_historial_url(origen, pid):
    """URL del historial de verificación del producto, o None si nunca se verificó."""
    if _verif_rol() not in VERIF_ROLES_VER:
        return None
    try:
        emp = 'IMPORTBOLTS' if str(origen).upper() == 'IMPORTBOLTS' else 'ANCLAJES'
        if int(pid) in _verif_con_historial().get(emp, set()):
            return url_for('verif_producto', emp=emp, pid=int(pid))
    except (TypeError, ValueError):
        pass
    return None


app.add_template_global(verif_historial_url, 'verif_historial_url')


@app.route('/verificacion/producto/<emp>/<int:pid>')
def verif_producto(emp, pid):
    """Todo lo de la verificación por bulto de UN producto: cambios aplicados al inventario, bultos, packing lists y fotos."""
    if not _verif_puede(VERIF_ROLES_VER):
        return _verif_denegado()
    _asegurar_verif()
    emp = 'IMPORTBOLTS' if emp.upper() == 'IMPORTBOLTS' else 'ANCLAJES'
    prod = _verif_producto(emp, pid)
    if not prod:
        return "Producto no encontrado", 404
    campo = VerifBulto.product_importbolts_id if emp == 'IMPORTBOLTS' else VerifBulto.product_id
    bultos = VerifBulto.query.filter(VerifBulto.empresa == emp, campo == pid).order_by(VerifBulto.id.desc()).all()
    cambios = VerifCambio.query.filter_by(empresa=emp, product_id=pid).order_by(VerifCambio.id.desc()).all()
    docs, vistos = [], set()
    for b in bultos:
        if b.packing_doc and b.packing_doc.id not in vistos and not b.anulado:
            vistos.add(b.packing_doc.id)
            docs.append(b.packing_doc)
    return render_template('verif_producto.html', emp=emp, prod=prod, bultos=bultos, cambios=cambios, docs=docs,
                           empresas=VERIF_EMPRESAS, campos_txt=VERIF_CAMPOS_TXT, importacion=es_importacion(emp, pid),
                           gestion=_verif_rol() in VERIF_ROLES_GESTION)



# ------------------------------------------------ v43.10 · datos de importación en el inventario ------------------------------------------------
def _verif_imp_info_todos():
    """{(empresa, product_id): [packing lists del producto, el más reciente primero]} (una consulta por página, en g)."""
    if 'verif_imp_info' not in g:
        res = {}
        try:
            if _asegurar_verif():
                filas = (db.session.query(VerifBulto.empresa, VerifBulto.product_id, VerifBulto.product_importbolts_id, VerifDoc)
                         .join(VerifDoc, VerifDoc.id == VerifBulto.packing_doc_id)
                         .filter(VerifBulto.anulado.is_(False), VerifDoc.activo.is_(True))
                         .order_by(VerifDoc.fecha_llegada.desc().nullslast(), VerifDoc.id.desc()).all())
                for emp, a, i, d in filas:
                    pid = i if emp == 'IMPORTBOLTS' else a
                    if not pid:
                        continue
                    lista = res.setdefault((emp, pid), [])
                    if d not in lista:
                        lista.append(d)
        except Exception:
            db.session.rollback()
            app.logger.exception("Verificación: no se pudo leer los datos de importación")
        g.verif_imp_info = res
    return g.verif_imp_info


def verif_importacion_info(origen, pid):
    """Para los inventarios: el packing list (importación) más reciente del producto con proveedor, fecha de llegada, Nº y
    los enlaces para ver / descargar el PDF. None si no tiene o si el rol no ve la verificación."""
    if _verif_rol() not in VERIF_ROLES_VER:
        return None
    try:
        emp = 'IMPORTBOLTS' if str(origen).upper() == 'IMPORTBOLTS' else 'ANCLAJES'
        docs = _pal_docs_producto(emp, pid) if '_pal_docs_producto' in globals() else None   # v45: los de sus paletas
        if docs is None:
            docs = _verif_imp_info_todos().get((emp, int(pid)))
    except (TypeError, ValueError):
        return None
    if not docs:
        return None
    d = docs[0]
    # v43.19: TODAS sus importaciones (un producto puede venir en la Nº 27 y en la Nº 30)
    lista = [{'id': x.id, 'numero': x.numero_importacion, 'tag': x.etiqueta_corta, 'titulo': x.titulo or x.nombre,
              'info': x.info_corta, 'ver': url_for('verif_doc', did=x.id),
              'descargar': url_for('verif_doc', did=x.id, download=1), 'ext': (x.ext or 'pdf').upper()} for x in docs]
    provs = []
    for x in docs:
        if x.proveedor and x.proveedor not in provs:
            provs.append(x.proveedor)
    if len(docs) > 1:
        llegadas = ' · '.join((('Nº' + x.numero_importacion + ' ') if x.numero_importacion else '')
                              + (('llegó ' + x.fecha_llegada.strftime('%d/%m')) if x.fecha_llegada else '') for x in docs)
        resumen = llegadas + ((' · ' + ', '.join(provs)) if provs else '')
    else:
        resumen = ' · '.join(t for t in [('llegó ' + d.fecha_llegada.strftime('%d/%m/%Y')) if d.fecha_llegada else '',
                                         d.proveedor or ''] if t)
    return {'id': d.id, 'titulo': d.titulo or d.nombre, 'proveedor': d.proveedor, 'numero': d.numero_importacion,
            'fecha': d.fecha_llegada.strftime('%d/%m/%Y') if d.fecha_llegada else None,
            'ver': url_for('verif_doc', did=d.id), 'descargar': url_for('verif_doc', did=d.id, download=1),
            'otros': len(docs) - 1, 'ext': (d.ext or 'pdf').upper(), 'docs': lista, 'resumen': resumen}


app.add_template_global(verif_importacion_info, 'verif_importacion_info')


# ------------------------------------------------ v43.11 · filtrar los inventarios por importación (packing list) ------------------------------------------------
def _verif_doc_productos(did):
    """{(empresa, product_id)} de los productos con bultos vigentes relacionados a ese packing list."""
    res = set()
    try:
        if _asegurar_verif():
            for emp, a, i in (db.session.query(VerifBulto.empresa, VerifBulto.product_id, VerifBulto.product_importbolts_id)
                              .filter(VerifBulto.packing_doc_id == did, VerifBulto.anulado.is_(False)).distinct().all()):
                pid = i if emp == 'IMPORTBOLTS' else a
                if pid:
                    res.add((emp, pid))
            if '_pal_mapa' in globals():                 # v45: con paletas registradas manda lo de sus paletas activas
                for k, v in _pal_mapa().items():
                    if any(x.doc_id == did for x in v['activas']):
                        res.add(k)
                    else:
                        res.discard(k)
    except Exception:
        db.session.rollback()
    return res


def _verif_importacion_pedida():
    """El packing list pedido con ?importacion=<id> (solo para roles que ven la verificación)."""
    if 'verif_imp_pedida' not in g:
        g.verif_imp_pedida = None
        v = (request.args.get('importacion') or '').strip()
        if v.isdigit() and _verif_rol() in VERIF_ROLES_VER and _asegurar_verif():
            d = db.session.get(VerifDoc, int(v))
            if d and d.activo:
                g.verif_imp_pedida = d
    return g.verif_imp_pedida


def _verif_doc_etiqueta(d):
    partes = [('Nº ' + d.numero_importacion) if d.numero_importacion else None, d.proveedor,
              d.fecha_llegada.strftime('%d/%m/%Y') if d.fecha_llegada else None]
    partes = [p for p in partes if p]
    return ' · '.join(partes) if partes else (d.titulo or d.nombre or f'Packing list #{d.id}')


def verif_filtro_importacion_query(query, emp, modelo):
    """Para /inventario y /inventario_importbolts: deja solo los productos de la importación pedida."""
    d = _verif_importacion_pedida()
    if not d:
        return query
    ids = [pid for (e, pid) in _verif_doc_productos(d.id) if e == emp]
    return query.filter(modelo.id.in_(ids or [-1]))


def verif_filtro_importacion_lista(resultados):
    """Para /inventario_general (lista de dicts con 'origen' e 'id')."""
    d = _verif_importacion_pedida()
    if not d:
        return resultados
    claves = _verif_doc_productos(d.id)
    return [r for r in resultados if (r.get('origen'), r.get('id')) in claves]


def verif_importaciones_filtro(emp=None):
    """Opciones del filtro "Importación" de los inventarios: packing lists con productos, el más reciente primero."""
    if _verif_rol() not in VERIF_ROLES_VER:
        return []
    clave = 'verif_imp_filtro_' + (emp or 'todos')
    if clave not in g:
        ops = []
        try:
            if _asegurar_verif():
                q = (db.session.query(VerifDoc, db.func.count(db.distinct(db.func.coalesce(VerifBulto.product_id, VerifBulto.product_importbolts_id) * 10
                                                                          + db.case((VerifBulto.empresa == 'IMPORTBOLTS', 1), else_=0))))
                     .join(VerifBulto, VerifBulto.packing_doc_id == VerifDoc.id)
                     .filter(VerifDoc.activo.is_(True), VerifBulto.anulado.is_(False), VerifBulto.empresa != 'NINGUNO'))
                if emp:
                    q = q.filter(VerifBulto.empresa == emp)
                for d, n in q.group_by(VerifDoc.id).order_by(VerifDoc.fecha_llegada.desc().nullslast(), VerifDoc.id.desc()).all():
                    ops.append({'id': d.id, 'etiqueta': _verif_doc_etiqueta(d), 'titulo': d.titulo or d.nombre, 'n': n})
        except Exception:
            db.session.rollback()
            app.logger.exception("Verificación: no se pudo armar el filtro de importación")
        setattr(g, clave, ops)
    return getattr(g, clave)


def verif_importacion_activa():
    """El filtro de importación puesto ahora (para el aviso "Mostrando solo la importación …"), o None."""
    d = _verif_importacion_pedida()
    if not d:
        return None
    return {'id': d.id, 'etiqueta': _verif_doc_etiqueta(d), 'titulo': d.titulo or d.nombre,
            'ver': url_for('verif_doc', did=d.id), 'descargar': url_for('verif_doc', did=d.id, download=1),
            'n': len(_verif_doc_productos(d.id))}


for _f in (verif_importaciones_filtro, verif_importacion_activa):
    app.add_template_global(_f, _f.__name__)


def _dict_sin_importacion(d):
    """Filtro de template: los parámetros de la URL sin 'importacion' ni 'page' (para "Quitar filtro")."""
    return {k: v for k, v in dict(d).items() if k not in ('importacion', 'page')}


app.add_template_filter(_dict_sin_importacion, 'dict_sin_importacion')



# ------------------------------------------------ v43.12 · ¿qué hay ya en esta paleta? (aviso del formulario) ------------------------------------------------
@app.route('/verificacion/<int:cid>/api/paleta')
def verif_api_paleta(cid):
    if not _verif_puede(VERIF_ROLES_VER):
        return {'ok': False}, 403
    _asegurar_verif()
    num = _verif_num_paleta(_verif_separar_paleta(request.args.get('n'))[0] or request.args.get('n'))
    if not num:
        return {'ok': False}
    doc_id = _verif_int(request.args.get('doc')) or None
    excluir = _verif_int(request.args.get('excluir')) or None
    bultos = _verif_bultos_paleta(cid, num, doc_id, excluir=excluir)
    # la misma N° en OTROS packing lists = otras paletas (no se juntan); se avisa para que no confundan
    otros = {}
    for x in VerifBulto.query.filter(VerifBulto.campana_id == cid, VerifBulto.anulado.is_(False), VerifBulto.tipo == 'PALETA',
                                     VerifBulto.id != (excluir or 0)).all():
        if num in x.paletas and (x.packing_doc_id or None) != doc_id:
            k = _verif_doc_corto(x.packing_doc)
            otros[k] = otros.get(k, 0) + 1
    d = db.session.get(VerifDoc, doc_id) if doc_id else None
    return {'ok': True, 'paleta': num, 'picking': _verif_doc_corto(d),
            'otros': [f"{k} ({n} medida{'s' if n != 1 else ''})" for k, n in otros.items()],
            'medidas': [{'numero': x.numero, 'sku': x.sku or (x.descripcion or '')[:40], 'cantidad': x.cantidad_total or 0,
                         'lote': x.paleta_txt if x.es_lote else ''} for x in bultos]}


app.add_template_global(verif_doc_corto, 'verif_doc_corto')



# ------------------------------------------------ v43.15 · ¿el bulto ya se pasó al inventario? ¿qué cambió? ------------------------------------------------
def _verif_inv_por_bulto(c, bultos):
    """{bulto_id: {'estado': 'ACTUALIZADO' | 'INCOMPLETO' | 'REVISION' | 'PENDIENTE' | 'NO_APLICA', 'cambios': [VerifCambio...],
    'fecha', 'reg_id', 'stock_por_revision', 'falta': ['STOCK', 'UBICACION', 'FOTOS']}}.
    INCOMPLETO (v48.1) = se actualizó, pero algún dato del bulto no está en la ficha ('falta'). Solo cuentan los cambios del
    producto que el bulto tiene HOY (si se le corrigió el producto, lo anterior no vale).
    ACTUALIZADO = algún cambio de "Comparar y actualizar" incluyó a este bulto, o su conteo se aplicó en Revisión de Conteos.
    Un bulto agregado DESPUÉS de actualizar queda PENDIENTE (no entró en esa actualización)."""
    res = {}
    if not bultos:
        return res
    por_num = {}
    for x in VerifCambio.query.filter_by(campana_id=c.id).order_by(VerifCambio.id).all():
        for n in (x.bultos or '').split(','):
            n = n.strip()
            if n:
                por_num.setdefault(n, []).append(x)
    regs = {}
    ids_reg = {b.registro_auditoria_id for b in bultos if b.registro_auditoria_id}
    if ids_reg:
        regs = {r.id: r for r in RegistroAuditoria.query.filter(RegistroAuditoria.id.in_(ids_reg)).all()}
    con_prod = [b for b in bultos if b.empresa != 'NINGUNO' and (b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id)]
    cambios_de, reg_de = {}, {}
    for b in con_prod:
        pid = b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id
        cambios_de[b.id] = [x for x in por_num.get(b.numero, []) if x.empresa == b.empresa and x.product_id == pid]
        reg = regs.get(b.registro_auditoria_id)
        reg_de[b.id] = reg if reg and _verif_reg_es_de(reg, b) else None
    falta = _verif_falta_por_bulto(c, con_prod, cambios_de, reg_de) if con_prod else {}
    for b in bultos:
        if b.id not in cambios_de:
            res[b.id] = {'estado': 'NO_APLICA', 'cambios': []}
            continue
        cambios, reg = cambios_de[b.id], reg_de[b.id]
        stock_rev = bool(reg and reg.estado_registro == 'APLICADO' and not any(x.campo == 'STOCK' for x in cambios))
        if cambios or stock_rev:
            fechas = [x.fecha for x in cambios if x.fecha]
            res[b.id] = {'estado': 'INCOMPLETO' if falta.get(b.id) else 'ACTUALIZADO', 'cambios': cambios, 'falta': falta.get(b.id, []), 'fecha': max(fechas) if fechas else None,
                         'reg_id': reg.id if reg else None, 'stock_por_revision': stock_rev}
        elif reg and reg.estado_registro in ('PENDIENTE', 'APROBADO'):
            res[b.id] = {'estado': 'REVISION', 'cambios': [], 'reg_id': reg.id, 'falta': falta.get(b.id, [])}
        else:
            res[b.id] = {'estado': 'PENDIENTE', 'cambios': [], 'falta': falta.get(b.id, [])}
    return res



# ------------------------------------------------ v43.17 · "#15 (28-10)" en la ubicación del inventario → enlace al packing ------------------------------------------------
def verif_ubic_links(texto, origen, pid):
    """Pone enlace al packing list en cada "(28-10)" / "(Nº30)" de la ubicación de un producto (solo si ese packing está
    relacionado al producto por sus bultos). Devuelve HTML seguro."""
    from markupsafe import Markup, escape
    t = str(texto or '')
    if '(' not in t or _verif_rol() not in VERIF_ROLES_VER:
        return t
    try:
        emp = 'IMPORTBOLTS' if str(origen).upper() == 'IMPORTBOLTS' else 'ANCLAJES'
        docs = _verif_imp_info_todos().get((emp, int(pid))) or []
    except (TypeError, ValueError):
        return t
    if not docs:
        return t
    por_tag = {}
    for d in docs:
        por_tag.setdefault(d.etiqueta_corta.upper(), d)

    def enlace(m):
        tag = m.group(1)
        d = por_tag.get(tag.upper())
        if not d:
            return str(escape(m.group(0)))
        return (f'(<a href="{url_for("verif_doc", did=d.id)}" target="_blank" class="text-decoration-none" '
                f'onclick="event.stopPropagation()" title="{escape(d.info_corta)} — ver packing list">{escape(tag)}</a>)')
    partes, ult = [], 0
    for m in re.finditer(r'\(([^()]{2,20})\)', t):
        partes.append(str(escape(t[ult:m.start()])))
        partes.append(enlace(m))
        ult = m.end()
    partes.append(str(escape(t[ult:])))
    return Markup(''.join(partes))


app.add_template_global(verif_ubic_links, 'verif_ubic_links')


def verif_ubic_corta(texto):
    """Para la celda del inventario (el texto completo queda en el detalle): 'ALMACEN 2 · PALETAS #1 (17-09), #3 (17-09)' →
    'Alm. 2 · #1, #3 (17-09)'; 'ANAQUEL #8 CASILLERO A3' → 'Anaq. #8 · A3'."""
    t = re.sub(r'\bALMAC[EÉ]N\s+(?=\d)', 'Alm. ', str(texto or ''), flags=re.I)
    t = re.sub(r'\bANAQUEL\s+(#?\w+)\s+CASILLERO\s+(?=\w)', r'Anaq. \1 · ', t, flags=re.I)
    t = re.sub(r'\bPALETAS?\s+(?=#)', '', t, flags=re.I)
    antes = None
    while antes != t:                                                      # la misma llegada seguida se escribe una sola vez
        antes, t = t, re.sub(r' (\([^()]{2,20}\))(, #[^,()]+ \1)', r'\2', t, count=1)
    return t


app.add_template_global(verif_ubic_corta, 'verif_ubic_corta')



# ------------------------------------------------ v43.18 · paleta SIN packing: ¿es la #15 de qué importación? → unir ------------------------------------------------
def _verif_pal_otros_picking(b):
    """Si el bulto es una PALETA sin packing list, las paletas con el mismo N° en los packing de la verificación:
    [{'doc': VerifDoc, 'medidas': [bultos]}] para ofrecer "Es esta: unir"."""
    if b.anulado or b.tipo != 'PALETA' or b.packing_doc_id or not b.paletas:
        return []
    grupos = {}
    for x in VerifBulto.query.filter(VerifBulto.campana_id == b.campana_id, VerifBulto.anulado.is_(False),
                                     VerifBulto.tipo == 'PALETA', VerifBulto.packing_doc_id.isnot(None),
                                     VerifBulto.id != b.id).order_by(VerifBulto.id).all():
        if any(p in x.paletas for p in b.paletas):
            grupos.setdefault(x.packing_doc_id, {'doc': x.packing_doc, 'medidas': []})['medidas'].append(x)
    return [g_ for g_ in grupos.values() if g_['doc'] and g_['doc'].activo]


@app.route('/verificacion/bulto/<int:bid>/packing', methods=['POST'])
def verif_bulto_packing(bid):
    """Asigna el packing list (picking) a un bulto: así la paleta #15 sin packing se une con la #15 de esa importación
    (misma hoja A4). No toca el inventario."""
    b = VerifBulto.query.get_or_404(bid)
    if not _verif_puede_editar(b):
        flash('No puedes cambiar este bulto (verificación cerrada, bulto anulado o no tienes permiso).', 'error')
        return redirect(url_for('verif_bulto', bid=b.id))
    d = db.session.get(VerifDoc, _verif_int(request.form.get('doc')) or 0)
    if not d or not d.activo or d.campana_id != b.campana_id:
        flash('Ese packing list no es de esta verificación.', 'error')
        return redirect(url_for('verif_bulto', bid=b.id))
    antes = b.packing_doc.titulo if b.packing_doc else 'sin packing list'
    b.packing_doc_id = d.id
    b.editado_por_id, b.fecha_edicion = session.get('user_id'), hora_peru()
    b.anotar(session.get('nombre'), 'PACKING LIST', f"{antes} → {d.titulo or d.nombre} (paleta {b.paleta_txt} ({d.etiqueta_corta}))")
    db.session.commit()
    n = len(_verif_bultos_paleta(b.campana_id, b.paletas[0], d.id)) if b.paletas else 1
    flash(f"Listo: {b.numero} ahora es de la paleta {b.paleta_txt} ({d.etiqueta_corta}) de {d.info_corta}. Esa paleta tiene {n} medida(s) "
          f"y salen juntas en su hoja A4.", 'success')
    return redirect(url_for('verif_bulto', bid=b.id))



# ------------------------------------------------ v43.19 · cuánto se contó en cada paleta (informativo, en el inventario) ------------------------------------------------
def _verif_bultos_por_producto():
    if 'verif_bxp' not in g:
        res = {}
        try:
            if _asegurar_verif():
                for b in (VerifBulto.query.filter(VerifBulto.anulado.is_(False), VerifBulto.empresa.in_(('ANCLAJES', 'IMPORTBOLTS')))
                          .order_by(VerifBulto.id).all()):
                    pid = b.product_importbolts_id if b.empresa == 'IMPORTBOLTS' else b.product_id
                    if pid:
                        res.setdefault((b.empresa, pid), []).append(b)
        except Exception:
            db.session.rollback()
        g.verif_bxp = res
    return g.verif_bxp


def _verif_con_cambio():
    """{(empresa, product_id)} con algún cambio hecho desde la verificación (una consulta, en g)."""
    if 'verif_con_cambio' not in g:
        g.verif_con_cambio = {(e, p) for e, p in db.session.query(VerifCambio.empresa, VerifCambio.product_id).distinct().all()}
    return g.verif_con_cambio


def verif_paletas_producto(origen, pid):
    """Para los inventarios: lo CONTADO por paleta del producto ('#15 (02-09)': 11,950), la fecha (actualizado al
    inventario o, si no, contado) y lo que se movió en el Kardex desde entonces. Es informativo: no descuenta salidas."""
    if _verif_rol() not in VERIF_ROLES_VER:
        return None
    try:
        emp = 'IMPORTBOLTS' if str(origen).upper() == 'IMPORTBOLTS' else 'ANCLAJES'
        vivo = _pal_vivo(emp, pid) if '_pal_vivo' in globals() else None   # v45: stock por paleta en vivo
        if vivo is not None:
            return vivo if vivo['paletas'] else None
        bultos = _verif_bultos_por_producto().get((emp, int(pid)))
    except (TypeError, ValueError):
        return None
    if not bultos:
        return None
    agrup = {}
    for b in bultos:
        ref = b.paleta_ref if b.tipo == 'PALETA' and b.paletas else ('suelto' + ((' ' + b.ref_bulto) if b.ref_bulto else ''))
        llegada = b.packing_doc.fecha_llegada if b.packing_doc else None
        num = b.paletas[0] if b.paletas else ''
        it = agrup.setdefault(ref, {'ref': ref, 'cantidad': 0, 'bultos': [], 'orden': (
            0 if b.paletas else 1, int(num) if num.isdigit() else 9999, llegada.toordinal() if llegada else 0, ref)})
        it['cantidad'] += b.cantidad_total or 0
        it['bultos'].append(b.numero)
    items = sorted(agrup.values(), key=lambda x: x['orden'])
    cambio = (VerifCambio.query.filter_by(empresa=emp, product_id=int(pid), campo='STOCK')
              .order_by(VerifCambio.id.desc()).first())
    if cambio and cambio.fecha:
        fecha, etiqueta = cambio.fecha, 'actualizado'
    else:
        fecha, etiqueta = max((b.fecha for b in bultos if b.fecha), default=None), 'contado'
    mov = None
    try:
        mov = _verif_mov_desde(emp, int(pid), fecha) if fecha else None
    except Exception:
        db.session.rollback()
    # v48.1: nada de lo contado se pasó con "Comparar y actualizar" ni se aplicó en Revisión: que se note en el inventario
    sin_pasar = not cambio and not any(b.registro_auditoria and b.registro_auditoria.estado_registro == 'APLICADO' for b in bultos) \
        and (emp, int(pid)) not in _verif_con_cambio()
    return {'paletas': items, 'total': sum(x['cantidad'] for x in items), 'etiqueta': etiqueta, 'sin_pasar': sin_pasar,
            'fecha': fecha.strftime('%d/%m') if fecha else '', 'mov': mov}


app.add_template_global(verif_paletas_producto, 'verif_paletas_producto')
