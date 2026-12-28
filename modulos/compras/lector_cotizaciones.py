# flake8: noqa
# =====================================================================================
# COMPRAS · LECTOR DE COTIZACIONES EN PDF (lo usa el comparador: modulos/compras/comparador.py)
# Lee la cotización de un proveedor (PDF con texto, no escaneado) y saca: proveedor, RUC, N°, fecha, validez, moneda, tipo de
# cambio, condición de pago, totales y la tabla de ítems (código, descripción, U.M., cantidad, peso, precio y total).
# No depende del formato de un proveedor en particular: busca la cabecera de la tabla y reparte cada palabra en su columna.
# También ENTIENDE el producto (tipo, medidas en mm, largo, calidad y acabado) para emparejar ítems iguales escritos distinto:
#     'REDONDO PULIDO SAE 1045 1.1/2" X 6M'  ~  'REDONDO LISO PULIDO A-36 1.1/2" x 6 mt'  (misma medida, OTRA calidad)
# No usa la base de datos ni servicios de internet. app.py lo carga con los demás (lista MODULOS_EN_ARCHIVOS). Ver MAPA.md.
# =====================================================================================
import io
import math
import re
import unicodedata
from datetime import date, timedelta


class CotizacionIlegible(Exception):
    """El PDF no se pudo leer (escaneado, con clave o dañado). El mensaje es para el usuario."""


CQ_MAX_PAGINAS = 12
CQ_MAX_ITEMS = 150


def _cq_norm(t):
    """MAYÚSCULAS sin tildes y con un solo espacio."""
    t = unicodedata.normalize('NFD', str(t or '').replace('”', '"').replace('“', '"').replace('″', '"').replace("''", '"').replace('’', "'"))
    return ' '.join(''.join(c for c in t if unicodedata.category(c) != 'Mn').upper().split())


def _cq_num(t):
    """'3,428.26' / '3.428,26' / 'S/ 57.14' -> número (None si no es un número)."""
    s = re.sub(r'(US\$|S/\.?|USD|PEN|\$|\s)', '', str(t if t is not None else ''), flags=re.I).strip('%:*')
    if not re.fullmatch(r'-?[\d.,]*\d[\d.,]*', s):
        return None
    s = s.strip('.,') if s[-1] in '.,' else s
    if ',' in s and '.' in s:
        s = s.replace(',', '') if s.rfind('.') > s.rfind(',') else s.replace('.', '').replace(',', '.')
    elif ',' in s:
        s = s.replace(',', '') if re.fullmatch(r'-?\d{1,3}(,\d{3})+', s) else s.replace(',', '.')
    elif re.fullmatch(r'-?\d{1,3}(\.\d{3}){2,}', s):
        s = s.replace('.', '')
    try:
        return float(s)
    except ValueError:
        return None


# ---------------------------- LA TABLA DE ÍTEMS ----------------------------
_CQ_VOCAB_CAB = set('''N NO NRO NUM ITEM IT POS LINEA COD CODIGO SKU ARTICULO DESCRIPCION DESCRIP PRODUCTO PRODUCTOS DETALLE CONCEPTO MATERIAL
    UND UNID UNIDAD UNIDADES UM U M MEDIDA CANT CANTIDAD CTD QTY PESO KG KGS KILOS SUBT SUB TOTAL SUBTOTAL TOTALES PRECIO VALOR UNIT UNITARIO UNI UN P V PU VU
    IMPORTE MONTO VENTA DSCTO DCTO DESC DESCUENTO DESCTO IGV SIN CON INC INCL INCLUYE USD US S PEN SOLES DOLARES DE POR X NETO BRUTO ENTREGA PLAZO STOCK
    DISPONIBILIDAD MARCA ESTADO TON TM REF REFERENCIA TIEMPO DIAS'''.split())


def _cq_campo_cabecera(texto):
    """A qué campo corresponde el título de una columna (None si no es una columna conocida)."""
    t = ' '.join(re.sub(r'[^A-Z0-9%/ ]', ' ', _cq_norm(texto)).split())
    t = ' '.join(re.sub(r'\b(USD|US|PEN|SOLES|DOLARES|S/)(?=\s|$)', ' ', t).split())
    if not t:
        return None
    if re.fullmatch(r'(N|NO|NRO|NUM|ITEM|ITEMS|IT|POS|LINEA|N O)', t):
        return 'item'
    if re.search(r'DSCTO|DCTO|DESCUENTO|DESCTO|^DESC %|% ?DESC|^%$', t):
        return 'dscto'
    if re.search(r'PESO|\bKGS?\b|KILOS', t):
        if re.search(r'TOTAL|SUBT|\bTOT\b', t):
            return 'peso_total'
        if re.search(r'UNIT|UNID|\bUN\b|\bUND\b|X PZA|/', t) and not re.search(r'PRECIO|VALOR|\bP ?U\b', t):
            return 'peso_unit'
        if re.search(r'PRECIO|VALOR|IMPORTE', t):
            return 'pu_kg'
        return 'peso'
    if re.search(r'DESCRIP|PRODUCTO|DETALLE|CONCEPTO|^MATERIAL|^ARTICULO', t):
        return 'descripcion'
    if re.search(r'^COD|SKU|^REF', t):
        return 'codigo'
    if re.search(r'CANT|\bCTD\b|\bQTY\b', t):
        return 'cantidad'
    if re.search(r'^(P|V|PRECIO|VALOR|COSTO|IMPORTE)\b.*\b(U|UN|UNI|UNIT|UNID|UNITARIO)\b|^(PU|VU)\b|^UNITARIO|^PRECIO$|^PRECIO NETO$|^P NETO$', t):
        return 'pu'
    if re.search(r'^(UND|UNID|UNIDAD|UNIDADES|UM|U M|U/M|UNI|MEDIDA)\b', t):
        return 'um'
    if re.search(r'ENTREGA|PLAZO|STOCK|DISPONIB', t):
        return 'entrega'
    if re.fullmatch(r'I ?G ?V( 18)?( ?%)?', t):
        return 'igv'
    if re.search(r'TOTAL|IMPORTE|MONTO|VENTA', t):
        return 'total'
    return None


def _cq_lineas(palabras, tol=3.0):
    """Agrupa las palabras en renglones (por el centro de la letra) y las ordena de izquierda a derecha."""
    lineas = []
    for w in sorted(palabras, key=lambda w: ((w['top'] + w['bottom']) / 2, w['x0'])):
        yc = (w['top'] + w['bottom']) / 2
        if lineas and abs(yc - lineas[-1]['y']) <= tol:
            lineas[-1]['w'].append(w)
        else:
            lineas.append({'y': yc, 'w': [w]})
    for l in lineas:
        l['w'].sort(key=lambda w: w['x0'])
        l['txt'] = ' '.join(w['text'] for w in l['w'])
    return lineas


def _cq_celdas(linea):
    """Une las palabras vecinas de un renglón en 'celdas' (separadas por un espacio grande)."""
    celdas = []
    for w in linea['w']:
        alto = max(w['bottom'] - w['top'], 5)
        if celdas and w['x0'] - celdas[-1]['x1'] <= alto * 0.62:
            celdas[-1]['x1'] = max(celdas[-1]['x1'], w['x1'])
            celdas[-1]['txt'] += ' ' + w['text']
        else:
            celdas.append({'x0': w['x0'], 'x1': w['x1'], 'txt': w['text'], 'y': linea['y']})
    return celdas


def _cq_buscar_cabecera(lineas):
    """La cabecera de la tabla: el renglón con más títulos conocidos, más los renglones pegados que la completan ('Valor' / 'Unitario')."""
    mejor = None
    for i, l in enumerate(lineas):
        campos = {_cq_campo_cabecera(c['txt']) for c in _cq_celdas(l)} - {None}
        if len(campos) >= 3 and campos & {'descripcion', 'codigo'} and campos & {'cantidad', 'pu', 'total', 'peso_total', 'pu_kg'}:
            if mejor is None or len(campos) > mejor[1]:
                mejor = (i, len(campos))
    if mejor is None:
        return None
    i = mejor[0]
    usados = [i]
    for paso in (-1, 1):
        j = i + paso
        while 0 <= j < len(lineas) and abs(lineas[j]['y'] - lineas[i]['y']) <= 17:
            toks = re.sub(r'[^A-Z0-9 ]', ' ', _cq_norm(lineas[j]['txt'])).split()
            if not toks or any(t not in _CQ_VOCAB_CAB for t in toks):
                break
            usados.append(j)
            j += paso
    celdas = []
    for j in sorted(usados):
        for c in _cq_celdas(lineas[j]):
            igual = next((x for x in celdas if min(x['x1'], c['x1']) - max(x['x0'], c['x0']) > 0), None)
            if igual:
                igual['txt'] += ' ' + c['txt']
                igual['x0'], igual['x1'] = min(igual['x0'], c['x0']), max(igual['x1'], c['x1'])
            else:
                celdas.append(dict(c))
    cols, vistos = [], set()
    for c in sorted(celdas, key=lambda c: c['x0']):
        campo = _cq_campo_cabecera(c['txt'])
        if campo in vistos and campo in ('descripcion', 'cantidad', 'um', 'codigo', 'item'):
            campo = None
        if campo == 'codigo' and not any(_cq_campo_cabecera(x['txt']) == 'descripcion' for x in celdas):
            campo = 'descripcion'
        vistos.add(campo)
        cols.append({'campo': campo, 'titulo': _cq_norm(c['txt']), 'x0': c['x0'], 'x1': c['x1']})
    return {'desde': min(usados), 'hasta': max(usados), 'cols': cols}


_CQ_FIN_TABLA = re.compile(r'^\W*(SUB ?-? ?TOTAL|TOTAL|TOTALES|SON ?:|I\.?G\.?V|OP\.? ?(GRAV|INAF|EXON)|OPERACION|VALOR (DE )?VENTA|OBSERVACI|CONDICION|IMPORTE TOTAL|'
                           r'PESO (TOTAL|REFERENCIAL)|FORMA DE PAGO|MONTO TOTAL|DESCUENTO|NOTAS?\b ?:?|TERMINOS|CUENTAS?\b|VALIDEZ|PLAZO DE|TIEMPO DE|PAGINA|DESCRIPCION DEL PAGO)')


def _cq_columnas(cols, lineas_cuerpo):
    """Límite entre columnas = el espacio en blanco más ancho entre un título y el siguiente (mirando todas las filas)."""
    ocupados = sorted([(w['x0'], w['x1']) for l in lineas_cuerpo for w in l['w']] + [(c['x0'], c['x1']) for c in cols])
    for a, b in zip(cols, cols[1:]):
        ca, cb = (a['x0'] + a['x1']) / 2, (b['x0'] + b['x1']) / 2
        mejor, fin = (0, (a['x1'] + b['x0']) / 2), ca
        for x0, x1 in ocupados:
            if x1 <= ca:
                continue
            if x0 >= cb:
                x0 = cb
            if x0 - fin > mejor[0]:
                mejor = (x0 - fin, (x0 + fin) / 2)
            fin = max(fin, x1)
            if fin >= cb:
                break
        a['lim'] = mejor[1]
    cols[-1]['lim'] = 10 ** 6
    return cols


def _cq_repartir(linea, cols):
    """Las palabras de un renglón en su columna: {n° de columna: 'texto'}."""
    r = {}
    for w in linea['w']:
        xc = (w['x0'] + w['x1']) / 2
        n = next(i for i, c in enumerate(cols) if xc <= c['lim'])
        r[n] = (r[n] + ' ' if n in r else '') + w['text']
    return r


def _cq_filas(lineas, cols):
    """Une los renglones de cada ítem (la descripción puede ocupar varios, debajo o alrededor de los números)."""
    n_num = [i for i, c in enumerate(cols) if c['campo'] in ('pu', 'total', 'pu_kg')]
    n_cant = [i for i, c in enumerate(cols) if c['campo'] == 'cantidad']
    n_desc = [i for i, c in enumerate(cols) if c['campo'] in ('descripcion', 'codigo', None)]
    filas, sueltos = [], []
    for l in lineas:
        r = _cq_repartir(l, cols)
        es_ancla = any(_cq_num(r.get(i)) is not None for i in n_num) and (not n_cant or any(_cq_num((r.get(i) or '').split()[0] if r.get(i) else '') is not None for i in n_cant))
        if es_ancla:
            filas.append({'y': l['y'], 'lineas': [(l['y'], r)]})
        elif all(i in n_desc for i in r):
            sueltos.append((l['y'], r))
    if not filas:
        return []
    centrado = any(y < filas[0]['y'] - 1 for y, _ in sueltos)       # hay descripción ARRIBA del primer precio: los números van centrados
    paso = min([b['y'] - a['y'] for a, b in zip(filas, filas[1:])] or [60])
    for y, r in sueltos:
        if centrado:
            f = min(filas, key=lambda f: abs(f['y'] - y))
            if abs(f['y'] - y) > max(paso, 30):
                continue
        else:
            f = next((f for f in reversed(filas) if f['y'] <= y + 1), None)
            if f is None or y - max(z for z, _ in f['lineas']) > 24:
                continue
        f['lineas'].append((y, r))
    res = []
    for f in filas:
        f['lineas'].sort(key=lambda x: x[0])
        juntas = {}
        for y, r in f['lineas']:
            for i, t in r.items():
                juntas.setdefault(i, []).append(t)
        res.append(juntas)
    return res


_CQ_COD_EN_DESC = re.compile(r'^(?=[^ ]*\d{3})[A-Z0-9]+([.\-_/][A-Z0-9]+){2,}$|^(?=[^ ]*\d{4})[A-Z0-9]{6,}$')


def _cq_item_de_fila(fila, cols):
    it = {'codigo': '', 'descripcion': '', 'um': '', 'cantidad': None, 'precio_unitario': None, 'total': None, 'dscto': None, 'peso_unitario': None,
          'peso_total': None, '_peso': None, 'entrega': ''}
    totales = []
    extra = []
    for i, c in enumerate(cols):
        partes = fila.get(i)
        if not partes:
            continue
        txt = ' '.join(' '.join(partes).split())
        campo = c['campo']
        if campo == 'descripcion':
            partes = [' '.join(p.split()) for p in partes]
            if len(partes) > 1 and not it['codigo'] and _CQ_COD_EN_DESC.match(partes[0].upper()):
                it['codigo'] = partes[0]
                partes = partes[1:]
            it['descripcion'] = ' '.join(partes)
        elif campo in ('codigo', 'um', 'entrega'):
            it[campo] = txt
        elif campo == 'cantidad':
            m = re.match(r'^([\d.,]+)\s*([A-Za-z]{1,6}\.?)?', txt)
            it['cantidad'] = _cq_num(m.group(1)) if m else None
            if m and m.group(2) and not it['um']:
                it['um'] = m.group(2)
        elif campo in ('pu', 'pu_kg'):
            it['precio_unitario'] = it['precio_unitario'] if it['precio_unitario'] is not None and campo == 'pu_kg' else _cq_num(txt)
            it['_titulo_pu'] = c['titulo']
        elif campo == 'total':
            totales.append(_cq_num(txt))
        elif campo == 'dscto':
            it['dscto'] = _cq_num(txt.replace('%', ''))
        elif campo in ('peso_unit', 'peso_total', 'peso'):
            it[{'peso_unit': 'peso_unitario', 'peso_total': 'peso_total', 'peso': '_peso'}[campo]] = _cq_num(txt)
        elif campo is None and re.search('[A-Za-z]', txt):
            extra.append(txt)
    if not it['codigo']:
        p = it['descripcion'].split(' ', 1)
        if len(p) == 2 and _CQ_COD_EN_DESC.match(p[0].upper()):
            it['codigo'], it['descripcion'] = p
    totales = [t for t in totales if t is not None]
    q, pu = it['cantidad'], it['precio_unitario']
    if totales:
        it['total'] = min(totales, key=lambda t: abs(t - q * pu)) if q and pu is not None else totales[0]
    if q is None:
        it['cantidad'] = q = 1.0
    if pu is None and it['total'] is not None and q:
        it['precio_unitario'] = round(it['total'] / q, 6)
    if it['total'] is None and it['precio_unitario'] is not None:
        it['total'] = round(q * it['precio_unitario'], 2)
    return it


def _cq_items_sin_tabla(lineas):
    """Último recurso si no hay cabecera reconocible: renglones donde cantidad x precio = total."""
    items = []
    for l in lineas:
        toks = l['txt'].split()
        nums = [(i, _cq_num(t)) for i, t in enumerate(toks) if _cq_num(t) is not None]
        if len(nums) < 3:
            continue
        (ip, pu), (it_, tot) = nums[-2], nums[-1]
        if not pu or not tot or _CQ_FIN_TABLA.match(_cq_norm(l['txt'])):
            continue
        cant = next(((i, n) for i, n in nums[:-2] if n and abs(n * pu - tot) <= max(0.02, tot * 0.002)), None)
        if not cant:
            continue
        resto = [t for i, t in enumerate(toks) if i not in (cant[0], ip, it_) and t.upper().strip('.') not in ('S/', '$', 'US$', 'USD', 'PEN')]
        um = next((t for t in resto if _cq_um(t) and t.upper().strip('.') in _CQ_UM), '')
        if um:
            resto.remove(um)
        if resto and re.fullmatch(r'\d{1,3}', resto[0]) and len(resto) > 1:
            resto = resto[1:]
        if not re.search('[A-Za-z]{3}', ' '.join(resto)):
            continue
        items.append({'codigo': '', 'descripcion': ' '.join(resto), 'um': um, 'cantidad': cant[1], 'precio_unitario': pu, 'total': tot, 'dscto': None,
                      'peso_unitario': None, 'peso_total': None, '_peso': None, 'entrega': ''})
    return items


# ---------------------------- UNIDADES DE MEDIDA ----------------------------
# Lo que escriben los proveedores -> clase de unidad. UN: una pieza (varilla, plancha, perno...).
_CQ_UM = {'UN': 'UN UND UNID UNIDAD UNIDADES UNI NIU U PZA PZ PZAS PZS PIEZA PIEZAS PC PCS EA VAR VARILLA VARILLAS VRL PL PLN PLANCHA PLANCHAS BARRA BARRAS BAR TIRA TUBO',
          'KG': 'KG KGS KGM KILO KILOS KILOGRAMO KILOGRAMOS', 'TN': 'TN TON TM TNE TONELADA TONELADAS', 'MT': 'M MT MTS MTR ML METRO METROS',
          'CTO': 'CTO CIENTO CIENTOS CEN', 'MIL': 'MIL MILLAR MILLARES MLL', 'JGO': 'JGO JGOS JUEGO JUEGOS SET KIT', 'PAR': 'PAR PARES', 'DOC': 'DOC DOCENA DZN DZ',
          'CJA': 'CJA CJ CAJA CAJAS BX', 'ROLLO': 'ROLLO ROLLOS RLL RO', 'GLN': 'GLN GL GAL GALON GALONES', 'LT': 'LT LTR L LITRO LITROS', 'BLS': 'BLS BOL BOLSA BOLSAS BG',
          'SERV': 'SERV SERVICIO ZZ SRV'}
_CQ_UM = {alias: clase for clase, lista in _CQ_UM.items() for alias in lista.split()}


def _cq_um(t):
    """Clase de la unidad de medida ('VAR' -> 'UN', 'KGM' -> 'KG'); si no se conoce, el mismo texto."""
    t = re.sub(r'[^A-Z0-9]', '', _cq_norm(t))
    return _CQ_UM.get(t, t)


# ---------------------------- ENTENDER EL PRODUCTO ----------------------------
_CQ_TIPOS = [('TUBO', r'\bTUBOS?\b|\bTUBERIA\b|\bTUB\b'), ('VIGA', r'\bVIGAS?\b'), ('CANAL', r'\bCANAL(ES)?\b'), ('ANGULO', r'\bANGULOS?\b|\bPERFIL L\b'),
             ('PLATINA', r'\bPLATINAS?\b|\bPLETINAS?\b'), ('PLANCHA', r'\bPLANCHAS?\b|\bPLCHA?S?\b|\bLAMINAS?\b'),
             ('TUERCA', r'\bTUERCAS?\b|\bNUTS?\b'), ('ARANDELA', r'\bARANDELAS?\b|\bWASHERS?\b|\bVOLANDAS?\b'), ('PERNO', r'\bPERNOS?\b|\bBOLTS?\b|\bTORNILLOS?\b'),
             ('ESPARRAGO', r'\bESPARRAGOS?\b|\bSTUDS?\b|\b(VARILLA|BARRA)S? ROSCADAS?\b'), ('CORRUGADO', r'\bCORRUGAD[OA]S?\b'),
             ('HEXAGONAL', r'\bBARRAS? HEX(AGONAL(ES)?)?\b|^HEXAGONAL'), ('CUADRADO', r'\bBARRAS? CUADRADAS?\b|\bCUADRADOS?\b'),
             ('REDONDO', r'\bREDONDOS?\b|\bBARRAS? (LISAS?|REDONDAS?)\b|\bEJES?\b|\bFIERRO LISO\b'), ('SOLDADURA', r'\bSOLDADURAS?\b|\bELECTRODOS?\b')]
_CQ_LARGOS = ('REDONDO', 'PLATINA', 'ANGULO', 'CUADRADO', 'HEXAGONAL', 'CORRUGADO', 'TUBO', 'VIGA', 'CANAL')      # se venden en varas de 6 m, 9 m, 12 m...
_CQ_PERNERIA = ('PERNO', 'ESPARRAGO', 'TUERCA', 'ARANDELA')
_CQ_CALIDADES = [
    (r'\b(?:ASTM[ -]*)?A[ -]?193(?:[ -]*(?:GR(?:ADO)?\.?)?[ -]*(B7M?|B8M?|B16))?\b', 'A193 {}'), (r'\b(?:ASTM[ -]*)?A[ -]?194(?:[ -]*(?:GR(?:ADO)?\.?)?[ -]*(2HM?|8M?|7))?\b', 'A194 {}'),
    (r'\b(?:ASTM[ -]*)?A[ -]?563(?:[ -]*(?:GR(?:ADO)?\.?)?[ -]*(DH|C|A))?\b', 'A563 {}'), (r'\b(?:ASTM[ -]*)?F[ -]?1554(?:[ -]*(?:GR(?:ADO)?\.?)?[ -]*(36|55|105))?\b', 'F1554 {}'),
    (r'\b(?:ASTM[ -]*)?A[ -]?572(?:[ -]*(?:GR(?:ADO)?\.?)?[ -]*(42|50|60|65))?\b', 'A572 {}'), (r'\b(?:ASTM[ -]*)?A[ -]?354(?:[ -]*(?:GR(?:ADO)?\.?)?[ -]*(BC|BD))?\b', 'A354 {}'),
    (r'\b(?:ASTM[ -]*)?A[ -]?516(?:[ -]*(?:GR(?:ADO)?\.?)?[ -]*(60|70))?\b', 'A516 {}'),
    (r'\b(?:ASTM[ -]*)?A[ -]?(36|53|106|283|307|325|320|449|490|500|588|615|706|992)\b', 'A{}'), (r'\b(?:ASTM[ -]*)?F[ -]?(436|959|3125|593|594)\b', 'F{}'),
    (r'\b(?:SAE|AISI)[ -]*(1\d{3}|4\d{3}|8\d{3}|5\d{3})\b', 'SAE {}'), (r'(?<![X\d.,/] )(?<![\d.,/])\b(1018|1020|1045|4140|4340)\b(?! ?(?:X|MM|M\b))', 'SAE {}'),
    (r'\b(?:INOX(?:IDABLE)?\.?|AISI|SS|ACERO INOX(?:IDABLE)?)[ -]*(?:AISI[ -]*)?(304L?|316L?|310|410|420)\b', 'INOX {}'),
    (r'\b(?:CLASE|CL|GRADO|GR|G|C)[ .-]*(4\.6|4\.8|5\.6|5\.8|6\.8|8\.8|10\.9|12\.9)\b', 'CLASE {}'), (r'(?<![\d.,/X])\b(8\.8|10\.9|12\.9)\b(?! ?(?:X|MM|M\b|"))', 'CLASE {}'),
    (r'\b(?:GRADO|GRADE|GR|G)[ .-]*(2|5|8|42|50|55|60|75|105)\b(?!/)(?!\.\d)', 'GRADO {}'), (r'\b(B7M?|B16|2HM?|DH)\b', '{}')]
_CQ_ACABADOS = [('GALVANIZADO', r'\bGALV(ANIZAD[OA]S?)?\b\.?|\bHDG\b|\bG\.?I\.?C\b'), ('ZINCADO', r'\bZINCAD[OA]S?\b|\bCINCAD[OA]S?\b|\bZINC\b'), ('PAVONADO', r'\bPAVONAD[OA]S?\b'),
                ('TROPICALIZADO', r'\bTROPICALIZAD[OA]S?\b'), ('PULIDO', r'\bPULID[OA]S?\b'), ('CALIBRADO', r'\bCALIBRAD[OA]S?\b|\bTREFILAD[OA]S?\b'),
                ('ESTRIADO', r'\bESTRIAD[OA]S?\b|\bANTIDESLIZANTE\b'), ('INOX', r'\bINOX(IDABLE)?\b')]


def _cq_producto(descripcion):
    """'REDONDO LISO PULIDO A-36 1.1/2" x 6 mt' -> tipo REDONDO, calidad A36, acabado PULIDO, medidas [38.1], largo 6000 (mm)."""
    t = ' ' + _cq_norm(descripcion) + ' '
    tipo, pos = None, 10 ** 6
    for nombre, pat in _CQ_TIPOS:
        m = re.search(pat, t.strip())
        if m and m.start() < pos:
            tipo, pos = nombre, m.start()
    calidades = []
    for pat, plantilla in _CQ_CALIDADES:
        for m in list(re.finditer(pat, t)):
            calidades.append(' '.join(plantilla.format(m.group(1) or '').split()))
        t = re.sub(pat, ' ', t)
    acabados = []
    for nombre, pat in _CQ_ACABADOS:
        if re.search(pat, t):
            acabados.append(nombre)
    if any(c.startswith('INOX') for c in calidades) and 'INOX' in acabados:
        acabados.remove('INOX')
    t = re.sub(r'[- ]\s?\d{1,2}\s?(HILOS|H|UNC|UNF|UN)\b|\b(UNC|UNF|SCH ?\d+)\b', ' ', t)
    # medidas: fracciones y pulgadas, métricas (M16), pies, metros y milímetros, en el orden en que aparecen
    pat = re.compile(r'\bM(?P<met>\d{1,3})\b(?!\d)|(?P<ent>\d{1,2})\s?[.\- ]\s?(?P<n1>\d{1,2})/(?P<d1>\d{1,2})\s?"?|(?P<n2>\d{1,2})/(?P<d2>\d{1,2})\s?"?|'
                     r'(?P<num>\d+(?:[.,]\d+)?)(?:\s?-\s?(?P<num2>\d+(?:[.,]\d+)?))?\s?(?P<u>"|PULG\b|\'|MM\b|MTS?\b|MTR\b|METROS?\b|M\b|CM\b)?')
    meds = []
    for m in pat.finditer(t):
        if m.group('met'):
            meds.append([float(m.group('met')), 'M'])
        elif m.group('n1') or m.group('n2'):
            d = float(m.group('d1') or m.group('d2'))
            if d not in (2, 4, 8, 16, 32, 64):
                continue
            meds.append([(float(m.group('ent') or 0) + float(m.group('n1') or m.group('n2')) / d) * 25.4, 'IN'])
        else:
            v = max(float(x.replace(',', '.')) for x in (m.group('num'), m.group('num2')) if x)
            u = m.group('u') or ''
            sep = t[m.end():m.end() + 2].strip()[:1] == 'X' or t[max(0, m.start() - 2):m.start()].strip()[-1:] == 'X'
            if u in ('"', 'PULG'):
                meds.append([v * 25.4, 'IN'])
            elif u == "'":
                meds.append([v * 304.8, 'FT'])
            elif u == 'MM':
                meds.append([v, 'MM'])
            elif u == 'CM':
                meds.append([v * 10, 'MM'])
            elif u:
                meds.append([v * 1000, 'MT'])
            elif sep:
                meds.append([v, ''])
    hay_pulg = any(u == 'IN' for _, u in meds)
    metrico = any(u == 'M' for _, u in meds)
    ult = len(meds) - 1
    for n, md in enumerate(meds):
        if md[1] == '':
            if tipo in _CQ_LARGOS and n == ult and md[0] <= 12 and n > 0 and not any(u == 'MT' for _, u in meds):
                md[0], md[1] = md[0] * 1000, 'MT'                       # '1" x 6' en barras: 6 metros
            elif hay_pulg and md[0] <= 40:
                md[0], md[1] = md[0] * 25.4, 'IN'                       # '3/4 x 4' en pernería: 4 pulgadas
            else:
                md[1] = 'MM'
    if metrico:
        meds = [md for md in meds if md[1] == 'M' or md[0] >= 4]        # M16 x 2.0 x 60: el 2.0 es el paso de la rosca
    largo = None
    if tipo in _CQ_LARGOS:
        cand = [md for md in meds if md[1] == 'MT' or md[0] >= 1000]
        if cand:
            largo = max(md[0] for md in cand)
            meds = [md for md in meds if md not in cand]
        medidas = sorted({round(md[0], 2) for md in meds})
    elif tipo == 'PLANCHA':
        medidas = sorted(round(md[0], 2) for md in meds)
    else:
        medidas = [round(md[0], 2) for md in meds]
    return {'tipo': tipo, 'calidades': sorted(set(calidades)), 'acabados': sorted(acabados), 'medidas': medidas, 'largo': largo,
            'palabras': set(re.findall(r'[A-Z]{3,}|\d+(?:[./]\d+)*', _cq_norm(descripcion)))}


def _cq_peso_teorico(p):
    """kg de UNA pieza según sus medidas (acero 7.85 g/cm3; inoxidable 7.93). None si no se puede calcular."""
    dens = 7.93e-6 if any(c.startswith('INOX') for c in p['calidades']) or 'INOX' in p['acabados'] else 7.85e-6
    m, l = p['medidas'], p['largo']
    if p['tipo'] == 'PLANCHA' and len(m) == 3 and m[1] >= 300:
        return round(m[0] * m[1] * m[2] * dens, 3)
    if not l or not m:
        return None
    if p['tipo'] == 'REDONDO' and len(m) == 1:
        area = math.pi / 4 * m[0] ** 2
    elif p['tipo'] == 'CUADRADO' and len(m) == 1:
        area = m[0] ** 2
    elif p['tipo'] == 'HEXAGONAL' and len(m) == 1:
        area = 0.866 * m[0] ** 2
    elif p['tipo'] == 'PLATINA' and len(m) == 2:
        area = m[0] * m[1]
    elif p['tipo'] == 'ANGULO' and len(m) == 2:
        area = m[0] * (2 * m[1] - m[0])
    else:
        return None
    return round(area * l * dens, 3)


def _cq_comparar_productos(a, b):
    """¿Es el mismo producto? Devuelve (puntaje 0-100, [diferencias]). Sin diferencias y puntaje alto = se compara directo;
    con diferencias (calidad, acabado, largo) = se propone juntos pero el usuario debe confirmar que son equivalentes."""
    com = len(a['palabras'] & b['palabras']) / max(1, len(a['palabras'] | b['palabras']))
    if a['tipo'] and b['tipo'] and a['tipo'] != b['tipo']:
        return 0, []
    if a['medidas'] and b['medidas']:
        if len(a['medidas']) != len(b['medidas']) or any(abs(x - y) > max(x, y) * 0.02 for x, y in zip(a['medidas'], b['medidas'])):
            return 0, []
    elif a['medidas'] or b['medidas'] or not (a['tipo'] and a['tipo'] == b['tipo'] and a['tipo'] not in _CQ_LARGOS + _CQ_PERNERIA + ('PLANCHA',)):
        # sin medidas que comparar (guantes, pintura, discos...): tienen que parecerse mucho las palabras
        return (round(60 * com + 30), []) if com >= 0.6 and bool(a['medidas']) == bool(b['medidas']) else (0, [])
    if not a['tipo'] and not b['tipo'] and com < 0.45:
        return 0, []
    if bool(a['tipo']) != bool(b['tipo']) and com < 0.45:
        return 0, []
    difs, puntos = [], 80
    if a['calidades'] != b['calidades']:
        if a['calidades'] and b['calidades']:
            difs.append(f"Calidad distinta: {' '.join(a['calidades'])} / {' '.join(b['calidades'])}")
            puntos -= 25
        else:
            difs.append(f"Calidad: {' '.join(a['calidades'] or b['calidades'])} en una y sin indicar en la otra")
            puntos -= 12
    if a['acabados'] != b['acabados']:
        difs.append(f"Acabado distinto: {' '.join(a['acabados']).lower() or 'sin indicar'} / {' '.join(b['acabados']).lower() or 'sin indicar'}")
        puntos -= 10
    if a['largo'] and b['largo'] and abs(a['largo'] - b['largo']) > max(a['largo'], b['largo']) * 0.02:
        difs.append(f"Largo distinto: {a['largo'] / 1000:g} m / {b['largo'] / 1000:g} m")
        puntos -= 15
    elif bool(a['largo']) != bool(b['largo']):
        difs.append(f"Largo: {(a['largo'] or b['largo']) / 1000:g} m en una y sin indicar en la otra")
        puntos -= 8
    return max(1, round(puntos + 20 * com)), difs


# ---------------------------- DATOS DE LA COTIZACIÓN ----------------------------
_CQ_MESES = {'ENE': 1, 'JAN': 1, 'FEB': 2, 'MAR': 3, 'ABR': 4, 'APR': 4, 'MAY': 5, 'JUN': 6, 'JUL': 7, 'AGO': 8, 'AUG': 8, 'SET': 9, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DIC': 12, 'DEC': 12}
_CQ_PAT_FECHA = r'\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}(?: DE)? [A-Z]{3,10}\.?,?(?: DEL?)? \d{4}'


def _cq_fecha(t):
    t = _cq_norm(t)
    try:
        m = re.search(r'(\d{4})-(\d{2})-(\d{2})', t)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.search(r'(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})', t)
        if m:
            a = int(m.group(3))
            return date(a + 2000 if a < 100 else a, int(m.group(2)), int(m.group(1)))
        m = re.search(r'(\d{1,2})(?: DE)? ([A-Z]{3})[A-Z]*\.?,?(?: DEL?)? (\d{4})', t)
        if m and m.group(2) in _CQ_MESES:
            return date(int(m.group(3)), _CQ_MESES[m.group(2)], int(m.group(1)))
    except ValueError:
        pass
    return None


_CQ_EMPRESA = re.compile(r"((?:[A-ZÑ&0-9][A-ZÑ&0-9.'\-]*[ ,]+){1,9}?(?:S\. ?A\. ?C\.?|S\. ?A\. ?A\.?|S\.? ?R\.? ?L\.?(?:TDA\.?)?|E\. ?I\. ?R\. ?L\.?|SAC|SAA|SRL|EIRL|S\. ?A\.?|SA))(?![A-Z0-9])")
_CQ_NO_PROVEEDOR = re.compile(r'\b(SRES?|SENOR(ES)?|CLIENTES?|ATENCION|ATTE|DIRIGIDO|BANCO|BCP|BBVA|SCOTIABANK|INTERBANK|REPRESENTANTE|FACTURAR|TRANSPORT|ORIGINACION)\b')


def _cq_dias_pago(cond):
    """'CH 90' -> 90 · 'Contado' -> 0 · 'Crédito 30 días' -> 30 · 'Factura a 30/60/90' -> 60 (plazo promedio). None si no se sabe."""
    t = _cq_norm(cond)
    if not t:
        return None
    if re.search(r'\d+ ?%', t):
        return None                                 # adelantos y saldos: el usuario decide cuántos días son
    dias = [int(x) for x in re.findall(r'\b(\d{1,3})\b', t) if 5 <= int(x) <= 180]
    if dias:
        return round(sum(dias) / len(dias))
    return 0 if re.search(r'CONTADO|EFECTIVO|TRANSFERENCIA|ANTICIPAD|ADELANTAD|CONTRA ?ENTREGA', t) else None


def _cq_datos(lineas, rucs_propios=(), nombres_propios=()):
    """Cabecera de la cotización a partir de los renglones de texto (todas las páginas)."""
    crudas = [l['txt'] for l in lineas]
    # cada renglón y también sus 'celdas' por separado (en un renglón puede haber dos datos: 'Cliente: X      Tipo de cambio: 3.40')
    trozos = [(c['txt'], i) for i, l in enumerate(lineas) for c in _cq_unir_etiquetas(_cq_celdas(l))]
    normas = [(_cq_norm(t), i) for t, i in trozos]
    todo = '\n'.join(_cq_norm(c) for c in crudas)
    d = {'ruc': '', 'razon_social': '', 'numero': '', 'fecha': None, 'valido_hasta': None, 'moneda': '', 'tipo_cambio': None, 'condicion_pago': '',
         'dias_pago': None, 'entrega': '', 'email': '', 'telefono': '', 'vendedor': '', 'cliente': '', 'cliente_ruc': '', 'subtotal': None, 'igv': None, 'total': None,
         'web': ''}

    def busca(pat, grupo=1, texto=None):
        m = re.search(pat, texto if texto is not None else todo)
        return m.group(grupo).strip(' :.-') if m else ''

    # --- cliente (a quién le cotizaron) y RUC del proveedor (el que no es del cliente ni nuestro)
    for t, i in normas:
        m = re.match(r'^(?:SRES?|SENOR(?:ES)?|CLIENTE|RAZON SOCIAL)\b ?\.?\(?E?S?\)?[ :.]*(.{4,})$', t)
        if m and not re.search(r'EN ATENCION|ESTIMAD', t):
            d['cliente'] = re.split(r'\s+(?:RUC|TIPO DE CAMBIO|TELEFONO|TLFN|FECHA)\b', m.group(1))[0].strip(' :.')
            zona = _cq_norm(' '.join(crudas[max(0, i - 1):i + 4]))
            m2 = re.search(r'\b((?:10|20)\d{9})\b', zona)
            d['cliente_ruc'] = m2.group(1) if m2 else ''
            break
    rucs = re.findall(r'(?<!\d)((?:10|15|17|20)\d{9})(?!\d)', re.sub(r'(?<=\d)-(?=\d$)', '', todo))
    propios = set(rucs_propios) | ({d['cliente_ruc']} if d['cliente_ruc'] else set())
    ajenos = [r for r in rucs if r not in propios]
    if ajenos:
        etiquetado = re.search(r'R\.?U\.?C\.? ?[N°ºO.:]* ?(' + '|'.join(map(re.escape, dict.fromkeys(ajenos))) + ')', todo)
        d['ruc'] = etiquetado.group(1) if etiquetado else ajenos[0]
    elif d['cliente_ruc'] and d['cliente_ruc'] not in rucs_propios and rucs.count(d['cliente_ruc']) == len(rucs) and not re.search(
            r'(SRES?|SENORES|CLIENTE)[^\n]{0,80}RUC', todo):
        d['ruc'], d['cliente_ruc'] = d['cliente_ruc'], ''
    # --- razón social del proveedor: empresas nombradas en el PDF que no sean el cliente, un banco ni nosotros
    cli = _cq_norm(d['cliente'])
    cand = {}
    for txt, i in trozos:
        n = _cq_norm(txt)
        for m in _CQ_EMPRESA.finditer(n):
            nombre = m.group(1).strip(' ,.-')
            nombre = re.sub(r'^(CUENTAS? (CORRIENTES?|BANCARIAS?)?( DE)?|A NOMBRE DE|ATENTAMENTE|POR|DE|EN|LA|EL)\s+', '', nombre).strip()
            nucleo = re.sub(r'[^A-Z0-9 ]', '', nombre)
            if len(nucleo) < 6 or (cli and (nucleo[:14] in re.sub(r'[^A-Z0-9 ]', '', cli))) or any(re.sub(r'[^A-Z0-9 ]', '', _cq_norm(p))[:12] in nucleo for p in nombres_propios if p):
                continue
            puntos = (3 if i < 6 else 0) - (6 if _CQ_NO_PROVEEDOR.search(n[:m.start() + 1]) or 'BANCO' in nombre else 0) + (2 if n.startswith(nombre[:10]) else 0) + (1 if len(nombre) > 12 else 0)
            puntos += 2 if re.search(r'CUENTAS? (CORRIENTE|BANCARIA)', n) else 0
            if puntos >= 0:
                cand[nombre] = max(cand.get(nombre, -9), puntos)
    if cand:
        d['razon_social'] = max(cand, key=lambda k: (cand[k], len(k)))
    # --- N° de cotización
    pat_num = r'(?=[A-Z0-9\-/]*\d{2})[A-Z0-9]{1,15}(?:[\-/][A-Z0-9]+){0,4}'
    m = re.search(r'(?:COTIZACION|PROFORMA|PRESUPUESTO|OFERTA|ESTIMATE|QUOTE)(?: DE VENTA)?\s?(?:N ?[°ºO.]?|NRO\.?|NUMERO|#|NO\.)? ?[:\-]?\s?\b(' + pat_num + r')\b', todo)
    if m and not _cq_fecha(m.group(1)):
        d['numero'] = m.group(1)
    else:
        for (t, i), (t2, _) in zip(normas, normas[1:]):
            if re.fullmatch(r'(COTIZACION|PROFORMA|PRESUPUESTO)( N[°ºRO.]*)?:?', t) and re.fullmatch(pat_num, t2):
                d['numero'] = t2
                break
    # --- fechas
    m = re.search(r'\bFECHA(?: DE)?(?: EMISION| COTIZACION)? ?:? ?(' + _CQ_PAT_FECHA + ')', todo)
    if m:
        d['fecha'] = _cq_fecha(m.group(1))
    if not d['fecha']:
        for t, _ in normas:
            m = None if re.search(r'IMPRES|VALID|VENC|ENTREGA', t) else re.search(_CQ_PAT_FECHA, t)
            if m and _cq_fecha(m.group(0)):
                d['fecha'] = _cq_fecha(m.group(0))
                break
    m = re.search(r'(?:VALID[OA] HASTA|VENCE|VENCIMIENTO|VALIDEZ HASTA)(?: EL)? ?:? ?(' + _CQ_PAT_FECHA + ')', todo)
    if m:
        d['valido_hasta'] = _cq_fecha(m.group(1))
    else:
        m = re.search(r'VALIDEZ[^\n]{0,45}?(\d{1,3}) ?(?:\w+ )?DIAS?|VALID[OA] POR (\d{1,3}) DIAS?', todo)
        if m and d['fecha']:
            d['valido_hasta'] = d['fecha'] + timedelta(days=int(m.group(1) or m.group(2)))
    # --- moneda y tipo de cambio
    mon = busca(r'\bMONEDA ?:? ?([A-Z$/. ]{2,20})')
    letras = busca(r'\bSON ?:? ?([A-Z0-9/ ]{10,200}?(?:SOLES|DOLARES|DOLAR))')
    usd = r'USD|US ?\$|DOLAR|DOLLAR'
    if mon and re.search(usd + r'|SOL|PEN|S/', mon):
        d['moneda'] = 'USD' if re.search(usd, mon) else 'PEN'
    elif letras:
        d['moneda'] = 'USD' if 'DOLAR' in letras else 'PEN'
    else:
        n_usd, n_pen = len(re.findall(usd, todo)), len(re.findall(r'\bS/|SOLES|\bPEN\b', todo))
        d['moneda'] = ('USD' if n_usd > n_pen else 'PEN') if n_usd or n_pen else ''
    m = re.search(r'(?:TIPO DE CAMBIO|T\.? ?C\.?)[^\d\n]{0,25}(\d[.,]\d{2,4})\b', todo)
    if m:
        d['tipo_cambio'] = _cq_num(m.group(1).replace(',', '.'))
        if not 2.5 <= d['tipo_cambio'] <= 5:
            d['tipo_cambio'] = None
    # --- pago, entrega y contacto
    for t, i in normas:
        m = re.search(r'(?:FORMA|TIPO|CONDICION(?:ES)?|MODALIDAD) DE PAGO ?:? ?(.{3,60})$', t)
        if m and re.search(r'CONTADO|CRED|CH\b|CHEQUE|LETRA|DIAS|FACT|EFECT|TRANSF|ADELANT|ANTICIP|CONTRA|\d', m.group(1)):
            d['condicion_pago'] = re.sub(r'^PAGO (AL )?', '', m.group(1)).strip(' :.-')
            break
    d['dias_pago'] = _cq_dias_pago(d['condicion_pago'])
    for t, i in normas:
        m = re.search(r'(?:PLAZO|TIEMPO|FECHA) DE ENTREGA ?:? ?(.{3,80})$|^-?ENTREGA ?: ?(.{3,80})$', t)
        if m:
            d['entrega'] = (m.group(1) or m.group(2)).strip(' :.-')
            break
    crudo = '\n'.join(crudas)
    correos = [c for c in re.findall(r'[\w.\-+]+@[\w\-]+(?:\.[\w\-]+)+', crudo) if not re.search(r'importbolts|anclajesperu', c, re.I)]
    d['email'] = correos[0].lower() if correos else ''
    m = re.search(r'\b(?:www\.)([\w\-]+(?:\.[\w\-]+)+)', crudo, re.I)
    d['web'] = m.group(1).lower() if m else (d['email'].split('@')[1] if d['email'] else '')
    m = re.search(r'(?:CEL(?:ULAR)?|TELF?|TELEFONOS?|CENTRAL|MOVIL)\b[ .:]*((?:\(?\+?51\)?[ -]?)?[\d][\d \-/()]{5,24}\d)', todo)
    d['telefono'] = ' '.join(m.group(1).split()) if m else ''
    for t, i in normas:
        m = re.search(r'(?:VENDEDOR|ASESOR(?: COMERCIAL)?|EJECUTIV[OA](?: DE VENTAS| COMERCIAL)?|REPRESENTANTE DE VENTAS) ?\(?A?\)? ?: ?([A-Z .,]{5,60})', t)
        if m:
            d['vendedor'] = m.group(1).strip()
            break
    # --- totales (el monto es el último número del renglón)
    for l in lineas:
        t = _cq_norm(l['txt'])
        for campo, pat in (('subtotal', r'\b(SUB ?-? ?TOTAL|VALOR (DE )?VENTA|OP(ERACION|\.)? ?GRAVADAS?|TOTAL GRAVAD[OA])\b'), ('igv', r'\bI\.?G\.?V\b\.?|TOTAL DE IMPUESTOS'),
                           ('total', r'(?<!SUB )(?<!SUB-)(?<!SUB - )\b(IMPORTE TOTAL|TOTAL A PAGAR|TOTAL GENERAL|PRECIO (DE )?VENTA|MONTO TOTAL|TOTAL)\b')):
            m = re.search(pat, t)
            if not m or (campo == 'total' and re.search(r'IMPUESTO|PESO|KG|GRAVAD|TOTALES|SUB ?-? ?TOTAL', t)):
                continue
            nums = [_cq_num(x) for x in re.findall(r'\d[\d.,]*', t[m.end():])]
            nums = [x for x in nums if x is not None]
            if not nums or (campo == 'igv' and nums[-1] in (18.0, 0.18)):
                continue
            if campo == 'total' and d['total'] is not None:
                if d['moneda'] == 'USD' and re.search(r'SOLES|S/', t):
                    continue                         # 'Importe Total Soles' de una cotización en dólares: es solo referencial
                if d['subtotal'] and d['igv'] and abs(d['total'] - d['subtotal'] - d['igv']) < 0.05:
                    continue
            if campo != 'total' and d[campo] is not None:
                continue
            d[campo] = nums[-1]
    return d


def _cq_unir_etiquetas(celdas):
    """'Forma de Pago :' + 'CH 90' quedan en la misma celda; dos etiquetas distintas quedan separadas."""
    res = []
    for c in celdas:
        if res and (res[-1]['txt'].rstrip().endswith(':') or c['txt'].lstrip().startswith(':') or
                    re.fullmatch(r'(SRES?|SENORES|CLIENTE|FECHA|MONEDA|RUC|N°|ATTE)\.?', _cq_norm(res[-1]['txt']))):
            res[-1] = {**res[-1], 'txt': res[-1]['txt'] + ' ' + c['txt'], 'x1': c['x1']}
        else:
            res.append(dict(c))
    return res


# ---------------------------- LEER EL PDF COMPLETO ----------------------------
def _cq_leer_pdf(contenido, rucs_propios=(), nombres_propios=()):
    """bytes del PDF -> {'datos': {...}, 'items': [...], 'avisos': [...]}. Lanza CotizacionIlegible con un mensaje claro."""
    import pdfplumber
    try:
        pdf = pdfplumber.open(io.BytesIO(contenido))
        paginas = pdf.pages[:CQ_MAX_PAGINAS]
        por_pagina = [_cq_lineas(p.dedupe_chars().extract_words(x_tolerance=2, y_tolerance=2)) for p in paginas]
        pdf.close()
    except Exception as e:
        if 'password' in f'{type(e).__name__} {e}'.lower() or 'encrypt' in str(e).lower():
            raise CotizacionIlegible('El PDF tiene clave. Ábrelo y guárdalo con "Imprimir → Guardar como PDF".')
        raise CotizacionIlegible('No se pudo abrir el PDF (puede estar dañado).')
    if sum(len(l['w']) for ls in por_pagina for l in ls) < 15:
        raise CotizacionIlegible('El PDF es una foto o un escaneo: no tiene texto que se pueda leer. Pide el PDF original al proveedor o escribe los precios a mano.')
    items, cols, seguir = [], None, True
    for lineas in por_pagina:
        if not seguir:
            break
        cab = _cq_buscar_cabecera(lineas)
        if cab:
            cols, desde = cab['cols'], cab['hasta'] + 1
        elif cols and items:
            desde = 0                                # la tabla sigue en esta página sin repetir la cabecera
        else:
            continue
        cuerpo, fin = [], False
        for l in lineas[desde:]:
            if any(_CQ_FIN_TABLA.match(_cq_norm(c['txt'])) for c in _cq_celdas(l)):
                fin = True
                break
            cuerpo.append(l)
        if not cuerpo:
            continue
        _cq_columnas(cols, cuerpo)
        nuevos = [_cq_item_de_fila(f, cols) for f in _cq_filas(cuerpo, cols)]
        nuevos = [i for i in nuevos if i['descripcion'] and i['precio_unitario'] is not None]
        items += nuevos
        if fin and nuevos and not cab:
            seguir = False
    todas = [l for ls in por_pagina for l in ls]
    if not items:
        items = _cq_items_sin_tabla(todas)
    items = items[:CQ_MAX_ITEMS]
    d = _cq_datos(todas, rucs_propios, nombres_propios)
    avisos = _cq_revisar(d, items)
    return {'datos': d, 'items': items, 'avisos': avisos}


def _cq_revisar(d, items):
    """Cuadra la suma con los totales del PDF: así se sabe si los precios son con o sin IGV, y qué es cada peso."""
    avisos = []
    suma = round(sum(i['total'] or 0 for i in items), 2)
    tol = max(0.05, 0.02 * len(items), suma * 0.0005)
    d['incluye_igv'] = False
    if not items:
        avisos.append('No se encontraron ítems: escríbelos a mano.')
    elif d['subtotal'] and abs(suma - d['subtotal']) <= tol:
        pass
    elif d['total'] and d['subtotal'] != d['total'] and abs(suma - d['total']) <= tol:
        d['incluye_igv'] = True
    elif d['total'] and abs(suma * 1.18 - d['total']) <= max(tol, d['total'] * 0.001):
        d['subtotal'] = suma
    elif d['subtotal'] or d['total']:
        avisos.append(f"La suma de los ítems leídos ({suma:,.2f}) no cuadra con el total del PDF ({(d['subtotal'] or d['total']):,.2f}): revisa si falta algún ítem o hay un descuento.")
    titulo = next((i.get('_titulo_pu') for i in items if i.get('_titulo_pu')), '')
    if items and not d['subtotal'] and not d['total']:
        d['incluye_igv'] = bool(re.search(r'(INC|CON)\w* ?(EL )?I ?G ?V', titulo))
        avisos.append('El PDF no muestra subtotal ni total: revisa si los precios son con o sin IGV.')
    suma_pesos = sum(i['_peso'] or 0 for i in items)
    for it in items:
        q = it['cantidad'] or 0
        it.pop('_titulo_pu', None)
        p = _cq_producto(it['descripcion'])
        teo = _cq_peso_teorico(p) if _cq_um(it['um']) == 'UN' or not it['um'] else None
        ps = it.pop('_peso', None)
        if ps and it['peso_unitario'] is None and it['peso_total'] is None:
            # la columna dice solo "Peso": ¿es de una pieza o de todas? Lo decide el peso teórico; si no hay, se asume el total del ítem
            es_unit = q > 1 and teo and abs(ps - teo) < abs(ps - teo * q)
            it['peso_unitario' if es_unit else 'peso_total'] = ps
        if q and it['peso_total'] and not it['peso_unitario']:
            it['peso_unitario'] = round(it['peso_total'] / q, 4)
        elif q and it['peso_unitario'] and not it['peso_total']:
            it['peso_total'] = round(it['peso_unitario'] * q, 3)
        esperado = q * (it['precio_unitario'] or 0) * (1 - (it['dscto'] or 0) / 100)
        if it['total'] and abs(esperado - it['total']) > max(0.05, it['total'] * 0.005):
            if it['dscto'] is None or abs(q * (it['precio_unitario'] or 0) - it['total']) > max(0.05, it['total'] * 0.005):
                avisos.append(f"\"{it['descripcion'][:45]}\": cantidad x precio da {esperado:,.2f} y el PDF dice {it['total']:,.2f}.")
        if it['dscto'] and it['total'] and q:
            it['precio_unitario'] = round(it['total'] / q, 6)       # el precio que cuenta es el que ya tiene el descuento
    return avisos
