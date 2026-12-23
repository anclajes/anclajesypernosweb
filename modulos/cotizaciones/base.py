# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v41 · COTIZACIONES RÁPIDAS (por vendedor). Ver MAPA.md → "## Cotizaciones".
#
#   · Cada vendedor arma, guarda y ordena SUS cotizaciones: sin revisión de Gerencia y sin pasar a Picking.
#     Las salidas de almacén siguen siendo solo de Almacén (Kardex): aprobar una cotización no mueve stock.
#   · Mismo formulario que Nueva Venta (cliente + SUNAT, directorio, contactos, inventario de Anclajes / Import Bolts,
#     servicios de fabricación, armados, descuentos, moneda y T.C.) y el MISMO PDF (pdf_cotizacion.html).
#   · Número único de la empresa por año: COT-2026-0001 (se asigna al guardar; como nada se borra, no quedan huecos).
#     Si se corrige una que ya no es borrador → revisión COT-2026-0001-R1 (la versión anterior queda en el historial).
#   · Estados (v41.6): COTIZADA → APROBADA (el cliente aceptó) → VENTA (pide OC, factura o voucher), o PERDIDA / ANULADA
#     / ANULADA (con motivo, se puede RESTAURAR). El vendedor los cambia libremente; todo queda en el historial.
#   · Quién ve qué: cada usuario solo las suyas; Gerencia (admin) ve las de todos (solo lectura de las ajenas).
#   · NADA se borra: no hay botón de eliminar cotizaciones; los contactos se DESACTIVAN (tabla cot_contacto_baja).
#   · El módulo antiguo (/nueva_venta, /historial_ventas) queda intacto; solo salió del menú.
# Este archivo NO se importa: app.py lo carga (lista MODULOS_EN_ARCHIVOS). Ver MAPA.md.
# =====================================================================================
from functools import wraps as _wraps_cot
from sqlalchemy import case
from models import Cotizacion, CotizacionItem, CotizacionKitComp, CotizacionEvento, CotizacionDoc, CotContactoBaja, CotConfig

ROLES_COT = ['vendedor', 'logistica', 'admin']          # v41.8: vendedores, Logística y Gerencia (menú y acceso)
ROLES_COT_ARMAN = ('vendedor', 'logistica')             # arman sus propias cotizaciones; Gerencia les da las empresas
ROLES_COT_VEN_TODO = ['admin']                          # Gerencia: ve las de todos (por ahora solo Gerencia)

ESTADOS_COT = {
    'COTIZADA': {'nombre': 'Cotizada', 'color': '#0369a1', 'fondo': '#e0f2fe', 'icono': 'bi-send'},
    'APROBADA': {'nombre': 'Aprobada', 'color': '#4338ca', 'fondo': '#e0e7ff', 'icono': 'bi-hand-thumbs-up'},
    'VENTA':    {'nombre': 'Venta', 'color': '#15803d', 'fondo': '#dcfce7', 'icono': 'bi-trophy'},
    'PERDIDA':  {'nombre': 'Perdida', 'color': '#b45309', 'fondo': '#fef3c7', 'icono': 'bi-x-octagon'},
    'ANULADA':  {'nombre': 'Anulada', 'color': '#475569', 'fondo': '#e2e8f0', 'icono': 'bi-slash-circle'},
}
# v41.5 · Estados que ya no se usan (se unieron). Solo para mostrar el historial antiguo y pasar los datos al estado nuevo.
ESTADOS_ANTIGUOS = {
    'BORRADOR': {'nombre': 'Borrador', 'color': '#64748b', 'fondo': '#f1f5f9', 'icono': 'bi-pencil-square', 'ahora': 'COTIZADA'},
    'ENVIADA':  {'nombre': 'Enviada', 'color': '#0369a1', 'fondo': '#e0f2fe', 'icono': 'bi-send', 'ahora': 'COTIZADA'},
}
ESTADOS_HIST = {**ESTADOS_COT, **ESTADOS_ANTIGUOS}
ESTADO_AHORA = {k: v['ahora'] for k, v in ESTADOS_ANTIGUOS.items()}
ESTADOS_COT_EDITABLES = ('COTIZADA',)      # Aprobada: para corregir, primero "Regresar a Cotizada" (con motivo)
ESTADOS_COT_EN_CURSO = ('COTIZADA',)
ESTADOS_COT_VIVOS = ('COTIZADA', 'APROBADA', 'VENTA', 'PERDIDA')     # "Todas" = sin anuladas

# v41.6 · Comprobantes: para pasar a VENTA hace falta al menos uno vigente (OC, factura o voucher de pago)
TIPOS_DOC = {
    'OC':      {'nombre': 'Orden de compra', 'corto': 'OC', 'num': 'N° de OC', 'ej': 'Ej: OC-2026-0154', 'icono': 'bi-file-earmark-text', 'color': '#4338ca'},
    'FACTURA': {'nombre': 'Factura', 'corto': 'Factura', 'num': 'N° de factura', 'ej': 'Ej: F001-000123', 'icono': 'bi-receipt', 'color': '#0369a1'},
    'VOUCHER': {'nombre': 'Voucher de pago', 'corto': 'Voucher', 'num': 'N° de operación', 'ej': 'Ej: 00123456 (BCP, Yape, Plin...)', 'icono': 'bi-cash-coin', 'color': '#15803d'},
}
COT_MAX_ARCHIVOS = 10

# Motivos: los del módulo antiguo (Gestión Comercial), agrupados y con descripción. Gerencia los edita en Configuración.
_G_ADM, _G_OPE, _G_COM, _G_CLI = '🏢 ADMINISTRATIVOS Y SISTEMA', '🚚 OPERACIONES Y LOGÍSTICA', '💼 GESTIÓN COMERCIAL', '👤 MOTIVOS DEL CLIENTE (EXTERNOS)'
_M_COMERCIAL = [{'val': 'Precio alto vs competencia', 'desc': 'El cliente encontró mejor precio'},
                {'val': 'Falta de seguimiento', 'desc': 'No se dio seguimiento oportuno'},
                {'val': 'Mala experiencia previa', 'desc': 'Experiencia negativa anterior del cliente'}]
_M_OPERACIONES = [{'val': 'Sin stock', 'desc': 'Falta definitiva del material'},
                  {'val': 'Demora en entrega', 'desc': 'Tiempos de entrega muy largos'}]
_M_CLIENTE = [{'val': 'Proyecto postergado/cancelado', 'desc': 'El proyecto del cliente se pospuso o canceló'},
              {'val': 'Compró a otro proveedor', 'desc': 'Por mejor precio en la competencia'},
              {'val': 'Compró a fabricante', 'desc': 'Compra directa, sin intermediarios'},
              {'val': 'Problemas de presupuesto', 'desc': 'El cliente no cuenta con presupuesto'},
              {'val': 'Cambio de especificaciones', 'desc': 'El cliente cambió los requisitos técnicos'},
              {'val': 'Cliente desistió', 'desc': 'Sin motivo claro'}]
MOTIVOS_DEFECTO = {
    'ANULADA': [
        {'titulo': _G_ADM, 'opciones': [{'val': 'Error de tipeo o cálculo', 'desc': 'Precios o datos ingresados incorrectamente'},
                                        {'val': 'Se reemplazará por nueva', 'desc': 'Se creará una nueva cotización'},
                                        {'val': 'Cotización confusa', 'desc': 'Faltan especificaciones claras'},
                                        {'val': 'Cotización duplicada', 'desc': 'Se registró dos veces'},
                                        {'val': 'Cotización de prueba', 'desc': 'Se hizo solo para probar'},
                                        {'val': 'Estado marcado por error', 'desc': 'Se marcó Aprobada o Venta por equivocación'}]},
        {'titulo': _G_OPE, 'opciones': list(_M_OPERACIONES)},
        {'titulo': _G_COM, 'opciones': _M_COMERCIAL + [{'val': '[OC] Incumplimiento plazos', 'desc': 'Cancelada por incumplir plazos'}]},
        {'titulo': _G_CLI, 'opciones': _M_CLIENTE + [{'val': '[OC] Cambio drástico pedido', 'desc': 'Modificación drástica del pedido original'},
                                                     {'val': '[OC] Fuerza mayor', 'desc': 'Fuerza mayor o mutuo acuerdo'}]},
    ],
    'PERDIDA': [
        {'titulo': _G_COM, 'opciones': list(_M_COMERCIAL)},
        {'titulo': _G_OPE, 'opciones': list(_M_OPERACIONES)},
        {'titulo': _G_CLI, 'opciones': _M_CLIENTE + [{'val': 'Cliente no respondió', 'desc': 'No contestó más después de enviarle la cotización'}]},
    ],
}
MOTIVOS_COT = MOTIVOS_DEFECTO      # compatibilidad
COLORES_GRUPO = [('ADMINISTRATIV', '#0d6efd'), ('OPERACION', '#fd7e14'), ('COMERCIAL', '#198754'), ('CLIENTE', '#6f42c1'), ('CALIDAD', '#dc3545')]

# Orden de los estados y movimientos permitidos (v41.3)
ORDEN_COT = ['COTIZADA', 'APROBADA', 'VENTA']
TIPOS_MOV = {
    'AVANCE':       {'nombre': 'Avance', 'icono': 'bi-arrow-right-circle', 'color': '#0369a1'},
    'RETROCESO':    {'nombre': 'Retroceso', 'icono': 'bi-arrow-counterclockwise', 'color': '#b45309'},
    'PERDIDA':      {'nombre': 'Perdida', 'icono': 'bi-x-octagon', 'color': '#b45309'},
    'REAPERTURA':   {'nombre': 'Reapertura', 'icono': 'bi-arrow-repeat', 'color': '#4338ca'},
    'ANULACION':    {'nombre': 'Anulación', 'icono': 'bi-slash-circle', 'color': '#b91c1c'},
    'RESTAURACION': {'nombre': 'Restauración', 'icono': 'bi-arrow-counterclockwise', 'color': '#15803d'},
}

COT_EXT_DOC = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}
COT_MAX_BYTES = 10 * 1024 * 1024
MAPA_SKU_SERVICIOS = {
    'SERVICIO DE CORTE': 'SRV-CORT', 'SERVICIO DE SOLDADURA': 'SRV-SOLD', 'SERVICIO DE GALVANIZADO': 'SRV-GALV',
    'SERVICIO DE ZINCADO': 'SRV-ZINC', 'SERVICIO DE ROSCADO': 'SRV-ROSC', 'SERVICIO DE TROPICALIZADO': 'SRV-TROP',
    'SERVICIO GENERAL': 'SRV-GEN',
}

NOMBRES_PAGINA.update({
    'cot_lista': ('Cotizaciones', 'Mis cotizaciones'),
    'cot_nueva': ('Cotizaciones', 'Nueva cotización'),
    'cot_editar': ('Cotizaciones', 'Editar cotización'),
    'cot_detalle': ('Cotizaciones', 'Ver cotización'),
    'cot_pdf': ('Cotizaciones', 'PDF de cotización'),
    'cot_clientes': ('Cotizaciones', 'Clientes y contactos'),
    'cot_cliente': ('Cotizaciones', 'Ficha de cliente'),
    'cot_clientes_excel': ('Cotizaciones', 'Excel de clientes y contactos'),
    'cot_config': ('Cotizaciones', 'Configuración'),
    'cot_estados': ('Cotizaciones', 'Movimientos de estado'),
    'cot_lista_excel': ('Cotizaciones', 'Excel de cotizaciones'),
    'cot_config_pdf_prueba': ('Cotizaciones', 'PDF de ejemplo de empresa'),
})

# ------------------------------------------------ configuración (Gerencia) ------------------------------------------------
TIPOS_CAMPO = {'texto': 'Texto', 'numero': 'Número', 'lista': 'Lista de opciones', 'sino': 'Sí / No', 'fecha': 'Fecha'}
SECCIONES_CAMPO = {'CONDICIONES': 'Condiciones comerciales', 'ENTREGA': 'Entrega'}
# v41.7 · Empresas que emiten cotizaciones (cada una con su correlativo, datos, logo y cuentas; todo editable en Configuración)
EMPRESAS_COT = {
    'ANCLAJES':    {'nombre': 'Anclajes', 'corto': 'ANC', 'color': '#0B3D91', 'fondo': '#e0e7ff'},
    'IMPORTBOLTS': {'nombre': 'Import Bolts', 'corto': 'IB', 'color': '#15803d', 'fondo': '#dcfce7'},
}
BANCOS_COT = {
    'BCP': {'nombre': 'BCP', 'logo': 'bancos/bcp.png'},
    'BBVA': {'nombre': 'BBVA', 'logo': 'bancos/bbva.png'},
    'INTERBANK': {'nombre': 'Interbank', 'logo': 'bancos/interbank.png'},
    'SCOTIABANK': {'nombre': 'Scotiabank', 'logo': 'bancos/scotiabank.png'},
    'BN': {'nombre': 'Banco de la Nación', 'logo': 'bancos/bn.png', 'ancho': 58},
    'OTRO': {'nombre': 'Otro banco', 'logo': ''},
}
MONEDAS_CTA = ['SOLES', 'DÓLARES']
# Cuentas de Anclajes: hoy salen de la imagen static/img/bancos.png. Esta lista (copiada de esa imagen) solo se carga si Gerencia
# pulsa "Pasar a lista editable" en Configuración, para que la revise antes de guardarla.
CUENTAS_ANCLAJES_IMAGEN = [
    {'banco': 'BCP', 'moneda': 'DÓLARES', 'cuenta': '191-7331588-1-52', 'cci': '002-191-007331588152-51', 'nota': ''},
    {'banco': 'BCP', 'moneda': 'SOLES', 'cuenta': '191-7332877-0-62', 'cci': '002-191-007332877062-50', 'nota': ''},
    {'banco': 'BN', 'moneda': 'SOLES', 'cuenta': '00-026-082927', 'cci': '', 'nota': 'DETRACCIÓN'},
    {'banco': 'BBVA', 'moneda': 'DÓLARES', 'cuenta': '0011-0847-0100025510-17', 'cci': '011-847-000-100025510-17', 'nota': ''},
    {'banco': 'BBVA', 'moneda': 'SOLES', 'cuenta': '0011-0847-0100025502-14', 'cci': '011-847-000-100052502-14', 'nota': ''},
    {'banco': 'SCOTIABANK', 'moneda': 'DÓLARES', 'cuenta': '53386086', 'cci': '009 170 000005338608 22', 'nota': ''},
    {'banco': 'SCOTIABANK', 'moneda': 'SOLES', 'cuenta': '4985456', 'cci': '009 170 000004985456 25', 'nota': ''},
]
EMPRESAS_DATOS_DEFECTO = {
    'ANCLAJES': {
        'razon_social': 'ANCLAJES Y PERNOS S.A.C.', 'ruc': '20611624671', 'logo': 'logo.png', 'logo_titulo': '',
        'lineas': ['JR. E.CORREA 407 SANTA LUZMILA', 'LIMA – COMAS', 'Cel: 940 479 303', 'Email: victorm@anclajesperu.com'],
        'email_defecto': 'ventas@anclajesperu.com', 'cuentas': [], 'imagen_bancos': 'bancos.png', 'siguiente': None,
    },
    'IMPORTBOLTS': {
        # logo = la tuerca (izquierda); logo_titulo = el nombre del logo, que reemplaza al título en texto (centro)
        'razon_social': 'IMPORT BOLTS & ESTRUCTURE S.A.C.', 'ruc': '20601850509', 'logo': 'logo_import_icono.png',
        'logo_titulo': 'logo_import_texto.png',
        'lineas': ['AV. SANTA ANA MZ S/N LOTE 40A', 'COMAS – LIMA – PERÚ', 'Telf: 660 2131 - 660 2137'],
        'email_defecto': 'ventas@importbolts.com', 'imagen_bancos': '', 'siguiente': None,
        'cuentas': [   # del PDF "Cta Cte Impor bolts & Estructure SAC"
            {'banco': 'BCP', 'moneda': 'DÓLARES', 'cuenta': '191-2616700-1-22', 'cci': '002-191-00261670012256', 'nota': ''},
            {'banco': 'BCP', 'moneda': 'SOLES', 'cuenta': '191-2663514-0-80', 'cci': '002-191-00266351408054', 'nota': ''},
            {'banco': 'BN', 'moneda': 'SOLES', 'cuenta': '00-026-053013', 'cci': '', 'nota': 'DETRACCIÓN'},
            {'banco': 'INTERBANK', 'moneda': 'DÓLARES', 'cuenta': '200-3003452830', 'cci': '003-200-003003452830-34', 'nota': ''},
            {'banco': 'INTERBANK', 'moneda': 'SOLES', 'cuenta': '200-3003452822', 'cci': '003-200-0030034528222-31', 'nota': ''},
            {'banco': 'SCOTIABANK', 'moneda': 'DÓLARES', 'cuenta': '000-5312966', 'cci': '009-010-000005312966-04', 'nota': ''},
            {'banco': 'SCOTIABANK', 'moneda': 'SOLES', 'cuenta': '000-4731784', 'cci': '009-170-000004731784-27', 'nota': ''},
        ],
    },
}

COT_CFG_DEFECTO = {
    'condiciones_pago': ['Contado', 'Contra-entrega', 'Crédito 7 días', 'Crédito 15 días', 'Crédito 30 días', 'Factura Negociable', 'Adelanto'],
    'validez': ['5 días', '7 días', '15 días', '30 días'],
    'motivos_perdida_g': MOTIVOS_DEFECTO['PERDIDA'],
    'motivos_anulacion_g': MOTIVOS_DEFECTO['ANULADA'],
    'campos': [],                                   # [{id, etiqueta, tipo, opciones, obligatorio, pdf, seccion, activo}]
    'semaforo': {'reciente': 30, 'medio': 90},
    'empresas': EMPRESAS_DATOS_DEFECTO,             # v41.7: datos de cada empresa para el PDF (editables)
    'permisos_empresa': {},                         # v41.7: {user_id: ['ANCLAJES', 'IMPORTBOLTS']}; sin dato = solo Anclajes
}


def _cot_cfg():
    """Configuración vigente (lo guardado por Gerencia sobre los valores por defecto). Se lee una vez por petición."""
    if 'cot_cfg' in g:
        return g.cot_cfg
    cfg = json.loads(json.dumps(COT_CFG_DEFECTO))
    try:
        for r in CotConfig.query.all():
            try:
                cfg[r.clave] = json.loads(r.valor)
            except (TypeError, ValueError):
                pass
    except Exception:
        db.session.rollback()
    emp = cfg.get('empresas') if isinstance(cfg.get('empresas'), dict) else {}
    cfg['empresas'] = {k: dict(json.loads(json.dumps(EMPRESAS_DATOS_DEFECTO[k])), **(emp.get(k) or {})) for k in EMPRESAS_COT}
    ib = emp.get('IMPORTBOLTS') or {}
    if 'logo_titulo' not in ib and ib.get('logo') == 'logo_import.png':     # guardado antes de separar el logo en 2 partes
        cfg['empresas']['IMPORTBOLTS']['logo'] = 'logo_import_icono.png'
    if not isinstance(cfg.get('permisos_empresa'), dict):
        cfg['permisos_empresa'] = {}
    g.cot_cfg = cfg
    return cfg


def _cot_empresas_de(uid=None, rol=None):
    """v41.7 · Empresas por las que el usuario puede CREAR cotizaciones. Gerencia: todas. Vendedor: lo que Gerencia le habilitó
    en Configuración (si nunca se le configuró, solo Anclajes, como hasta ahora)."""
    uid = session.get('user_id') if uid is None else uid
    rol = session.get('role') if rol is None else rol
    if rol == 'admin':
        return list(EMPRESAS_COT)
    p = _cot_cfg()['permisos_empresa'].get(str(uid))
    if p is None:          # nunca configurado: vendedor = solo Anclajes (como antes); Logística = las dos
        return list(EMPRESAS_COT) if rol == 'logistica' else ['ANCLAJES']
    return [e for e in EMPRESAS_COT if e in p]


def _cot_cuentas_agrupadas(cuentas):
    """Cuentas por banco (en el orden en que se escribieron), con la ruta del logo para el PDF."""
    grupos = []
    for cta in cuentas or []:
        b = cta.get('banco') if cta.get('banco') in BANCOS_COT else 'OTRO'
        if not grupos or grupos[-1]['banco'] != b or (b == 'OTRO' and grupos[-1].get('nombre_libre') != cta.get('banco_nombre')):
            logo = BANCOS_COT[b]['logo']
            grupos.append({'banco': b, 'nombre': cta.get('banco_nombre') or BANCOS_COT[b]['nombre'], 'nombre_libre': cta.get('banco_nombre'),
                           'ancho': BANCOS_COT[b].get('ancho', 50),
                           'logo_path': os.path.join(app.root_path, 'static', 'img', logo).replace('\\', '/') if logo else '',
                           'cuentas': []})
        grupos[-1]['cuentas'].append(cta)
    return grupos


_COT_LOGOS_CACHE = {}


def _cot_logo_rec(nombre):
    """v41.7 · Logo sin los márgenes blancos (así se ve grande y nítido en el PDF y en pantalla). Se guarda una copia recortada en
    la carpeta temporal y se reutiliza mientras el archivo original no cambie. Devuelve (ruta, ancho/alto)."""
    orig = os.path.join(app.root_path, 'static', 'img', nombre or 'logo.png')
    try:
        mt = os.path.getmtime(orig)
    except OSError:
        return orig.replace('\\', '/'), 1.0
    clave = (orig, mt)
    if clave in _COT_LOGOS_CACHE and os.path.exists(_COT_LOGOS_CACHE[clave][0]):
        return _COT_LOGOS_CACHE[clave]
    try:
        import tempfile
        from PIL import Image
        im = Image.open(orig).convert('RGBA')
        fondo = Image.new('RGBA', im.size, (255, 255, 255, 255))
        fondo.alpha_composite(im)
        im = fondo.convert('RGB')
        caja = im.convert('L').point(lambda v: 255 if v < 235 else 0).getbbox() or (0, 0, im.width, im.height)
        m = max(4, int(0.02 * max(caja[2] - caja[0], caja[3] - caja[1])))
        im = im.crop((max(0, caja[0] - m), max(0, caja[1] - m), min(im.width, caja[2] + m), min(im.height, caja[3] + m)))
        if im.width > 1000:
            im = im.resize((1000, round(im.height * 1000 / im.width)), Image.LANCZOS)
        carpeta = os.path.join(tempfile.gettempdir(), 'cot_logos')
        os.makedirs(carpeta, exist_ok=True)
        destino = os.path.join(carpeta, f"{os.path.splitext(os.path.basename(nombre))[0]}_{int(mt)}.png")
        im.save(destino, optimize=True)
        res = (destino.replace('\\', '/'), im.width / max(1, im.height))
    except Exception:
        app.logger.exception('No se pudo recortar el logo %s', nombre)
        res = (orig.replace('\\', '/'), 1.0)
    _COT_LOGOS_CACHE[clave] = res
    return res


def _cot_empresa_pdf(emp):
    """Datos de la empresa emisora para el PDF (pdf_cotizacion.html los usa si vienen; si no, sale lo de Anclajes de siempre)."""
    d = _cot_cfg()['empresas'].get(emp) or EMPRESAS_DATOS_DEFECTO['ANCLAJES']
    ruta = lambda f: os.path.join(app.root_path, 'static', 'img', f).replace('\\', '/') if f else ''
    grupos = _cot_cuentas_agrupadas(d.get('cuentas'))
    filas = [grupos[i:i + 2] for i in range(0, len(grupos), 2)]      # 2 bancos por fila, como la imagen de Anclajes
    logo, prop = _cot_logo_rec(d.get('logo') or 'logo.png')
    titulo = _cot_logo_rec(d['logo_titulo'])[0] if d.get('logo_titulo') else ''
    ancho = prop >= 1.8 and not titulo   # logo alargado con el nombre incluido: columna más ancha
    return {'razon_social': d.get('razon_social') or '', 'ruc': d.get('ruc') or '', 'lineas': d.get('lineas') or [],
            'logo_path': logo, 'logo_col': 34 if ancho else 20, 'logo_w': 185 if ancho else (78 if titulo else 95),
            'titulo_path': titulo, 'bancos_filas': filas,
            'bancos_img': ruta(d.get('imagen_bancos')) if not grupos and d.get('imagen_bancos') else ''}


def _cot_color_grupo(titulo):
    t = (titulo or '').upper()
    return next((c for k, c in COLORES_GRUPO if k in t), '#6c757d')


def _cot_motivos():
    """Motivos agrupados (con color y descripción) para Perdida y Anulación; "Otro" siempre al final."""
    cfg = _cot_cfg()
    salida = {}
    for clave, k in (('PERDIDA', 'motivos_perdida_g'), ('ANULADA', 'motivos_anulacion_g')):
        grupos = [dict(g, color=_cot_color_grupo(g.get('titulo'))) for g in cfg.get(k) or MOTIVOS_DEFECTO[clave]]
        grupos.append({'titulo': 'OTROS', 'color': '#6c757d', 'opciones': [{'val': 'Otro', 'desc': 'Especificar manualmente'}]})
        salida[clave] = grupos
    return salida


def _cot_motivo_valido(tipo, cat):
    return any(o['val'] == cat for g in _cot_motivos()[tipo] for o in g['opciones'])


def _cot_motivos_a_texto(grupos):
    lineas = []
    for g in grupos or []:
        lineas.append(f"# {g.get('titulo', '')}")
        lineas += [f"{o['val']} | {o['desc']}" if o.get('desc') else o['val'] for o in g.get('opciones', [])]
        lineas.append('')
    return '\n'.join(lineas).strip()


def _cot_texto_a_motivos(txt):
    """'# Grupo' abre un grupo; cada línea 'Motivo | descripción'."""
    grupos, actual, vistos = [], None, set()
    for linea in (txt or '').splitlines():
        linea = ' '.join(linea.split())
        if not linea:
            continue
        if linea.startswith('#'):
            actual = {'titulo': linea.lstrip('#').strip()[:60] or 'MOTIVOS', 'opciones': []}
            grupos.append(actual)
            continue
        val, _, desc = linea.partition('|')
        val, desc = val.strip()[:90], desc.strip()[:120]
        if not val or val.lower() == 'otro' or val.lower() in vistos:
            continue
        vistos.add(val.lower())
        if actual is None:
            actual = {'titulo': 'MOTIVOS', 'opciones': []}
            grupos.append(actual)
        actual['opciones'].append({'val': val, 'desc': desc})
    return [g for g in grupos if g['opciones']][:12]


def _cot_campos_activos():
    return [c for c in _cot_cfg().get('campos', []) if c.get('activo', True)]


def _cot_valor_campo(cf, v):
    """Texto para mostrar el valor de un campo adicional (PDF y detalle)."""
    if cf.get('tipo') == 'sino':
        return {'SI': 'Sí', 'NO': 'No'}.get(v, v)
    if cf.get('tipo') == 'fecha':
        try:
            return datetime.strptime(v, '%Y-%m-%d').strftime('%d/%m/%Y')
        except (TypeError, ValueError):
            return v
    return v


def _cot_leer_campos(extra_in):
    """Valida los campos adicionales del formulario. Devuelve (lista_para_guardar, error)."""
    extra_in = extra_in if isinstance(extra_in, dict) else {}
    salida = []
    for cf in _cot_campos_activos():
        v = str(extra_in.get(cf['id'], '') or '').strip()[:300]
        et = cf.get('etiqueta', 'campo')
        if v:
            if cf['tipo'] == 'numero':
                try:
                    float(v.replace(',', '.'))
                except ValueError:
                    return None, f'"{et}" debe ser un número.'
            elif cf['tipo'] == 'lista' and v not in (cf.get('opciones') or []):
                return None, f'Elige una opción válida en "{et}".'
            elif cf['tipo'] == 'sino' and v not in ('SI', 'NO'):
                return None, f'Elige Sí o No en "{et}".'
            elif cf['tipo'] == 'fecha':
                try:
                    datetime.strptime(v, '%Y-%m-%d')
                except ValueError:
                    return None, f'"{et}" debe ser una fecha.'
        if cf.get('obligatorio') and not v:
            return None, f'Completa el campo "{et}".'
        if v:
            salida.append({'id': cf['id'], 'etiqueta': et, 'tipo': cf['tipo'], 'valor': v, 'texto': _cot_valor_campo(cf, v),
                           'pdf': bool(cf.get('pdf')), 'seccion': cf.get('seccion', 'CONDICIONES')})
    return salida, None


# ------------------------------------------------ tablas ------------------------------------------------
_cot_ok = False


def _asegurar_cot():
    """Crea las tablas del módulo si faltan (una sola vez). No toca ninguna tabla existente."""
    global _cot_ok
    if _cot_ok:
        return True
    try:
        for modelo in (Cotizacion, CotizacionItem, CotizacionKitComp, CotizacionEvento, CotizacionDoc, CotContactoBaja, CotConfig):
            modelo.__table__.create(bind=db.engine, checkfirst=True)
        # v41.1: foto del stock al cotizar (informativo)
        _agregar_columnas_si_faltan('cotizacion', [('alerta_stock', 'VARCHAR(10)'), ('campos_extra', 'TEXT')])
        _agregar_columnas_si_faltan('cotizacion_item', [('stock_origen', 'INTEGER'), ('stock_otro', 'INTEGER')])
        _agregar_columnas_si_faltan('cotizacion_doc', [('numero', 'VARCHAR(60)')])
        _agregar_columnas_si_faltan('cotizacion', [('empresa', "VARCHAR(15) DEFAULT 'ANCLAJES'")])
        _cot_migrar_empresa()
        _agregar_columnas_si_faltan('cotizacion_evento', [('tipo_mov', 'VARCHAR(15)'), ('estado_desde', 'VARCHAR(15)'),
                                                          ('estado_hacia', 'VARCHAR(15)'), ('motivo_categoria', 'VARCHAR(100)')])
        _cot_migrar_estados()
        _cot_ok = True
    except Exception as e:
        db.session.rollback()
        print(f"Aviso: no se pudo preparar el módulo de Cotizaciones: {e}")
    return _cot_ok


def _cot_migrar_empresa():
    """v41.7 · Correlativo propio por empresa: las cotizaciones de antes quedan como Anclajes (mismo número) y la unicidad pasa
    de (año, correlativo) / número a (empresa, año, correlativo) / (empresa, número). Se puede correr muchas veces."""
    with db.engine.begin() as cn:
        cn.execute(text("UPDATE cotizacion SET empresa = 'ANCLAJES' WHERE empresa IS NULL OR empresa = ''"))
    if db.engine.dialect.name != 'postgresql':
        return
    for sql in ("ALTER TABLE cotizacion DROP CONSTRAINT IF EXISTS uq_cotizacion_anio_correlativo",
                "ALTER TABLE cotizacion DROP CONSTRAINT IF EXISTS cotizacion_numero_key",
                "DROP INDEX IF EXISTS ix_cotizacion_numero_unico",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_cot_empresa_anio_corr ON cotizacion (empresa, anio, correlativo)",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_cot_empresa_numero ON cotizacion (empresa, numero)",
                "CREATE INDEX IF NOT EXISTS ix_cotizacion_empresa ON cotizacion (empresa)",
                "ALTER TABLE cotizacion ALTER COLUMN empresa SET NOT NULL"):
        try:
            with db.engine.begin() as cn:
                cn.execute(text("SET LOCAL lock_timeout = '5s'"))
                cn.execute(text(sql))
        except Exception as e:
            app.logger.warning("Cotizaciones: %s → %s", sql, e)


def _cot_migrar_estados():
    """Borrador y Enviada → Cotizada (v41.5). v41.6: Venta vuelve a ser un estado; si en v41.5 alguna Venta pasó a Aprobada,
    se devuelve a Venta (tiene fecha_venta) y su estado previo se corrige con el historial. Nada se borra; se puede correr
    muchas veces (no hace nada si ya está)."""
    with db.engine.begin() as cn:
        for viejo, nuevo in ESTADO_AHORA.items():
            cn.execute(text("UPDATE cotizacion SET estado = :n WHERE estado = :v"), {'n': nuevo, 'v': viejo})
            cn.execute(text("UPDATE cotizacion SET estado_previo = :n WHERE estado_previo = :v"), {'n': nuevo, 'v': viejo})
        cn.execute(text("UPDATE cotizacion SET estado = 'VENTA' WHERE estado = 'APROBADA' AND fecha_venta IS NOT NULL"))
        filas = cn.execute(text(
            "SELECT c.id, (SELECT e.estado_desde FROM cotizacion_evento e WHERE e.cotizacion_id = c.id "
            "AND e.tipo_mov IN ('ANULACION', 'PERDIDA') ORDER BY e.id DESC LIMIT 1) "
            "FROM cotizacion c WHERE c.estado IN ('ANULADA', 'PERDIDA') AND c.estado_previo = 'APROBADA'")).fetchall()
        for cid, desde in filas:
            if desde == 'VENTA':
                cn.execute(text("UPDATE cotizacion SET estado_previo = 'VENTA' WHERE id = :i"), {'i': cid})


with app.app_context():
    _asegurar_cot()


@app.context_processor
def _cot_contexto():
    return {'ESTADOS_COT': ESTADOS_COT, 'ESTADOS_HIST': ESTADOS_HIST, 'TIPOS_DOC': TIPOS_DOC, 'EMPRESAS_COT': EMPRESAS_COT, 'ROLES_COT': ROLES_COT, 'ORDEN_COT': ORDEN_COT, 'TIPOS_MOV': TIPOS_MOV,
            'cot_acciones': _cot_acciones, 'cot_ya': _cot_ya}


def _cot_ya(c):
    """Comprobantes vigentes en texto corto ('Factura F001-12', 'Voucher 998877') para los avisos de la pantalla."""
    return [f"{TIPOS_DOC[d.tipo]['corto']} {d.numero or '(sin N°)'}" for d in c.docs if d.vigente and d.tipo in TIPOS_DOC]


def _cot_ultimo_desde(c, tipo):
    """Estado que tenía antes de la última anulación / pérdida (del historial; si no hay, el estado previo guardado)."""
    e = CotizacionEvento.query.filter_by(cotizacion_id=c.id, tipo_mov=tipo).order_by(CotizacionEvento.id.desc()).first()
    d = ESTADO_AHORA.get(e.estado_desde, e.estado_desde) if e else None
    return d if d in ESTADOS_COT and d != 'ANULADA' else None


def _cot_acciones(c):
    """Cambios de estado permitidos (v41.6): Cotizada → Aprobada → Venta (se puede saltar hacia adelante; Venta pide OC, factura
    o voucher); regresar UN paso con motivo; perder (antes de Venta) / reabrir; anular desde cualquier estado / restaurar."""
    est = c.estado
    nom = lambda k: ESTADOS_COT[k]['nombre']
    acc = []
    if est == 'ANULADA':
        hacia = _cot_ultimo_desde(c, 'ANULACION') or (c.estado_previo if c.estado_previo in ESTADOS_COT and c.estado_previo != 'ANULADA' else 'COTIZADA')
        return [{'accion': 'RESTAURACION', 'hacia': hacia, 'etiqueta': f'Restaurar (vuelve a {nom(hacia)})', 'icono': 'bi-arrow-counterclockwise',
                 'color': '#15803d', 'principal': True}]
    if est == 'PERDIDA':
        hacia = _cot_ultimo_desde(c, 'PERDIDA') or (c.estado_previo if c.estado_previo in ORDEN_COT else 'COTIZADA')
        acc.append({'accion': 'REAPERTURA', 'hacia': hacia, 'etiqueta': f'Reabrir (vuelve a {nom(hacia)})', 'icono': 'bi-arrow-repeat',
                    'color': '#4338ca', 'principal': True})
    else:
        i = ORDEN_COT.index(est)
        for n, h in enumerate(ORDEN_COT[i + 1:]):
            acc.append({'accion': 'AVANCE', 'hacia': h, 'etiqueta': f'Pasar a {nom(h)}', 'icono': ESTADOS_COT[h]['icono'],
                        'color': ESTADOS_COT[h]['color'], 'principal': n == 0})
        if i > 0:
            h = ORDEN_COT[i - 1]
            acc.append({'accion': 'RETROCESO', 'hacia': h, 'etiqueta': f'Regresar a {nom(h)}', 'icono': 'bi-arrow-counterclockwise',
                        'color': '#b45309', 'principal': False})
        if est in ('COTIZADA', 'APROBADA'):
            acc.append({'accion': 'PERDIDA', 'hacia': 'PERDIDA', 'etiqueta': 'Marcar como perdida', 'icono': 'bi-x-octagon',
                        'color': '#b45309', 'principal': False})
    acc.append({'accion': 'ANULACION', 'hacia': 'ANULADA', 'etiqueta': 'Anular', 'icono': 'bi-slash-circle', 'color': '#b91c1c', 'principal': False})
    return acc


def _ruta_cot(como_json=False):
    def deco(fn):
        @_wraps_cot(fn)
        def envoltura(*args, **kwargs):
            if not session.get('user_id'):
                return ({'status': 'error', 'msg': 'Vuelve a ingresar.'}, 401) if como_json else redirect(url_for('login'))
            if session.get('role') not in ROLES_COT:
                return ({'status': 'error', 'msg': 'No autorizado.'}, 403) if como_json else ("Acceso denegado", 403)
            if not _asegurar_cot():
                msg = 'El módulo de Cotizaciones no está listo (no se pudo preparar la base de datos). Intenta en un momento.'
                return ({'status': 'error', 'msg': msg}, 503) if como_json else (msg, 503)
            return fn(*args, **kwargs)
        return envoltura
    return deco


# ------------------------------------------------ utilidades ------------------------------------------------
def _cot_usuario():
    return (session.get('nombre') or session.get('username') or 'Sistema')[:150]


def _cot_ve_todo():
    return session.get('role') in ROLES_COT_VEN_TODO


def _cot_puede_ver(c):
    return _cot_ve_todo() or c.vendedor_id == session.get('user_id')


def _cot_es_mia(c):
    """Solo el dueño modifica (Gerencia ve las ajenas, no las cambia)."""
    return c.vendedor_id == session.get('user_id')


def _cot_evento(c, accion, detalle='', datos=None, tipo_mov=None, desde=None, hacia=None, motivo=None):
    db.session.add(CotizacionEvento(cotizacion=c, fecha=hora_peru(), user_id=session.get('user_id'), usuario=_cot_usuario(),
                                    accion=accion, detalle=(detalle or '')[:500],
                                    datos=json.dumps(datos, ensure_ascii=False, default=str) if datos is not None else None,
                                    tipo_mov=tipo_mov, estado_desde=desde, estado_hacia=hacia, motivo_categoria=(motivo or None) and motivo[:100]))


def _cot_float(v, defecto=0.0):
    try:
        f = float(v)
        return f if math.isfinite(f) else defecto
    except (TypeError, ValueError):
        return defecto


def _cot_dias_validez(txt):
    nums = re.findall(r'\d+', txt or '')
    return int(nums[0]) if nums else 5


def _cot_snapshot(c):
    """Copia de la versión actual (se guarda en el historial antes de editar)."""
    return {
        'numero': c.numero_visual, 'fecha': c.fecha.strftime('%d/%m/%Y %H:%M') if c.fecha else '',
        'moneda': c.moneda, 'tc': c.tipo_cambio, 'subtotal_bruto': c.subtotal_bruto, 'descuento': c.descuento_total,
        'subtotal': c.subtotal, 'igv': c.igv, 'total': c.total, 'atencion': c.atencion, 'orden_compra': c.orden_compra,
        'condicion_pago': c.condicion_pago, 'validez': c.validez_oferta, 'entrega': _cot_texto_entrega(c),
        'campos': [f"{e['etiqueta']}: {e.get('texto', e['valor'])}" for e in c.extras],
        'items': [{'sku': i.sku, 'desc': i.descripcion, 'um': i.um, 'cant': i.cantidad, 'precio': i.precio_aplicado,
                   'subtotal': i.subtotal} for i in c.items],
    }


def _cot_texto_entrega(c):
    if c.dias_habiles_entrega is not None:
        return 'Inmediata' if c.dias_habiles_entrega == 0 else f"{c.dias_habiles_entrega} días hábiles"
    if c.fecha_entrega:
        return c.fecha_entrega.strftime('%d/%m/%Y')
    return 'A coordinar'


def _cot_descripcion_html(i):
    """Descripción para el PDF: el nombre del producto, o TÍTULO en negrita + detalle (servicios y armados)."""
    if i.item_type == 'PRODUCTO':
        return html.escape(i.descripcion or (i.producto.nombre if i.producto else ''))
    titulo = (i.nombre_personalizado_titulo or '').upper()
    cuerpo = (i.nombre_personalizado or '').upper()
    partes = []
    if titulo:
        partes.append(f"<b>{html.escape(titulo)}</b>")
    if cuerpo:
        partes.append(html.escape(cuerpo).replace('\n', '<br>'))
    return ' '.join(partes)


def _cot_crea_revision(c):
    """v41.5 · Corregir el mismo día en que se creó (o se corrigió por última vez) = corrección, sin revisión.
    Corregir otro día = nueva revisión (-R1, -R2...) porque lo más probable es que el cliente ya la tenga."""
    ultima = c.actualizado_en or c.creado_en
    return bool(ultima) and ultima.date() < hora_peru().date()


def _cot_numerar(c):
    """Pone el siguiente número del año DE SU EMPRESA (cada empresa tiene su correlativo). Si dos se guardan a la vez, el segundo
    toma el siguiente. Gerencia puede fijar desde qué número sigue (Configuración → Empresas), solo para ese año."""
    c.anio = hora_peru().year
    c.empresa = c.empresa or 'ANCLAJES'
    sig = (_cot_cfg()['empresas'].get(c.empresa) or {}).get('siguiente') or {}
    minimo = int(sig.get('numero') or 0) if isinstance(sig, dict) and sig.get('anio') == c.anio else 0
    for _ in range(8):
        n = (db.session.query(func.max(Cotizacion.correlativo)).filter(Cotizacion.anio == c.anio, Cotizacion.empresa == c.empresa).scalar() or 0) + 1
        n = max(n, minimo)
        c.correlativo, c.numero = n, f"COT-{c.anio}-{n:04d}"
        try:
            with db.session.begin_nested():
                db.session.add(c)
                db.session.flush()
            return True
        except IntegrityError:
            continue
    return False


def _cot_contactos_baja_ids(ids):
    if not ids:
        return set()
    return {b.contacto_id for b in CotContactoBaja.query.filter(CotContactoBaja.contacto_id.in_(list(ids)),
                                                                CotContactoBaja.inactivo.is_(True)).all()}


ALERTAS_STOCK = {
    'OK':       {'txt': 'Hay stock para todo', 'icono': 'bi-check-circle-fill', 'color': '#15803d'},
    'COMPLETA': {'txt': 'Alcanza sumando Anclajes + Import Bolts', 'icono': 'bi-exclamation-circle-fill', 'color': '#b45309'},
    'FALTA':    {'txt': 'Falta stock (ni sumando las dos empresas)', 'icono': 'bi-x-circle-fill', 'color': '#b91c1c'},
}


def _cot_alerta_stock(items):
    """Con la foto del stock al cotizar: OK (cada línea alcanza en su empresa), COMPLETA (no alcanza en la empresa elegida
    pero sí sumando las dos) o FALTA. Solo informativo: nunca bloquea."""
    por_sku = {}
    for i in items:
        if i.item_type != 'PRODUCTO' or not i.sku:
            continue
        g = por_sku.setdefault(i.sku, {'pedido': {}, 'stock': {}})
        g['pedido'][i.origen_inventario] = g['pedido'].get(i.origen_inventario, 0) + (i.cantidad or 0)
        otro = 'ANCLAJES' if i.origen_inventario == 'IMPORTBOLTS' else 'IMPORTBOLTS'
        g['stock'][i.origen_inventario] = i.stock_origen or 0
        if i.stock_otro is not None:
            g['stock'].setdefault(otro, i.stock_otro or 0)
    if not por_sku:
        return None
    peor = 'OK'
    for g in por_sku.values():
        if all(q <= g['stock'].get(o, 0) for o, q in g['pedido'].items()):
            continue
        if sum(g['pedido'].values()) <= sum(max(v, 0) for v in g['stock'].values()):
            peor = 'COMPLETA' if peor == 'OK' else peor
        else:
            peor = 'FALTA'
    return peor


# ------------------------------------------------ LISTA ------------------------------------------------
# v41.4 · periodos rápidos de la lista (Hoy, Esta semana, Este mes, Mes anterior, ...)
PERIODOS_COT = {
    'hoy': 'Hoy', 'semana': 'Esta semana', 'mes': 'Este mes', 'mes_ant': 'Mes anterior',
    '30d': 'Últimos 30 días', 'trim': 'Últimos 3 meses', 'anio': 'Este año',
}


def _cot_rango_periodo(p, hoy):
    if p == 'hoy':
        return hoy, hoy
    if p == 'semana':
        return hoy - timedelta(days=hoy.weekday()), hoy
    if p == 'mes':
        return hoy.replace(day=1), hoy
    if p == 'mes_ant':
        fin = hoy.replace(day=1) - timedelta(days=1)
        return fin.replace(day=1), fin
    if p == '30d':
        return hoy - timedelta(days=29), hoy
    if p == 'trim':
        return hoy - timedelta(days=89), hoy
    return hoy.replace(month=1, day=1), hoy


def _cot_mon_q(q):
    """Cuántas y cuánto (en su moneda, sin convertir) de lo que se está listando: {'PEN': [n, total], 'USD': [n, total]}."""
    r = {'PEN': [0, 0.0], 'USD': [0, 0.0]}
    for mon, n, t in q.with_entities(Cotizacion.moneda, func.count(Cotizacion.id), func.sum(Cotizacion.total)) \
                      .group_by(Cotizacion.moneda).order_by(None).all():
        m = 'PEN' if mon == 'PEN' else 'USD'
        r[m][0] += n
        r[m][1] += float(t or 0)
    return r


def _cot_filtros_lista():
    """v41.4 · Filtros de la lista de cotizaciones (los usa la pantalla y su Excel). Devuelve (consulta, datos de los filtros).
    El vendedor SIEMPRE queda limitado a sus propias cotizaciones; solo Gerencia ve las de todos."""
    uid = session.get('user_id')
    ve_todo = _cot_ve_todo()
    vista = request.args.get('vista', 'todas')
    texto = (request.args.get('q') or '').strip()
    vendedor_f = request.args.get('vendedor', '')
    desde, hasta = request.args.get('desde', ''), request.args.get('hasta', '')
    # v41.4 · filtros rápidos
    periodo = request.args.get('periodo', '')
    cliente_f = request.args.get('cliente', '')
    empresa_f = request.args.get('empresa', '')
    moneda_f = request.args.get('moneda', '')
    venc_f = request.args.get('venc', '')
    oc_f = request.args.get('oc', '')
    alerta_f = request.args.get('alerta', '')
    orden_f = request.args.get('orden', '')
    dep_f = request.args.get('dep', '')
    emisora_f = request.args.get('emisora', '')

    hoy = hora_peru().date()
    if periodo in PERIODOS_COT:
        d1, d2 = _cot_rango_periodo(periodo, hoy)
        desde, hasta = d1.strftime('%Y-%m-%d'), d2.strftime('%Y-%m-%d')
    elif desde or hasta:
        periodo = ''

    base = Cotizacion.query
    if not ve_todo:
        base = base.filter(Cotizacion.vendedor_id == uid)
    elif vendedor_f.isdigit():
        base = base.filter(Cotizacion.vendedor_id == int(vendedor_f))
    # Clientes ya cotizados (por el vendedor, o por todos si es Gerencia) para el buscador de cliente
    clientes_cot = db.session.query(Client.id, Client.nombre, Client.documento, func.count(Cotizacion.id)) \
        .join(Cotizacion, Cotizacion.cliente_id == Client.id) \
        .filter(Cotizacion.id.in_(base.with_entities(Cotizacion.id))) \
        .group_by(Client.id, Client.nombre, Client.documento).order_by(Client.nombre).all()
    try:
        if desde:
            base = base.filter(Cotizacion.fecha >= datetime.strptime(desde, '%Y-%m-%d'))
        if hasta:
            base = base.filter(Cotizacion.fecha < datetime.strptime(hasta, '%Y-%m-%d') + timedelta(days=1))
    except ValueError:
        pass
    if cliente_f.isdigit():
        base = base.filter(Cotizacion.cliente_id == int(cliente_f))
    if empresa_f in ('ANCLAJES', 'IMPORTBOLTS', 'MIXTO'):
        base = base.filter(Cotizacion.origen_inventario == empresa_f)
    if moneda_f in ('USD', 'PEN'):
        base = base.filter(Cotizacion.moneda == moneda_f)
    if venc_f == 'vencidas':
        base = base.filter(Cotizacion.estado == 'COTIZADA', Cotizacion.fecha_vence < hoy)
    elif venc_f == 'por_vencer':
        base = base.filter(Cotizacion.estado == 'COTIZADA', Cotizacion.fecha_vence >= hoy,
                           Cotizacion.fecha_vence <= hoy + timedelta(days=3))
    hay_doc = db.session.query(CotizacionDoc.id).filter(CotizacionDoc.cotizacion_id == Cotizacion.id,
                                                       CotizacionDoc.vigente.is_(True)).exists()
    if oc_f == 'si':
        base = base.filter(or_(hay_doc, and_(Cotizacion.orden_compra.isnot(None), Cotizacion.orden_compra != '')))
    elif oc_f == 'no':
        base = base.filter(~hay_doc, or_(Cotizacion.orden_compra.is_(None), Cotizacion.orden_compra == ''))
    if emisora_f in EMPRESAS_COT:
        base = base.filter(Cotizacion.empresa == emisora_f)
    if dep_f:
        base = base.filter(Cotizacion.cliente_id.in_(db.session.query(Client.id).filter(Client.departamento == dep_f)))
    if alerta_f == 'si':
        base = base.filter(Cotizacion.alerta_stock.in_(('COMPLETA', 'FALTA')))
    if texto:
        like = f"%{texto}%"
        base = base.join(Client, Cotizacion.cliente_id == Client.id).filter(or_(
            Cotizacion.numero.ilike(like), Client.nombre.ilike(like), Client.documento.ilike(like),
            Cotizacion.atencion.ilike(like), Cotizacion.orden_compra.ilike(like), Cotizacion.observacion.ilike(like)))

    # Departamentos de los clientes que puede ver (para el filtro de ubicación)
    deps = sorted({r[0] for r in db.session.query(Client.departamento).filter(
        Client.id.in_([x[0] for x in clientes_cot]), Client.departamento.isnot(None), Client.departamento != '').distinct()})
    return base, dict(uid=uid, ve_todo=ve_todo, vista=vista, texto=texto, vendedor_f=vendedor_f, desde=desde, hasta=hasta, periodo=periodo,
                      cliente_f=cliente_f, empresa_f=empresa_f, moneda_f=moneda_f, venc_f=venc_f, oc_f=oc_f, alerta_f=alerta_f,
                      orden_f=orden_f, dep_f=dep_f, emisora_f=emisora_f, deps=deps, hoy=hoy, clientes_cot=clientes_cot)


def _cot_ordenar(q, orden_f):
    if orden_f == 'monto':
        usd_expr = case((Cotizacion.moneda == 'PEN', Cotizacion.total / func.nullif(Cotizacion.tipo_cambio, 0)), else_=Cotizacion.total)
        return q.order_by(func.coalesce(usd_expr, 0).desc(), Cotizacion.id.desc())
    if orden_f == 'vence':
        return q.order_by(Cotizacion.fecha_vence.is_(None), Cotizacion.fecha_vence.asc(), Cotizacion.id.desc())
    if orden_f == 'antiguas':
        return q.order_by(Cotizacion.fecha.asc(), Cotizacion.id.asc())
    return q.order_by(Cotizacion.fecha.desc(), Cotizacion.id.desc())


def _cot_filtrar_vista(q, vista, desde_estado):
    if vista in ESTADOS_ANTIGUOS:          # enlaces guardados de antes
        vista = ESTADO_AHORA[vista]
    if vista in ESTADOS_COT:
        q = q.filter(Cotizacion.estado == vista)
        if vista in ('ANULADA', 'PERDIDA') and desde_estado in ESTADOS_COT:
            q = q.filter(Cotizacion.estado_previo == desde_estado)
        return q, vista
    return q.filter(Cotizacion.estado.in_(ESTADOS_COT_VIVOS)), 'todas'


@app.route('/cotizaciones')
@_ruta_cot()
def cot_lista():
    base, F = _cot_filtros_lista()
    uid, ve_todo, vista, hoy = F['uid'], F['ve_todo'], F['vista'], F['hoy']

    # Conteo y monto por estado y MONEDA (v41.5: sin convertir; cada cotización en la moneda en que se hizo)
    conteo = {k: 0 for k in ESTADOS_COT}
    por_mon = {k: {'PEN': [0, 0.0], 'USD': [0, 0.0]} for k in list(ESTADOS_COT) + ['todas']}
    for est, mon, n, tot in base.with_entities(Cotizacion.estado, Cotizacion.moneda, func.count(Cotizacion.id), func.sum(Cotizacion.total)) \
                                .group_by(Cotizacion.estado, Cotizacion.moneda).all():
        est = ESTADO_AHORA.get(est, est)
        if est not in conteo:
            continue
        mon = 'PEN' if mon == 'PEN' else 'USD'
        conteo[est] += n
        por_mon[est][mon][0] += n
        por_mon[est][mon][1] += float(tot or 0)
        if est in ESTADOS_COT_VIVOS:
            por_mon['todas'][mon][0] += n
            por_mon['todas'][mon][1] += float(tot or 0)
    conteo['todas'] = sum(conteo[k] for k in ESTADOS_COT_VIVOS)

    # Anuladas: desde qué estado se anularon (para saber, por ejemplo, cuántas se anularon estando en Venta)
    anuladas_desde = {}
    for prev, n in base.filter(Cotizacion.estado == 'ANULADA').with_entities(Cotizacion.estado_previo, func.count(Cotizacion.id)) \
                       .group_by(Cotizacion.estado_previo).all():
        prev = ESTADO_AHORA.get(prev, prev)
        anuladas_desde[prev] = anuladas_desde.get(prev, 0) + n
    desde_estado = request.args.get('desde_estado', '')

    q, vista = _cot_filtrar_vista(base, vista, desde_estado)
    montos = {}

    pagina = max(1, request.args.get('pagina', 1, type=int))
    por_pagina = 50
    total_filas = q.count()
    q = _cot_ordenar(q, F['orden_f'])
    cotizaciones = q.offset((pagina - 1) * por_pagina).limit(por_pagina).all()
    # Retrocesos y restauraciones de cada cotización (se marcan en la lista)
    marcas = {}
    if cotizaciones:
        for cid, tipo, n in db.session.query(CotizacionEvento.cotizacion_id, CotizacionEvento.tipo_mov, func.count(CotizacionEvento.id)) \
                .filter(CotizacionEvento.cotizacion_id.in_([x.id for x in cotizaciones]),
                        CotizacionEvento.tipo_mov.in_(['RETROCESO', 'RESTAURACION', 'REAPERTURA'])) \
                .group_by(CotizacionEvento.cotizacion_id, CotizacionEvento.tipo_mov).all():
            marcas.setdefault(cid, {})[tipo] = n

    vendedores = []
    if ve_todo:
        ids = [r[0] for r in db.session.query(Cotizacion.vendedor_id).distinct().all()]
        vendedores = User.query.filter(User.id.in_(ids)).order_by(User.nombre_completo).all() if ids else []

    pestanas = [(k, e['nombre']) for k, e in ESTADOS_COT.items()] + [('todas', 'Todas')]
    F.pop('vista')
    return render_template('cot_lista.html', cotizaciones=cotizaciones, conteo=conteo, pestanas=pestanas, vista=vista,
                           vendedores=vendedores, montos=montos, pagina=pagina, paginas=max(1, math.ceil(total_filas / por_pagina)),
                           total_filas=total_filas, MOTIVOS_COT=_cot_motivos(), PERIODOS_COT=PERIODOS_COT,
                           EDITABLES=ESTADOS_COT_EDITABLES, ALERTAS_STOCK=ALERTAS_STOCK, por_mon=por_mon, anuladas_desde=anuladas_desde,
                           desde_estado=desde_estado, marcas=marcas, mon_q=_cot_mon_q(q), **F)


# ------------------------------------------------ FORMULARIO ------------------------------------------------
def _cot_datos_formulario():
    """Lo mismo que necesita la pantalla de Nueva Venta + la configuración del módulo."""
    config_tc = SystemConfig.query.get('tipo_cambio')
    cfg = _cot_cfg()
    return dict(
        cfg=cfg, campos_extra_cfg=_cot_campos_activos(), SECCIONES_CAMPO=SECCIONES_CAMPO,
        categorias=Category.query.filter(Category.nombre != 'TRASLADO IMPORTBOLTS').all(),
        categorias_importbolts=CategoryImportBolts.query.all(),
        updated_at=config_tc.updated_at.strftime('%d/%m %H:%M') if config_tc and config_tc.updated_at else None,
        updated_by=config_tc.updated_by if config_tc else None,
        info_importacion=SystemConfig.query.get('ultima_importacion'),
        info_importacion_ib=SystemConfig.query.get('ultima_importacion_importbolts'),
    )


@app.route('/cotizaciones/nueva')
@_ruta_cot()
def cot_nueva():
    empresas = _cot_empresas_de()
    if not empresas:
        flash('No tienes habilitada ninguna empresa para crear cotizaciones. Pídele a Gerencia que te habilite Anclajes o Import Bolts.', 'error')
        return redirect(url_for('cot_lista'))
    tc_hoy = obtener_tipo_cambio(usuario_solicitante="Sistema Automático")
    return render_template('cot_form.html', tc=tc_hoy, modo_edicion=False, orden=None, empresas_ok=empresas,
                           empresa_actual=empresas[0], **_cot_datos_formulario())


@app.route('/cotizaciones/<int:cot_id>/editar')
@_ruta_cot()
def cot_editar(cot_id):
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        flash('Solo el vendedor dueño puede editar esta cotización.', 'error')
        return redirect(url_for('cot_detalle', cot_id=c.id))
    if c.estado not in ESTADOS_COT_EDITABLES:
        flash(f'La cotización está en "{ESTADOS_COT[c.estado]["nombre"]}". Para corregirla, primero regrésala a Cotizada '
              f'(con motivo).', 'error')
        return redirect(url_for('cot_detalle', cot_id=c.id))

    items_js = []
    for d in c.items:
        prod = d.producto
        item = {
            'id': (d.product_id_importbolts if d.origen_inventario == 'IMPORTBOLTS' else d.product_id),
            'sku': d.sku or (prod.sku if prod else 'GEN'),
            'nombre': d.descripcion or (prod.nombre if prod else (d.nombre_personalizado or 'Item')),
            'tipo': d.item_type, 'stock': 0, 'cantidad': d.cantidad, 'precio': d.precio_aplicado, 'subtotal': d.subtotal,
            'um': d.um or 'UND', 'origen_inventario': d.origen_inventario or 'ANCLAJES',
            'estado': (prod.estado or '') if (prod and hasattr(prod, 'estado')) else '',
            'precioBase': d.precio_base if d.precio_base is not None else d.precio_aplicado,
            'precio_catalogo_sistema': d.precio_catalogo_sistema or 0,
            'tipo_precio': d.tipo_precio_usado or 'Manual',
            'desc_tipo': d.desc_tipo or '', 'desc_valor': d.desc_valor or 0.0, 'desc_label': d.desc_label or '',
        }
        if d.item_type == 'PRODUCTO':
            item['stock'] = prod.stock_actual if prod else 0
            if prod:
                item['nombre'] = prod.nombre
                item['sku'] = prod.sku
        elif d.item_type == 'FABRICACION':
            item.update(titulo_glb=d.nombre_personalizado_titulo, descripcion_glb=d.nombre_personalizado, stock=9999,
                        um=d.um or 'SRV', origen_inventario='ANCLAJES',
                        nombre=f"<strong>{html.escape(d.nombre_personalizado_titulo or '')}</strong> {html.escape(d.nombre_personalizado or '')}")
        elif d.item_type == 'LIBRE':
            item.update(sku=d.sku or '', titulo_glb=d.nombre_personalizado_titulo or '', descripcion_glb=d.nombre_personalizado or '',
                        stock=9999, um=d.um or 'UND', origen_inventario='ANCLAJES',
                        nombre=(f"<strong>{html.escape(d.nombre_personalizado_titulo)}</strong> " if d.nombre_personalizado_titulo else '')
                        + html.escape(d.nombre_personalizado or ''))
        elif d.item_type == 'GLB':
            item.update(sku='GLB', titulo_glb=d.nombre_personalizado_titulo, descripcion_glb=d.nombre_personalizado, stock=9999,
                        um=d.um or 'GLB', origen_inventario='ANCLAJES',
                        nombre=f"<strong>{html.escape(d.nombre_personalizado_titulo or '')}</strong> {html.escape(d.nombre_personalizado or '')}",
                        componentes=[{'id': k.product_id, 'nombre': (k.product.nombre if k.product else k.nombre) or '',
                                      'qty': k.cantidad_requerida, 'stock_individual': k.product.stock_actual if k.product else 0}
                                     for k in d.kit_components])
        items_js.append(item)

    datos_cot = {
        'ruc': c.cliente.documento, 'nombre': c.cliente.nombre, 'dir_fiscal': c.cliente.direccion or '',
        'dir': c.direccion_envio or c.cliente.direccion or '', 'ubigeo': c.cliente.ubigeo or '',
        'departamento': c.cliente.departamento or '', 'provincia': c.cliente.provincia or '', 'distrito': c.cliente.distrito or '',
        'estado_sunat': c.cliente.estado or '', 'condicion_sunat': c.cliente.condicion or '',
        'contacto_id': c.contacto_id or '', 'atte': c.atencion or '', 'tel': c.contacto_telefono or '',
        'area': c.contacto_area or '', 'correo': c.contacto_correo or '', 'oc': c.orden_compra or '',
        'tipo_entrega': c.tipo_entrega or 'Recojo',
        'dias_habiles': '' if c.dias_habiles_entrega is None else str(c.dias_habiles_entrega),
        'fecha': c.fecha_entrega.strftime('%Y-%m-%d') if c.fecha_entrega else '',
        'condicion': c.condicion_pago or 'Contado', 'validez': c.validez_oferta or '5 días', 'obs': c.observacion or '',
        'agencia': c.agencia or 'NO REQUIERE', 'control_calidad': c.control_calidad or 'NO', 'penalidad': c.penalidad or 'NO',
        'moneda': c.moneda or 'USD', 'desc_tipo': c.descuento_tipo or 'MONTO', 'desc_valor': c.descuento_valor or 0,
        'origen': 'IMPORTBOLTS' if c.origen_inventario == 'IMPORTBOLTS' else 'ANCLAJES',   # MIXTO → abre en Anclajes
        'extras': {e['id']: e['valor'] for e in c.extras},
    }
    return render_template('cot_form.html', modo_edicion=True, orden=c, items_json=items_js, datos_cot=datos_cot, crea_revision=_cot_crea_revision(c),
                           empresas_ok=[c.empresa or 'ANCLAJES'], empresa_actual=c.empresa or 'ANCLAJES',
                           tc=c.tipo_cambio or 1.0, **_cot_datos_formulario())


@app.route('/cotizaciones/guardar', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_guardar():
    """Crea o actualiza una cotización (JSON del formulario). Recalcula todos los montos en el servidor."""
    data = request.get_json(silent=True) or {}
    uid = session.get('user_id')
    cot_id = str(data.get('cot_id') or '').strip()
    items_in = data.get('items') or []
    ruc = (data.get('cliente_ruc') or '').strip()
    nombre_cli = (data.get('cliente_nombre') or '').strip()

    if not ruc or not nombre_cli:
        return {'status': 'error', 'msg': 'Elige o consulta el cliente (RUC / DNI y razón social).'}
    if not items_in:
        return {'status': 'error', 'msg': 'Agrega al menos un producto o servicio.'}
    if data.get('control_calidad') not in ('SI', 'NO') or data.get('penalidad') not in ('SI', 'NO'):
        return {'status': 'error', 'msg': 'Indica si requiere certificado de calidad y si aplica penalidad.'}
    campos_val, err_campos = _cot_leer_campos(data.get('campos_extra'))
    if err_campos:
        return {'status': 'error', 'msg': err_campos}

    c = None
    if cot_id:
        if not cot_id.isdigit():
            return {'status': 'error', 'msg': 'Cotización no válida.'}
        c = Cotizacion.query.get(int(cot_id))
        if not c:
            return {'status': 'error', 'msg': 'La cotización ya no existe.'}
        if not _cot_es_mia(c):
            return {'status': 'error', 'msg': 'Solo el vendedor dueño puede editar esta cotización.'}, 403
        if c.estado not in ESTADOS_COT_EDITABLES:
            return {'status': 'error', 'msg': f'La cotización está en "{ESTADOS_COT[c.estado]["nombre"]}": no se puede editar.'}

    try:
        # 1. CLIENTE (el mismo de siempre: se crea si es nuevo; solo se actualiza lo que viene con dato)
        cliente = Client.query.filter_by(documento=ruc).first()
        if not cliente:
            cliente = Client(documento=ruc[:20], nombre=nombre_cli[:100], direccion=(data.get('cliente_dir') or '')[:200],
                             telefono=(data.get('cliente_tel') or '')[:20] or None, contacto_nombre=(data.get('cliente_atte') or '')[:150] or None,
                             ubigeo=data.get('cliente_ubigeo') or None, distrito=data.get('cliente_distrito') or None,
                             provincia=data.get('cliente_provincia') or None, departamento=data.get('cliente_departamento') or None,
                             area=data.get('cliente_area') or None, correo=data.get('cliente_correo') or None,
                             rubro=data.get('cliente_rubro') or None, creado_por_id=uid, estado='ACTIVO', condicion='HABIDO',
                             last_updated=hora_peru(), updated_by=(session.get('username') or 'Sistema')[:50])
            db.session.add(cliente)
        else:
            cliente.nombre = nombre_cli[:100]
            if data.get('cliente_dir'):
                cliente.direccion = data['cliente_dir'][:200]
            for campo in ('ubigeo', 'distrito', 'provincia', 'departamento'):
                if data.get(f'cliente_{campo}'):
                    setattr(cliente, campo, data[f'cliente_{campo}'])
            if not cliente.telefono and data.get('cliente_tel'):
                cliente.telefono = data['cliente_tel'][:20]
        db.session.flush()

        # 2. MONTOS (recalculados aquí)
        moneda = 'PEN' if data.get('moneda') == 'PEN' else 'USD'
        tc = _cot_float(data.get('tc'), 1.0) or 1.0
        filas, subtotal_calc = [], 0.0
        for n, it in enumerate(items_in):
            tipo = it.get('tipo') if it.get('tipo') in ('PRODUCTO', 'FABRICACION', 'GLB', 'LIBRE') else 'PRODUCTO'
            cant = int(max(1, _cot_float(it.get('cantidad'), 1)))
            precio = max(0.0, _cot_float(it.get('precio_final_venta', it.get('precio')), 0.0))
            sub = round(cant * precio, 2)
            subtotal_calc += sub
            filas.append((n, it, tipo, cant, precio, sub))
        subtotal_calc = round(subtotal_calc, 2)
        desc_tipo = 'PORCENTAJE' if data.get('descuento_tipo') == 'PORCENTAJE' else 'MONTO'
        desc_valor = max(0.0, _cot_float(data.get('descuento_valor'), 0.0))
        if desc_tipo == 'PORCENTAJE':
            desc_valor = min(desc_valor, 100.0)
            monto_desc = round(subtotal_calc * desc_valor / 100, 2)
        else:
            monto_desc = round(min(desc_valor, subtotal_calc), 2)
        neto = round(subtotal_calc - monto_desc, 2)
        igv = round(neto * 0.18, 2)
        total = round(neto + igv, 2)

        # 3. CABECERA
        nueva = c is None
        if nueva:
            emp = data.get('empresa') if data.get('empresa') in EMPRESAS_COT else 'ANCLAJES'
            if emp not in _cot_empresas_de():
                db.session.rollback()
                return {'status': 'error', 'msg': f'No tienes permiso para cotizar por {EMPRESAS_COT[emp]["nombre"]}. Pídeselo a Gerencia.'}
            c = Cotizacion(vendedor_id=uid, estado='COTIZADA', creado_en=hora_peru(), empresa=emp)
        else:
            anterior = _cot_snapshot(c)
            crea_rev = _cot_crea_revision(c)      # antes de cualquier flush (actualizado_en se actualiza solo)
        ahora = hora_peru()
        c.cliente_id = cliente.id
        c.fecha = ahora
        contacto_id = str(data.get('contacto_id') or '').strip()
        c.contacto_id = int(contacto_id) if contacto_id.isdigit() else None
        c.atencion = (data.get('cliente_atte') or '').strip()[:150]
        c.contacto_telefono = (data.get('cliente_tel') or '').strip()[:30]
        c.contacto_area = (data.get('cliente_area') or '').strip()[:150]
        c.contacto_correo = (data.get('cliente_correo') or '').strip()[:150]
        c.orden_compra = (data.get('orden_compra') or '').strip()[:50]
        c.moneda, c.tipo_cambio = moneda, tc
        c.subtotal, c.igv, c.total = neto, igv, total
        c.descuento_tipo, c.descuento_valor, c.descuento_total = desc_tipo, desc_valor, monto_desc
        c.condicion_pago = (data.get('condicion_pago') or 'Contado')[:50]
        c.validez_oferta = (data.get('validez_oferta') or '5 días')[:50]
        c.fecha_vence = ahora.date() + timedelta(days=_cot_dias_validez(c.validez_oferta))
        c.observacion = (data.get('observacion') or '').strip()
        c.agencia = ((data.get('agencia') or '').strip() or 'NO REQUIERE')[:150]
        c.control_calidad, c.penalidad = data['control_calidad'], data['penalidad']
        c.campos_extra = json.dumps(campos_val, ensure_ascii=False) if campos_val else None
        c.tipo_entrega = 'Envio' if data.get('tipo_entrega') == 'Envio' else 'Recojo'
        c.direccion_envio = ('RECOJO EN TIENDA / ALMACÉN' if c.tipo_entrega == 'Recojo'
                             else (data.get('direccion_entrega') or cliente.direccion or ''))[:250]
        dias = str(data.get('dias_habiles_entrega') or '').strip().upper()
        c.dias_habiles_entrega = 0 if dias == 'HOY' else (min(int(dias), 365) if dias.isdigit() else None)
        try:
            c.fecha_entrega = datetime.strptime(data.get('fecha_entrega') or '', '%Y-%m-%d').date() if c.dias_habiles_entrega is None else None
        except ValueError:
            c.fecha_entrega = None

        # 4. ÍTEMS (con copia del código y la descripción)
        if not nueva:
            c.items = []
            db.session.flush()
        origenes = set()
        for n, it, tipo, cant, precio, sub in filas:
            origen = 'IMPORTBOLTS' if (tipo == 'PRODUCTO' and it.get('origen_inventario') == 'IMPORTBOLTS') else 'ANCLAJES'
            item = CotizacionItem(orden=n, item_type=tipo, origen_inventario=origen, cantidad=cant, precio_aplicado=precio,
                                  subtotal=sub, precio_base=_cot_float(it.get('precioBase', precio), precio),
                                  tipo_precio_usado=(it.get('tipo_precio') or 'Manual')[:50],
                                  desc_tipo=(it.get('desc_tipo') or '')[:10], desc_valor=_cot_float(it.get('desc_valor'), 0.0),
                                  desc_label=(it.get('desc_label') or '')[:100],
                                  um=((it.get('um') or '').strip().upper() or {'FABRICACION': 'SRV', 'GLB': 'GLB'}.get(tipo, 'UND'))[:10])
            if tipo == 'PRODUCTO':
                Modelo = get_modelo_stock(origen)
                prod = Modelo.query.get(int(it['id'])) if str(it.get('id') or '').isdigit() else None
                if not prod:
                    db.session.rollback()
                    return {'status': 'error', 'msg': f'El producto "{it.get("sku") or it.get("nombre")}" ya no existe en el inventario. Quítalo y vuelve a agregarlo.'}
                if origen == 'IMPORTBOLTS':
                    item.product_id_importbolts = prod.id
                else:
                    item.product_id = prod.id
                item.sku, item.descripcion = prod.sku, prod.nombre[:600]
                item.stock_origen = prod.stock_actual or 0
                OtroModelo = get_modelo_stock('ANCLAJES' if origen == 'IMPORTBOLTS' else 'IMPORTBOLTS')
                otro_q = OtroModelo.query.filter(OtroModelo.sku == prod.sku)
                if OtroModelo is Product:
                    otro_q = otro_q.filter(Product.es_shadow_importbolts.isnot(True))
                otro_p = otro_q.first()
                item.stock_otro = (otro_p.stock_actual or 0) if otro_p else None
                cat = it.get('precio_catalogo_sistema')
                item.precio_catalogo_sistema = _cot_float(cat, 0.0) if cat is not None else \
                    round((prod.precio_unidad or 0) * (tc if moneda == 'PEN' else 1), 6)
                origenes.add(origen)
            else:
                titulo = (it.get('titulo_glb') or '').strip().upper()[:200]
                cuerpo = (it.get('descripcion_glb') or ('' if tipo == 'LIBRE' else re.sub(r'<[^>]*>', '', it.get('nombre') or ''))).strip().upper()[:2000]
                item.nombre_personalizado_titulo, item.nombre_personalizado = titulo, cuerpo
                item.descripcion = f"{titulo} {cuerpo}".strip()[:600]
                item.precio_catalogo_sistema = _cot_float(it.get('precio_catalogo_sistema'), 0.0)
                if tipo == 'LIBRE':
                    # v41.4 · Ítem libre: no está en el inventario (sin stock ni Kardex); el código es opcional
                    if not cuerpo:
                        db.session.rollback()
                        return {'status': 'error', 'msg': 'Hay un ítem libre sin descripción. Escribe qué estás cotizando.'}
                    item.sku = (it.get('sku') or '').strip().upper()[:50]
                elif tipo == 'FABRICACION':
                    sku = (it.get('sku') or '').strip()
                    prod = Product.query.filter_by(sku=sku).first() if sku else None
                    if prod:
                        item.product_id = prod.id
                    item.sku = (sku or MAPA_SKU_SERVICIOS.get(titulo, 'SRV-GEN'))[:50]
                else:
                    item.sku = 'GLB-001'
                    for comp in (it.get('componentes') or []):
                        pid = int(comp['id']) if str(comp.get('id') or '').isdigit() else None
                        p_comp = Product.query.get(pid) if pid else None
                        item.kit_components.append(CotizacionKitComp(
                            product_id=p_comp.id if p_comp else None, nombre=((p_comp.nombre if p_comp else comp.get('nombre')) or '')[:500],
                            cantidad_requerida=int(max(1, _cot_float(comp.get('qty'), 1)))))
            c.items.append(item)
        c.origen_inventario = 'MIXTO' if len(origenes) > 1 else (origenes.pop() if origenes else 'ANCLAJES')
        c.alerta_stock = _cot_alerta_stock(c.items)

        # 5. NÚMERO / HISTORIAL
        if nueva:
            if not _cot_numerar(c):
                db.session.rollback()
                return {'status': 'error', 'msg': 'No se pudo numerar la cotización. Inténtalo de nuevo.'}
            c.estado_fecha, c.estado_por = ahora, _cot_usuario()
            _cot_evento(c, 'CREADA', f"{c.numero} · {cliente.nombre} · {moneda} {total:,.2f} · {len(filas)} ítem(s)")
            registrar_log(f"Creó la cotización {c.numero} ({cliente.nombre}, {moneda} {total:,.2f})", 'bi-file-earmark-plus', 'text-success')
        else:
            if crea_rev:
                c.revision = (c.revision or 0) + 1
                det = f"Corregida → {c.numero_visual} (nueva revisión para el cliente)"
            else:
                det = 'Corregida el mismo día (sin nueva revisión)'
            _cot_evento(c, 'EDITADA', f"{det} · {anterior['moneda']} {anterior['total']:,.2f} → {moneda} {total:,.2f}", datos=anterior)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Error al guardar la cotización")
        return {'status': 'error', 'msg': f'No se pudo guardar: {e}'}, 500

    return {'status': 'success', 'cot_id': c.id, 'numero': c.numero_visual, 'nueva': nueva, 'alerta_stock': c.alerta_stock,
            'empresa': c.empresa, 'empresa_nombre': EMPRESAS_COT.get(c.empresa, {}).get('nombre', ''),
            'url_pdf': url_for('cot_pdf', cot_id=c.id), 'url_detalle': url_for('cot_detalle', cot_id=c.id),
            'url_editar': url_for('cot_editar', cot_id=c.id), 'url_lista': url_for('cot_lista'),
            'url_nueva': url_for('cot_nueva')}


# ------------------------------------------------ DETALLE ------------------------------------------------
@app.route('/cotizaciones/<int:cot_id>')
@_ruta_cot()
def cot_detalle(cot_id):
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_puede_ver(c):
        return "No autorizado", 403
    eventos = []
    for e in reversed(c.eventos):
        try:
            datos = json.loads(e.datos) if e.datos else None
        except ValueError:
            datos = None
        eventos.append((e, datos))
    return render_template('cot_detalle.html', c=c, eventos=eventos, es_mia=_cot_es_mia(c), hoy=hora_peru().date(),
                           MOTIVOS_COT=_cot_motivos(), EDITABLES=ESTADOS_COT_EDITABLES, texto_entrega=_cot_texto_entrega(c), ALERTAS_STOCK=ALERTAS_STOCK,
                           duplicada_de=Cotizacion.query.get(c.duplicada_de_id) if c.duplicada_de_id else None)


# ------------------------------------------------ PDF (la misma plantilla de siempre) ------------------------------------------------
@app.route('/cotizaciones/<int:cot_id>/pdf')
@_ruta_cot()
def cot_pdf(cot_id):
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_puede_ver(c):
        return "No autorizado", 403
    v = c.vendedor
    simbolo = "S/" if c.moneda == 'PEN' else "$"
    nombre_moneda = "SOLES" if c.moneda == 'PEN' else "DOLARES AMERICANOS"
    lista_items = [{'item': n, 'sku': i.sku or ('-' if i.item_type == 'LIBRE' else 'SERV'), 'um': i.um or 'UND', 'desc': _cot_descripcion_html(i), 'cant': i.cantidad,
                    'unit': f"{i.precio_aplicado:,.2f}", 'subtotal': f"{i.subtotal:,.2f}"} for n, i in enumerate(c.items, start=1)]
    try:
        entera = int(c.total or 0)
        dec = int(round(((c.total or 0) - entera) * 100))
        if dec == 100:
            entera, dec = entera + 1, 0
        total_letras = f"{num2words(entera, lang='es').upper()} CON {dec:02d}/100 {nombre_moneda}"
    except Exception:
        total_letras = "---"
    texto_entrega = _cot_texto_entrega(c)
    if c.dias_habiles_entrega is None and not c.fecha_entrega:
        texto_entrega = "A coordinar"
    context = {
        'titulo_documento': 'COTIZACIÓN',
        'codigo_pedido': c.numero_visual,
        'mostrar_precios': True,
        'fecha': c.fecha.strftime("%d/%m/%Y") if c.fecha else '',
        'cliente_nombre': c.cliente.nombre,
        'cliente_ruc': c.cliente.documento,
        'cliente_direccion_fiscal': c.cliente.direccion or '',
        'cliente_telefono': c.contacto_telefono or c.cliente.telefono or "",
        'contacto_atte': c.atencion or "",
        'orden_compra': c.orden_compra or "",
        'vendedor_celular': (v.celular or "") if v else "",
        'tipo_entrega': c.tipo_entrega,
        'lugar_entrega': c.direccion_envio or '',
        'plazo_entrega': texto_entrega,
        'vendedor_nombre': v.nombre_completo if v else '',
        'vendedor_cargo': (v.cargo_formal or "Asesor Comercial") if v else "Asesor Comercial",
        'vendedor_email': (v.email_empresa if v and v.email_empresa else _cot_cfg()['empresas'][c.empresa or 'ANCLAJES'].get('email_defecto', '')),
        'tbl_contents': lista_items,
        'simbolo': simbolo,
        'subtotal_bruto': f"{c.subtotal_bruto:,.2f}",
        'label_descuento': (f"DESCUENTO ({c.descuento_valor:g}%)" if c.descuento_tipo == 'PORCENTAJE' else "DESCUENTO"),
        'monto_descuento': f"- {(c.descuento_total or 0):,.2f}",
        'subtotal_neto': f"{(c.subtotal or 0):,.2f}",
        'igv': f"{(c.igv or 0):,.2f}",
        'total': f"{(c.total or 0):,.2f}",
        'son_letras': total_letras,
        'condicion_pago': c.condicion_pago or "Contado",
        'validez': c.validez_oferta or "5 días",
        'observacion': c.observacion or "",
        'campos_extra': [{'etiqueta': e['etiqueta'], 'valor': e.get('texto', e['valor'])} for e in c.extras if e.get('pdf')],
        'logo_path': os.path.join(app.root_path, 'static', 'img', 'logo.png').replace('\\', '/'),
        'bancos_path': os.path.join(app.root_path, 'static', 'img', 'bancos.png').replace('\\', '/'),
        'empresa_pdf': _cot_empresa_pdf(c.empresa or 'ANCLAJES'),      # v41.7: datos, logo y cuentas de la empresa que emite
    }
    html_pdf = render_template('pdf_cotizacion.html', **context)
    buf = io.BytesIO()
    res = pisa.CreatePDF(src=html_pdf, dest=buf, encoding='utf-8')
    if res.err:
        return "<h3>No se pudo generar el PDF de la cotización.</h3>", 500
    buf.seek(0)
    nombre = "".join(ch for ch in f"{c.numero_visual}_{c.cliente.nombre[:20]}" if ch.isalnum() or ch in (' ', '.', '-', '_')).strip()
    # ?ver=1 → se abre en la pestaña del navegador (sin descargar); sin caché para ver siempre la última versión
    resp = send_file(buf, as_attachment=request.args.get('ver') != '1', download_name=f"{nombre}.pdf", mimetype='application/pdf')
    resp.headers['Cache-Control'] = 'no-store'
    return resp


# ------------------------------------------------ ESTADOS ------------------------------------------------
def _cot_subir_doc(c, archivo, tipo='OC', numero=''):
    """v41.6 · Sube un comprobante (OC, factura o voucher; PDF o imagen, también capturas pegadas) a S3. Nunca borra los
    anteriores: se pueden tener varios (ej. voucher en 2 capturas). Devuelve un error (texto) o None."""
    tipo = tipo if tipo in TIPOS_DOC else 'OC'
    numero = (numero or '').strip()[:60]
    nombre = archivo.filename or ''
    ext = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if ext not in COT_EXT_DOC:
        return f'"{nombre or "archivo"}": solo PDF o imagen (JPG, PNG, WEBP).'
    datos = archivo.read()
    if not datos:
        return f'"{nombre}" está vacío.'
    if len(datos) > COT_MAX_BYTES:
        return f'"{nombre}" pesa más de 10 MB.'
    cab = datos[:12]
    if (ext == 'pdf' and not cab.startswith(b'%PDF')) or (ext in ('jpg', 'jpeg') and not cab.startswith(b'\xff\xd8\xff')) \
            or (ext == 'png' and not cab.startswith(b'\x89PNG')) or (ext == 'webp' and not (cab[:4] == b'RIFF' and cab[8:12] == b'WEBP')):
        return f'"{nombre}" no es un archivo válido (o su extensión no coincide).'
    key = f"cotizaciones/{c.empresa or 'ANCLAJES'}/{c.numero}/{tipo.lower()}_{uuid.uuid4().hex[:12]}.{ext}"
    s3_client.upload_fileobj(io.BytesIO(datos), S3_BUCKET_NAME, key, ExtraArgs={'ContentType': COT_EXT_DOC[ext]})
    c.docs.append(CotizacionDoc(tipo=tipo, numero=numero or None, s3_key=key, nombre=secure_filename(nombre)[:200] or f'{tipo.lower()}.{ext}',
                                content_type=COT_EXT_DOC[ext], bytes=len(datos), vigente=True, subido_por=_cot_usuario(),
                                fecha=hora_peru()))
    if tipo == 'OC' and numero and numero != (c.orden_compra or ''):
        c.orden_compra = numero[:50]
    _cot_evento(c, 'OC', f"Adjuntó {TIPOS_DOC[tipo]['nombre'].lower()}{' N° ' + numero if numero else ' (sin número)'}: {nombre[:120]}")
    return None


def _cot_subir_oc(c, archivo):
    return _cot_subir_doc(c, archivo, 'OC', c.orden_compra or '')


def _cot_recibir_docs(c, form, files):
    """Lee del formulario: tipo_doc, numero_doc y archivos (varios: elegidos, arrastrados o pegados). Devuelve (n_subidos, error)."""
    archivos = [f for f in files.getlist('archivos') if f and f.filename]
    if len(archivos) > COT_MAX_ARCHIVOS:
        return 0, f'Máximo {COT_MAX_ARCHIVOS} archivos a la vez.'
    tipo = (form.get('tipo_doc') or 'OC').strip().upper()
    numero = form.get('numero_doc') or ''
    for f in archivos:
        err = _cot_subir_doc(c, f, tipo, numero)
        if err:
            return 0, err
    return len(archivos), None


def _cot_tiene_comprobante(c):
    return any(d.vigente and d.tipo in TIPOS_DOC for d in c.docs)


@app.route('/cotizaciones/<int:cot_id>/estado', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_estado(cot_id):
    """Cambio de estado ORDENADO (ver _cot_acciones). Cada cambio queda en el historial con su tipo, desde / hacia y motivo."""
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede cambiar el estado.'}, 403
    f = request.form
    acc = (f.get('accion') or '').strip().upper()
    hacia_pedido = (f.get('hacia') or '').strip().upper()
    actual = c.estado
    opciones = [a for a in _cot_acciones(c) if a['accion'] == acc and (acc != 'AVANCE' or a['hacia'] == hacia_pedido)]
    if not opciones:
        return {'status': 'error', 'msg': f'Ese cambio no está permitido desde "{ESTADOS_COT[actual]["nombre"]}". Recarga la página.'}
    nuevo = opciones[0]['hacia']
    cat = (f.get('motivo_categoria') or '').strip()[:100]
    det = (f.get('motivo_detalle') or '').strip()[:300]
    if acc in ('PERDIDA', 'ANULACION'):
        tipo = 'PERDIDA' if acc == 'PERDIDA' else 'ANULADA'
        if not cat or not _cot_motivo_valido(tipo, cat):
            return {'status': 'error', 'msg': 'Elige el motivo de la lista.'}
        if cat == 'Otro' and len(det) < 3:
            return {'status': 'error', 'msg': 'Escribe el motivo.'}
    elif acc in ('RETROCESO', 'REAPERTURA', 'RESTAURACION'):
        if len(det) < 5:
            return {'status': 'error', 'msg': 'Explica brevemente por qué (queda registrado para Gerencia).'}
        cat = ''
    ahora = hora_peru()
    try:
        if nuevo in ('APROBADA', 'VENTA') and acc == 'AVANCE':
            oc = (f.get('orden_compra') or '').strip()[:50]
            if oc and oc != (c.orden_compra or ''):
                _cot_evento(c, 'OC', f"N° de OC del cliente: {c.orden_compra or '—'} → {oc}")
                c.orden_compra = oc
            archivo = request.files.get('archivo')
            if archivo and archivo.filename:
                err = _cot_subir_oc(c, archivo)
                if err:
                    db.session.rollback()
                    return {'status': 'error', 'msg': err}
            n, err = _cot_recibir_docs(c, f, request.files)
            if err:
                db.session.rollback()
                return {'status': 'error', 'msg': err}
            if nuevo == 'VENTA' and not _cot_tiene_comprobante(c):
                db.session.rollback()
                return {'status': 'error', 'msg': 'Para pasar a Venta adjunta al menos un comprobante: orden de compra, factura o voucher de pago.'}
            c.fecha_aprobada = c.fecha_aprobada or ahora
            if nuevo == 'VENTA':
                c.fecha_venta = ahora
        if acc == 'RETROCESO':
            if actual == 'VENTA':
                c.fecha_venta = None
            elif actual == 'APROBADA':
                c.fecha_aprobada = None
        if acc in ('PERDIDA', 'ANULACION'):
            c.estado_previo = actual
            c.motivo_categoria, c.motivo_detalle = cat, det
        else:
            c.motivo_categoria = c.motivo_detalle = None
        c.estado, c.estado_fecha, c.estado_por = nuevo, ahora, _cot_usuario()
        txt = f"{TIPOS_MOV[acc]['nombre']}: {ESTADOS_COT[actual]['nombre']} → {ESTADOS_COT[nuevo]['nombre']}"
        if cat:
            txt += f" · Motivo: {cat}" + (f" ({det})" if det else '')
        elif det:
            txt += f" · {det}"
        _cot_evento(c, 'ESTADO', txt, tipo_mov=acc, desde=actual, hacia=nuevo, motivo=cat or None)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        app.logger.exception("Error al cambiar el estado de la cotización")
        return {'status': 'error', 'msg': f'No se pudo guardar: {e}'}, 500
    return {'status': 'success', 'msg': f"{c.numero_visual}: {ESTADOS_COT[c.estado]['nombre']}", 'estado': c.estado}


@app.route('/cotizaciones/<int:cot_id>/oc', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_oc_subir(cot_id):
    """Adjuntar o reemplazar la OC del cliente (y su número) sin cambiar el estado."""
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede adjuntar la OC.'}, 403
    if c.estado == 'ANULADA':
        return {'status': 'error', 'msg': 'Está anulada: primero restáurala.'}
    try:
        oc = (request.form.get('orden_compra') or '').strip()[:50]
        if oc and oc != (c.orden_compra or ''):
            _cot_evento(c, 'OC', f"N° de OC del cliente: {c.orden_compra or '—'} → {oc}")
            c.orden_compra = oc
        archivo = request.files.get('archivo')
        if archivo and archivo.filename:
            err = _cot_subir_oc(c, archivo)
            if err:
                db.session.rollback()
                return {'status': 'error', 'msg': err}
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return {'status': 'error', 'msg': f'No se pudo guardar: {e}'}, 500
    return {'status': 'success', 'msg': 'OC guardada.'}


@app.route('/cotizaciones/<int:cot_id>/documentos', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_docs_subir(cot_id):
    """v41.6 · Adjuntar comprobantes (OC, factura, voucher) sin cambiar el estado: archivos elegidos, arrastrados o pegados."""
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede adjuntar documentos.'}, 403
    if c.estado == 'ANULADA':
        return {'status': 'error', 'msg': 'Está anulada: primero restáurala.'}
    try:
        n, err = _cot_recibir_docs(c, request.form, request.files)
        if err:
            db.session.rollback()
            return {'status': 'error', 'msg': err}
        if not n:
            return {'status': 'error', 'msg': 'Pega, arrastra o elige al menos un archivo.'}
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return {'status': 'error', 'msg': f'No se pudo guardar: {e}'}, 500
    return {'status': 'success', 'msg': f'{n} archivo(s) adjuntado(s).'}


@app.route('/cotizaciones/documento/<int:doc_id>/quitar', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_doc_quitar(doc_id):
    """No se borra: queda NO vigente (tachado) con el motivo en el historial. Una Venta no puede quedarse sin comprobante."""
    d = CotizacionDoc.query.get_or_404(doc_id)
    c = d.cotizacion
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede quitar documentos.'}, 403
    motivo = (request.form.get('motivo') or '').strip()[:200]
    if len(motivo) < 3:
        return {'status': 'error', 'msg': 'Escribe por qué lo quitas.'}
    d.vigente = False
    if c.estado == 'VENTA' and not _cot_tiene_comprobante(c):
        db.session.rollback()
        return {'status': 'error', 'msg': 'Es el único comprobante de esta Venta. Adjunta otro antes de quitarlo.'}
    _cot_evento(c, 'OC', f"Quitó {TIPOS_DOC.get(d.tipo, {}).get('nombre', d.tipo).lower()} {d.numero or ''} ({d.nombre}): {motivo}")
    db.session.commit()
    return {'status': 'success', 'msg': 'Documento quitado (queda en el historial).'}


@app.route('/cotizaciones/<int:cot_id>/documentos.zip')
@_ruta_cot()
def cot_docs_zip(cot_id):
    """Todos los comprobantes vigentes de la cotización en un .zip (nombre: tipo_numero_archivo)."""
    import zipfile
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_puede_ver(c):
        return "No autorizado", 403
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        usados = set()
        for d in c.docs_vigentes:
            try:
                datos = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=d.s3_key)['Body'].read()
            except Exception:
                continue
            base_n = re.sub(r'[^A-Za-z0-9._-]+', '_', f"{TIPOS_DOC.get(d.tipo, {}).get('corto', d.tipo)}_{d.numero or 'sin_numero'}_{d.nombre}")
            n, k = base_n, 1
            while n in usados:
                k += 1
                n = f"{k}_{base_n}"
            usados.add(n)
            z.writestr(n, datos)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"{c.numero_visual}_comprobantes.zip", mimetype='application/zip')


@app.route('/cotizaciones/documento/<int:doc_id>')
@_ruta_cot()
def cot_doc_ver(doc_id):
    d = CotizacionDoc.query.get_or_404(doc_id)
    if not _cot_puede_ver(d.cotizacion):
        return "No autorizado", 403
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=d.s3_key)
    except Exception as e:
        return f"<h3>No se pudo recuperar el archivo</h3><p>{html.escape(str(e))}</p>", 404
    resp = send_file(io.BytesIO(obj['Body'].read()), mimetype=d.content_type or 'application/octet-stream',
                     as_attachment=request.args.get('download') == '1', download_name=d.nombre or 'documento')
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Cache-Control'] = 'private, max-age=300'
    return resp


@app.route('/cotizaciones/<int:cot_id>/nota', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_nota(cot_id):
    """Nota de seguimiento (solo para el sistema, no sale en el PDF): 'llamé al cliente', 'pidió rebaja'..."""
    c = Cotizacion.query.get_or_404(cot_id)
    if not _cot_es_mia(c):
        return {'status': 'error', 'msg': 'Solo el vendedor dueño puede anotar seguimiento.'}, 403
    txt = (request.form.get('nota') or '').strip()
    if not txt:
        return {'status': 'error', 'msg': 'Escribe la nota.'}
    _cot_evento(c, 'NOTA', txt[:500])
    db.session.commit()
    return {'status': 'success'}


@app.route('/cotizaciones/<int:cot_id>/duplicar', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_duplicar(cot_id):
    """Copia la cotización (cliente, condiciones e ítems) como una COTIZADA nueva con su propio número."""
    o = Cotizacion.query.get_or_404(cot_id)
    if not _cot_puede_ver(o):
        return {'status': 'error', 'msg': 'No autorizado.'}, 403
    if (o.empresa or 'ANCLAJES') not in _cot_empresas_de():
        return {'status': 'error', 'msg': f'No tienes permiso para cotizar por {EMPRESAS_COT[o.empresa or "ANCLAJES"]["nombre"]}.'}
    ahora = hora_peru()
    try:
        c = Cotizacion(vendedor_id=session.get('user_id'), estado='COTIZADA', creado_en=ahora, fecha=ahora, duplicada_de_id=o.id,
                       empresa=o.empresa or 'ANCLAJES',
                       estado_fecha=ahora, estado_por=_cot_usuario())
        for campo in ('cliente_id', 'atencion', 'contacto_telefono', 'contacto_area', 'contacto_correo',
                      'origen_inventario', 'moneda', 'tipo_cambio', 'subtotal', 'igv', 'total', 'descuento_tipo', 'descuento_valor',
                      'descuento_total', 'condicion_pago', 'validez_oferta', 'observacion', 'agencia', 'control_calidad', 'penalidad',
                      'tipo_entrega', 'direccion_envio', 'fecha_entrega', 'dias_habiles_entrega', 'campos_extra'):
            setattr(c, campo, getattr(o, campo))
        if o.vendedor_id == c.vendedor_id:
            c.contacto_id = o.contacto_id       # el contacto es del vendedor: solo se copia si es el mismo
        c.fecha_vence = ahora.date() + timedelta(days=_cot_dias_validez(c.validez_oferta))
        for i in o.items:
            ni = CotizacionItem()
            for campo in ('orden', 'item_type', 'origen_inventario', 'product_id', 'product_id_importbolts', 'sku', 'descripcion', 'um',
                          'nombre_personalizado', 'nombre_personalizado_titulo', 'cantidad', 'precio_aplicado',
                          'precio_catalogo_sistema', 'precio_base', 'tipo_precio_usado', 'subtotal', 'desc_tipo', 'desc_valor', 'desc_label'):
                setattr(ni, campo, getattr(i, campo))
            for k in i.kit_components:
                ni.kit_components.append(CotizacionKitComp(product_id=k.product_id, nombre=k.nombre, cantidad_requerida=k.cantidad_requerida))
            c.items.append(ni)
        if not _cot_numerar(c):
            db.session.rollback()
            return {'status': 'error', 'msg': 'No se pudo numerar la cotización. Inténtalo de nuevo.'}
        _cot_evento(c, 'CREADA', f"Duplicada de {o.numero_visual}")
        _cot_evento(o, 'DUPLICADA', f"Se copió como {c.numero}")
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return {'status': 'error', 'msg': f'No se pudo duplicar: {e}'}, 500
    return {'status': 'success', 'msg': f'Se creó {c.numero} ({EMPRESAS_COT[c.empresa]["nombre"]}, Cotizada).', 'numero': c.numero,
            'url': url_for('cot_editar', cot_id=c.id)}


# ------------------------------------------------ CONTACTOS (desactivar en vez de borrar) ------------------------------------------------
@app.route('/cotizaciones/api/contactos/<documento>')
@_ruta_cot(como_json=True)
def cot_api_contactos(documento):
    """Contactos del vendedor para ese cliente (activos e inactivos, marcados). vendedor_id: contexto del Directorio."""
    cliente = Client.query.filter_by(documento=documento).first()
    if not cliente:
        return {'status': 'success', 'contactos': []}
    q = ClientContact.query.filter_by(client_id=cliente.id)
    vid = request.args.get('vendedor_id', '')
    if vid.isdigit() and (_cot_ve_todo() or int(vid) == session.get('user_id')):
        q = q.filter(ClientContact.creado_por_id == int(vid))
    else:
        q = q.filter(ClientContact.creado_por_id == session.get('user_id'))
    contactos = q.order_by(ClientContact.created_at.desc()).all()
    bajas = _cot_contactos_baja_ids([x.id for x in contactos])
    return {'status': 'success', 'contactos': [{
        'id': x.id, 'nombre': x.nombre, 'telefono': x.telefono or '', 'area': x.area or '', 'correo': x.correo or '',
        'fecha': x.created_at.strftime('%d/%m/%Y') if x.created_at else '', 'activo': x.id not in bajas,
        'vendedor_nombre': x.creado_por.nombre_completo if x.creado_por else 'Sin asignar'} for x in contactos]}


@app.route('/cotizaciones/api/contacto/<int:contacto_id>/<accion>', methods=['POST'])
@_ruta_cot(como_json=True)
def cot_api_contacto_estado(contacto_id, accion):
    if accion not in ('desactivar', 'reactivar'):
        return {'status': 'error', 'msg': 'Acción no válida.'}, 400
    x = ClientContact.query.get_or_404(contacto_id)
    if x.creado_por_id != session.get('user_id') and not _cot_ve_todo():
        return {'status': 'error', 'msg': 'Solo el dueño del contacto puede cambiarlo.'}, 403
    b = CotContactoBaja.query.filter_by(contacto_id=x.id).first()
    inactivo = accion == 'desactivar'
    if not b:
        b = CotContactoBaja(contacto_id=x.id)
        db.session.add(b)
    b.inactivo, b.fecha, b.por = inactivo, hora_peru(), _cot_usuario()
    registrar_log_contacto(x.client_id, x.id, 'DESACTIVADO' if inactivo else 'REACTIVADO',
                           nombre=x.nombre, telefono=x.telefono, area=x.area, correo=x.correo)
    db.session.commit()
    return {'status': 'success', 'msg': 'Contacto desactivado.' if inactivo else 'Contacto reactivado.'}


# ------------------------------------------------ v41.1 · CATÁLOGO Y STOCK DE LAS 2 EMPRESAS ------------------------------------------------
def _cot_fecha_corta(f):
    return f.strftime('%d/%m/%y') if f else ''


@app.route('/cotizaciones/api/productos')
@_ruta_cot(como_json=True)
def cot_api_productos():
    """Catálogo COMPLETO del inventario elegido (se carga una vez y se filtra en el navegador: familia, calidad y búsqueda
    al instante). Cada producto trae también el stock del MISMO código en la otra empresa (None si allí no existe)."""
    inv = 'IMPORTBOLTS' if request.args.get('inv') == 'IMPORTBOLTS' else 'ANCLAJES'
    anc = Product.query.with_entities(Product.id, Product.sku, Product.nombre, Product.categoria, Product.calidad,
                                       Product.stock_actual, Product.precio_unidad, Product.estado) \
        .filter(Product.es_shadow_importbolts.isnot(True), Product.activo.is_(True)).all()
    ib = ProductImportBolts.query.with_entities(ProductImportBolts.id, ProductImportBolts.sku, ProductImportBolts.nombre,
                                                ProductImportBolts.categoria, ProductImportBolts.calidad,
                                                ProductImportBolts.stock_actual, ProductImportBolts.precio_unidad,
                                                ProductImportBolts.estado) \
        .filter(ProductImportBolts.activo.is_(True)).all()
    propios, otros = (ib, anc) if inv == 'IMPORTBOLTS' else (anc, ib)
    stock_otro = {p.sku: (p.stock_actual or 0) for p in otros}
    return {'inv': inv, 'productos': [{
        'id': p.id, 'sku': p.sku, 'nombre': p.nombre, 'familia': p.categoria or '', 'calidad': p.calidad or '',
        'stock': p.stock_actual or 0, 'p_unidad': p.precio_unidad or 0, 'estado': p.estado or '',
        'otro': stock_otro.get(p.sku)} for p in sorted(propios, key=lambda x: x.sku or '')]}


def _cot_mov_dict(m, hoy):
    return {'fecha': _cot_fecha_corta(m.fecha), 'dias': (hoy - m.fecha.date()).days if m.fecha else None,
            'tipo': (m.tipo or '').upper(), 'cantidad': m.cantidad, 'stock': m.stock_nuevo,
            'motivo': (m.motivo or '')[:70], 'quien': (m.cliente_razon or m.razon_social_proveedor or '')[:60],
            'ref': (m.referencia or m.oc_cliente or '')[:40]}


COT_DIAS_RECIENTE, COT_DIAS_MEDIO = 30, 90       # semáforo de "qué tan al día está el stock"


def _cot_ficha_empresa(Modelo, prod, n):
    """Stock, últimos movimientos y RESUMEN del Kardex de un producto en una empresa: carga inicial (Excel), última
    entrada y salida reales (sin saldo inicial ni ajustes de conteo), último conteo físico y desde cuándo no se mueve."""
    hoy = hora_peru().date()
    base = Modelo.query.filter_by(product_id=prod.id)
    es_inicial = Modelo.motivo.ilike('saldo inicial%')
    es_conteo = Modelo.motivo.ilike('%conteo f%sico%')
    reales = base.filter(or_(Modelo.motivo.is_(None), and_(~es_inicial, ~es_conteo)))
    desc = (Modelo.fecha.desc(), Modelo.id.desc())
    movs = base.order_by(*desc).limit(n).all()
    ini = base.filter(es_inicial).order_by(Modelo.fecha.asc(), Modelo.id.asc()).first()
    ent = reales.filter(Modelo.tipo == 'ENTRADA').order_by(*desc).first()
    sal = reales.filter(Modelo.tipo == 'SALIDA').order_by(*desc).first()
    n_reales = reales.count()
    conteo = None
    if getattr(prod, 'ultimo_ajuste_auditoria_fecha', None):
        f = prod.ultimo_ajuste_auditoria_fecha
        conteo = {'fecha': _cot_fecha_corta(f), 'dias': (hoy - f.date()).days,
                  'por': prod.ultimo_ajuste_auditoria_conteo_por or prod.ultimo_ajuste_auditoria_por or ''}
    ult_real = max([m for m in (ent, sal) if m and m.fecha], key=lambda m: m.fecha, default=None)
    dias_real = (hoy - ult_real.fecha.date()).days if ult_real else None
    refs = [d for d in (dias_real, conteo['dias'] if conteo else None) if d is not None]
    dias_ref = min(refs) if refs else None
    if dias_ref is None:
        frescura = 'SIN_MOV'
    elif dias_ref <= _cot_cfg()['semaforo'].get('reciente', COT_DIAS_RECIENTE):
        frescura = 'RECIENTE'
    elif dias_ref <= _cot_cfg()['semaforo'].get('medio', COT_DIAS_MEDIO):
        frescura = 'MEDIA'
    else:
        frescura = 'ANTIGUA'
    if ult_real:
        txt = (f"Último movimiento: {'entrada' if ult_real.tipo == 'ENTRADA' else 'salida'} "
               f"{'hoy' if dias_real == 0 else f'hace {dias_real} día(s)'} ({_cot_fecha_corta(ult_real.fecha)})")
    elif ini:
        d_ini = (hoy - ini.fecha.date()).days if ini.fecha else None
        txt = (f"Sin entradas ni salidas desde la carga inicial por Excel del {_cot_fecha_corta(ini.fecha)}"
               + (f" ({d_ini} días)" if d_ini is not None else ''))
    else:
        txt = 'Sin movimientos registrados en el Kardex'
    return {'existe': True, 'stock': prod.stock_actual or 0, 'ubicacion': prod.ubicacion or '',
            'movs': [_cot_mov_dict(m, hoy) for m in movs],
            'resumen': {'texto': txt, 'frescura': frescura, 'dias_sin_mov': dias_real, 'n_movs': n_reales, 'conteo': conteo,
                        'carga_inicial': {'fecha': _cot_fecha_corta(ini.fecha), 'cantidad': ini.cantidad} if ini else None,
                        'ultima_entrada': _cot_mov_dict(ent, hoy) if ent else None,
                        'ultima_salida': _cot_mov_dict(sal, hoy) if sal else None}}


_COT_SIN_FICHA = {'existe': False, 'stock': None, 'ubicacion': '', 'movs': [], 'resumen': None}


@app.route('/cotizaciones/api/movimientos')
@_ruta_cot(como_json=True)
def cot_api_movimientos():
    """Stock y últimos movimientos (Kardex) de uno o varios códigos en las DOS empresas. ?skus=A,B&n=3 (máx. 40 códigos).
    No manda costos ni precios de compra."""
    skus = [s.strip() for s in (request.args.get('skus') or '').split(',') if s.strip()][:40]
    n = min(max(request.args.get('n', 3, type=int), 1), 10)
    datos = {}
    for sku in dict.fromkeys(skus):
        pa = Product.query.filter(Product.sku == sku, Product.es_shadow_importbolts.isnot(True)).first()
        pi = ProductImportBolts.query.filter_by(sku=sku).first()
        datos[sku] = {
            'nombre': (pa or pi).nombre if (pa or pi) else '',
            'ANCLAJES': _cot_ficha_empresa(ProductMovement, pa, n) if pa else dict(_COT_SIN_FICHA),
            'IMPORTBOLTS': _cot_ficha_empresa(ProductMovementImportBolts, pi, n) if pi else dict(_COT_SIN_FICHA),
        }
    return {'status': 'success', 'datos': datos, 'hora': hora_peru().strftime('%d/%m/%Y %H:%M'), 'umbral': _cot_cfg()['semaforo']}


# ------------------------------------------------ v41.2 · CONFIGURACIÓN (solo Gerencia) ------------------------------------------------
def _cot_lineas(txt, max_items=40, max_len=60):
    vistos, salida = set(), []
    for linea in (txt or '').splitlines():
        v = ' '.join(linea.split())[:max_len]
        if v and v.lower() not in vistos:
            vistos.add(v.lower())
            salida.append(v)
    return salida[:max_items]


@app.route('/cotizaciones/configuracion', methods=['GET', 'POST'])
@_ruta_cot()
def cot_config():
    if session.get('role') != 'admin':
        return "Solo Gerencia puede cambiar la configuración de cotizaciones.", 403
    cfg = _cot_cfg()
    if request.method == 'POST':
        f = request.form
        nuevo = {
            'condiciones_pago': _cot_lineas(f.get('condiciones_pago')),
            'validez': _cot_lineas(f.get('validez')),
            'motivos_perdida_g': _cot_texto_a_motivos(f.get('motivos_perdida')),
            'motivos_anulacion_g': _cot_texto_a_motivos(f.get('motivos_anulacion')),
        }
        errores = []
        if not nuevo['condiciones_pago']:
            errores.append('Pon al menos una condición de pago.')
        if not nuevo['motivos_perdida_g'] or not nuevo['motivos_anulacion_g']:
            errores.append('Pon al menos un motivo de perdida y uno de anulación.')
        if not nuevo['validez'] or any(not re.search(r'\d', v) for v in nuevo['validez']):
            errores.append('Cada validez debe tener el número de días (ej: "10 días"): con eso se calcula el vencimiento.')
        try:
            rec, med = int(f.get('dias_reciente', 30)), int(f.get('dias_medio', 90))
            if not (1 <= rec < med <= 730):
                raise ValueError
            nuevo['semaforo'] = {'reciente': rec, 'medio': med}
        except (TypeError, ValueError):
            errores.append('Días del semáforo: "Al día" debe ser menor que "Revisar" (entre 1 y 730).')
        # Campos adicionales (vienen como JSON desde la tabla editable). No se borran: se desactivan.
        try:
            filas = json.loads(f.get('campos_json') or '[]')
        except ValueError:
            filas = []
        previos = {c['id']: c for c in cfg.get('campos', [])}
        campos, usados = [], set()
        sig = max([int(c['id'][1:]) for c in previos.values() if re.fullmatch(r'c\d+', c.get('id', ''))] or [0]) + 1
        for fila in filas[:30]:
            et = ' '.join(str(fila.get('etiqueta') or '').split())[:60]
            if not et:
                continue
            tipo = fila.get('tipo') if fila.get('tipo') in TIPOS_CAMPO else 'texto'
            cid = fila.get('id') if fila.get('id') in previos else None
            if not cid:
                cid, sig = f'c{sig}', sig + 1
            if cid in usados:
                continue
            usados.add(cid)
            opciones = _cot_lineas('\n'.join(str(fila.get('opciones') or '').split(',')), max_items=30) if tipo == 'lista' else []
            if tipo == 'lista' and not opciones:
                errores.append(f'El campo "{et}" es una lista: escribe sus opciones separadas por comas.')
            campos.append({'id': cid, 'etiqueta': et, 'tipo': tipo, 'opciones': opciones, 'obligatorio': bool(fila.get('obligatorio')),
                           'pdf': bool(fila.get('pdf')), 'seccion': fila.get('seccion') if fila.get('seccion') in SECCIONES_CAMPO else 'CONDICIONES',
                           'activo': bool(fila.get('activo', True))})
        for cid, c in previos.items():          # un campo quitado de la tabla queda desactivado (no se pierde)
            if cid not in usados:
                campos.append(dict(c, activo=False))
        nuevo['campos'] = campos
        # v41.7 · Empresas emisoras (datos del PDF, cuentas, desde qué número sigue) y permisos de cada vendedor
        empresas, err_emp = _cot_leer_empresas(f.get('empresas_json'), cfg)
        errores += err_emp
        nuevo['empresas'] = empresas
        nuevo['permisos_empresa'] = _cot_leer_permisos(f.get('permisos_json'))
        if errores:
            for e in errores:
                flash(e, 'error')
            return _cot_config_render(dict(cfg, **{k: v for k, v in nuevo.items() if k != 'semaforo'}), {
                'PERDIDA': f.get('motivos_perdida', ''), 'ANULADA': f.get('motivos_anulacion', '')})
        ahora = hora_peru()
        for clave, valor in nuevo.items():
            r = CotConfig.query.filter_by(clave=clave).first() or CotConfig(clave=clave)
            r.valor, r.actualizado_por, r.actualizado_en = json.dumps(valor, ensure_ascii=False), _cot_usuario(), ahora
            db.session.add(r)
        registrar_log("Cambió la configuración de Cotizaciones", 'bi-sliders', 'text-primary')
        db.session.commit()
        g.pop('cot_cfg', None)
        flash('Configuración guardada.', 'success')
        return redirect(url_for('cot_config'))
    return _cot_config_render(cfg, {'PERDIDA': _cot_motivos_a_texto(cfg['motivos_perdida_g']),
                                    'ANULADA': _cot_motivos_a_texto(cfg['motivos_anulacion_g'])})


@app.route('/cotizaciones/logo/<emp>')
@_ruta_cot()
def cot_logo(emp):
    """Logo recortado de la empresa (lo usa el formulario al elegir "Cotiza como")."""
    if emp not in EMPRESAS_COT:
        return "No existe", 404
    ruta, _ = _cot_logo_rec(_cot_cfg()['empresas'][emp].get('logo'))
    resp = send_file(ruta, mimetype='image/png', max_age=3600)
    return resp


@app.route('/cotizaciones/configuracion/pdf_ejemplo/<emp>')
@_ruta_cot()
def cot_config_pdf_prueba(emp):
    """PDF de muestra con los datos guardados de la empresa (logo, cabecera, RUC, cuentas) para revisarlos."""
    if session.get('role') != 'admin':
        return "Solo Gerencia.", 403
    if emp not in EMPRESAS_COT:
        return "Empresa no válida", 404
    u = User.query.get(session.get('user_id'))
    items = [{'item': 1, 'sku': 'P08075I010C', 'um': 'UND', 'desc': 'PERNO HEX ASTM A325 F.N 1/2" X 1" R/C (EJEMPLO)', 'cant': 100, 'unit': '0.50', 'subtotal': '50.00'},
             {'item': 2, 'sku': 'T06011M020A', 'um': 'UND', 'desc': 'TUERCA COBREADA GR-8.8 M10 (EJEMPLO)', 'cant': 100, 'unit': '0.20', 'subtotal': '20.00'}]
    ctx = {'titulo_documento': 'COTIZACIÓN', 'codigo_pedido': f'COT-{hora_peru().year}-0000 (EJEMPLO)', 'mostrar_precios': True,
           'fecha': hora_peru().strftime('%d/%m/%Y'), 'cliente_nombre': 'CLIENTE DE EJEMPLO S.A.C.', 'cliente_ruc': '20000000001',
           'cliente_direccion_fiscal': 'AV. EJEMPLO 123 - LIMA', 'cliente_telefono': '999 999 999', 'contacto_atte': 'SR. EJEMPLO',
           'orden_compra': '', 'vendedor_celular': (u.celular or '') if u else '', 'lugar_entrega': 'ALMACÉN DEL CLIENTE',
           'plazo_entrega': 'Inmediato', 'vendedor_nombre': u.nombre_completo if u else '', 'vendedor_cargo': (u.cargo_formal or 'Asesor Comercial') if u else '',
           'vendedor_email': (u.email_empresa if u and u.email_empresa else _cot_cfg()['empresas'][emp].get('email_defecto', '')),
           'tbl_contents': items, 'simbolo': '$', 'subtotal_bruto': '70.00', 'label_descuento': 'DESCUENTO', 'monto_descuento': '- 0.00',
           'subtotal_neto': '70.00', 'igv': '12.60', 'total': '82.60', 'son_letras': 'OCHENTA Y DOS CON 60/100 DOLARES AMERICANOS',
           'condicion_pago': 'Contado', 'validez': '5 días', 'observacion': 'PDF DE EJEMPLO PARA REVISAR LOS DATOS DE LA EMPRESA',
           'campos_extra': [], 'logo_path': '', 'bancos_path': '', 'empresa_pdf': _cot_empresa_pdf(emp)}
    buf = io.BytesIO()
    res = pisa.CreatePDF(src=render_template('pdf_cotizacion.html', **ctx), dest=buf, encoding='utf-8')
    if res.err:
        return "<h3>No se pudo generar el PDF de ejemplo.</h3>", 500
    buf.seek(0)
    resp = send_file(buf, as_attachment=False, download_name=f"ejemplo_{emp.lower()}.pdf", mimetype='application/pdf')
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def _cot_logos_disponibles():
    carpeta = os.path.join(app.root_path, 'static', 'img')
    try:
        return sorted(f for f in os.listdir(carpeta) if f.lower().endswith(('.png', '.jpg', '.jpeg')) and os.path.isfile(os.path.join(carpeta, f)))
    except OSError:
        return ['logo.png', 'logo_import.png']


def _cot_config_render(cfg, txt_motivos):
    anio = hora_peru().year
    ultimos = {e: db.session.query(func.max(Cotizacion.correlativo)).filter(Cotizacion.anio == anio, Cotizacion.empresa == e).scalar() or 0
               for e in EMPRESAS_COT}
    vendedores = User.query.filter(User.role.in_(ROLES_COT_ARMAN), User.desactivado.isnot(True)).order_by(User.role.desc(), User.nombre_completo).all()
    return render_template('cot_config.html', cfg=cfg, TIPOS_CAMPO=TIPOS_CAMPO, SECCIONES_CAMPO=SECCIONES_CAMPO,
                           ultimo=CotConfig.query.order_by(CotConfig.actualizado_en.desc()).first(), txt_motivos=txt_motivos,
                           EMPRESAS_COT=EMPRESAS_COT, BANCOS_COT=BANCOS_COT, MONEDAS_CTA=MONEDAS_CTA, LOGOS=_cot_logos_disponibles(),
                           CUENTAS_ANC_IMG=CUENTAS_ANCLAJES_IMAGEN, ultimos=ultimos, anio=anio, vendedores_cfg=vendedores,
                           permisos={str(v.id): _cot_empresas_de(v.id, v.role) for v in vendedores})


def _cot_leer_empresas(texto, cfg):
    """Valida lo que viene de la sección Empresas de Configuración. Devuelve (empresas, errores)."""
    try:
        data = json.loads(texto or '{}')
    except ValueError:
        data = {}
    if not data:                                    # la sección no vino: se deja como está
        return cfg['empresas'], []
    errores, res, anio = [], {}, hora_peru().year
    logos = set(_cot_logos_disponibles())
    for emp, base_e in cfg['empresas'].items():
        d = data.get(emp) or {}
        nom = EMPRESAS_COT[emp]['nombre']
        e = dict(base_e)
        e['razon_social'] = ' '.join(str(d.get('razon_social', e['razon_social'])).split())[:120]
        e['ruc'] = re.sub(r'\D', '', str(d.get('ruc', e['ruc'])))[:11]
        e['lineas'] = _cot_lineas(str(d.get('lineas', '\n'.join(e['lineas']))), max_items=6)
        e['email_defecto'] = str(d.get('email_defecto', e.get('email_defecto', ''))).strip()[:120]
        if d.get('logo') in logos:
            e['logo'] = d['logo']
        if 'logo_titulo' in d:
            e['logo_titulo'] = d['logo_titulo'] if d['logo_titulo'] in logos else ''
        if not e['razon_social']:
            errores.append(f'{nom}: falta la razón social.')
        if len(e['ruc']) != 11:
            errores.append(f'{nom}: el RUC debe tener 11 dígitos.')
        cuentas = []
        for i, cta in enumerate((d.get('cuentas') if isinstance(d.get('cuentas'), list) else e['cuentas'])[:20], start=1):
            banco = cta.get('banco') if cta.get('banco') in BANCOS_COT else 'OTRO'
            fila = {'banco': banco, 'moneda': cta.get('moneda') if cta.get('moneda') in MONEDAS_CTA else 'SOLES',
                    'cuenta': ' '.join(str(cta.get('cuenta') or '').split())[:40], 'cci': ' '.join(str(cta.get('cci') or '').split())[:40],
                    'nota': ' '.join(str(cta.get('nota') or '').split()).upper()[:30]}
            if banco == 'OTRO':
                fila['banco_nombre'] = ' '.join(str(cta.get('banco_nombre') or '').split())[:40]
                if not fila['banco_nombre']:
                    errores.append(f'{nom}: la cuenta {i} es de "Otro banco": escribe el nombre del banco.')
            if not fila['cuenta']:
                errores.append(f'{nom}: a la cuenta {i} ({BANCOS_COT[banco]["nombre"]}) le falta el número de cuenta.')
            cuentas.append(fila)
        e['cuentas'] = cuentas
        sig = str(d.get('siguiente') or '').strip()
        if sig:
            if not sig.isdigit() or not 1 <= int(sig) <= 999999:
                errores.append(f'{nom}: "siguiente número" debe ser un número entero.')
            else:
                ult = db.session.query(func.max(Cotizacion.correlativo)).filter(Cotizacion.anio == anio, Cotizacion.empresa == emp).scalar() or 0
                if int(sig) <= ult:
                    errores.append(f'{nom}: ya existe hasta el N° {ult:04d} de {anio}; el siguiente número debe ser mayor.')
                e['siguiente'] = {'anio': anio, 'numero': int(sig)}
        else:
            e['siguiente'] = None
        res[emp] = e
    return res, errores


def _cot_leer_permisos(texto):
    """{user_id: [empresas]} para vendedores y Logística (Gerencia siempre puede todo)."""
    try:
        data = json.loads(texto or '{}')
    except ValueError:
        data = {}
    if not data:
        return _cot_cfg()['permisos_empresa']
    ids = {str(v.id) for v in User.query.filter(User.role.in_(ROLES_COT_ARMAN)).all()}
    res = dict(_cot_cfg()['permisos_empresa'])
    for uid, emps in data.items():
        if str(uid) in ids and isinstance(emps, list):
            res[str(uid)] = [e for e in EMPRESAS_COT if e in emps]
    return res


# ------------------------------------------------ v41.2 · CLIENTES Y CONTACTOS (cartera) ------------------------------------------------
def _cot_ids_cartera(uid):
    """Clientes de un vendedor: los que cotizó, aquellos donde guardó contactos o rubro, o los que creó."""
    ids = {r[0] for r in db.session.query(Cotizacion.cliente_id).filter(Cotizacion.vendedor_id == uid).distinct()}
    ids |= {r[0] for r in db.session.query(ClientContact.client_id).filter(ClientContact.creado_por_id == uid).distinct()}
    ids |= {r[0] for r in db.session.query(ClientRubroVendedor.client_id).filter(ClientRubroVendedor.vendedor_id == uid).distinct()}
    ids |= {r[0] for r in db.session.query(Client.id).filter(Client.creado_por_id == uid)}
    return ids


def _cot_rango(desde, hasta):
    try:
        d = datetime.strptime(desde, '%Y-%m-%d') if desde else None
    except ValueError:
        d = None
    try:
        h = datetime.strptime(hasta, '%Y-%m-%d') + timedelta(days=1) if hasta else None
    except ValueError:
        h = None
    return d, h


def _cot_metricas(vendedor_id=None, desde=None, hasta=None, por='cliente', ids=None):
    """Cotizaciones agrupadas por cliente (o por contacto): cantidad por estado, monto por estado y moneda, equivalente en USD
    (soles ÷ T.C. de cada cotización) y fecha de la última."""
    campo = Cotizacion.cliente_id if por == 'cliente' else Cotizacion.contacto_id
    q = db.session.query(campo, Cotizacion.estado, Cotizacion.moneda, func.count(Cotizacion.id), func.sum(Cotizacion.total),
                         func.sum(Cotizacion.total / func.nullif(Cotizacion.tipo_cambio, 0)), func.max(Cotizacion.fecha))
    if vendedor_id:
        q = q.filter(Cotizacion.vendedor_id == vendedor_id)
    if desde:
        q = q.filter(Cotizacion.fecha >= desde)
    if hasta:
        q = q.filter(Cotizacion.fecha < hasta)
    if ids is not None:
        if not ids:
            return {}
        q = q.filter(campo.in_(list(ids)))
    m = {}
    for clave, est, mon, n, tot, tot_div, ult in q.group_by(campo, Cotizacion.estado, Cotizacion.moneda).all():
        if clave is None:
            continue
        est = ESTADO_AHORA.get(est, est)
        x = m.setdefault(clave, {'n': {}, 'monto': {}, 'usd': {}, 'ultima': None})
        x['n'][est] = x['n'].get(est, 0) + n
        x['monto'].setdefault(est, {})
        x['monto'][est][mon or 'USD'] = x['monto'][est].get(mon or 'USD', 0) + float(tot or 0)
        x['usd'][est] = x['usd'].get(est, 0) + float((tot_div if mon == 'PEN' else tot) or 0)
        if ult and (not x['ultima'] or ult > x['ultima']):
            x['ultima'] = ult
    return m


def _cot_suma(x, estados, campo='usd'):
    if not x:
        return 0 if campo == 'usd' else {}
    if campo == 'usd':
        return sum(v for k, v in x['usd'].items() if k in estados)
    tot = {}
    for k, por_mon in x['monto'].items():
        if k in estados:
            for mon, v in por_mon.items():
                tot[mon] = tot.get(mon, 0) + v
    return tot


def _cot_filtros_cartera():
    a = request.args
    ve_todo = _cot_ve_todo()
    vend = a.get('vendedor', '')
    vendedor_id = (int(vend) if vend.isdigit() else None) if ve_todo else session.get('user_id')
    estado = a.get('estado', '')
    estados = [estado] if estado in ESTADOS_COT else [k for k in ESTADOS_COT if k != 'ANULADA']
    desde, hasta = _cot_rango(a.get('desde', ''), a.get('hasta', ''))
    return dict(ve_todo=ve_todo, vend=vend, vendedor_id=vendedor_id, estado=estado, estados=estados, desde=desde, hasta=hasta,
                dep=(a.get('dep') or '').strip(), rubro=(a.get('rubro') or '').strip(),
                texto=(a.get('q') or '').strip(), orden=a.get('orden', 'vendido'), con_cot=a.get('con_cot') == '1' or bool(estado))


def _cot_filas_cartera(fx):
    """Clientes visibles con sus métricas, filtrados y ordenados (para la lista y el Excel)."""
    if fx['vendedor_id']:
        ids = _cot_ids_cartera(fx['vendedor_id'])
        q = Client.query.filter(Client.id.in_(list(ids))) if ids else None
    else:
        # Gerencia, general: los clientes del módulo (cotizados o con contactos), no toda la base de clientes
        q = Client.query.filter(or_(Client.id.in_(db.session.query(Cotizacion.cliente_id)),
                                    Client.id.in_(db.session.query(ClientContact.client_id))))
    if q is None:
        return [], {}
    if fx.get('dep'):
        q = q.filter(Client.departamento == fx['dep'])
    if fx.get('rubro'):
        q = q.filter(Client.rubro == fx['rubro'])
    if fx['texto']:
        like = f"%{fx['texto']}%"
        por_contacto = db.session.query(ClientContact.client_id).filter(ClientContact.nombre.ilike(like))
        if fx['vendedor_id']:
            por_contacto = por_contacto.filter(ClientContact.creado_por_id == fx['vendedor_id'])
        q = q.filter(or_(Client.nombre.ilike(like), Client.documento.ilike(like), Client.rubro.ilike(like), Client.distrito.ilike(like),
                         Client.provincia.ilike(like), Client.departamento.ilike(like), Client.id.in_(por_contacto)))
    clientes = q.all()
    met = _cot_metricas(fx['vendedor_id'], fx['desde'], fx['hasta'], ids={c.id for c in clientes})
    filas = []
    for c in clientes:
        x = met.get(c.id)
        n_filtro = sum(v for k, v in (x['n'].items() if x else []) if k in fx['estados'])
        if fx['con_cot'] and not n_filtro:
            continue
        filas.append({'c': c, 'm': x, 'n_filtro': n_filtro, 'usd_filtro': _cot_suma(x, fx['estados']),
                      'monto_filtro': _cot_suma(x, fx['estados'], 'monto'), 'usd_venta': _cot_suma(x, ['VENTA']),
                      'monto_venta': _cot_suma(x, ['VENTA'], 'monto'), 'monto_aprob': _cot_suma(x, ['APROBADA'], 'monto'), 'ultima': x['ultima'] if x else None})
    claves = {'vendido': lambda f: (-f['usd_venta'], -f['usd_filtro'], f['c'].nombre or ''),
              'cotizado': lambda f: (-f['usd_filtro'], f['c'].nombre or ''),
              'reciente': lambda f: (-(f['ultima'].timestamp() if f['ultima'] else 0), f['c'].nombre or ''),
              'nombre': lambda f: (f['c'].nombre or '')}
    filas.sort(key=claves.get(fx['orden'], claves['vendido']))
    return filas, met


def _cot_contactos_de(cliente_ids, vendedor_id):
    q = ClientContact.query.filter(ClientContact.client_id.in_(list(cliente_ids))) if cliente_ids else None
    if q is None:
        return []
    if vendedor_id:
        q = q.filter(ClientContact.creado_por_id == vendedor_id)
    return q.order_by(ClientContact.nombre).all()


@app.route('/cotizaciones/clientes')
@_ruta_cot()
def cot_clientes():
    fx = _cot_filtros_cartera()
    filas, _ = _cot_filas_cartera(fx)
    # totales de lo que se está viendo
    tot = {'clientes': len(filas), 'n_filtro': sum(f['n_filtro'] for f in filas),
           'mon_filtro': {m: sum(f['monto_filtro'].get(m, 0) for f in filas) for m in ('PEN', 'USD')},
           'mon_aprobado': {m: sum(f['monto_aprob'].get(m, 0) for f in filas) for m in ('PEN', 'USD')},
           'mon_vendido': {m: sum(f['monto_venta'].get(m, 0) for f in filas) for m in ('PEN', 'USD')}}
    pagina = max(1, request.args.get('pagina', 1, type=int))
    por_pagina = 50
    vista = filas[(pagina - 1) * por_pagina: pagina * por_pagina]
    ids = [f['c'].id for f in vista]
    n_contactos = {}
    if ids:
        qc = db.session.query(ClientContact.client_id, func.count(ClientContact.id)).filter(ClientContact.client_id.in_(ids))
        if fx['vendedor_id']:
            qc = qc.filter(ClientContact.creado_por_id == fx['vendedor_id'])
        n_contactos = dict(qc.group_by(ClientContact.client_id).all())
    vendedores = User.query.filter(User.role.in_(ROLES_COT), User.desactivado.isnot(True)).order_by(User.nombre_completo).all() if fx['ve_todo'] else []
    # Opciones de ubicación y rubro: de la cartera visible (sin los filtros de ubicación/rubro)
    fx_op = dict(fx, dep='', rubro='', texto='', con_cot=False)
    todos, _ = _cot_filas_cartera(fx_op) if (fx['dep'] or fx['rubro'] or fx['texto'] or fx['con_cot']) else (filas, None)
    deps = sorted({f['c'].departamento for f in todos if f['c'].departamento})
    rubros = sorted({f['c'].rubro for f in todos if f['c'].rubro})
    return render_template('cot_clientes.html', filas=vista, fx=fx, tot=tot, n_contactos=n_contactos, vendedores=vendedores, deps=deps, rubros=rubros,
                           pagina=pagina, paginas=max(1, math.ceil(len(filas) / por_pagina)), args=request.args.to_dict())


@app.route('/cotizaciones/clientes/<int:cliente_id>')
@_ruta_cot()
def cot_cliente(cliente_id):
    c = Client.query.get_or_404(cliente_id)
    ve_todo = _cot_ve_todo()
    uid = session.get('user_id')
    if not ve_todo and c.id not in _cot_ids_cartera(uid):
        return "Este cliente no está en tu cartera.", 403
    vendedor_id = None if ve_todo else uid
    estado = request.args.get('estado', '')
    qc = Cotizacion.query.filter(Cotizacion.cliente_id == c.id)
    if vendedor_id:
        qc = qc.filter(Cotizacion.vendedor_id == vendedor_id)
    todas = qc.order_by(Cotizacion.fecha.desc()).all()
    cotizaciones = [x for x in todas if x.estado == estado] if estado in ESTADOS_COT else todas
    met = _cot_metricas(vendedor_id, por='cliente', ids={c.id}).get(c.id)
    contactos = _cot_contactos_de({c.id}, vendedor_id)
    bajas = _cot_contactos_baja_ids([x.id for x in contactos])
    met_ct = _cot_metricas(vendedor_id, por='contacto', ids={x.id for x in contactos})
    vivos = [k for k in ESTADOS_COT if k != 'ANULADA']
    resumen = {
        'cotizado': _cot_suma(met, vivos, 'monto'), 'aprobado': _cot_suma(met, ['APROBADA'], 'monto'), 'vendido': _cot_suma(met, ['VENTA'], 'monto'),
        'n': met['n'] if met else {}, 'ultima': met['ultima'] if met else None,
    }
    ganadas = resumen['n'].get('APROBADA', 0) + resumen['n'].get('VENTA', 0)
    cerradas = ganadas + resumen['n'].get('PERDIDA', 0)
    resumen['cierre'] = round(100 * ganadas / cerradas) if cerradas else None
    rubro = ClientRubroVendedor.query.filter_by(client_id=c.id, vendedor_id=uid).first()
    return render_template('cot_cliente.html', c=c, cotizaciones=cotizaciones, total_cot=len(todas), estado=estado, resumen=resumen,
                           contactos=contactos, bajas=bajas, met_ct=met_ct, ve_todo=ve_todo, vivos=vivos,
                           rubro=(rubro.rubro if rubro and rubro.rubro else c.rubro), hoy=hora_peru().date())


# ------------------------------------------------ v41.4 · EXCEL (propio del vendedor; Gerencia: general o por vendedor) ------------------------------------------------
TIPOS_ITEM_XLS = {'PRODUCTO': 'Producto', 'FABRICACION': 'Fabricación', 'GLB': 'Armado / kit', 'LIBRE': 'Ítem libre'}
EMPRESA_XLS = {'ANCLAJES': 'Anclajes', 'IMPORTBOLTS': 'Import Bolts', 'MIXTO': 'Mixta (ANC + IB)'}


def _cot_mon(c):
    return 'PEN' if c.moneda == 'PEN' else 'USD'


def _cot_xls_libro():
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def _cot_xls_hoja(wb, titulo, columnas, filas):
    """Hoja con tabla de Excel (filtros y orden en cada columna, filas alternadas). columnas = [(nombre, ancho, formato)]
    formato: 'txt', 'num' (2 decimales), 'ent' (entero), 'fecha'."""
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo
    ws = wb.create_sheet(titulo)
    ws.append([c[0] for c in columnas])
    for f in filas:
        ws.append(f)
    fmt = {'num': '#,##0.00', 'ent': '#,##0', 'fecha': 'DD/MM/YYYY'}
    for i, (nom, ancho, tipo) in enumerate(columnas, start=1):
        letra = get_column_letter(i)
        ws.column_dimensions[letra].width = ancho
        if tipo in fmt:
            for celda in ws[letra][1:]:
                celda.number_format = fmt[tipo]
        if tipo == 'largo':
            for celda in ws[letra][1:]:
                celda.alignment = Alignment(wrap_text=True, vertical='top')
    for celda in ws[1]:
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='0B3D91')
        celda.alignment = Alignment(vertical='center', wrap_text=True)
    ws.row_dimensions[1].height = 30
    ws.freeze_panes = 'B2'
    ref = f"A1:{get_column_letter(len(columnas))}{max(1, len(filas)) + 1}"
    if filas:
        t = Table(displayName=re.sub(r'[^A-Za-z]', '', titulo) or 'Tabla', ref=ref)
        t.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
        ws.add_table(t)
    else:
        ws.auto_filter.ref = ref
    return ws


def _cot_xls_resumen(wb, titulo, lineas, cots, por_vendedor):
    """Primera hoja: de quién es la data, filtros, totales por estado y moneda (sin convertir) y (general) por vendedor."""
    from openpyxl.styles import Font, PatternFill, Alignment
    ws = wb.create_sheet('Resumen', 0)
    ws['A1'] = titulo
    ws['A1'].font = Font(bold=True, size=14, color='0B3D91')
    fila = 2
    for l in lineas:
        ws.cell(row=fila, column=1, value=l).font = Font(color='475569')
        fila += 1
    fila += 1

    def tabla(cab, datos):
        nonlocal fila
        for j, v in enumerate(cab, start=1):
            c = ws.cell(row=fila, column=j, value=v)
            c.font, c.fill = Font(bold=True, color='FFFFFF'), PatternFill('solid', fgColor='0B3D91')
            c.alignment = Alignment(wrap_text=True, vertical='center')
        fila += 1
        for d in datos:
            for j, v in enumerate(d, start=1):
                c = ws.cell(row=fila, column=j, value=v)
                if isinstance(v, float):
                    c.number_format = '#,##0.00'
            fila += 1
        fila += 1

    def acum(lista):
        r = {k: {'PEN': [0, 0.0], 'USD': [0, 0.0]} for k in ESTADOS_COT}
        for c in lista:
            x = r[ESTADO_AHORA.get(c.estado, c.estado)][_cot_mon(c)]
            x[0] += 1
            x[1] += c.total or 0
        return r

    r = acum(cots)
    datos = [[ESTADOS_COT[k]['nombre'], v['PEN'][0], round(v['PEN'][1], 2), v['USD'][0], round(v['USD'][1], 2)] for k, v in r.items()]
    datos.append(['TOTAL (sin anuladas)'] + [f(sum(r[k][m][i] for k in ESTADOS_COT_VIVOS)) for m in ('PEN', 'USD') for i, f in ((0, int), (1, lambda x: round(x, 2)))])
    tabla(['Estado', 'N° en soles', 'Monto S/', 'N° en dólares', 'Monto US$'], datos)
    if por_vendedor:
        grupos = {}
        for c in cots:
            grupos.setdefault(c.vendedor.nombre_completo if c.vendedor else '—', []).append(c)
        datos = []
        for nom, lista in sorted(grupos.items()):
            v = acum(lista)
            n = lambda k: v[k]['PEN'][0] + v[k]['USD'][0]
            ganadas = n('APROBADA') + n('VENTA')
            cerradas = ganadas + n('PERDIDA')
            datos.append([nom, sum(n(k) for k in ESTADOS_COT_VIVOS), n('APROBADA'), n('VENTA'), n('PERDIDA'), n('ANULADA'),
                          round(sum(v[k]['PEN'][1] for k in ESTADOS_COT_VIVOS), 2), round(sum(v[k]['USD'][1] for k in ESTADOS_COT_VIVOS), 2),
                          round(v['VENTA']['PEN'][1], 2), round(v['VENTA']['USD'][1], 2),
                          f"{round(100 * ganadas / cerradas)}%" if cerradas else '—'])
        tabla(['Vendedor', 'Cotizaciones (sin anuladas)', 'Aprobadas', 'Ventas', 'Perdidas', 'Anuladas', 'Cotizado S/', 'Cotizado US$',
               'Vendido S/', 'Vendido US$', '% cierre (aprobadas+ventas / +perdidas)'], datos)
    ws.cell(row=fila, column=1, value='Los montos están en la moneda en que se cotizó (sin convertir). En cada hoja puedes filtrar y '
                                      'ordenar con las flechas de la cabecera (cliente, departamento, estado, moneda, vendedor...).').font = Font(italic=True, color='64748B')
    for col, w in zip('ABCDEFGHIJK', (30, 14, 14, 14, 14, 14, 14, 14, 14, 14, 18)):
        ws.column_dimensions[col].width = w


def _cot_xls_cotizaciones(wb, cots, con_vendedor):
    col = [('Emite', 13, 'txt'), ('N°', 16, 'txt'), ('Fecha', 11, 'fecha'), ('Estado', 11, 'txt'), ('RUC / DNI', 13, 'txt'), ('Cliente', 36, 'txt'),
           ('Rubro', 16, 'txt'), ('Departamento', 14, 'txt'), ('Provincia', 14, 'txt'), ('Distrito', 16, 'txt'), ('Atención', 22, 'txt')]
    col += [('Vendedor', 22, 'txt')] if con_vendedor else []
    col += [('Inventario', 13, 'txt'), ('Moneda', 8, 'txt'), ('Valor venta', 13, 'num'), ('IGV', 11, 'num'), ('Total', 13, 'num'),
            ('Total S/', 13, 'num'), ('Total US$', 13, 'num'), ('Condición de pago', 16, 'txt'), ('OC cliente', 14, 'txt'), ('Fecha aprobada', 12, 'fecha'),
            ('Fecha venta', 12, 'fecha'), ('Comprobantes', 40, 'largo'), ('Válida hasta', 12, 'fecha'), ('Motivo (perdida / anulada)', 28, 'txt'), ('Estaba en', 11, 'txt')]
    filas = []
    for c in cots:
        cl = c.cliente
        f = [EMPRESAS_COT.get(c.empresa or 'ANCLAJES', {}).get('nombre', c.empresa), c.numero_visual, c.fecha, ESTADOS_COT[c.estado]['nombre'], cl.documento, cl.nombre, cl.rubro or '', cl.departamento or '',
             cl.provincia or '', cl.distrito or '', c.atencion or '']
        f += [c.vendedor.nombre_completo if c.vendedor else ''] if con_vendedor else []
        f += [EMPRESA_XLS.get(c.origen_inventario, c.origen_inventario or ''), c.moneda, round(c.subtotal or 0, 2), round(c.igv or 0, 2),
              round(c.total or 0, 2), round(c.total or 0, 2) if _cot_mon(c) == 'PEN' else None,
              round(c.total or 0, 2) if _cot_mon(c) == 'USD' else None, c.condicion_pago or '', c.orden_compra or '', c.fecha_aprobada, c.fecha_venta,
              ' | '.join(f"{TIPOS_DOC[d.tipo]['corto']} {d.numero or '(sin N°)'}" for d in c.docs if d.vigente and d.tipo in TIPOS_DOC), c.fecha_vence,
              (c.motivo_categoria or '') if c.estado in ('PERDIDA', 'ANULADA') else '',
              ESTADOS_HIST[c.estado_previo]['nombre'] if c.estado in ('PERDIDA', 'ANULADA') and c.estado_previo in ESTADOS_HIST else '']
        filas.append(f)
    _cot_xls_hoja(wb, 'Cotizaciones', col, filas)


def _cot_xls_items(wb, cots, con_vendedor):
    col = [('Emite', 12, 'txt'), ('N°', 16, 'txt'), ('Fecha', 11, 'fecha'), ('Estado', 11, 'txt'), ('Cliente', 30, 'txt'), ('Departamento', 14, 'txt')]
    col += [('Vendedor', 20, 'txt')] if con_vendedor else []
    col += [('Tipo', 13, 'txt'), ('Inventario', 12, 'txt'), ('Código', 16, 'txt'), ('Descripción', 50, 'largo'), ('U.M.', 7, 'txt'),
            ('Cantidad', 10, 'ent'), ('Moneda', 8, 'txt'), ('P. unit', 11, 'num'), ('Subtotal', 12, 'num')]
    filas = []
    for c in cots:
        for i in c.items:
            desc = i.descripcion if i.item_type == 'PRODUCTO' else ' '.join(x for x in (i.nombre_personalizado_titulo, i.nombre_personalizado) if x)
            f = [EMPRESAS_COT.get(c.empresa or 'ANCLAJES', {}).get('nombre', c.empresa), c.numero_visual, c.fecha, ESTADOS_COT[c.estado]['nombre'], c.cliente.nombre, c.cliente.departamento or '']
            f += [c.vendedor.nombre_completo if c.vendedor else ''] if con_vendedor else []
            sub = round(i.subtotal or 0, 2)
            f += [TIPOS_ITEM_XLS.get(i.item_type, i.item_type), EMPRESA_XLS.get(i.origen_inventario, '') if i.item_type == 'PRODUCTO' else '',
                  i.sku or '', (desc or '')[:2000], i.um or '', i.cantidad or 0, c.moneda, round(i.precio_aplicado or 0, 4), sub]
            filas.append(f)
    _cot_xls_hoja(wb, 'Items', col, filas)


def _cot_xls_enviar(wb, nombre):
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    limpio = re.sub(r'[^A-Za-z0-9_-]+', '_', nombre).strip('_')
    return send_file(buf, as_attachment=True, download_name=f"{limpio}_{hora_peru().strftime('%Y%m%d_%H%M')}.xlsx",
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def _cot_xls_de_quien(ve_todo, vendedor_id):
    """Nombre de la data: el vendedor (siempre el propio si no es Gerencia) o 'Todos los vendedores'."""
    if vendedor_id:
        u = User.query.get(vendedor_id)
        return u.nombre_completo if u else 'Vendedor'
    return 'Todos los vendedores'


def _cot_cargar(q):
    from sqlalchemy.orm import selectinload
    return q.options(selectinload(Cotizacion.items), selectinload(Cotizacion.cliente), selectinload(Cotizacion.vendedor)).all()


@app.route('/cotizaciones/excel')
@_ruta_cot()
def cot_lista_excel():
    """Excel de la lista de cotizaciones con los MISMOS filtros de la pantalla (periodo, cliente, departamento, estado...).
    Vendedor: solo sus cotizaciones. Gerencia: todas o las de un vendedor (filtro Vendedor)."""
    base, F = _cot_filtros_lista()
    q, vista = _cot_filtrar_vista(base, F['vista'], request.args.get('desde_estado', ''))
    cots = _cot_cargar(_cot_ordenar(q, F['orden_f']))
    vendedor_id = F['uid'] if not F['ve_todo'] else (int(F['vendedor_f']) if F['vendedor_f'].isdigit() else None)
    quien = _cot_xls_de_quien(F['ve_todo'], vendedor_id)
    general = F['ve_todo'] and not vendedor_id
    filtros = []
    if F['periodo']:
        filtros.append(PERIODOS_COT[F['periodo']] + f" ({F['desde']} a {F['hasta']})")
    elif F['desde'] or F['hasta']:
        filtros.append(f"Fechas {F['desde'] or '…'} a {F['hasta'] or '…'}")
    if vista != 'todas':
        filtros.append(ESTADOS_COT[vista]['nombre'])
    if F['cliente_f'].isdigit():
        cl = Client.query.get(int(F['cliente_f']))
        filtros.append(f"Cliente {cl.nombre if cl else ''}")
    if F['dep_f']:
        filtros.append(f"Departamento {F['dep_f']}")
    if F['emisora_f'] in EMPRESAS_COT:
        filtros.append(f"Emite {EMPRESAS_COT[F['emisora_f']]['nombre']}")
    if F['empresa_f']:
        filtros.append('Inventario ' + EMPRESA_XLS.get(F['empresa_f'], F['empresa_f']))
    if F['moneda_f']:
        filtros.append('Soles' if F['moneda_f'] == 'PEN' else 'Dólares')
    if F['texto']:
        filtros.append(f'Búsqueda "{F["texto"]}"')
    wb = _cot_xls_libro()
    _cot_xls_cotizaciones(wb, cots, general)
    _cot_xls_items(wb, cots, general)
    _cot_xls_resumen(wb, f'Cotizaciones · {quien}',
                     [f"Generado el {hora_peru().strftime('%d/%m/%Y %H:%M')} por {session.get('nombre') or session.get('username') or ''}",
                      'Filtros: ' + (' · '.join(filtros) if filtros else 'ninguno (todas)'), f'{len(cots)} cotizaciones'], cots, general)
    return _cot_xls_enviar(wb, f'cotizaciones_{quien}')


@app.route('/cotizaciones/clientes/excel')
@_ruta_cot()
def cot_clientes_excel():
    """Clientes y contactos con lo cotizado y vendido + sus cotizaciones e ítems. Mismos filtros que la pantalla.
    Vendedor: solo su cartera, sus contactos y sus cotizaciones. Gerencia: general (todos) o un vendedor (filtro Vendedor)."""
    fx = _cot_filtros_cartera()
    filas, _ = _cot_filas_cartera(fx)
    ids = {f['c'].id for f in filas}
    contactos = _cot_contactos_de(ids, fx['vendedor_id'])
    bajas = _cot_contactos_baja_ids([x.id for x in contactos])
    met_ct = _cot_metricas(fx['vendedor_id'], fx['desde'], fx['hasta'], por='contacto', ids={x.id for x in contactos})
    cots = []
    if ids:
        qc = Cotizacion.query.filter(Cotizacion.cliente_id.in_(list(ids)))
        if fx['vendedor_id']:
            qc = qc.filter(Cotizacion.vendedor_id == fx['vendedor_id'])
        if fx['desde']:
            qc = qc.filter(Cotizacion.fecha >= fx['desde'])
        if fx['hasta']:
            qc = qc.filter(Cotizacion.fecha < fx['hasta'])
        if fx['estado'] in ESTADOS_COT:
            qc = qc.filter(Cotizacion.estado == fx['estado'])
        cots = _cot_cargar(qc.order_by(Cotizacion.fecha.desc()))
    general = fx['ve_todo'] and not fx['vendedor_id']
    quien = _cot_xls_de_quien(fx['ve_todo'], fx['vendedor_id'])
    vendedores_de = {}
    if general and ids:
        for cid, nom in db.session.query(Cotizacion.cliente_id, User.nombre_completo).join(User, User.id == Cotizacion.vendedor_id) \
                .filter(Cotizacion.cliente_id.in_(list(ids))).distinct().all():
            vendedores_de.setdefault(cid, set()).add(nom)

    wb = _cot_xls_libro()
    vivos = [k for k in ESTADOS_COT if k != 'ANULADA']
    col = [('RUC / DNI', 13, 'txt'), ('Razón social', 38, 'txt'), ('Rubro', 18, 'txt'), ('Departamento', 14, 'txt'), ('Provincia', 14, 'txt'),
           ('Distrito', 16, 'txt'), ('Dirección', 36, 'txt')]
    col += [('Vendedores', 26, 'txt')] if general else []
    col += [('Contactos', 10, 'ent'), ('Cotizaciones', 12, 'ent'), ('Aprobadas', 10, 'ent'), ('Ventas', 9, 'ent'), ('Perdidas', 9, 'ent'),
            ('Cotizado S/', 13, 'num'), ('Cotizado US$', 13, 'num'), ('Vendido S/', 13, 'num'), ('Vendido US$', 13, 'num'),
            ('% cierre', 9, 'txt'), ('Última cotización', 13, 'fecha')]
    datos = []
    for f in filas:
        c, n = f['c'], (f['m']['n'] if f['m'] else {})
        ganadas = n.get('APROBADA', 0) + n.get('VENTA', 0)
        cerradas = ganadas + n.get('PERDIDA', 0)
        coti = _cot_suma(f['m'], vivos, 'monto')
        d = [c.documento, c.nombre, c.rubro or '', c.departamento or '', c.provincia or '', c.distrito or '', c.direccion or '']
        d += [', '.join(sorted(vendedores_de.get(c.id, [])))] if general else []
        d += [sum(1 for x in contactos if x.client_id == c.id), sum(n.get(k, 0) for k in vivos), n.get('APROBADA', 0), n.get('VENTA', 0),
              n.get('PERDIDA', 0), round(coti.get('PEN', 0), 2), round(coti.get('USD', 0), 2), round(f['monto_venta'].get('PEN', 0), 2),
              round(f['monto_venta'].get('USD', 0), 2), f"{round(100 * ganadas / cerradas)}%" if cerradas else '—', f['ultima']]
        datos.append(d)
    _cot_xls_hoja(wb, 'Clientes', col, datos)

    cli = {f['c'].id: f['c'] for f in filas}
    col = [('RUC / DNI', 13, 'txt'), ('Cliente', 34, 'txt'), ('Departamento', 14, 'txt'), ('Contacto', 26, 'txt'), ('Área', 18, 'txt'),
           ('Teléfono', 13, 'txt'), ('Correo', 28, 'txt'), ('Estado', 11, 'txt')]
    col += [('Vendedor', 22, 'txt')] if general else []
    col += [('Cotizaciones', 12, 'ent'), ('Ventas', 9, 'ent'), ('Vendido S/', 13, 'num'), ('Vendido US$', 13, 'num'), ('Última cotización', 13, 'fecha')]
    datos = []
    for x in contactos:
        m = met_ct.get(x.id) or {'n': {}, 'ultima': None}
        c = cli.get(x.client_id)
        d = [c.documento if c else '', c.nombre if c else '', (c.departamento or '') if c else '', x.nombre, x.area or '', x.telefono or '',
             x.correo or '', 'Desactivado' if x.id in bajas else 'Activo']
        d += [x.creado_por.nombre_completo if x.creado_por else ''] if general else []
        ap = _cot_suma(met_ct.get(x.id), ['VENTA'], 'monto')
        d += [sum(m['n'].get(k, 0) for k in vivos), m['n'].get('VENTA', 0), round(ap.get('PEN', 0), 2), round(ap.get('USD', 0), 2), m['ultima']]
        datos.append(d)
    _cot_xls_hoja(wb, 'Contactos', col, datos)
    _cot_xls_cotizaciones(wb, cots, general)
    _cot_xls_items(wb, cots, general)
    filtros = [x for x in (
        ESTADOS_COT[fx['estado']]['nombre'] if fx['estado'] in ESTADOS_COT else '',
        f"Departamento {fx['dep']}" if fx.get('dep') else '', f"Rubro {fx['rubro']}" if fx.get('rubro') else '',
        f'Búsqueda "{fx["texto"]}"' if fx['texto'] else '',
        f"Desde {request.args.get('desde')}" if request.args.get('desde') else '', f"Hasta {request.args.get('hasta')}" if request.args.get('hasta') else '') if x]
    _cot_xls_resumen(wb, f'Clientes y contactos · {quien}',
                     [f"Generado el {hora_peru().strftime('%d/%m/%Y %H:%M')} por {session.get('nombre') or session.get('username') or ''}",
                      'Filtros: ' + (' · '.join(filtros) if filtros else 'ninguno'),
                      f'{len(filas)} clientes · {len(contactos)} contactos · {len(cots)} cotizaciones'], cots, general)
    return _cot_xls_enviar(wb, f'clientes_{quien}')



# ------------------------------------------------ v41.3 · MOVIMIENTOS DE ESTADO (Gerencia) ------------------------------------------------
@app.route('/cotizaciones/movimientos')
@_ruta_cot()
def cot_estados():
    """Para Gerencia: qué cotizaciones se anularon (y desde qué estado), retrocesos, pérdidas, reaperturas y restauraciones,
    con motivo, quién y cuándo."""
    if not _cot_ve_todo():
        return "Solo Gerencia.", 403
    a = request.args
    tipo, desde_est, vend = a.get('tipo', ''), a.get('desde_estado', ''), a.get('vendedor', '')
    f_desde, f_hasta = _cot_rango(a.get('desde', ''), a.get('hasta', ''))
    base = CotizacionEvento.query.join(Cotizacion, CotizacionEvento.cotizacion_id == Cotizacion.id) \
        .filter(CotizacionEvento.tipo_mov.isnot(None), CotizacionEvento.tipo_mov != 'AVANCE')
    if vend.isdigit():
        base = base.filter(Cotizacion.vendedor_id == int(vend))
    if f_desde:
        base = base.filter(CotizacionEvento.fecha >= f_desde)
    if f_hasta:
        base = base.filter(CotizacionEvento.fecha < f_hasta)
    por_tipo = dict(base.with_entities(CotizacionEvento.tipo_mov, func.count(CotizacionEvento.id)).group_by(CotizacionEvento.tipo_mov).all())
    matriz = {}
    for t, d, n in base.with_entities(CotizacionEvento.tipo_mov, CotizacionEvento.estado_desde, func.count(CotizacionEvento.id)) \
                       .group_by(CotizacionEvento.tipo_mov, CotizacionEvento.estado_desde).all():
        d = ESTADO_AHORA.get(d, d)      # historial antiguo (Borrador / Enviada / Venta) se suma a su estado actual
        matriz.setdefault(t, {})[d] = matriz.get(t, {}).get(d, 0) + n
    motivos = base.filter(CotizacionEvento.motivo_categoria.isnot(None)) \
        .with_entities(CotizacionEvento.tipo_mov, CotizacionEvento.motivo_categoria, func.count(CotizacionEvento.id)) \
        .group_by(CotizacionEvento.tipo_mov, CotizacionEvento.motivo_categoria).order_by(func.count(CotizacionEvento.id).desc()).limit(12).all()
    q = base
    if tipo in TIPOS_MOV:
        q = q.filter(CotizacionEvento.tipo_mov == tipo)
    if desde_est in ESTADOS_COT:
        q = q.filter(CotizacionEvento.estado_desde.in_([desde_est] + [k for k, v in ESTADO_AHORA.items() if v == desde_est]))
    pagina = max(1, a.get('pagina', 1, type=int))
    total = q.count()
    eventos = q.order_by(CotizacionEvento.fecha.desc(), CotizacionEvento.id.desc()).offset((pagina - 1) * 100).limit(100).all()
    ids = [r[0] for r in db.session.query(Cotizacion.vendedor_id).distinct().all()]
    vendedores = User.query.filter(User.id.in_(ids)).order_by(User.nombre_completo).all() if ids else []
    return render_template('cot_estados.html', eventos=eventos, por_tipo=por_tipo, matriz=matriz, motivos=motivos, total=total,
                           pagina=pagina, paginas=max(1, math.ceil(total / 100)), vendedores=vendedores, args=a.to_dict(),
                           tipo=tipo, desde_est=desde_est)
