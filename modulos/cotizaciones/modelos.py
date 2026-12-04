"""Modelos (tablas) de COTIZACIONES RÁPIDAS (v41): cada vendedor arma, guarda y ordena sus propias cotizaciones, sin
revisión de Gerencia y sin pasar a Picking. Se importan al final de models.py: "from models import X" sigue funcionando
igual. Ver MAPA.md ("## Cotizaciones").

Son tablas PROPIAS (no usan Order / OrderDetail): el módulo antiguo de Nueva Venta, el Picking y los dashboards de
toneladas no se tocan. Los clientes, contactos y productos son los mismos de siempre.
Los nombres de las columnas son los mismos que en Order / OrderDetail para que el formulario y el PDF funcionen igual.
NADA se borra: una cotización se ANULA (y se puede restaurar) y un contacto se DESACTIVA (y se puede reactivar)."""
import json
from models import db, hora_peru

__all__ = ['Cotizacion', 'CotizacionItem', 'CotizacionKitComp', 'CotizacionEvento', 'CotizacionDoc', 'CotContactoBaja', 'CotConfig']


class Cotizacion(db.Model):
    """Cabecera. Número correlativo ÚNICO de la empresa por año (COT-2026-0001), se asigna al guardar por primera vez.
    Estados (v41.6): COTIZADA → APROBADA (el cliente aceptó) → VENTA (con OC, factura o voucher), o PERDIDA / ANULADA. (Borrador y Enviada → Cotizada.)
    El vendedor los cambia libremente (todo queda en el historial). Si se corrige una cotización que ya no es borrador,
    sube su revisión: COT-2026-0001-R1."""
    __tablename__ = 'cotizacion'
    # v41.7: el correlativo es propio de cada empresa emisora (Anclajes / Import Bolts)
    __table_args__ = (db.UniqueConstraint('empresa', 'anio', 'correlativo', name='uq_cot_empresa_anio_corr'),
                      db.UniqueConstraint('empresa', 'numero', name='uq_cot_empresa_numero'))
    id = db.Column(db.Integer, primary_key=True)
    empresa = db.Column(db.String(15), nullable=False, default='ANCLAJES', index=True)   # v41.7: quién emite (ANCLAJES / IMPORTBOLTS)
    numero = db.Column(db.String(20), nullable=False, index=True)           # COT-2026-0001 (único dentro de su empresa)
    anio = db.Column(db.Integer, nullable=False)
    correlativo = db.Column(db.Integer, nullable=False)
    revision = db.Column(db.Integer, default=0)                             # 0 = original; 1 = R1...
    fecha = db.Column(db.DateTime, default=hora_peru, index=True)           # fecha de la cotización (sale en el PDF)
    estado = db.Column(db.String(15), nullable=False, default='COTIZADA', index=True)

    cliente_id = db.Column(db.Integer, db.ForeignKey('client.id'), nullable=False, index=True)
    vendedor_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)

    # A quién se le cotiza (copia de los datos del contacto en ese momento: el PDF no cambia si luego editan el contacto)
    contacto_id = db.Column(db.Integer, nullable=True)                      # client_contact.id (referencia, no FK)
    atencion = db.Column(db.String(150))
    contacto_telefono = db.Column(db.String(30))
    contacto_area = db.Column(db.String(150))
    contacto_correo = db.Column(db.String(150))

    orden_compra = db.Column(db.String(50))                                 # N° de OC del cliente (texto)
    origen_inventario = db.Column(db.String(20), default='ANCLAJES')

    # Montos (el servidor los recalcula: no se confía en el navegador)
    moneda = db.Column(db.String(5), default='USD')
    tipo_cambio = db.Column(db.Float, default=1.0)
    subtotal = db.Column(db.Float, default=0.0)                             # valor de venta NETO (ya con descuento)
    igv = db.Column(db.Float, default=0.0)
    total = db.Column(db.Float, default=0.0)
    descuento_tipo = db.Column(db.String(10), default='MONTO')
    descuento_valor = db.Column(db.Float, default=0.0)
    descuento_total = db.Column(db.Float, default=0.0)

    # Condiciones comerciales y entrega
    condicion_pago = db.Column(db.String(50))
    validez_oferta = db.Column(db.String(50))
    fecha_vence = db.Column(db.Date, nullable=True)                         # fecha + días de validez
    observacion = db.Column(db.Text)
    agencia = db.Column(db.String(150))
    control_calidad = db.Column(db.String(2), default='NO')
    penalidad = db.Column(db.String(2), default='NO')
    tipo_entrega = db.Column(db.String(20))
    direccion_envio = db.Column(db.String(250))
    fecha_entrega = db.Column(db.Date, nullable=True)
    dias_habiles_entrega = db.Column(db.Integer, nullable=True)             # 0 = inmediata; vacío = a coordinar

    # Último cambio de estado
    estado_fecha = db.Column(db.DateTime, nullable=True)
    estado_por = db.Column(db.String(150))
    estado_previo = db.Column(db.String(15))                                # para RESTAURAR una anulada
    motivo_categoria = db.Column(db.String(100))                            # PERDIDA / ANULADA
    motivo_detalle = db.Column(db.String(300))
    fecha_aprobada = db.Column(db.DateTime, nullable=True)
    fecha_venta = db.Column(db.DateTime, nullable=True)

    duplicada_de_id = db.Column(db.Integer, nullable=True)                  # si nació con "Duplicar"
    alerta_stock = db.Column(db.String(10))                                 # v41.1: OK / COMPLETA / FALTA (foto al guardar, informativo)
    campos_extra = db.Column(db.Text)                                       # v41.2: JSON [{id, etiqueta, tipo, valor, pdf, seccion}] (copia al guardar)
    creado_en = db.Column(db.DateTime, default=hora_peru)
    actualizado_en = db.Column(db.DateTime, default=hora_peru, onupdate=hora_peru)

    cliente = db.relationship('Client')
    vendedor = db.relationship('User', foreign_keys=[vendedor_id])
    items = db.relationship('CotizacionItem', backref='cotizacion', order_by='CotizacionItem.orden',
                            cascade='all, delete-orphan')
    eventos = db.relationship('CotizacionEvento', backref='cotizacion', order_by='CotizacionEvento.id',
                              cascade='all, delete-orphan')
    docs = db.relationship('CotizacionDoc', backref='cotizacion', order_by='CotizacionDoc.id',
                           cascade='all, delete-orphan')

    @property
    def numero_visual(self):
        return f"{self.numero}-R{self.revision}" if self.revision else self.numero

    @property
    def details(self):
        """Mismo nombre que Order.details (el formulario y el PDF lo usan igual)."""
        return self.items

    @property
    def subtotal_bruto(self):
        return round((self.subtotal or 0) + (self.descuento_total or 0), 2)

    @property
    def extras(self):
        """Campos adicionales (configurables por Gerencia) con su valor al guardar."""
        try:
            return json.loads(self.campos_extra) if self.campos_extra else []
        except ValueError:
            return []

    @property
    def docs_vigentes(self):
        return [d for d in self.docs if d.vigente]

    @property
    def oc_vigente(self):
        """Último archivo de OC adjuntado que sigue vigente (los reemplazados quedan en el historial)."""
        vigentes = [d for d in self.docs if d.tipo == 'OC' and d.vigente]
        return vigentes[-1] if vigentes else None


class CotizacionItem(db.Model):
    """Ítem. PRODUCTO (Anclajes o Import Bolts), FABRICACION (servicio) o GLB (armado / kit).
    Guarda una copia del código, la descripción y la U.M. para que el PDF no cambie si luego editan el producto."""
    __tablename__ = 'cotizacion_item'
    id = db.Column(db.Integer, primary_key=True)
    cotizacion_id = db.Column(db.Integer, db.ForeignKey('cotizacion.id'), nullable=False, index=True)
    orden = db.Column(db.Integer, default=0)
    item_type = db.Column(db.String(20), default='PRODUCTO')                # PRODUCTO / FABRICACION / GLB / LIBRE (v41.4)
    origen_inventario = db.Column(db.String(20), default='ANCLAJES')
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=True)
    product_id_importbolts = db.Column(db.Integer, db.ForeignKey('product_importbolts.id'), nullable=True)

    sku = db.Column(db.String(50))
    descripcion = db.Column(db.String(600))
    um = db.Column(db.String(10), default='UND')
    nombre_personalizado = db.Column(db.Text)                               # descripción (servicios y armados)
    nombre_personalizado_titulo = db.Column(db.String(200))                 # parte en NEGRITA (servicios y armados)

    cantidad = db.Column(db.Integer, nullable=False, default=1)
    precio_aplicado = db.Column(db.Float, nullable=False, default=0.0)      # precio final, en la moneda de la cotización
    precio_catalogo_sistema = db.Column(db.Float, default=0.0)              # precio del sistema en ese momento (misma moneda)
    precio_base = db.Column(db.Float, default=0.0)                          # precio del catálogo en USD (base del formulario)
    tipo_precio_usado = db.Column(db.String(50))
    subtotal = db.Column(db.Float, nullable=False, default=0.0)
    desc_tipo = db.Column(db.String(10), default='')
    desc_valor = db.Column(db.Float, default=0.0)
    desc_label = db.Column(db.String(100), default='')
    stock_origen = db.Column(db.Integer, nullable=True)                     # v41.1: stock en su empresa al cotizar
    stock_otro = db.Column(db.Integer, nullable=True)                       # v41.1: stock en la otra empresa al cotizar (None = no existe)

    product = db.relationship('Product')
    product_importbolts = db.relationship('ProductImportBolts')
    kit_components = db.relationship('CotizacionKitComp', backref='item', order_by='CotizacionKitComp.id',
                                     cascade='all, delete-orphan')

    @property
    def producto(self):
        """El producto real según el inventario de origen (Anclajes o Import Bolts)."""
        return self.product_importbolts if self.origen_inventario == 'IMPORTBOLTS' else self.product


class CotizacionKitComp(db.Model):
    """Componentes de un armado (GLB). Siempre del inventario de Anclajes, como en Nueva Venta."""
    __tablename__ = 'cotizacion_kit_comp'
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('cotizacion_item.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=True)
    nombre = db.Column(db.String(500))
    cantidad_requerida = db.Column(db.Integer, nullable=False, default=1)

    product = db.relationship('Product')


class CotizacionEvento(db.Model):
    """Historial: quién hizo qué y cuándo (creada, editada con la copia anterior, estados, OC, PDF, notas)."""
    __tablename__ = 'cotizacion_evento'
    id = db.Column(db.Integer, primary_key=True)
    cotizacion_id = db.Column(db.Integer, db.ForeignKey('cotizacion.id'), nullable=False, index=True)
    fecha = db.Column(db.DateTime, default=hora_peru)
    user_id = db.Column(db.Integer, nullable=True)
    usuario = db.Column(db.String(150))
    accion = db.Column(db.String(20), nullable=False)
    detalle = db.Column(db.String(500))
    # v41.3: cambios de estado ordenados (para el reporte de Gerencia "Movimientos de estado")
    tipo_mov = db.Column(db.String(15), index=True)        # AVANCE / RETROCESO / PERDIDA / REAPERTURA / ANULACION / RESTAURACION
    estado_desde = db.Column(db.String(15))
    estado_hacia = db.Column(db.String(15))
    motivo_categoria = db.Column(db.String(100))
    datos = db.Column(db.Text)                                              # JSON: copia de la versión anterior al editar


class CotizacionDoc(db.Model):
    """Archivos de la cotización: OC del cliente, factura o voucher de pago (v41.6). Nunca se borran: si se quita uno queda NO vigente."""
    __tablename__ = 'cotizacion_doc'
    id = db.Column(db.Integer, primary_key=True)
    cotizacion_id = db.Column(db.Integer, db.ForeignKey('cotizacion.id'), nullable=False, index=True)
    tipo = db.Column(db.String(10), default='OC')           # OC / FACTURA / VOUCHER (v41.6)
    numero = db.Column(db.String(60))                       # v41.6: N° de OC, de factura o de operación
    s3_key = db.Column(db.String(300), nullable=False)
    nombre = db.Column(db.String(200))
    content_type = db.Column(db.String(80))
    bytes = db.Column(db.Integer, default=0)
    vigente = db.Column(db.Boolean, default=True)
    subido_por = db.Column(db.String(150))
    fecha = db.Column(db.DateTime, default=hora_peru)


class CotContactoBaja(db.Model):
    """Contactos de clientes DESACTIVADOS desde Cotizaciones (en vez de borrarlos). Tabla aparte para no tocar
    client_contact: si inactivo=False el contacto se reactivó (la fila queda como historial)."""
    __tablename__ = 'cot_contacto_baja'
    id = db.Column(db.Integer, primary_key=True)
    contacto_id = db.Column(db.Integer, nullable=False, unique=True, index=True)
    inactivo = db.Column(db.Boolean, default=True)
    fecha = db.Column(db.DateTime, default=hora_peru)
    por = db.Column(db.String(150))


class CotConfig(db.Model):
    """v41.2 · Configuración del módulo que edita Gerencia (clave → JSON): listas de condiciones de pago, validez, motivos,
    campos adicionales del formulario y días del semáforo de stock."""
    __tablename__ = 'cot_config'
    id = db.Column(db.Integer, primary_key=True)
    clave = db.Column(db.String(40), unique=True, nullable=False)
    valor = db.Column(db.Text)
    actualizado_por = db.Column(db.String(150))
    actualizado_en = db.Column(db.DateTime, default=hora_peru)
