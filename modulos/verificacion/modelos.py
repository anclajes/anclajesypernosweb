"""Modelos (tablas) de VERIFICACIÓN POR BULTO (v43). Se importan al final de models.py: "from models import X" sigue
funcionando igual. Ver MAPA.md ("## Verificación por bulto").

Es un conteo DIRECTO (no ciego) para revisar un almacén abierto (paletas y bultos sueltos, p. ej. ALMACÉN 2): quien
verifica ve lo que dice el sistema en Anclajes y en Import Bolts mientras cuenta, y cada bulto verificado lleva una
ETIQUETA adhesiva con un número único (V-00001) para no perder la marca.
NO cambia el stock: es un registro de lo que hay y dónde. Las diferencias se ven en el Resumen por producto y las
corrige Gerencia con las herramientas de siempre. Nada se borra: un bulto mal registrado se ANULA (con motivo)."""
import json
from models import db, hora_peru

__all__ = ['VerifCampana', 'VerifBulto', 'VerifFoto', 'VerifDoc']


class VerifCampana(db.Model):
    """Una verificación (campaña): p. ej. "Almacén 2 · diciembre 2026". Agrupa los bultos verificados."""
    __tablename__ = 'verif_campana'
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False)
    almacen = db.Column(db.String(100), nullable=False, default='ALMACEN 2')   # ubicación principal (se propone en cada bulto)
    nota = db.Column(db.Text)
    estado = db.Column(db.String(10), nullable=False, default='ABIERTA', index=True)   # ABIERTA / CERRADA
    creado_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha_creacion = db.Column(db.DateTime, default=hora_peru)
    cerrado_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha_cierre = db.Column(db.DateTime, nullable=True)

    creado_por = db.relationship('User', foreign_keys=[creado_por_id])
    cerrado_por = db.relationship('User', foreign_keys=[cerrado_por_id])

    @property
    def abierta(self):
        return self.estado == 'ABIERTA'


class VerifBulto(db.Model):
    """Un bulto verificado = UN producto dentro de una paleta o un bulto suelto. Una paleta con 3 productos son 3 bultos
    (3 etiquetas) con la misma referencia de paleta. Su número de etiqueta es V-<id> (único y correlativo)."""
    __tablename__ = 'verif_bulto'
    id = db.Column(db.Integer, primary_key=True)
    campana_id = db.Column(db.Integer, db.ForeignKey('verif_campana.id'), nullable=False, index=True)

    # --- dónde está ---
    tipo = db.Column(db.String(10), nullable=False, default='PALETA')     # PALETA / SUELTO
    ref_bulto = db.Column(db.String(100))                                 # texto libre: "6#", "paleta azul junto al portón"
    ubicacion = db.Column(db.String(200))                                 # texto libre: "ALMACEN 2 - fila B"

    # --- packing list (opcional) ---
    packing_ref = db.Column(db.String(150))                               # "OC 2026-00037", "PL INSY20260423VC"...
    cantidad_packing = db.Column(db.Integer, nullable=True)               # lo que dice el packing para este bulto

    # --- qué producto (empresa = en qué inventario está registrado) ---
    empresa = db.Column(db.String(12), nullable=False, default='ANCLAJES', index=True)   # ANCLAJES / IMPORTBOLTS / NINGUNO
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=True, index=True)
    product_importbolts_id = db.Column(db.Integer, db.ForeignKey('product_importbolts.id'), nullable=True, index=True)
    sku = db.Column(db.String(50), index=True)
    descripcion = db.Column(db.String(500))                               # nombre del producto, o descripción libre si NINGUNO
    familia = db.Column(db.String(200))
    calidad = db.Column(db.String(200))

    # --- conteo ---
    num_cajas = db.Column(db.Integer, default=0)
    pzas_por_caja = db.Column(db.Integer, default=0)
    sueltas = db.Column(db.Integer, default=0)
    cantidad_total = db.Column(db.Integer, nullable=False, default=0)
    estado_fisico = db.Column(db.String(100))
    observaciones = db.Column(db.Text)

    # --- foto del sistema al verificar (informativo) ---
    stock_sistema = db.Column(db.Integer, nullable=True)                  # stock del producto en SU empresa
    stock_otra = db.Column(db.Integer, nullable=True)                     # mismo código en la otra empresa (None = no existe)
    ubicacion_sistema = db.Column(db.String(200))

    verificado_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha = db.Column(db.DateTime, default=hora_peru, index=True)
    editado_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha_edicion = db.Column(db.DateTime, nullable=True)

    impresiones = db.Column(db.Integer, default=0)
    ultima_impresion = db.Column(db.DateTime, nullable=True)

    anulado = db.Column(db.Boolean, default=False, nullable=False, index=True)
    anulado_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha_anulacion = db.Column(db.DateTime, nullable=True)
    motivo_anulacion = db.Column(db.Text)

    historial_json = db.Column(db.Text)                                   # [{fecha, usuario, accion, detalle}, ...]

    campana = db.relationship('VerifCampana', backref=db.backref('bultos', lazy='dynamic'))
    verificado_por = db.relationship('User', foreign_keys=[verificado_por_id])
    editado_por = db.relationship('User', foreign_keys=[editado_por_id])
    anulado_por = db.relationship('User', foreign_keys=[anulado_por_id])
    product = db.relationship('Product')
    product_importbolts = db.relationship('ProductImportBolts')

    @property
    def numero(self):
        return f"V-{self.id:05d}" if self.id else 'V-?????'

    @property
    def producto(self):
        if self.empresa == 'IMPORTBOLTS':
            return self.product_importbolts
        if self.empresa == 'ANCLAJES':
            return self.product
        return None

    @property
    def detalle_conteo(self):
        """'36 cj × 75 + 12 sueltas' (vacío si se contó solo el total)."""
        partes = []
        if self.num_cajas and self.pzas_por_caja:
            partes.append(f"{self.num_cajas:,} cj × {self.pzas_por_caja:,}")
        elif self.num_cajas:
            partes.append(f"{self.num_cajas:,} cj")
        if self.sueltas and partes:
            partes.append(f"+ {self.sueltas:,} sueltas")
        return ' '.join(partes)

    @property
    def dif_packing(self):
        if self.cantidad_packing is None:
            return None
        return (self.cantidad_total or 0) - self.cantidad_packing

    @property
    def reimprimir(self):
        """Se editó después de su última impresión: la etiqueta pegada tiene datos viejos."""
        return bool(self.impresiones and self.fecha_edicion and self.ultima_impresion
                    and self.fecha_edicion > self.ultima_impresion)

    @property
    def historial(self):
        try:
            return json.loads(self.historial_json or '[]')
        except (ValueError, TypeError):
            return []

    def anotar(self, usuario, accion, detalle=''):
        h = self.historial
        h.append({'fecha': hora_peru().strftime('%d/%m/%Y %H:%M'), 'usuario': usuario or '', 'accion': accion,
                  'detalle': detalle or ''})
        self.historial_json = json.dumps(h, ensure_ascii=False)


class VerifFoto(db.Model):
    """Fotos de un bulto verificado (opcionales, máx. 3)."""
    __tablename__ = 'verif_foto'
    id = db.Column(db.Integer, primary_key=True)
    bulto_id = db.Column(db.Integer, db.ForeignKey('verif_bulto.id'), nullable=False, index=True)
    s3_key = db.Column(db.String(500), nullable=False)
    subido_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha = db.Column(db.DateTime, default=hora_peru)

    bulto = db.relationship('VerifBulto', backref=db.backref('fotos', order_by='VerifFoto.id'))


class VerifDoc(db.Model):
    """Packing lists (PDF, Excel o imagen) adjuntados a la verificación, solo para consultarlos (opcional)."""
    __tablename__ = 'verif_doc'
    id = db.Column(db.Integer, primary_key=True)
    campana_id = db.Column(db.Integer, db.ForeignKey('verif_campana.id'), nullable=False, index=True)
    nombre = db.Column(db.String(200))
    s3_key = db.Column(db.String(500), nullable=False)
    mime = db.Column(db.String(100))
    subido_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha = db.Column(db.DateTime, default=hora_peru)
    activo = db.Column(db.Boolean, default=True, nullable=False)

    campana = db.relationship('VerifCampana', backref=db.backref('docs', order_by='VerifDoc.id'))
    subido_por = db.relationship('User')
