# flake8: noqa
# pyright: reportUndefinedVariable=false
# =====================================================================================
# v40 · PERSONAL: lista única de trabajadores, áreas con su jefe y TICKETS DE PERMISO (faltas, salidas temprano,
# comisiones de servicio fuera de la empresa, descansos médicos, licencias...). Ver MAPA.md → "## Personal y permisos".
#
#   · Trabajadores: la MISMA tabla de siempre (insumo_trabajador). Personal le agrega código del marcador (101–144, igual
#     que en ZKBio Time), DNI, fecha de ingreso, turno, área de planilla y su usuario del sistema. Quien se crea aquí sale en
#     la tableta de insumos, y quien se crea en Insumos sale aquí. El PIN es el mismo.
#   · Quién pide: el propio trabajador desde el PORTAL DE PERMISOS (/permisos: código del marcador + PIN, sin usuario del
#     sistema; desde el celular o una PC), el que tiene usuario desde su sesión, o su jefe / Contabilidad a su nombre.
#     La tableta de insumos NO se toca (no se mezcla).
#   · Flujo: PENDIENTE_JEFE → (el jefe del área o su suplente aprueba) → PENDIENTE_RRHH → (Contabilidad / RRHH valida y decide
#     el TRATAMIENTO: con goce, sin goce = se descuenta, a cuenta de vacaciones, compensa horas) → APROBADO.
#     Si lo registra el jefe, su paso queda aprobado. Las licencias con documento (descanso médico, maternidad, paternidad)
#     no pasan por el jefe. Si el área no tiene jefe (o el jefe es el mismo trabajador y no hay suplente), aprueba Gerencia.
#   · Contabilidad: por mes y por trabajador, qué días / horas faltó, por qué y si se descuenta (y Excel).
#   · Fase 2 (pendiente): importar las marcaciones de ZKBio Time y cruzarlas con estos tickets (faltas sin ticket).
# Este archivo NO se importa: app.py lo carga (lista MODULOS_EN_ARCHIVOS), al final. Ver MAPA.md.
# =====================================================================================
import unicodedata as _ud_rh
from functools import wraps as _wraps_rh
from models import RhArea, RhPermiso, RhPermisoEvento, RhPermisoDoc

ROL_RRHH = 'rrhh'
ROLE_LABELS[ROL_RRHH] = 'Contabilidad / RRHH'
ROLES_RRHH = ['admin', ROL_RRHH]                 # validan, deciden el descuento, ven Contabilidad y administran el personal
ROLES_SIN_PERSONAL = ('tableta', 'almacen_visor', 'auditor_stock')
RUTAS_RRHH_LIBRES = {'index', 'login', 'logout', 'static', 'perfil_usuario', 'actividad_pulso'}

REFRIGERIO_RH = ('13:00', '14:00')               # de lunes a viernes (se descuenta solo; el sábado no hay)
TURNOS_RH = {
    'OFICINA':          {'nombre': 'Oficina 08:00', 'lv': ('08:00', '18:00'), 'sab': ('08:00', '11:00'), 'extras': False},
    'OFICINA_0830':     {'nombre': 'Oficina 08:30', 'lv': ('08:30', '18:30'), 'sab': ('08:30', '11:30'), 'extras': False},
    'ALMACEN':          {'nombre': 'Almacén y Transporte 07:30', 'lv': ('07:30', '17:30'), 'sab': ('07:30', '10:30'), 'extras': True},
    'ALMACEN_SIN_SAB':  {'nombre': 'Almacén sin sábado 07:30–18:06', 'lv': ('07:30', '18:06'), 'sab': None, 'extras': True},
    'MAESTRANZA':       {'nombre': 'Maestranza 07:00', 'lv': ('07:00', '17:00'), 'sab': ('07:00', '10:00'), 'extras': True},
    'ESTRUCTURAS_0800': {'nombre': 'Estructuras 08:00', 'lv': ('08:00', '18:00'), 'sab': ('08:00', '11:00'), 'extras': True},
    'ESTRUCTURAS_0900': {'nombre': 'Estructuras 09:00', 'lv': ('09:00', '19:00'), 'sab': ('09:00', '12:00'), 'extras': False},
    'LIMPIEZA':         {'nombre': 'Limpieza 07:00–17:36 (sin sábado)', 'lv': ('07:00', '17:36'), 'sab': None, 'extras': False},
    'SIN_TURNO':        {'nombre': 'Sin turno · pago por horas', 'lv': None, 'sab': None, 'extras': False, 'por_horas': True},
}
TURNO_RH_DEFECTO = 'OFICINA'                     # si el trabajador aún no tiene turno, se calcula con 9 h L–V y 3 h el sábado

# Tipos de permiso. modalidad: DIAS / HORAS / AMBAS. sugerido: tratamiento que se propone a Contabilidad (ella decide).
# sustento: OBLIGATORIO (no se valida sin documento o sin marcar "lo recibí en físico") / RECOMENDADO / None.
# jefe: False = no pasa por el jefe (licencia con documento). lugar: pide dónde (comisión de servicio).
TIPOS_PERMISO = {
    'ASUNTO_PERSONAL': {'nombre': 'Permiso por asunto personal', 'icono': 'bi-person', 'modalidad': 'AMBAS', 'sugerido': 'SIN_GOCE',
                        'sustento': None, 'jefe': True, 'ayuda': 'Trámite personal, tema familiar, mudanza, etc.'},
    'SALIDA_TEMPRANA': {'nombre': 'Salida antes de la hora', 'icono': 'bi-box-arrow-right', 'modalidad': 'HORAS', 'sugerido': 'SIN_GOCE',
                        'sustento': None, 'jefe': True, 'ayuda': 'Se retira antes de su hora de salida.'},
    'INGRESO_TARDE':   {'nombre': 'Ingreso después de la hora (con aviso)', 'icono': 'bi-alarm', 'modalidad': 'HORAS', 'sugerido': 'SIN_GOCE',
                        'sustento': None, 'jefe': True, 'ayuda': 'Avisa que llegará más tarde.'},
    'COMISION':        {'nombre': 'Comisión de servicio (trabajo fuera de la empresa)', 'icono': 'bi-truck', 'modalidad': 'AMBAS',
                        'sugerido': 'CON_GOCE', 'sustento': None, 'jefe': True, 'lugar': True,
                        'ayuda': 'Reparto, obra, visita a cliente, compra o trámite DE LA EMPRESA. Es trabajo: no se descuenta.'},
    'CITA_MEDICA':     {'nombre': 'Cita o atención médica', 'icono': 'bi-hospital', 'modalidad': 'AMBAS', 'sugerido': None,
                        'sustento': 'RECOMENDADO', 'jefe': True, 'ayuda': 'Adjunta la constancia de la atención si la tienes.'},
    'DESCANSO_MEDICO': {'nombre': 'Descanso médico (con certificado)', 'icono': 'bi-heart-pulse', 'modalidad': 'DIAS', 'sugerido': 'CON_GOCE',
                        'sustento': 'OBLIGATORIO', 'jefe': False, 'ayuda': 'Certificado médico o CITT de EsSalud. No pasa por el jefe.'},
    'FALLECIMIENTO':   {'nombre': 'Fallecimiento de un familiar', 'icono': 'bi-flower1', 'modalidad': 'DIAS', 'sugerido': 'CON_GOCE',
                        'sustento': 'RECOMENDADO', 'jefe': True, 'ayuda': 'Indica el parentesco en el motivo.'},
    'PATERNIDAD':      {'nombre': 'Licencia por paternidad', 'icono': 'bi-person-hearts', 'modalidad': 'DIAS', 'sugerido': 'CON_GOCE',
                        'sustento': 'OBLIGATORIO', 'jefe': False, 'ayuda': 'Adjunta el certificado de nacimiento.'},
    'MATERNIDAD':      {'nombre': 'Licencia por maternidad', 'icono': 'bi-person-hearts', 'modalidad': 'DIAS', 'sugerido': 'CON_GOCE',
                        'sustento': 'OBLIGATORIO', 'jefe': False, 'ayuda': 'Adjunta el certificado médico (CITT).'},
    'CAPACITACION':    {'nombre': 'Capacitación / curso', 'icono': 'bi-mortarboard', 'modalidad': 'AMBAS', 'sugerido': None,
                        'sustento': 'RECOMENDADO', 'jefe': True, 'ayuda': 'Si la empresa lo envía, normalmente no se descuenta.'},
    'COMPENSACION':    {'nombre': 'Compensación de horas (descanso por horas extra)', 'icono': 'bi-arrow-left-right', 'modalidad': 'AMBAS',
                        'sugerido': 'COMPENSA', 'sustento': None, 'jefe': True, 'ayuda': 'Usa horas extra trabajadas antes en lugar de cobrarlas.'},
    'VACACIONES':      {'nombre': 'Vacaciones', 'icono': 'bi-sun', 'modalidad': 'DIAS', 'sugerido': 'A_CUENTA_VAC', 'sustento': None, 'jefe': True,
                        'ayuda': 'Días de vacaciones (el saldo de días llegará en una fase siguiente).'},
    'FALTA_AVISADA':   {'nombre': 'Falta por imprevisto (avisó)', 'icono': 'bi-telephone', 'modalidad': 'DIAS', 'sugerido': 'SIN_GOCE',
                        'sustento': None, 'jefe': True, 'ayuda': 'No pudo venir y avisó (normalmente lo registra el jefe después).'},
    'OTRO':            {'nombre': 'Otro motivo', 'icono': 'bi-three-dots', 'modalidad': 'AMBAS', 'sugerido': None, 'sustento': None, 'jefe': True,
                        'ayuda': 'Explica el motivo.'},
}
TRATAMIENTOS_RH = {
    'CON_GOCE':     {'nombre': 'Con goce', 'largo': 'Con goce de haber · NO se descuenta', 'color': '#15803d'},
    'SIN_GOCE':     {'nombre': 'Sin goce', 'largo': 'Sin goce de haber · SE DESCUENTA', 'color': '#b91c1c'},
    'A_CUENTA_VAC': {'nombre': 'A cuenta de vacaciones', 'largo': 'A cuenta de vacaciones · se resta de sus días', 'color': '#7c3aed'},
    'COMPENSA':     {'nombre': 'Compensa horas', 'largo': 'Compensa con horas extra / a recuperar · no se descuenta', 'color': '#0369a1'},
}
ESTADOS_PERMISO = {
    'PENDIENTE_JEFE': {'nombre': 'Espera al jefe', 'color': '#b45309', 'icono': 'bi-hourglass-split'},
    'PENDIENTE_RRHH': {'nombre': 'Espera a Contabilidad', 'color': '#0369a1', 'icono': 'bi-hourglass-bottom'},
    'APROBADO':       {'nombre': 'Aprobado', 'color': '#15803d', 'icono': 'bi-check-circle-fill'},
    'RECHAZADO':      {'nombre': 'Rechazado', 'color': '#b91c1c', 'icono': 'bi-x-circle-fill'},
    'ANULADO':        {'nombre': 'Anulado', 'color': '#64748b', 'icono': 'bi-slash-circle'},
}
ESTADOS_VIVOS_RH = ('PENDIENTE_JEFE', 'PENDIENTE_RRHH', 'APROBADO')
ORIGENES_RH = {'PORTAL': 'Portal de permisos', 'USUARIO': 'Desde su usuario', 'JEFE': 'Registrado por su jefe', 'RRHH': 'Registrado por Contabilidad / RRHH'}
RH_MAX_DIAS = 120                 # un ticket no puede durar más (la licencia por maternidad entra)
RH_ATRAS_DIAS = 60                # regularizar hasta 60 días atrás (Contabilidad / Gerencia sin límite)
RH_PORTAL_ATRAS_DIAS = 30
RH_PORTAL_MINUTOS = 15            # el portal se cierra solo tras 15 min sin uso
RH_EXT_DOC = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}

AREAS_RH_INICIALES = ['Administración', 'Logística', 'Ventas', 'Calidad', 'Diseño', 'Almacén', 'Transporte', 'Maestranza',
                      'Estructuras', 'Limpieza', 'Vigilancia']
# Los 44 del marcador (PDF "Trabajadores por área y turno", 02/12/2026): código, nombre, área, turno
PERSONAL_MARCADOR_RH = [
    ('101', 'Roswhita Vasquez Bardales', 'Administración', 'OFICINA'), ('102', 'Mirna Luz Torres Corrales', 'Administración', 'OFICINA'),
    ('103', 'Betsy Pamela Blas Cayo', 'Administración', 'OFICINA_0830'), ('104', 'Ronald Marquez Cabana', 'Administración', 'OFICINA'),
    ('105', 'Anita Chilcon Aschcalla', 'Administración', 'OFICINA'), ('106', 'Jim Pool Carpio Mucha', 'Administración', 'OFICINA'),
    ('107', 'Luis E. Carlos Belleza', 'Logística', 'OFICINA'), ('108', 'Aldo Flores Maldonado', 'Ventas', 'OFICINA'),
    ('109', 'Luis Cachay Envagelista', 'Ventas', 'OFICINA'), ('110', 'Jorge Alejandro Lopez Sagarvenaga', 'Ventas', 'OFICINA'),
    ('111', 'Moisés Muñoz', 'Ventas', 'OFICINA'), ('112', 'Miguel Tineo', 'Ventas', 'OFICINA'),
    ('113', 'David Alberto Jara Rojas', 'Almacén', 'ALMACEN'), ('114', 'Mario Luis Villafana Ramos', 'Almacén', 'ALMACEN'),
    ('115', 'Juan Carlos Galvez Vasquez', 'Almacén', 'ALMACEN'), ('116', 'Victoria Gamarra Cruz', 'Almacén', 'ALMACEN'),
    ('117', 'Eugenia Fibiana Vivar Aguilar', 'Almacén', 'ALMACEN'), ('118', 'Jorge Alfredo Gonzales Sanchez', 'Almacén', 'ALMACEN'),
    ('119', 'Alexis Ancajima', 'Almacén', 'ALMACEN_SIN_SAB'), ('120', 'Carmen Fernández Quispe', 'Almacén', 'ALMACEN'),
    ('121', 'Pedro Javier Huapaya Arias', 'Transporte', 'ALMACEN'), ('122', 'Juan Antonio Sanchez S.', 'Transporte', 'ALMACEN'),
    ('123', 'Miguel Angel Dextre Palomino', 'Calidad', 'OFICINA'), ('124', 'Renato Chavez Villareal', 'Estructuras', 'MAESTRANZA'),
    ('125', 'Edgar Mogollon Carrasco', 'Estructuras', 'ESTRUCTURAS_0900'), ('126', 'Francisco Santamaria Neyra', 'Estructuras', 'MAESTRANZA'),
    ('127', 'Hector Hugo Nunahuanca Zavaleta', 'Estructuras', 'ESTRUCTURAS_0800'), ('128', 'Jim Obra Cardenas Raymondi', 'Estructuras', 'ESTRUCTURAS_0800'),
    ('129', 'Roberto Samuel Nunahuanca Zavaleta', 'Estructuras', 'ESTRUCTURAS_0800'), ('130', 'Dany Morales Garces', 'Estructuras', 'ESTRUCTURAS_0800'),
    ('131', 'Martín Huiza Villar', 'Diseño', 'OFICINA'), ('132', 'Jesús Senador Chavesta', 'Diseño', 'OFICINA'),
    ('133', 'Gregorio Segundo Coaguila Ydrogo', 'Maestranza', 'MAESTRANZA'), ('134', 'Isabel Espilco Vasquez', 'Maestranza', 'MAESTRANZA'),
    ('135', 'Jorge Fernandez Masgo', 'Maestranza', 'MAESTRANZA'), ('136', 'Juan Verastegui Muñoz', 'Maestranza', 'MAESTRANZA'),
    ('137', 'Apolinario Ausberto Hernandez Pino', 'Maestranza', 'MAESTRANZA'), ('138', 'Alfonso Rigoberto Pinedo Ruiz', 'Maestranza', 'MAESTRANZA'),
    ('139', 'Facundo Johao Burgos Esteban', 'Maestranza', 'MAESTRANZA'), ('140', 'Natalia', 'Maestranza', 'MAESTRANZA'),
    ('141', 'Marby Quinteros Pinto', 'Limpieza', 'LIMPIEZA'), ('142', 'María Martinez', 'Limpieza', 'LIMPIEZA'),
    ('143', 'Daniel Alberto Garcia Galvez', 'Vigilancia', 'SIN_TURNO'), ('144', 'Hernan Huaman Paz', 'Vigilancia', 'SIN_TURNO'),
]

# ------------------------------------------------ avisos (campana) ------------------------------------------------
ROLES_RH_AVISOS = [r for r in ROLE_LABELS if r not in ROLES_SIN_PERSONAL]
TIPOS_NOTIF['PER_POR_APROBAR'] = {'txt': 'Permisos de tu área por aprobar', 'ayuda': 'Cuando un trabajador del área de la que eres jefe (o suplente) '
                                  'pide un permiso. Solo te llega si eres jefe de un área en Personal → Áreas y jefes.',
                                  'roles': ROLES_RH_AVISOS, 'defecto': ROLES_RH_AVISOS, 'icono': 'bi-person-raised-hand', 'color': '#d97706'}
TIPOS_NOTIF['PER_POR_VALIDAR'] = {'txt': 'Permisos por validar (Contabilidad / RRHH)', 'ayuda': 'Cuando el jefe aprueba un permiso (o llega una licencia '
                                  'con documento) y falta decidir si se descuenta.', 'roles': ROLES_RRHH, 'defecto': [ROL_RRHH],
                                  'icono': 'bi-calculator', 'color': '#0369a1'}
TIPOS_NOTIF['PER_RESUELTO'] = {'txt': 'Tus permisos: aprobados o rechazados', 'ayuda': 'Cuando se resuelve un permiso tuyo o uno que registraste.',
                               'roles': ROLES_RH_AVISOS, 'defecto': ROLES_RH_AVISOS, 'icono': 'bi-person-check', 'color': '#16a34a'}
ROLES_NOTIF = sorted({r for t in TIPOS_NOTIF.values() for r in t['roles']})

# ------------------------------------------------ tablas ------------------------------------------------
_rh_ok = False


def _asegurar_rh():
    """Tablas del módulo, columnas nuevas de la lista de trabajadores y las 11 áreas (una sola vez)."""
    global _rh_ok
    if _rh_ok:
        return True
    try:
        for modelo in (InsumoArea, InsumoTrabajador, RhArea, RhPermiso, RhPermisoEvento, RhPermisoDoc):
            modelo.__table__.create(bind=db.engine, checkfirst=True)
        _agregar_columnas_si_faltan('insumo_trabajador', [
            ('pin_hash', 'VARCHAR(200)'), ('pin_fallos', 'INTEGER DEFAULT 0'), ('pin_bloqueo_hasta', 'TIMESTAMP'),
            ('codigo_marcador', 'VARCHAR(10)'), ('dni', 'VARCHAR(15)'), ('fecha_ingreso', 'DATE'), ('turno', 'VARCHAR(20)'),
            ('rh_area_id', 'INTEGER'), ('user_id', 'INTEGER'), ('celular', 'VARCHAR(20)')])
        if not SystemConfig.query.get('rh_sembrado'):
            for i, nombre in enumerate(AREAS_RH_INICIALES):
                if not RhArea.query.filter(func.lower(RhArea.nombre) == nombre.lower()).first():
                    db.session.add(RhArea(nombre=nombre, orden=i, activo=True))
            db.session.add(SystemConfig(key='rh_sembrado', value='1', updated_by='Sistema'))
            db.session.commit()
        _rh_ok = True
    except Exception as e:
        db.session.rollback()
        print(f"Aviso: no se pudo preparar el módulo de Personal: {e}")
    return _rh_ok


with app.app_context():
    _asegurar_rh()


@app.before_request
def _rh_antes():
    """Reintenta preparar las tablas si falló al arrancar (las columnas nuevas de trabajadores son necesarias para todo el
    sistema) y limita el rol Contabilidad / RRHH a su módulo."""
    if not _rh_ok:
        _asegurar_rh()
    if session.get('role') == ROL_RRHH and request.endpoint and request.endpoint not in RUTAS_RRHH_LIBRES \
            and not request.endpoint.startswith(('rh_', 'notif', 'push', 'agente')):
        if _quiere_json():
            return {'status': 'error', 'msg': 'Tu usuario solo tiene acceso a Personal y permisos.'}, 403
        return redirect(url_for('rh_permisos'))


# ------------------------------------------------ utilidades ------------------------------------------------
def _rh_norm(txt):
    t = _ud_rh.normalize('NFD', (txt or '').lower())
    t = ''.join(c for c in t if _ud_rh.category(c) != 'Mn')
    return ' '.join(re.sub(r'[^a-z0-9 ]', ' ', t).split())


def _rh_min(hhmm):
    """'07:30' -> 450 ; inválido -> None."""
    m = re.fullmatch(r'(\d{1,2}):(\d{2})', (hhmm or '').strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def _rh_cruce(a1, a2, b1, b2):
    return max(0, min(a2, b2) - max(a1, b1))


def _rh_turno(t):
    clave = (t.turno if t and t.turno in TURNOS_RH else None) or TURNO_RH_DEFECTO
    return clave, TURNOS_RH[clave]


def _rh_horario_dia(turno, fecha):
    """(entrada, salida, refrigerio?) en minutos del turno ese día, o None si es descanso."""
    if fecha.weekday() == 6 or turno.get('por_horas'):
        return None
    tramo = turno['sab'] if fecha.weekday() == 5 else turno['lv']
    if not tramo:
        return None
    return _rh_min(tramo[0]), _rh_min(tramo[1]), fecha.weekday() < 5


def _rh_horas_programadas(turno, fecha):
    h = _rh_horario_dia(turno, fecha)
    if not h:
        return 0.0
    ent, sal, ref = h
    mins = sal - ent - (_rh_cruce(ent, sal, _rh_min(REFRIGERIO_RH[0]), _rh_min(REFRIGERIO_RH[1])) if ref else 0)
    return round(mins / 60, 2)


def _rh_desglose(trabajador, modalidad, desde, hasta, hora_desde=None, hora_hasta=None, solo_mes=None):
    """Día por día lo que toca el permiso: [{'fecha', 'prog' (h programadas), 'horas' (h que toca), 'dia' (1 / fracción / 0)}].
    Por horas: lo que cae dentro de su horario, sin el refrigerio. Sin turno (pago por horas): las horas pedidas."""
    _, turno = _rh_turno(trabajador)
    filas = []
    if modalidad == 'HORAS':
        hd, hh = _rh_min(hora_desde), _rh_min(hora_hasta)
        if hd is None or hh is None or hh <= hd:
            return []
        h = _rh_horario_dia(turno, desde)
        prog = _rh_horas_programadas(turno, desde)
        if turno.get('por_horas'):
            horas = (hh - hd) / 60
        elif not h:
            horas = 0
        else:
            ent, sal, ref = h
            mins = _rh_cruce(hd, hh, ent, sal)
            if ref:
                mins -= _rh_cruce(max(hd, ent), min(hh, sal), _rh_min(REFRIGERIO_RH[0]), _rh_min(REFRIGERIO_RH[1]))
            horas = max(mins, 0) / 60
        filas.append({'fecha': desde, 'prog': prog, 'horas': round(horas, 2), 'dia': round(horas / prog, 3) if prog else 0})
    else:
        d = desde
        while d <= hasta:
            if turno.get('por_horas'):
                filas.append({'fecha': d, 'prog': 0, 'horas': 0, 'dia': 1})
            else:
                prog = _rh_horas_programadas(turno, d)
                if prog:
                    filas.append({'fecha': d, 'prog': prog, 'horas': prog, 'dia': 1})
            d += timedelta(days=1)
    if solo_mes:
        ini, fin = solo_mes
        filas = [f for f in filas if ini <= f['fecha'] <= fin]
    return filas


def _rh_totales(desg):
    return round(sum(f['dia'] for f in desg if f['dia'] >= 1), 2), round(sum(f['horas'] for f in desg), 2)


def _rh_area_de(t):
    return RhArea.query.get(t.rh_area_id) if t and t.rh_area_id else None


def _rh_aprobadores(t):
    """user_id del jefe (o suplente) que aprueba a este trabajador; [] = aprueba Gerencia."""
    a = _rh_area_de(t)
    if not a:
        return []
    return [u for u in (a.jefe_user_id, a.suplente_user_id) if u and u != t.user_id]


def _rh_areas_que_dirige(uid):
    if not uid:
        return set()
    return {a.id for a in RhArea.query.filter(or_(RhArea.jefe_user_id == uid, RhArea.suplente_user_id == uid)).all()}


def _rh_trabajador_de(uid):
    return InsumoTrabajador.query.filter(InsumoTrabajador.user_id == uid, InsumoTrabajador.activo.is_(True)).first() if uid else None


def _rh_puede_ver(p, uid, rol, dirige=None):
    if rol in ROLES_RRHH:
        return True
    dirige = _rh_areas_que_dirige(uid) if dirige is None else dirige
    return bool(uid) and (p.trabajador.user_id == uid or p.registrado_por_id == uid or p.jefe_user_id == uid or (p.rh_area_id in dirige))


def _rh_puede_jefe(p, uid, rol):
    """Puede aprobar / rechazar el paso del jefe."""
    if p.estado != 'PENDIENTE_JEFE':
        return False
    if rol == 'admin':
        return True
    if not uid or p.trabajador.user_id == uid:
        return False
    return uid == p.jefe_user_id or uid in _rh_aprobadores(p.trabajador)


def _rh_trabajadores_para(uid, rol):
    """A nombre de quién puede registrar un permiso este usuario."""
    q = InsumoTrabajador.query.filter(InsumoTrabajador.activo.is_(True))
    if rol in ROLES_RRHH:
        return q.order_by(InsumoTrabajador.nombre).all()
    dirige = _rh_areas_que_dirige(uid)
    conds = [InsumoTrabajador.user_id == uid]
    if dirige:
        conds.append(InsumoTrabajador.rh_area_id.in_(list(dirige)))
    return q.filter(or_(*conds)).order_by(InsumoTrabajador.nombre).all()


def _rh_nombre_t(t):
    return f"{t.codigo_marcador} · {t.nombre}" if t.codigo_marcador else t.nombre


def _rh_evento(p, accion, detalle='', usuario=None):
    db.session.add(RhPermisoEvento(permiso=p, fecha=hora_peru(), usuario=(usuario or session.get('nombre') or 'Sistema')[:150],
                                   accion=accion, detalle=(detalle or '')[:500]))


def _rh_avisar(user_ids, tipo, titulo, texto='', url=''):
    """Aviso de la campana (y de Windows) a usuarios puntuales (el jefe del área, quien pidió). Nunca rompe la acción."""
    ids = {u for u in (user_ids or []) if u}
    if not ids:
        return 0
    try:
        creados = []
        with db.session.begin_nested():
            for u in User.query.filter(User.id.in_(ids)).all():
                if getattr(u, 'desactivado', False) or getattr(u, 'bloqueado', False) or u.role not in TIPOS_NOTIF[tipo]['roles']:
                    continue
                if not _notif_cfg(u.id, u.role)['tipos'].get(tipo, True):
                    continue
                a = Notificacion(user_id=u.id, tipo=tipo, titulo=titulo[:150], texto=(texto or '')[:300], url=(url or '')[:300],
                                 fecha=hora_peru(), leida=False)
                db.session.add(a)
                creados.append(a)
            db.session.flush()
        g.push_cola = (g.get('push_cola') or []) + [a.id for a in creados if a.id]
        return len(creados)
    except Exception:
        app.logger.exception("Personal: no se pudo crear el aviso %s", tipo)
        return 0


def _rh_txt_fechas(p):
    if p.modalidad == 'HORAS':
        return f"{p.fecha_desde.strftime('%d/%m/%Y')} de {p.hora_desde} a {p.hora_hasta}"
    if p.fecha_desde == p.fecha_hasta:
        return p.fecha_desde.strftime('%d/%m/%Y')
    return f"del {p.fecha_desde.strftime('%d/%m/%Y')} al {p.fecha_hasta.strftime('%d/%m/%Y')}"


def _rh_avisar_siguiente(p):
    """Avisa a quien le toca: el jefe (o Gerencia) o Contabilidad / RRHH."""
    url = url_for('rh_permiso_detalle', permiso_id=p.id)
    tipo_txt = TIPOS_PERMISO.get(p.tipo, {}).get('nombre', p.tipo)
    texto = f"{p.trabajador.nombre} · {tipo_txt} · {_rh_txt_fechas(p)}"
    if p.estado == 'PENDIENTE_JEFE':
        ids = [p.jefe_user_id] + _rh_aprobadores(p.trabajador) if p.jefe_user_id else \
            [u.id for u in User.query.filter(User.role == 'admin').all()]
        _rh_avisar(ids, 'PER_POR_APROBAR', f"Permiso por aprobar {p.numero}", texto, url)
    elif p.estado == 'PENDIENTE_RRHH':
        _notif_crear('PER_POR_VALIDAR', f"Permiso por validar {p.numero}", texto, url)


def _rh_avisar_resuelto(p):
    est = ESTADOS_PERMISO[p.estado]['nombre']
    trat = f" · {TRATAMIENTOS_RH[p.tratamiento]['nombre']}" if p.estado == 'APROBADO' and p.tratamiento in TRATAMIENTOS_RH else ''
    _rh_avisar([p.trabajador.user_id, p.registrado_por_id], 'PER_RESUELTO', f"Permiso {p.numero}: {est}{trat}",
               f"{TIPOS_PERMISO.get(p.tipo, {}).get('nombre', p.tipo)} · {_rh_txt_fechas(p)}", url_for('rh_permiso_detalle', permiso_id=p.id))


def _rh_subir_docs(p, archivos, claves, usuario):
    """Sube los documentos de sustento a S3. Devuelve mensaje de error o None."""
    for f in archivos:
        if not f or not f.filename:
            continue
        ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
        if ext not in RH_EXT_DOC:
            return f'"{f.filename}": solo se aceptan PDF o fotos (JPG, PNG, WEBP).'
        datos = f.read()
        if not datos:
            continue
        key = f"personal/permisos/{p.numero}/{uuid.uuid4().hex[:10]}.{ext}"
        s3_client.upload_fileobj(io.BytesIO(datos), S3_BUCKET_NAME, key, ExtraArgs={'ContentType': RH_EXT_DOC[ext]})
        claves.append(key)
        db.session.add(RhPermisoDoc(permiso=p, s3_key=key, nombre=secure_filename(f.filename)[:200] or f'documento.{ext}', bytes=len(datos),
                                    subido_por=usuario[:150], fecha=hora_peru()))
        _rh_evento(p, 'DOCUMENTO', f"Adjuntó {f.filename[:150]}", usuario)
    return None


def _rh_leer_form(f, trabajador, limite_atras):
    """Valida el formulario del permiso. Devuelve (datos, error)."""
    tipo = f.get('tipo')
    info = TIPOS_PERMISO.get(tipo)
    if not info:
        return None, 'Elige el tipo de permiso.'
    modalidad = f.get('modalidad') if info['modalidad'] == 'AMBAS' else info['modalidad']
    if modalidad not in ('DIAS', 'HORAS'):
        return None, 'Elige si es por días completos o por horas.'
    try:
        desde = datetime.strptime(f.get('fecha_desde', ''), '%Y-%m-%d').date()
    except ValueError:
        return None, 'Pon la fecha del permiso.'
    hasta = desde
    if modalidad == 'DIAS' and f.get('fecha_hasta'):
        try:
            hasta = datetime.strptime(f.get('fecha_hasta'), '%Y-%m-%d').date()
        except ValueError:
            return None, 'La fecha "hasta" no es válida.'
    if hasta < desde:
        return None, 'La fecha "hasta" no puede ser antes de la fecha "desde".'
    if (hasta - desde).days + 1 > RH_MAX_DIAS:
        return None, f'Un permiso puede durar como máximo {RH_MAX_DIAS} días.'
    hoy = hora_peru().date()
    if limite_atras is not None and desde < hoy - timedelta(days=limite_atras):
        return None, f'Solo se puede regularizar hasta {limite_atras} días atrás. Para algo más antiguo, pídelo a Contabilidad / RRHH.'
    if desde > hoy + timedelta(days=365):
        return None, 'La fecha está demasiado lejos.'
    hora_desde = hora_hasta = None
    if modalidad == 'HORAS':
        hora_desde, hora_hasta = (f.get('hora_desde') or '').strip()[:5], (f.get('hora_hasta') or '').strip()[:5]
        if _rh_min(hora_desde) is None or _rh_min(hora_hasta) is None:
            return None, 'Pon la hora de inicio y de fin del permiso.'
        if _rh_min(hora_hasta) <= _rh_min(hora_desde):
            return None, 'La hora de fin debe ser después de la hora de inicio.'
    motivo = ' '.join((f.get('motivo') or '').split())[:1000]
    if len(motivo) < 5:
        return None, 'Explica el motivo (mínimo 5 letras).'
    lugar = ' '.join((f.get('lugar') or '').split())[:200] or None
    if info.get('lugar') and not lugar:
        return None, 'Indica dónde fue el trabajo (cliente, obra o dirección).'
    desg = _rh_desglose(trabajador, modalidad, desde, hasta, hora_desde, hora_hasta)
    dias, horas = _rh_totales(desg)
    _, turno = _rh_turno(trabajador)
    if not turno.get('por_horas') and horas <= 0:
        return None, ('Ese horario no cae dentro de su turno.' if modalidad == 'HORAS' else
                      'Esas fechas son solo días de descanso según su turno (domingo, o sábado si no trabaja sábados).')
    # que no se cruce con otro permiso vivo del mismo trabajador
    otros = RhPermiso.query.filter(RhPermiso.trabajador_id == trabajador.id, RhPermiso.estado.in_(ESTADOS_VIVOS_RH),
                                   RhPermiso.fecha_desde <= hasta, RhPermiso.fecha_hasta >= desde).all()
    for o in otros:
        if o.id == f.get('editando', type=int):
            continue
        if modalidad == 'HORAS' and o.modalidad == 'HORAS' and \
                not _rh_cruce(_rh_min(hora_desde), _rh_min(hora_hasta), _rh_min(o.hora_desde) or 0, _rh_min(o.hora_hasta) or 0):
            continue
        return None, f'Se cruza con el permiso {o.numero} ({_rh_txt_fechas(o)}, {ESTADOS_PERMISO[o.estado]["nombre"].lower()}).'
    return {'tipo': tipo, 'modalidad': modalidad, 'desde': desde, 'hasta': hasta, 'hora_desde': hora_desde, 'hora_hasta': hora_hasta,
            'motivo': motivo, 'lugar': lugar, 'dias': dias, 'horas': horas,
            'regularizacion': desde < hoy}, None


def _rh_crear_permiso(datos, trabajador, origen, uid=None, nombre_registra='', jefe_ok=False, archivos=()):
    """Crea el ticket con su número, su primer paso y sus documentos. Devuelve (permiso, error)."""
    info = TIPOS_PERMISO[datos['tipo']]
    ahora = hora_peru()
    p = RhPermiso(trabajador_id=trabajador.id, rh_area_id=trabajador.rh_area_id, tipo=datos['tipo'], modalidad=datos['modalidad'],
                  fecha_desde=datos['desde'], fecha_hasta=datos['hasta'], hora_desde=datos['hora_desde'], hora_hasta=datos['hora_hasta'],
                  dias=datos['dias'], horas=datos['horas'], motivo=datos['motivo'], lugar=datos['lugar'],
                  es_regularizacion=datos['regularizacion'], origen=origen, registrado_por_id=uid,
                  registrado_por_nombre=(nombre_registra or '')[:150], tratamiento_sugerido=info.get('sugerido'),
                  creado_en=ahora, anio=ahora.year)
    p.trabajador = trabajador
    aprob = _rh_aprobadores(trabajador)
    p.jefe_user_id = aprob[0] if aprob else None
    if not info.get('jefe'):
        p.estado = 'PENDIENTE_RRHH'
        p.jefe_comentario = 'No pasa por el jefe (licencia con documento).'
    elif origen == 'JEFE' or (origen == 'RRHH' and (jefe_ok or session.get('role') == 'admin')):
        p.estado = 'PENDIENTE_RRHH'
        p.jefe_resuelto_por, p.jefe_fecha = nombre_registra[:150], ahora
        p.jefe_comentario = ('Registrado y aprobado por su jefe.' if origen == 'JEFE' else
                             'Aprobado por Gerencia al registrarlo.' if session.get('role') == 'admin' else
                             'El jefe ya lo autorizó (registrado por Contabilidad / RRHH).')
    else:
        p.estado = 'PENDIENTE_JEFE'
    # número correlativo del año (PER-2026-0001); si dos se guardan a la vez, el segundo toma el siguiente
    for _ in range(8):
        n = (db.session.query(func.max(RhPermiso.correlativo)).filter(RhPermiso.anio == p.anio).scalar() or 0) + 1
        p.correlativo, p.numero = n, f"PER-{p.anio}-{n:04d}"
        try:
            with db.session.begin_nested():
                db.session.add(p)
                db.session.flush()
            break
        except IntegrityError:
            continue
    else:
        db.session.rollback()
        return None, 'No se pudo numerar el permiso. Inténtalo de nuevo.'
    _rh_evento(p, 'CREADO', f"{ORIGENES_RH.get(origen, origen)}. {TIPOS_PERMISO[p.tipo]['nombre']} · {_rh_txt_fechas(p)}"
               + (' · REGULARIZACIÓN (ya pasó)' if p.es_regularizacion else ''), nombre_registra or trabajador.nombre)
    if p.estado == 'PENDIENTE_RRHH' and p.jefe_resuelto_por:
        _rh_evento(p, 'APROBADO_JEFE', p.jefe_comentario, nombre_registra)
    claves = []
    try:
        err = _rh_subir_docs(p, archivos, claves, nombre_registra or trabajador.nombre)
        if err:
            raise ValueError(err)
        _rh_avisar_siguiente(p)
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        _borrar_de_s3(claves)
        return None, str(e)
    except Exception:
        db.session.rollback()
        _borrar_de_s3(claves)
        app.logger.exception("Personal: no se pudo guardar el permiso")
        return None, 'No se pudo guardar (¿se pudo subir el documento?). Inténtalo de nuevo.'
    return p, None


def _ruta_rh(rrhh=False, como_json=False):
    """Usuario del sistema (no tableta ni visor). rrhh=True: solo Contabilidad / RRHH y Gerencia."""
    def deco(fn):
        @_wraps_rh(fn)
        def envoltura(*args, **kwargs):
            rol = session.get('role')
            if not session.get('user_id'):
                return ({'status': 'error', 'msg': 'Vuelve a ingresar'}, 401) if como_json else redirect(url_for('login'))
            if rol in ROLES_SIN_PERSONAL or (rrhh and rol not in ROLES_RRHH):
                return ({'status': 'error', 'msg': 'No autorizado'}, 403) if como_json else ("Acceso denegado", 403)
            if not _asegurar_rh():
                return "El módulo de Personal no está listo (no se pudo preparar la base de datos). Vuelve a intentar en un momento.", 503
            return fn(*args, **kwargs)
        return envoltura
    return deco


def _rh_mes(txt):
    """'2026-12' -> (date ini, date fin, '2026-12'); vacío/ inválido -> mes actual."""
    try:
        ini = datetime.strptime(txt or '', '%Y-%m').date()
    except ValueError:
        ini = hora_peru().date().replace(day=1)
    fin = (ini.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return ini, fin, ini.strftime('%Y-%m')


MESES_RH = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'setiembre', 'octubre', 'noviembre', 'diciembre']
DIAS_RH = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom']


@app.template_filter('rh_horas')
def _rh_filtro_horas(h):
    """9.6 -> '9 h 36 min' ; 0 -> '—'."""
    try:
        mins = int(round(float(h or 0) * 60))
    except (TypeError, ValueError):
        return '—'
    if mins <= 0:
        return '—'
    return f"{mins // 60} h {mins % 60:02d} min" if mins % 60 else f"{mins // 60} h"


@app.context_processor
def _ctx_personal():
    def rh_menu():
        if 'rh_menu' in g:
            return g.rh_menu
        uid, rol = session.get('user_id'), session.get('role')
        m = None
        if uid and rol not in ROLES_SIN_PERSONAL and _rh_ok:
            try:
                dirige = _rh_areas_que_dirige(uid)
                propio = _rh_trabajador_de(uid)
                n_aprobar = 0
                if dirige or rol == 'admin':
                    q = RhPermiso.query.filter(RhPermiso.estado == 'PENDIENTE_JEFE')
                    if rol != 'admin':
                        q = q.filter(or_(RhPermiso.jefe_user_id == uid, RhPermiso.rh_area_id.in_(list(dirige))))
                    n_aprobar = q.count()
                n_validar = RhPermiso.query.filter(RhPermiso.estado == 'PENDIENTE_RRHH').count() if rol in ROLES_RRHH else 0
                m = {'nuevo': bool(propio or dirige or rol in ROLES_RRHH), 'jefe': bool(dirige) or rol == 'admin', 'rrhh': rol in ROLES_RRHH,
                     'aprobar': n_aprobar, 'validar': n_validar, 'ver': bool(propio or dirige or rol in ROLES_RRHH)}
            except Exception:
                db.session.rollback()
                m = None
        g.rh_menu = m
        return m
    return {'rh_menu': rh_menu, 'TIPOS_PERMISO': TIPOS_PERMISO, 'ESTADOS_PERMISO': ESTADOS_PERMISO, 'TRATAMIENTOS_RH': TRATAMIENTOS_RH}


# =============================================== BANDEJA DE PERMISOS ===============================================
@app.route('/personal/permisos')
@_ruta_rh()
def rh_permisos():
    uid, rol = session.get('user_id'), session.get('role')
    dirige = _rh_areas_que_dirige(uid)
    propio = _rh_trabajador_de(uid)
    es_rrhh, es_jefe = rol in ROLES_RRHH, bool(dirige) or rol == 'admin'
    q_aprobar = RhPermiso.query.filter(RhPermiso.estado == 'PENDIENTE_JEFE')
    if rol != 'admin':
        q_aprobar = q_aprobar.filter(or_(RhPermiso.jefe_user_id == uid, RhPermiso.rh_area_id.in_(list(dirige) or [0])))
    conteo = {'aprobar': q_aprobar.count() if es_jefe else 0,
              'validar': RhPermiso.query.filter(RhPermiso.estado == 'PENDIENTE_RRHH').count() if es_rrhh else 0}
    pestanas = []
    if es_jefe:
        pestanas.append(('aprobar', 'Por aprobar (jefe)'))
    if es_rrhh:
        pestanas.append(('validar', 'Por validar (Contabilidad)'))
    pestanas.append(('mios', 'Mis solicitudes'))
    if es_jefe or es_rrhh:
        pestanas.append(('todos', 'Todos' if es_rrhh else 'Mis áreas'))
    vista = request.args.get('vista')
    if vista not in [k for k, _ in pestanas]:
        vista = 'validar' if conteo['validar'] else ('aprobar' if conteo['aprobar'] else ('todos' if es_rrhh else 'mios'))
    if vista == 'aprobar':
        q = q_aprobar
    elif vista == 'validar':
        q = RhPermiso.query.filter(RhPermiso.estado == 'PENDIENTE_RRHH')
    elif vista == 'mios':
        conds = [RhPermiso.registrado_por_id == uid]
        if propio:
            conds.append(RhPermiso.trabajador_id == propio.id)
        q = RhPermiso.query.filter(or_(*conds))
    else:
        q = RhPermiso.query
        if not es_rrhh and rol != 'admin':
            q = q.filter(or_(RhPermiso.rh_area_id.in_(list(dirige) or [0]), RhPermiso.jefe_user_id == uid))
    # filtros
    a = request.args
    if a.get('estado') in ESTADOS_PERMISO:
        q = q.filter(RhPermiso.estado == a['estado'])
    if a.get('tipo') in TIPOS_PERMISO:
        q = q.filter(RhPermiso.tipo == a['tipo'])
    if a.get('area', type=int):
        q = q.filter(RhPermiso.rh_area_id == a.get('area', type=int))
    if a.get('mes'):
        ini, fin, _ = _rh_mes(a.get('mes'))
        q = q.filter(RhPermiso.fecha_desde <= fin, RhPermiso.fecha_hasta >= ini)
    texto = ' '.join((a.get('q') or '').split())[:60]
    if texto:
        like = f"%{texto}%"
        q = q.join(InsumoTrabajador, RhPermiso.trabajador_id == InsumoTrabajador.id).filter(
            or_(InsumoTrabajador.nombre.ilike(like), InsumoTrabajador.codigo_marcador.ilike(like), RhPermiso.numero.ilike(like),
                RhPermiso.motivo.ilike(like)))
    orden = RhPermiso.creado_en.asc() if vista in ('aprobar', 'validar') else RhPermiso.creado_en.desc()
    permisos = q.order_by(orden).limit(400).all()
    return render_template('rh_permisos.html', permisos=permisos, vista=vista, pestanas=pestanas, conteo=conteo, es_rrhh=es_rrhh,
                           areas=RhArea.query.order_by(RhArea.orden, RhArea.nombre).all(), filtros=a, texto=texto, hoy=hora_peru().date(),
                           puede_jefe=lambda p: _rh_puede_jefe(p, uid, rol), seccion='permisos')


# =============================================== NUEVA SOLICITUD ===============================================
@app.route('/personal/permisos/nuevo', methods=['GET', 'POST'])
@_ruta_rh()
def rh_permiso_nuevo():
    uid, rol = session.get('user_id'), session.get('role')
    opciones = _rh_trabajadores_para(uid, rol)
    propio = _rh_trabajador_de(uid)
    if request.method == 'POST':
        f = request.form
        t = InsumoTrabajador.query.get(f.get('trabajador_id', type=int) or 0)
        if not t or t.id not in {x.id for x in opciones}:
            flash('⛔ Elige un trabajador de la lista.', 'error')
            return redirect(url_for('rh_permiso_nuevo'))
        if propio and t.id == propio.id:
            origen = 'USUARIO'          # su propio permiso: siempre pasa por su jefe (nadie se aprueba a sí mismo)
        elif rol in ROLES_RRHH:
            origen = 'RRHH'
        else:
            origen = 'JEFE'
        datos, err = _rh_leer_form(f, t, None if rol in ROLES_RRHH else RH_ATRAS_DIAS)
        if err:
            flash(f'⛔ {err}', 'error')
            return render_template('rh_permiso_form.html', opciones=opciones, propio=propio, form=f, es_rrhh=rol in ROLES_RRHH,
                                   turnos=TURNOS_RH, areas={a.id: a for a in RhArea.query.all()}, hoy=hora_peru().date(), seccion='nuevo')
        p, err = _rh_crear_permiso(datos, t, origen, uid, session.get('nombre') or '', jefe_ok=f.get('jefe_ok') == '1',
                                   archivos=request.files.getlist('documentos'))
        if err:
            flash(f'⛔ {err}', 'error')
            return render_template('rh_permiso_form.html', opciones=opciones, propio=propio, form=f, es_rrhh=rol in ROLES_RRHH,
                                   turnos=TURNOS_RH, areas={a.id: a for a in RhArea.query.all()}, hoy=hora_peru().date(), seccion='nuevo')
        registrar_log(f"Registró el permiso {p.numero} de {t.nombre}", 'bi-person-raised-hand', 'text-primary')
        db.session.commit()
        flash(f'✅ Permiso {p.numero} registrado · {ESTADOS_PERMISO[p.estado]["nombre"]}.')
        return redirect(url_for('rh_permiso_detalle', permiso_id=p.id))
    return render_template('rh_permiso_form.html', opciones=opciones, propio=propio, form={}, es_rrhh=rol in ROLES_RRHH, turnos=TURNOS_RH,
                           areas={a.id: a for a in RhArea.query.all()}, hoy=hora_peru().date(), seccion='nuevo')


@app.route('/personal/permisos/calcular')
@_ruta_rh(como_json=True)
def rh_permiso_calcular():
    """Vista previa en el formulario: cuántos días / horas de su jornada toca (según su turno)."""
    t = InsumoTrabajador.query.get(request.args.get('trabajador_id', type=int) or 0)
    if not t:
        return {'status': 'ok', 'txt': ''}
    clave, turno = _rh_turno(t)
    try:
        desde = datetime.strptime(request.args.get('desde', ''), '%Y-%m-%d').date()
        hasta = datetime.strptime(request.args.get('hasta') or request.args.get('desde', ''), '%Y-%m-%d').date()
    except ValueError:
        return {'status': 'ok', 'txt': '', 'turno': turno['nombre'], 'sin_turno': not t.turno}
    if hasta < desde or (hasta - desde).days > RH_MAX_DIAS:
        return {'status': 'ok', 'txt': ''}
    mod = request.args.get('modalidad', 'DIAS')
    desg = _rh_desglose(t, mod, desde, hasta if mod == 'DIAS' else desde, request.args.get('hd'), request.args.get('hh'))
    dias, horas = _rh_totales(desg)
    if turno.get('por_horas'):
        txt = 'Sin turno (pago por horas): ' + (f"{_rh_filtro_horas(horas)}" if mod == 'HORAS' else f"{len(desg)} día(s)")
    elif mod == 'HORAS':
        txt = f"Toca {_rh_filtro_horas(horas)} de su jornada" if horas else 'Ese horario no cae dentro de su turno'
    else:
        txt = (f"Toca {dias:g} día(s) de trabajo · {_rh_filtro_horas(horas)} de jornada" if dias else
               'Son solo días de descanso según su turno')
    return {'status': 'ok', 'txt': txt, 'turno': turno['nombre'], 'sin_turno': not t.turno}


# =============================================== DETALLE Y ACCIONES ===============================================
@app.route('/personal/permisos/<int:permiso_id>')
@_ruta_rh()
def rh_permiso_detalle(permiso_id):
    uid, rol = session.get('user_id'), session.get('role')
    p = RhPermiso.query.get_or_404(permiso_id)
    if not _rh_puede_ver(p, uid, rol):
        return "No tienes acceso a este permiso.", 403
    desg = _rh_desglose(p.trabajador, p.modalidad, p.fecha_desde, p.fecha_hasta, p.hora_desde, p.hora_hasta)
    es_rrhh = rol in ROLES_RRHH
    puede_anular = p.estado != 'ANULADO' and (es_rrhh or (p.estado == 'PENDIENTE_JEFE' and (p.registrado_por_id == uid or p.trabajador.user_id == uid)))
    aprob = _rh_aprobadores(p.trabajador)
    jefes_txt = ', '.join(u.nombre_completo for u in User.query.filter(User.id.in_(aprob or [0])).all()) or 'Gerencia (el área no tiene jefe)'
    return render_template('rh_permiso_detalle.html', p=p, desg=desg, es_rrhh=es_rrhh, puede_jefe=_rh_puede_jefe(p, uid, rol),
                           puede_validar=es_rrhh and p.estado == 'PENDIENTE_RRHH' and (p.trabajador.user_id != uid or rol == 'admin'), puede_anular=puede_anular,
                           puede_doc=p.estado != 'ANULADO', jefes_txt=jefes_txt, turno=_rh_turno(p.trabajador)[1], dias_sem=DIAS_RH,
                           info=TIPOS_PERMISO.get(p.tipo, {}), origenes=ORIGENES_RH, seccion='permisos')


@app.route('/personal/permisos/<int:permiso_id>/accion', methods=['POST'])
@_ruta_rh()
def rh_permiso_accion(permiso_id):
    uid, rol = session.get('user_id'), session.get('role')
    p = RhPermiso.query.get_or_404(permiso_id)
    if not _rh_puede_ver(p, uid, rol):
        return "No tienes acceso a este permiso.", 403
    f = request.form
    accion = f.get('accion')
    comentario = ' '.join((f.get('comentario') or '').split())[:300]
    nombre = session.get('nombre') or ''
    ahora = hora_peru()
    volver = redirect(request.referrer or url_for('rh_permiso_detalle', permiso_id=p.id)) if f.get('volver_lista') == '1' else \
        redirect(url_for('rh_permiso_detalle', permiso_id=p.id))
    if accion in ('jefe_aprobar', 'jefe_rechazar'):
        if not _rh_puede_jefe(p, uid, rol):
            flash('⛔ Este permiso ya no espera tu aprobación (o no eres el jefe de su área).', 'error')
            return volver
        if accion == 'jefe_rechazar' and len(comentario) < 5:
            flash('⛔ Para rechazar escribe el motivo (mínimo 5 letras).', 'error')
            return volver
        p.jefe_resuelto_por, p.jefe_fecha, p.jefe_comentario = nombre[:150], ahora, comentario or None
        if accion == 'jefe_aprobar':
            p.estado = 'PENDIENTE_RRHH'
            _rh_evento(p, 'APROBADO_JEFE', comentario or 'Aprobado por el jefe.')
            _rh_avisar_siguiente(p)
            msg = f'✅ {p.numero} aprobado: pasa a Contabilidad / RRHH.'
        else:
            p.estado = 'RECHAZADO'
            _rh_evento(p, 'RECHAZADO_JEFE', comentario)
            _rh_avisar_resuelto(p)
            msg = f'{p.numero} rechazado.'
    elif accion in ('validar', 'rrhh_rechazar', 'tratamiento'):
        if rol not in ROLES_RRHH:
            return "Solo Contabilidad / RRHH.", 403
        if accion == 'tratamiento':
            if p.estado != 'APROBADO' or f.get('tratamiento') not in TRATAMIENTOS_RH or len(comentario) < 5:
                flash('⛔ Elige el nuevo tratamiento y escribe por qué se cambia (mínimo 5 letras).', 'error')
                return volver
            antes = TRATAMIENTOS_RH.get(p.tratamiento, {}).get('nombre', '-')
            p.tratamiento = f.get('tratamiento')
            _rh_evento(p, 'TRATAMIENTO', f"{antes} → {TRATAMIENTOS_RH[p.tratamiento]['nombre']}: {comentario}")
            msg = f'✅ Tratamiento de {p.numero} cambiado.'
        else:
            if p.estado != 'PENDIENTE_RRHH':
                flash('⛔ Este permiso ya no espera la validación de Contabilidad.', 'error')
                return volver
            if p.trabajador.user_id == uid and rol != 'admin':
                flash('⛔ Es tu propio permiso: lo valida otra persona de Contabilidad / RRHH o Gerencia.', 'error')
                return volver
            if accion == 'validar':
                trat = f.get('tratamiento')
                if trat not in TRATAMIENTOS_RH:
                    flash('⛔ Elige si es con goce, sin goce (se descuenta), a cuenta de vacaciones o compensa horas.', 'error')
                    return volver
                info = TIPOS_PERMISO.get(p.tipo, {})
                if info.get('sustento') == 'OBLIGATORIO' and not p.docs and f.get('doc_fisico') != '1':
                    flash('⛔ Este tipo de permiso necesita su documento: adjúntalo o marca "Recibí el documento en físico".', 'error')
                    return volver
                p.estado, p.tratamiento = 'APROBADO', trat
                p.rrhh_resuelto_por, p.rrhh_fecha, p.rrhh_comentario = nombre[:150], ahora, comentario or None
                _rh_evento(p, 'VALIDADO', f"{TRATAMIENTOS_RH[trat]['largo']}" + (' · documento recibido en físico' if f.get('doc_fisico') == '1' else '')
                           + (f" · {comentario}" if comentario else ''))
                msg = f'✅ {p.numero} validado: {TRATAMIENTOS_RH[trat]["nombre"]}.'
            else:
                if len(comentario) < 5:
                    flash('⛔ Para rechazar escribe el motivo (mínimo 5 letras).', 'error')
                    return volver
                p.estado = 'RECHAZADO'
                p.rrhh_resuelto_por, p.rrhh_fecha, p.rrhh_comentario = nombre[:150], ahora, comentario
                _rh_evento(p, 'RECHAZADO_RRHH', comentario)
                msg = f'{p.numero} rechazado.'
            _rh_avisar_resuelto(p)
    elif accion == 'anular':
        es_rrhh = rol in ROLES_RRHH
        propio = p.registrado_por_id == uid or p.trabajador.user_id == uid
        if p.estado == 'ANULADO' or not (es_rrhh or (p.estado == 'PENDIENTE_JEFE' and propio)):
            flash('⛔ No puedes anular este permiso.', 'error')
            return volver
        if len(comentario) < 5:
            flash('⛔ Escribe por qué se anula (mínimo 5 letras).', 'error')
            return volver
        p.estado, p.anulado_por, p.anulado_fecha, p.anulado_motivo = 'ANULADO', nombre[:150], ahora, comentario
        _rh_evento(p, 'ANULADO', comentario)
        msg = f'{p.numero} anulado.'
    else:
        return "Acción no válida", 400
    registrar_log(f"Permiso {p.numero}: {accion} ({p.trabajador.nombre})", 'bi-person-raised-hand', 'text-primary')
    db.session.commit()
    flash(msg)
    return volver


@app.route('/personal/permisos/<int:permiso_id>/documento', methods=['POST'])
@_ruta_rh()
def rh_permiso_doc_subir(permiso_id):
    uid, rol = session.get('user_id'), session.get('role')
    p = RhPermiso.query.get_or_404(permiso_id)
    if not _rh_puede_ver(p, uid, rol) or p.estado == 'ANULADO':
        return "No autorizado", 403
    claves = []
    try:
        err = _rh_subir_docs(p, request.files.getlist('documentos'), claves, session.get('nombre') or '')
        if err:
            raise ValueError(err)
        db.session.commit()
        flash('✅ Documento adjuntado.' if claves else 'No elegiste ningún archivo.')
    except ValueError as e:
        db.session.rollback()
        _borrar_de_s3(claves)
        flash(f'⛔ {e}', 'error')
    except Exception:
        db.session.rollback()
        _borrar_de_s3(claves)
        app.logger.exception("Personal: no se pudo subir el documento")
        flash('⛔ No se pudo subir el documento. Inténtalo de nuevo.', 'error')
    return redirect(url_for('rh_permiso_detalle', permiso_id=p.id))


def _rh_enviar_doc(d):
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=d.s3_key)
    except Exception as e:
        return f"<h3>No se pudo recuperar el documento</h3><p>{html.escape(str(e))}</p>", 404
    ext = d.s3_key.rsplit('.', 1)[-1].lower()
    resp = send_file(io.BytesIO(obj['Body'].read()), mimetype=RH_EXT_DOC.get(ext, 'application/octet-stream'),
                     as_attachment=request.args.get('download') == '1', download_name=d.nombre or f'documento.{ext}')
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Cache-Control'] = 'private, max-age=300'
    return resp


@app.route('/personal/permisos/documento/<int:doc_id>')
@_ruta_rh()
def rh_permiso_doc_ver(doc_id):
    d = RhPermisoDoc.query.get_or_404(doc_id)
    if not _rh_puede_ver(d.permiso, session.get('user_id'), session.get('role')):
        return "No autorizado", 403
    return _rh_enviar_doc(d)


@app.route('/personal/permisos/<int:permiso_id>/papeleta')
@_ruta_rh()
def rh_permiso_papeleta(permiso_id):
    """Papeleta de permiso para imprimir o guardar en PDF (con las firmas)."""
    p = RhPermiso.query.get_or_404(permiso_id)
    if not _rh_puede_ver(p, session.get('user_id'), session.get('role')):
        return "No autorizado", 403
    return render_template('rh_papeleta.html', p=p, info=TIPOS_PERMISO.get(p.tipo, {}), turno=_rh_turno(p.trabajador)[1],
                           area=p.area, txt_fechas=_rh_txt_fechas(p), ahora=hora_peru())


# =============================================== CONTABILIDAD ===============================================
def _rh_datos_mes(ini, fin, area_id=None):
    """Permisos del mes (vivos) recortados al mes: por trabajador y el detalle."""
    q = RhPermiso.query.filter(RhPermiso.estado.in_(ESTADOS_VIVOS_RH), RhPermiso.fecha_desde <= fin, RhPermiso.fecha_hasta >= ini)
    if area_id:
        q = q.filter(RhPermiso.rh_area_id == area_id)
    filas, por_t = [], {}
    for p in q.order_by(RhPermiso.fecha_desde).all():
        desg = _rh_desglose(p.trabajador, p.modalidad, p.fecha_desde, p.fecha_hasta, p.hora_desde, p.hora_hasta, solo_mes=(ini, fin))
        dias, horas = _rh_totales(desg)
        clave = p.tratamiento if p.estado == 'APROBADO' else 'PENDIENTE'
        filas.append({'p': p, 'dias': dias, 'horas': horas, 'clave': clave, 'desg': desg})
        t = por_t.setdefault(p.trabajador_id, {'t': p.trabajador, 'area': p.area,
                                                'tot': {k: {'dias': 0, 'horas': 0} for k in list(TRATAMIENTOS_RH) + ['PENDIENTE']},
                                                'n': 0, 'n_pend': 0, 'comision_dias': 0, 'comision_horas': 0})
        t['tot'][clave]['dias'] += dias
        t['tot'][clave]['horas'] += horas
        t['n'] += 1
        t['n_pend'] += 1 if clave == 'PENDIENTE' else 0
        if p.tipo == 'COMISION':
            t['comision_dias'] += dias
            t['comision_horas'] += horas
    resumen = sorted(por_t.values(), key=lambda r: (int(r['t'].codigo_marcador) if (r['t'].codigo_marcador or '').isdigit() else 9999, r['t'].nombre))
    return filas, resumen


@app.route('/personal/contabilidad')
@_ruta_rh(rrhh=True)
def rh_contabilidad():
    ini, fin, mes = _rh_mes(request.args.get('mes'))
    area_id = request.args.get('area', type=int)
    filas, resumen = _rh_datos_mes(ini, fin, area_id)
    if request.args.get('excel') == '1':
        return _rh_excel_mes(ini, fin, mes, filas, resumen)
    tot = {k: {'dias': sum(r['tot'][k]['dias'] for r in resumen), 'horas': sum(r['tot'][k]['horas'] for r in resumen)}
           for k in list(TRATAMIENTOS_RH) + ['PENDIENTE']}
    previo = (ini - timedelta(days=1)).strftime('%Y-%m')
    siguiente = (fin + timedelta(days=1)).strftime('%Y-%m')
    return render_template('rh_contabilidad.html', filas=filas, resumen=resumen, tot=tot, mes=mes, ini=ini, fin=fin,
                           mes_txt=f"{MESES_RH[ini.month - 1].capitalize()} {ini.year}", previo=previo, siguiente=siguiente,
                           areas=RhArea.query.order_by(RhArea.orden, RhArea.nombre).all(), area_id=area_id, dias_sem=DIAS_RH, seccion='contabilidad')


def _rh_excel_mes(ini, fin, mes, filas, resumen):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = 'Resumen por trabajador'
    cab = Font(bold=True, color='FFFFFF')
    fondo = PatternFill('solid', fgColor='0B3D91')
    ws.append([f"Permisos y faltas justificadas · {MESES_RH[ini.month - 1].capitalize()} {ini.year} · generado {hora_peru().strftime('%d/%m/%Y %H:%M')}"])
    ws['A1'].font = Font(bold=True, size=13)
    ws.append([])
    enc = ['Código', 'Trabajador', 'Área', 'Turno', 'Días con goce', 'Días SIN goce (descontar)', 'Horas SIN goce (descontar)',
           'Días a cuenta de vacaciones', 'Días compensa horas', 'Horas compensa', 'Días en comisión (trabajo fuera)', 'Permisos sin decidir']
    ws.append(enc)
    for c in ws[3]:
        c.font, c.fill, c.alignment = cab, fondo, Alignment(wrap_text=True, vertical='center')
    for r in resumen:
        t, tt = r['t'], r['tot']
        ws.append([t.codigo_marcador or '', t.nombre, r['area'].nombre if r['area'] else '', _rh_turno(t)[1]['nombre'],
                   tt['CON_GOCE']['dias'], tt['SIN_GOCE']['dias'], round(tt['SIN_GOCE']['horas'], 2), tt['A_CUENTA_VAC']['dias'],
                   tt['COMPENSA']['dias'], round(tt['COMPENSA']['horas'], 2), r['comision_dias'], r['n_pend']])
    for col, ancho in zip('ABCDEFGHIJKL', (9, 36, 16, 26, 12, 16, 16, 16, 14, 12, 16, 14)):
        ws.column_dimensions[col].width = ancho
    ws.row_dimensions[3].height = 45
    ws2 = wb.create_sheet('Detalle')
    enc2 = ['N° permiso', 'Código', 'Trabajador', 'Área', 'Tipo', 'Modalidad', 'Desde', 'Hasta', 'Hora desde', 'Hora hasta',
            'Días (en el mes)', 'Horas (en el mes)', 'Estado', 'Tratamiento', 'Motivo', 'Lugar', 'Aprobó jefe', 'Validó', 'Comentario Contabilidad', 'Documentos']
    ws2.append(enc2)
    for c in ws2[1]:
        c.font, c.fill = cab, fondo
    for fi in filas:
        p = fi['p']
        ws2.append([p.numero, p.trabajador.codigo_marcador or '', p.trabajador.nombre, p.area.nombre if p.area else '',
                    TIPOS_PERMISO.get(p.tipo, {}).get('nombre', p.tipo), 'Por horas' if p.modalidad == 'HORAS' else 'Días',
                    p.fecha_desde, p.fecha_hasta, p.hora_desde or '', p.hora_hasta or '', fi['dias'], fi['horas'],
                    ESTADOS_PERMISO[p.estado]['nombre'], TRATAMIENTOS_RH.get(p.tratamiento, {}).get('nombre', '') if p.estado == 'APROBADO' else '',
                    p.motivo or '', p.lugar or '', p.jefe_resuelto_por or '', p.rrhh_resuelto_por or '', p.rrhh_comentario or '', len(p.docs)])
    for row in ws2.iter_rows(min_row=2, min_col=7, max_col=8):
        for c in row:
            c.number_format = 'DD/MM/YYYY'
    for col, ancho in zip('ABCDEFGHIJKLMNOPQRST', (15, 8, 32, 14, 30, 10, 11, 11, 9, 9, 10, 10, 18, 18, 40, 24, 22, 22, 30, 10)):
        ws2.column_dimensions[col].width = ancho
    ws2.freeze_panes = 'A2'
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    registrar_log(f"Exportó Excel de permisos de {mes}", 'bi-file-earmark-excel', 'text-success')
    db.session.commit()
    return send_file(buf, as_attachment=True, download_name=f"permisos_{mes}.xlsx",
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# =============================================== TRABAJADORES (lista única) ===============================================
@app.route('/personal/trabajadores')
@_ruta_rh(rrhh=True)
def rh_trabajadores():
    _asegurar_insumos()
    trab = InsumoTrabajador.query.order_by(InsumoTrabajador.activo.desc(), InsumoTrabajador.nombre).all()
    trab.sort(key=lambda t: (not t.activo, int(t.codigo_marcador) if (t.codigo_marcador or '').isdigit() else 99999, t.nombre))
    usuarios = User.query.filter(or_(User.desactivado.is_(None), User.desactivado.is_(False)), User.role.notin_(ROLES_SIN_PERSONAL)) \
        .order_by(User.nombre_completo).all()
    areas = RhArea.query.order_by(RhArea.orden, RhArea.nombre).all()
    return render_template('rh_trabajadores.html', trabajadores=trab, usuarios=usuarios, usuarios_por_id={u.id: u for u in usuarios},
                           areas=areas, areas_por_id={a.id: a for a in areas}, turnos=TURNOS_RH,
                           areas_gasto=InsumoArea.query.filter_by(activo=True).order_by(InsumoArea.nombre).all(),
                           pin_tipo=_pin_tipo, seccion='trabajadores')


@app.route('/personal/trabajadores/guardar', methods=['POST'])
@_ruta_rh(rrhh=True, como_json=True)
def rh_trabajador_guardar():
    f = request.form
    tid = f.get('id', type=int)
    if f.get('accion') == 'toggle':
        t = InsumoTrabajador.query.get_or_404(tid)
        t.activo = not t.activo
        registrar_log(f"{'Activó' if t.activo else 'Desactivó'} al trabajador {t.nombre}", 'bi-person', 'text-info')
        db.session.commit()
        return {'status': 'success', 'activo': t.activo}
    nombre = ' '.join((f.get('nombre') or '').split()).title()[:150]
    if len(nombre) < 3:
        return {'status': 'error', 'msg': 'Escribe el nombre del trabajador.'}
    cod = re.sub(r'\D', '', f.get('codigo_marcador') or '')[:10] or None
    if cod and InsumoTrabajador.query.filter(InsumoTrabajador.codigo_marcador == cod, InsumoTrabajador.id != (tid or 0)).first():
        return {'status': 'error', 'msg': f'El código del marcador {cod} ya lo tiene otro trabajador.'}
    dni = re.sub(r'\s', '', f.get('dni') or '')[:15] or None
    if dni and InsumoTrabajador.query.filter(InsumoTrabajador.dni == dni, InsumoTrabajador.id != (tid or 0)).first():
        return {'status': 'error', 'msg': f'El DNI {dni} ya lo tiene otro trabajador.'}
    user_id = f.get('user_id', type=int) or None
    if user_id and InsumoTrabajador.query.filter(InsumoTrabajador.user_id == user_id, InsumoTrabajador.id != (tid or 0)).first():
        return {'status': 'error', 'msg': 'Ese usuario del sistema ya está vinculado a otro trabajador.'}
    fecha_ingreso = None
    if f.get('fecha_ingreso'):
        try:
            fecha_ingreso = datetime.strptime(f.get('fecha_ingreso'), '%Y-%m-%d').date()
        except ValueError:
            return {'status': 'error', 'msg': 'La fecha de ingreso no es válida.'}
    t = InsumoTrabajador.query.get_or_404(tid) if tid else InsumoTrabajador(activo=True, empresa='AMBAS')
    t.nombre = nombre
    t.codigo_marcador, t.dni, t.fecha_ingreso, t.user_id = cod, dni, fecha_ingreso, user_id
    if dni and not t.codigo:
        t.codigo = dni                  # Insumos usa "codigo" (DNI o código interno) y de ahí sale el PIN por defecto
    t.cargo = ' '.join((f.get('cargo') or '').split())[:100] or None
    t.celular = re.sub(r'[^\d+ ]', '', f.get('celular') or '')[:20] or None
    t.turno = f.get('turno') if f.get('turno') in TURNOS_RH else None
    a = RhArea.query.get(f.get('rh_area_id', type=int) or 0)
    t.rh_area_id = a.id if a else None
    ag = InsumoArea.query.get(f.get('area_id', type=int) or 0)
    t.area_id = ag.id if ag else None
    empresa = (f.get('empresa') or 'AMBAS').upper()
    t.empresa = empresa if empresa in ('ANCLAJES', 'IMPORTBOLTS', 'AMBAS') else 'AMBAS'
    t.es_jefe = f.get('es_jefe') == '1'
    if f.get('pin_quitar') == '1':
        _poner_pin(t, '')
    elif (f.get('pin') or '').strip():
        err = _poner_pin(t, f.get('pin'))
        if err:
            return {'status': 'error', 'msg': err}
    if not tid:
        db.session.add(t)
    registrar_log(f"{'Editó' if tid else 'Creó'} al trabajador {nombre}", 'bi-person-vcard', 'text-primary')
    db.session.commit()
    return {'status': 'success'}


def _rh_buscar_coincidencia(nombre, codigo, existentes):
    """Trabajador ya creado que parece ser el mismo: por código del marcador, nombre igual o nombre + primer apellido."""
    for t in existentes:
        if t.codigo_marcador == codigo:
            return t, 'mismo código'
    n = _rh_norm(nombre)
    iguales = [t for t in existentes if _rh_norm(t.nombre) == n]
    if len(iguales) == 1:
        return iguales[0], 'mismo nombre'
    pal = n.split()
    if len(pal) >= 2:
        par = set(pal[:2])
        cand = [t for t in existentes if par <= set(_rh_norm(t.nombre).split())]
        if len(cand) == 1:
            return cand[0], 'nombre parecido'
        # el ya creado tiene menos nombres ("Jorge Gonzales" ⊂ "Jorge Alfredo Gonzales Sanchez")
        cand = [t for t in existentes if len(_rh_norm(t.nombre).split()) >= 2 and set(_rh_norm(t.nombre).split()) <= set(pal)]
        if len(cand) == 1:
            return cand[0], 'nombre parecido'
    return None, ''


@app.route('/personal/trabajadores/cargar-marcador', methods=['GET', 'POST'])
@_ruta_rh(rrhh=True)
def rh_trabajadores_cargar():
    """Carga los 44 trabajadores del marcador (código, área y turno). Primero muestra qué va a hacer con cada uno."""
    _asegurar_insumos()
    existentes = InsumoTrabajador.query.all()
    areas = {_rh_norm(a.nombre): a for a in RhArea.query.all()}
    filas = []
    for cod, nombre, area, turno in PERSONAL_MARCADOR_RH:
        t, como = _rh_buscar_coincidencia(nombre, cod, [x for x in existentes if not x.codigo_marcador or x.codigo_marcador == cod])
        filas.append({'cod': cod, 'nombre': nombre, 'area': area, 'turno': turno, 't': t, 'como': como})
    if request.method == 'POST':
        f = request.form
        creados = vinculados = 0
        usados = set()
        for fi in filas:
            eleccion = f.get(f"c_{fi['cod']}", 'nuevo')
            if eleccion == 'no' or InsumoTrabajador.query.filter(InsumoTrabajador.codigo_marcador == fi['cod']).first():
                continue                                  # ya cargado (o no se quiere cargar)
            t = InsumoTrabajador.query.get(int(eleccion)) if eleccion.isdigit() else None
            if t and (t.id in usados or t.codigo_marcador):
                continue                                  # ese trabajador ya se vinculó con otro código: no se pisa
            if not t:
                t = InsumoTrabajador(nombre=fi['nombre'].title()[:150], activo=True, empresa='AMBAS')
                db.session.add(t)
                creados += 1
            else:
                vinculados += 1
            a = areas.get(_rh_norm(fi['area']))
            db.session.flush()
            usados.add(t.id)
            t.codigo_marcador = fi['cod']
            t.rh_area_id = t.rh_area_id or (a.id if a else None)
            t.turno = t.turno or fi['turno']
        registrar_log(f"Cargó los trabajadores del marcador: {creados} nuevos, {vinculados} vinculados", 'bi-people', 'text-primary')
        db.session.commit()
        flash(f'✅ Listo: {creados} trabajador(es) nuevo(s) y {vinculados} vinculado(s) con los que ya existían. Revisa su DNI y fecha de ingreso.')
        return redirect(url_for('rh_trabajadores'))
    return render_template('rh_trabajadores_cargar.html', filas=filas, existentes=sorted(existentes, key=lambda x: x.nombre),
                           turnos=TURNOS_RH, seccion='trabajadores')


# =============================================== ÁREAS Y JEFES ===============================================
@app.route('/personal/areas', methods=['GET', 'POST'])
@_ruta_rh(rrhh=True)
def rh_areas():
    if request.method == 'POST':
        f = request.form
        if f.get('accion') == 'nueva':
            nombre = ' '.join((f.get('nombre') or '').split())[:80]
            if len(nombre) < 2:
                flash('⛔ Escribe el nombre del área.', 'error')
            elif RhArea.query.filter(func.lower(RhArea.nombre) == nombre.lower()).first():
                flash('⛔ Esa área ya existe.', 'error')
            else:
                db.session.add(RhArea(nombre=nombre, orden=(db.session.query(func.max(RhArea.orden)).scalar() or 0) + 1, activo=True))
                registrar_log(f"Creó el área de personal {nombre}", 'bi-diagram-3', 'text-primary')
                db.session.commit()
                flash('✅ Área creada.')
            return redirect(url_for('rh_areas'))
        cambios = 0
        for a in RhArea.query.all():
            j, s = f.get(f'jefe_{a.id}', type=int) or None, f.get(f'sup_{a.id}', type=int) or None
            if s == j:
                s = None
            if (a.jefe_user_id, a.suplente_user_id) != (j, s):
                a.jefe_user_id, a.suplente_user_id = j, s
                cambios += 1
            a.activo = f.get(f'activo_{a.id}') == '1'
        registrar_log(f"Cambió los jefes de {cambios} área(s) de personal", 'bi-diagram-3', 'text-primary')
        db.session.commit()
        flash('✅ Jefes guardados. Los permisos que ya esperan al jefe los podrá aprobar el nuevo jefe de su área.')
        return redirect(url_for('rh_areas'))
    areas = RhArea.query.order_by(RhArea.orden, RhArea.nombre).all()
    n_por_area = dict(db.session.query(InsumoTrabajador.rh_area_id, func.count(InsumoTrabajador.id))
                      .filter(InsumoTrabajador.activo.is_(True)).group_by(InsumoTrabajador.rh_area_id).all())
    usuarios = User.query.filter(or_(User.desactivado.is_(None), User.desactivado.is_(False)), User.role.notin_(ROLES_SIN_PERSONAL)) \
        .order_by(User.nombre_completo).all()
    return render_template('rh_areas.html', areas=areas, usuarios=usuarios, n_por_area=n_por_area, seccion='areas',
                           portal_url=url_for('rh_portal', _external=True))


@app.route('/personal/portal-qr.png')
@_ruta_rh()
def rh_portal_qr():
    """QR del portal de permisos (para pegarlo en el comedor o en el reloj marcador)."""
    img = qrcode.make(url_for('rh_portal', _external=True))
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png', download_name='qr_portal_permisos.png')


# =============================================== PORTAL DEL TRABAJADOR (sin usuario) ===============================================
def _rh_portal_trabajador():
    d = session.get('rh_portal') or {}
    try:
        cuando = datetime.fromisoformat(d.get('h'))
    except (TypeError, ValueError):
        return None
    if hora_peru() - cuando > timedelta(minutes=RH_PORTAL_MINUTOS):
        session.pop('rh_portal', None)
        return None
    t = InsumoTrabajador.query.get(d.get('id'))
    if not t or not t.activo:
        session.pop('rh_portal', None)
        return None
    session['rh_portal'] = {'id': t.id, 'h': hora_peru().isoformat()}
    return t


def _rh_portal_render(t, modo, **extra):
    permisos = RhPermiso.query.filter(RhPermiso.trabajador_id == t.id).order_by(RhPermiso.creado_en.desc()).limit(25).all() if t else []
    tipos = {k: v for k, v in TIPOS_PERMISO.items()}
    return render_template('rh_portal.html', t=t, modo=modo, permisos=permisos, tipos=tipos, hoy=hora_peru().date(),
                           turno=_rh_turno(t)[1] if t else None, area=_rh_area_de(t) if t else None,
                           atras=RH_PORTAL_ATRAS_DIAS, minutos=RH_PORTAL_MINUTOS, **extra)


@app.route('/permisos')
def rh_portal():
    if not _asegurar_rh():
        return "El portal no está disponible en este momento. Vuelve a intentar en un momento.", 503
    t = _rh_portal_trabajador()
    modo = 'nuevo' if t and request.args.get('nuevo') == '1' else ('inicio' if t else 'entrar')
    return _rh_portal_render(t, modo, form={})


@app.route('/permisos/entrar', methods=['POST'])
def rh_portal_entrar():
    if not _asegurar_rh():
        return redirect(url_for('rh_portal'))
    ahora = hora_peru()
    try:
        bloqueo = datetime.fromisoformat(session.get('rh_pb') or '')
    except (TypeError, ValueError):
        bloqueo = None
    if bloqueo and bloqueo > ahora:
        flash(f'Demasiados intentos. Espera hasta las {bloqueo.strftime("%H:%M")}.', 'error')
        return redirect(url_for('rh_portal'))
    ident = re.sub(r'\s', '', request.form.get('codigo') or '')[:15]
    pin = re.sub(r'\D', '', request.form.get('pin') or '')[:4]
    t = None
    if ident:
        t = (InsumoTrabajador.query.filter(InsumoTrabajador.activo.is_(True), InsumoTrabajador.codigo_marcador == ident).first() or
             InsumoTrabajador.query.filter(InsumoTrabajador.activo.is_(True), or_(InsumoTrabajador.dni == ident, InsumoTrabajador.codigo == ident)).first())
    if t and t.pin_bloqueo_hasta and t.pin_bloqueo_hasta > ahora:
        flash(f'Tu PIN está bloqueado por intentos fallidos hasta las {t.pin_bloqueo_hasta.strftime("%H:%M")}.', 'error')
        return redirect(url_for('rh_portal'))
    if t and not _pin_tipo(t):
        flash('Todavía no tienes PIN. Pídelo a Contabilidad / RRHH.', 'error')
        return redirect(url_for('rh_portal'))
    if not t or not _pin_correcto(t, pin):
        fallos = (session.get('rh_pf') or 0) + 1
        session['rh_pf'] = fallos
        if fallos >= 10:
            session['rh_pb'], session['rh_pf'] = (ahora + timedelta(minutes=PIN_BLOQUEO_MIN)).isoformat(), 0
        if t:
            t.pin_fallos = (t.pin_fallos or 0) + 1
            if t.pin_fallos >= PIN_MAX_FALLOS:
                t.pin_fallos, t.pin_bloqueo_hasta = 0, ahora + timedelta(minutes=PIN_BLOQUEO_MIN)
            db.session.commit()
        flash('Código o PIN incorrecto.', 'error')
        return redirect(url_for('rh_portal'))
    t.pin_fallos, t.pin_bloqueo_hasta = 0, None
    db.session.commit()
    session.pop('rh_pf', None)
    session['rh_portal'] = {'id': t.id, 'h': ahora.isoformat()}
    return redirect(url_for('rh_portal'))


@app.route('/permisos/salir')
def rh_portal_salir():
    session.pop('rh_portal', None)
    return redirect(url_for('rh_portal'))


@app.route('/permisos/solicitar', methods=['POST'])
def rh_portal_solicitar():
    if not _asegurar_rh():
        return redirect(url_for('rh_portal'))
    t = _rh_portal_trabajador()
    if not t:
        flash('Tu sesión del portal se cerró. Vuelve a poner tu código y PIN.', 'error')
        return redirect(url_for('rh_portal'))
    datos, err = _rh_leer_form(request.form, t, RH_PORTAL_ATRAS_DIAS)
    if not err:
        p, err = _rh_crear_permiso(datos, t, 'PORTAL', None, t.nombre, archivos=request.files.getlist('documentos'))
    if err:
        flash(err, 'error')
        return _rh_portal_render(t, 'nuevo', form=request.form)
    flash(f'Listo: tu permiso {p.numero} fue enviado. {"Lo verá tu jefe." if p.estado == "PENDIENTE_JEFE" else "Lo verá Contabilidad."}')
    return redirect(url_for('rh_portal'))


@app.route('/permisos/<int:permiso_id>/anular', methods=['POST'])
def rh_portal_anular(permiso_id):
    t = _rh_portal_trabajador()
    p = RhPermiso.query.get_or_404(permiso_id)
    if not t or p.trabajador_id != t.id:
        return redirect(url_for('rh_portal'))
    if p.estado != 'PENDIENTE_JEFE':
        flash('Ese permiso ya fue revisado: para anularlo habla con tu jefe o con Contabilidad.', 'error')
        return redirect(url_for('rh_portal'))
    p.estado, p.anulado_por, p.anulado_fecha, p.anulado_motivo = 'ANULADO', t.nombre[:150], hora_peru(), 'Lo anuló el trabajador desde el portal.'
    _rh_evento(p, 'ANULADO', 'Lo anuló el trabajador desde el portal.', t.nombre)
    db.session.commit()
    flash(f'{p.numero} anulado.')
    return redirect(url_for('rh_portal'))


@app.route('/permisos/documento/<int:doc_id>')
def rh_portal_doc(doc_id):
    t = _rh_portal_trabajador()
    d = RhPermisoDoc.query.get_or_404(doc_id)
    if not t or d.permiso.trabajador_id != t.id:
        return redirect(url_for('rh_portal'))
    return _rh_enviar_doc(d)
