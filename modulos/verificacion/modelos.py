"""Modelos (tablas) de VERIFICACIÓN POR BULTO (v43). Se importan al final de models.py: "from models import X" sigue
funcionando igual. Ver MAPA.md ("## Verificación por bulto").

Es un conteo DIRECTO (no ciego) para revisar un almacén abierto (paletas y bultos sueltos, p. ej. ALMACÉN 2): quien
verifica ve lo que dice el sistema en Anclajes y en Import Bolts mientras cuenta, y cada bulto verificado lleva una
ETIQUETA adhesiva con un número único (V-00001) para no perder la marca.
NO cambia el stock: es un registro de lo que hay y dónde. Las diferencias se ven en el Resumen por producto y las
corrige Gerencia con las herramientas de siempre. Nada se borra: un bulto mal registrado se ANULA (con motivo)."""
import json
from models import db, hora_peru

__all__ = ['VerifCampana', 'VerifBulto', 'VerifFoto', 'VerifDoc', 'VerifImportacion', 'VerifCambio', 'VerifHoja', 'VerifFotoHuella']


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
    periodo_id = db.Column(db.Integer, db.ForeignKey('periodo_auditoria.id'), nullable=True)   # v43.2: a dónde van sus conteos

    creado_por = db.relationship('User', foreign_keys=[creado_por_id])
    cerrado_por = db.relationship('User', foreign_keys=[cerrado_por_id])
    periodo = db.relationship('PeriodoAuditoria')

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
    ref_bulto = db.Column(db.String(100))                                 # PALETA: solo el N° ("7"); SUELTO: texto libre
    # v43.12: la paleta separada en datos (antes todo iba en ref_bulto: "#2 #3(sellado)")
    lote_con = db.Column(db.String(60))          # otras paletas contadas JUNTO con esta (lote): "8" o "8,9"
    estado_paleta = db.Column(db.String(12))     # SELLADA / ABIERTA / FONDO
    nota_paleta = db.Column(db.String(200))      # "ambos salieron de la fila B"
    ubicacion = db.Column(db.String(200))                                 # texto libre: "ALMACEN 2 - fila B"

    # --- packing list (opcional) ---
    packing_ref = db.Column(db.String(150))                               # texto libre si no hay PDF ("OC 2026-00037")
    packing_doc_id = db.Column(db.Integer, db.ForeignKey('verif_doc.id'), nullable=True, index=True)   # v43.1: PDF del packing list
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
    es_importacion = db.Column(db.Boolean, nullable=True)                 # v43.6: el bulto es material de importación
    # v43.2: conteo de Revisión de Conteos (RegistroAuditoria) al que se envió este bulto (sumado con los del mismo producto)
    registro_auditoria_id = db.Column(db.Integer, db.ForeignKey('registro_auditoria.id'), nullable=True, index=True)

    campana = db.relationship('VerifCampana', backref=db.backref('bultos', lazy='dynamic'))
    verificado_por = db.relationship('User', foreign_keys=[verificado_por_id])
    editado_por = db.relationship('User', foreign_keys=[editado_por_id])
    anulado_por = db.relationship('User', foreign_keys=[anulado_por_id])
    product = db.relationship('Product')
    product_importbolts = db.relationship('ProductImportBolts')
    packing_doc = db.relationship('VerifDoc', foreign_keys=[packing_doc_id])
    registro_auditoria = db.relationship('RegistroAuditoria')

    # ---------------- v43.12 · paleta ----------------
    @property
    def paletas(self):
        """N° de las paletas físicas de este bulto: ['7'] o, si es un lote contado junto, ['7', '8']."""
        if self.tipo != 'PALETA' or not (self.ref_bulto or '').strip():
            return []
        res = [self.ref_bulto.strip().upper()]
        for x in (self.lote_con or '').split(','):
            x = x.strip().upper()
            if x and x not in res:
                res.append(x)
        return res

    @property
    def es_lote(self):
        return len(self.paletas) > 1

    @property
    def paleta_txt(self):
        """'#7', '#7 + #8' (lote) o la referencia del suelto."""
        if self.tipo != 'PALETA':
            return (self.ref_bulto or '').strip()
        if not self.paletas:
            return (self.ref_bulto or '').strip()
        return ' + '.join('#' + p for p in self.paletas)

    @property
    def paleta_tag(self):
        """v43.17 · La llegada del packing para distinguir la #15 de una importación de la #15 de otra: '28-10'."""
        return self.packing_doc.etiqueta_corta if self.packing_doc else ''

    @property
    def paleta_ref(self):
        """'#15 (28-10)', '#2 + #3 (02-09)'; sin packing: '#15'."""
        t = self.paleta_txt
        return f"{t} ({self.paleta_tag})" if t and self.tipo == 'PALETA' and self.paleta_tag else t

    @property
    def lugar_txt(self):
        """'PALETA #7 (28-10)', 'PALETA #7 + #8 (28-10) (LOTE)', 'SUELTO junto a la puerta'."""
        if self.tipo == 'PALETA':
            return ('PALETA ' + self.paleta_ref + (' (LOTE)' if self.es_lote else '')).strip()
        return ('SUELTO ' + (self.ref_bulto or '')).strip()

    @property
    def estado_paleta_txt(self):
        return {'SELLADA': 'sellada', 'ABIERTA': 'abierta', 'FONDO': 'fondo / restos'}.get(self.estado_paleta or '', '')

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
    def packing_txt(self):
        """Cómo se nombra su packing list: el nombre del PDF relacionado y/o la referencia escrita."""
        partes = []
        if self.packing_doc_id and self.packing_doc:
            partes.append(self.packing_doc.titulo or self.packing_doc.nombre or '')
        if self.packing_ref and self.packing_ref not in partes:
            partes.append(self.packing_ref)
        return ' · '.join(p for p in partes if p)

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
    """Packing lists (PDF, Excel o imagen) adjuntados a la verificación (opcional). Cada uno con un NOMBRE para saber cuál es
    (p. ej. "PL Hebei julio · OC 2026-00037"); cada bulto puede relacionarse con uno (VerifBulto.packing_doc_id)."""
    __tablename__ = 'verif_doc'
    id = db.Column(db.Integer, primary_key=True)
    campana_id = db.Column(db.Integer, db.ForeignKey('verif_campana.id'), nullable=False, index=True)
    titulo = db.Column(db.String(150))                                    # v43.1: nombre que le pone el usuario
    nombre = db.Column(db.String(200))                                    # nombre del archivo
    s3_key = db.Column(db.String(500), nullable=False)
    mime = db.Column(db.String(100))
    subido_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha = db.Column(db.DateTime, default=hora_peru)
    activo = db.Column(db.Boolean, default=True, nullable=False)
    # v43.10: datos de la importación, para verlos rápido en el inventario
    proveedor = db.Column(db.String(200))
    fecha_llegada = db.Column(db.Date)
    numero_importacion = db.Column(db.String(50))

    campana = db.relationship('VerifCampana', backref=db.backref('docs', order_by='VerifDoc.id'))
    subido_por = db.relationship('User')

    @property
    def ext(self):
        return self.s3_key.rsplit('.', 1)[-1].lower() if self.s3_key and '.' in self.s3_key else ''

    @property
    def etiqueta_corta(self):
        """v43.17 · Para distinguir paletas con el mismo N° de distintas importaciones: '28-10' (llegada), si no 'Nº30',
        si no 'PL12'. Se muestra como '#15 (28-10)'."""
        if self.fecha_llegada:
            return self.fecha_llegada.strftime('%d-%m')
        if self.numero_importacion:
            return 'Nº' + self.numero_importacion
        return f'PL{self.id}'

    @property
    def info_corta(self):
        """'Imp. Nº 30 · HEBEI CHENGYI · llegó 28/10/2026' (para el título del enlace)."""
        partes = [('Imp. Nº ' + self.numero_importacion) if self.numero_importacion else None, self.proveedor,
                  ('llegó ' + self.fecha_llegada.strftime('%d/%m/%Y')) if self.fecha_llegada else None]
        return ' · '.join(p for p in partes if p) or (self.titulo or self.nombre or '')

    @property
    def nombre_descarga(self):
        """Nombre con el que se descarga: el que le pusieron + extensión."""
        base = ' '.join((self.titulo or self.nombre or 'packing list').replace('/', '-').replace('\\', '-').split())
        return f"{base}.{self.ext}" if self.ext and not base.lower().endswith('.' + self.ext) else base


class VerifImportacion(db.Model):
    """v43.6 · Productos marcados como IMPORTACIÓN (desde la verificación por bulto). Una fila = un producto de una empresa;
    en los inventarios sale la etiqueta IMPORTACIÓN. Quitar la marca = borrar la fila (queda en el log y en el historial
    del bulto). Tabla propia: no cambia las tablas de productos."""
    __tablename__ = 'verif_importacion'
    __table_args__ = (db.UniqueConstraint('empresa', 'product_id', name='uq_verif_importacion'),)
    id = db.Column(db.Integer, primary_key=True)
    empresa = db.Column(db.String(12), nullable=False)          # ANCLAJES / IMPORTBOLTS
    product_id = db.Column(db.Integer, nullable=False, index=True)   # product.id o product_importbolts.id según la empresa
    sku = db.Column(db.String(50))
    bulto_id = db.Column(db.Integer, nullable=True)             # desde qué bulto se marcó
    marcado_por_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    fecha = db.Column(db.DateTime, default=hora_peru)

    marcado_por = db.relationship('User')


class VerifCambio(db.Model):
    """v43.9 · Lo que se CAMBIÓ en el inventario desde la verificación ("Comparar y actualizar inventario"): un registro por
    dato (STOCK, UBICACION, FOTOS, IMPORTACION, PACKING) con cómo estaba y cómo quedó. Es el historial que se ve con el
    botón "Verificación" del producto en los inventarios."""
    __tablename__ = 'verif_cambio'
    id = db.Column(db.Integer, primary_key=True)
    empresa = db.Column(db.String(12), nullable=False, index=True)
    product_id = db.Column(db.Integer, nullable=False, index=True)
    sku = db.Column(db.String(50))
    campana_id = db.Column(db.Integer, db.ForeignKey('verif_campana.id'), nullable=True)
    registro_auditoria_id = db.Column(db.Integer, nullable=True)
    campo = db.Column(db.String(20), nullable=False)        # STOCK / UBICACION / FOTOS / IMPORTACION / PACKING
    antes = db.Column(db.Text)
    despues = db.Column(db.Text)
    detalle = db.Column(db.Text)
    bultos = db.Column(db.String(300))                      # "V-00001, V-00004"
    usuario_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    usuario = db.Column(db.String(150))
    fecha = db.Column(db.DateTime, default=hora_peru, index=True)

    campana = db.relationship('VerifCampana')


class VerifFotoHuella(db.Model):
    """v48.1 · Huella (ETag de S3) de una foto: la del bulto y su copia en la galería del producto tienen la misma, y así se
    sabe cuáles ya pasaron y no se repiten. '' = el archivo ya no existe."""
    __tablename__ = 'verif_foto_huella'
    s3_key = db.Column(db.String(500), primary_key=True)
    huella = db.Column(db.String(80), index=True)


class VerifHoja(db.Model):
    """v43.12 · Hoja A4 (tarjeta de existencia) impresa por paleta. 'firma' resume lo que llevaba la hoja: si los bultos
    de la paleta cambian (otra medida, otra cantidad, lote...), la firma ya no coincide y se avisa "reimprimir"."""
    __tablename__ = 'verif_hoja'
    id = db.Column(db.Integer, primary_key=True)
    campana_id = db.Column(db.Integer, db.ForeignKey('verif_campana.id'), nullable=False, index=True)
    paleta = db.Column(db.String(20), nullable=False)
    firma = db.Column(db.String(64))
    veces = db.Column(db.Integer, default=0)
    impresa_en = db.Column(db.DateTime)
    impresa_por = db.Column(db.String(150))
    __table_args__ = (db.UniqueConstraint('campana_id', 'paleta', name='uq_verif_hoja_paleta'),)
