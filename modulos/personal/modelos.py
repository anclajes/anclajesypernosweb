"""Modelos (tablas) de PERSONAL: áreas con su jefe aprobador y TICKETS DE PERMISO (faltas, salidas temprano, comisiones...).
Se importan al final de models.py: "from models import X" sigue funcionando igual. Ver MAPA.md ("## Personal y permisos").

La lista de trabajadores es UNA SOLA para todo el sistema: la tabla insumo_trabajador (InsumoTrabajador). Este módulo le
agrega sus datos de personal (código del marcador, DNI, fecha de ingreso, turno, área de planilla, usuario del sistema),
así que quien se crea en Personal sale también en la tableta de insumos, y al revés."""
from models import db, hora_peru

__all__ = ['RhArea', 'RhPermiso', 'RhPermisoEvento', 'RhPermisoDoc']


class RhArea(db.Model):
    """Área de planilla (la misma que el departamento del marcador ZKBio Time) con su jefe que aprueba y un suplente."""
    __tablename__ = 'rh_area'
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False, unique=True)
    jefe_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    suplente_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    orden = db.Column(db.Integer, default=0)
    activo = db.Column(db.Boolean, default=True)
    creado_en = db.Column(db.DateTime, default=hora_peru)

    jefe = db.relationship('User', foreign_keys=[jefe_user_id])
    suplente = db.relationship('User', foreign_keys=[suplente_user_id])


class RhPermiso(db.Model):
    """Ticket de permiso. Flujo: PENDIENTE_JEFE → PENDIENTE_RRHH → APROBADO (con su tratamiento: con goce, sin goce...)
    o RECHAZADO / ANULADO. Las licencias con documento (descanso médico, maternidad, paternidad) saltan al jefe."""
    __tablename__ = 'rh_permiso'
    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(20), unique=True, nullable=False)          # PER-2026-0001
    anio = db.Column(db.Integer, nullable=False)
    correlativo = db.Column(db.Integer, nullable=False)
    trabajador_id = db.Column(db.Integer, db.ForeignKey('insumo_trabajador.id'), nullable=False, index=True)
    rh_area_id = db.Column(db.Integer, db.ForeignKey('rh_area.id'), nullable=True)   # área del trabajador al pedirlo
    tipo = db.Column(db.String(20), nullable=False)
    modalidad = db.Column(db.String(5), nullable=False, default='DIAS')      # DIAS (días completos) / HORAS (parte del día)
    fecha_desde = db.Column(db.Date, nullable=False, index=True)
    fecha_hasta = db.Column(db.Date, nullable=False, index=True)
    hora_desde = db.Column(db.String(5))                                     # 'HH:MM' (solo por horas)
    hora_hasta = db.Column(db.String(5))
    dias = db.Column(db.Float, default=0)                                    # días de trabajo que toca (según su turno)
    horas = db.Column(db.Float, default=0)                                   # horas de jornada que toca (según su turno)
    motivo = db.Column(db.Text)
    lugar = db.Column(db.String(200))                                        # comisión de servicio: cliente / obra / dirección
    es_regularizacion = db.Column(db.Boolean, default=False)                 # se registró después de que pasó
    estado = db.Column(db.String(20), nullable=False, default='PENDIENTE_JEFE', index=True)
    origen = db.Column(db.String(10), default='USUARIO')                     # PORTAL / USUARIO / JEFE / RRHH
    registrado_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    registrado_por_nombre = db.Column(db.String(150))
    jefe_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)   # quién debe aprobar (vacío = Gerencia)
    jefe_resuelto_por = db.Column(db.String(150))
    jefe_fecha = db.Column(db.DateTime)
    jefe_comentario = db.Column(db.String(300))
    rrhh_resuelto_por = db.Column(db.String(150))
    rrhh_fecha = db.Column(db.DateTime)
    rrhh_comentario = db.Column(db.String(300))
    tratamiento_sugerido = db.Column(db.String(20))
    tratamiento = db.Column(db.String(20))                                   # CON_GOCE / SIN_GOCE / A_CUENTA_VAC / COMPENSA
    anulado_por = db.Column(db.String(150))
    anulado_fecha = db.Column(db.DateTime)
    anulado_motivo = db.Column(db.String(300))
    creado_en = db.Column(db.DateTime, default=hora_peru, index=True)
    actualizado_en = db.Column(db.DateTime, default=hora_peru, onupdate=hora_peru)

    trabajador = db.relationship('InsumoTrabajador')
    area = db.relationship('RhArea')
    jefe = db.relationship('User', foreign_keys=[jefe_user_id])
    eventos = db.relationship('RhPermisoEvento', backref='permiso', order_by='RhPermisoEvento.id', cascade='all, delete-orphan')
    docs = db.relationship('RhPermisoDoc', backref='permiso', order_by='RhPermisoDoc.id', cascade='all, delete-orphan')


class RhPermisoEvento(db.Model):
    """Historial del ticket: quién hizo qué y cuándo."""
    __tablename__ = 'rh_permiso_evento'
    id = db.Column(db.Integer, primary_key=True)
    permiso_id = db.Column(db.Integer, db.ForeignKey('rh_permiso.id'), nullable=False, index=True)
    fecha = db.Column(db.DateTime, default=hora_peru)
    usuario = db.Column(db.String(150))
    accion = db.Column(db.String(30))          # CREADO / APROBADO_JEFE / RECHAZADO_JEFE / VALIDADO / RECHAZADO_RRHH / TRATAMIENTO / DOCUMENTO / ANULADO
    detalle = db.Column(db.String(500))


class RhPermisoDoc(db.Model):
    """Documento de sustento (certificado médico, constancia, foto...) en S3."""
    __tablename__ = 'rh_permiso_doc'
    id = db.Column(db.Integer, primary_key=True)
    permiso_id = db.Column(db.Integer, db.ForeignKey('rh_permiso.id'), nullable=False, index=True)
    s3_key = db.Column(db.String(300), nullable=False)
    nombre = db.Column(db.String(200))
    bytes = db.Column(db.Integer)
    subido_por = db.Column(db.String(150))
    fecha = db.Column(db.DateTime, default=hora_peru)
