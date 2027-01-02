# MAPA DEL SISTEMA (Anclajes y Pernos Perú SAC / Import Bolts & Estructure SAC)

ERP en Flask + SQLAlchemy (Postgres en Render), archivos en S3, PDF con xhtml2pdf y Excel con openpyxl.
Se despliega con GitHub → Render (`Procfile`: `gunicorn app:app`). Las tablas y columnas nuevas se crean
solas al arrancar (`_agregar_columnas_si_faltan`): no hay que correr migraciones.

**Para trabajar con Claude:** abrir una conversación nueva por tema y empezar con
"lee MAPA.md". Así no hace falta arrastrar el historial de conversaciones anteriores.

## Estructura

```
app.py                 núcleo y módulos antiguos (todavía juntos) + carga de modulos/
models.py              modelos del núcleo + importa los modelos de cada módulo (al final)
modulos/
  insumos/             INSUMOS INTERNOS
    modelos.py           tablas: Insumo, InsumoStock, InsumoLote, InsumoSalidaLote, ingresos, salidas, movimientos, documentos...
    base.py              empresas, permisos (_ruta_insumos), tablas, LOTES PEPS (entrar/sacar/poner precio), migración a lotes
    inventario.py        inventario por empresa, importar Excel, maestro de insumos, proveedores de insumos
    movimientos.py       ingresos (factura / desde OC), salidas (PDF y firma), kardex valorizado, precio de un lote
    gasto_config.py      gasto por área, configuración, vaciar el módulo
    estadisticas.py      ficha de precios de un insumo (/insumos/ficha/<id>: lotes, históricos, gráfico por proveedor)
                         y ESTADÍSTICAS (/insumos/estadisticas: mejores precios, proveedores, más comprado / gastado / consumido, alertas)
    herramientas.py      HERRAMIENTAS (activos, v30/v42): clasificar consumo/activo, registro por unidad, préstamo/dotación, malograda, reparación, baja, constancia
    revertir.py          REVERTIR desde el Kardex de insumos (v31): ingresos, salidas, cargas Excel y "pasó a herramientas" (ver "## Insumos: revertir…")
    tableta.py           TABLETA DE ALMACÉN (v37): trabajadores piden insumos con su PIN; Almacén entrega (ver "## Tableta de almacén")
    pendientes.py        v39: SALIDAS PENDIENTES (entregar sin stock; se descuentan solas al ingresar) (ver "## Insumos: salidas pendientes")
  compras/             ÓRDENES DE COMPRA / SERVICIO y REQUERIMIENTOS
    modelos.py           tablas: OrdenCompra, OrdenCompraItem, entregas, eventos, documentos, proveedores,
                         cuentas, motivos, requerimientos, OCConfig
    base.py              roles (ROLES_OC_*), empresas, catálogos, tablas, permisos (_ruta_oc), numeración,
                         _leer_orden_form (validación e IGV), recepción (_oc_recepcion) y pagos
    ordenes.py           lista (con aprobación rápida), Excel, crear/editar (incluye cambiar de empresa),
                         detalle y flujo (enviar, aprobar, rechazar, anular, observación)
    reportes.py          REPORTES DE COMPRAS (/ordenes/reportes): tablero con Visión ejecutiva y Visión operativa, Excel
    lector_cotizaciones.py  LEE los PDF de cotizaciones de proveedores (datos, ítems, medidas, calidad, peso teórico). No toca la base (v46)
    comparador.py        COMPARATIVO DE COTIZACIONES (/ordenes/comparador): cuadro por ítem, Excel, PDF y paso a la OC (v46)
    mejores_precios.py   MEJORES PRECIOS (/ordenes/precios, también el menú "Mejores Precios"): por producto, por proveedor,
                         detalle, gráficos, ahorro potencial y Excel con gráficos (productos, insumos y servicios)
    en_camino.py         EN CAMINO (Gerencia, Logística y Almacén desde v35): en los inventarios de Anclajes, Import Bolts e Insumos, por producto,
                         lo que viene en OC aprobadas (en camino / llegó / por sumar / sumado hace X días) y la línea de tiempo
    entregas.py          llegadas totales/parciales, conformidad, pago y factura, cuentas bancarias,
                         cliente, ingresos pendientes al inventario e ingreso al Kardex
    uso_directo.py       USO DIRECTO (/ordenes/uso-directo): bienes que no van a ningún inventario (PC, muebles...):
                         registrar / corregir la entrega (a quién, dónde, serie y garantía) y el registro con Excel
    duplicados.py        POSIBLES ÓRDENES DUPLICADAS: en vivo en el formulario, aviso en detalle/lista, "No es duplicada", "Anular por duplicada"
    movilidad.py         PLANILLA POR GASTO DE MOVILIDAD por OC/OS (/ordenes/<id>/movilidad/nueva, /ordenes/movilidad):
                         crear/editar, firma en pantalla u hoja firmada, anular, PDF (pdf_movilidad.html) y lista del mes
    certificados.py      CERTIFICADOS POR SUBIR (/ordenes/certificados): importaciones sin certificado de calidad
                         (el certificado es opcional: nunca frena la conformidad ni el ingreso)
    pdf_proveedores_config.py   PDF de la orden, proveedores y contactos, buscador de productos, configuración
    vista_previa.py      v38: VISTA PREVIA de la orden SIN guardar (foto rápida / PDF / Excel) y EXCEL de una orden guardada
    requerimientos.py    requerimientos de compra (Inventario General o Insumos internos), seguimiento, novedades
    vaciar_menu.py       vaciar datos de órdenes (pruebas) y los números del menú
  kardex/              KARDEX (lo nuevo; el resto del Kardex sigue en app.py)
    modelos.py           tabla MovimientoEliminado (auditoría de movimientos eliminados)
    eliminar.py          ELIMINAR un movimiento registrado por error (Gerencia y Jefe de Almacén): revierte el stock, corrige
                         los saldos posteriores y guarda la copia en "Movimientos eliminados" (/kardex/eliminados)
    cambiar_empresa.py   v44: PASAR UN MOVIMIENTO A LA OTRA EMPRESA (se registró en la equivocada) (ver "## Kardex")
    revertir_oc.py       REVERTIR EL INGRESO AL KARDEX de una OC (v28): lo pide Almacén, lo confirma Logística (ver "## Kardex")
    maestro_familias.py  MAESTRO · FAMILIAS (v29): "Nueva familia" sola (Category + CategoryImportBolts, máx. 50 letras, sin
    maestro_codigos.py   v36: CAMBIAR CÓDIGO de un producto y ver DÓNDE QUEDA en el orden de su familia (ver "## Maestro: códigos y orden")
    novedades.py         v33: PRODUCTOS NUEVOS (Maestro, últimos N días, si ya llegaron) y ÚLTIMAS SALIDAS (Gerencia y Vendedores) (ver "## Novedades del inventario")
                         repetir ignorando mayúsc./espacios) y "Pasar a otra familia" de los productos marcados con los checks del
                         catálogo (misma selección en localStorage que "Imprimir códigos"; máx. 500): cambia MaestroProducto.familia,
                         Product.categoria y ProductImportBolts.categoria, con MaestroCambioLog campo 'familia' (lote FAM-...).
                         Global `maestro_familias_conteo()` (familias con cuántos productos; 0 = vacía). UI en admin_maestro.html.
                         v29.1: mientras se escribe busca familias PARECIDAS (JS famParecido: sin acentos/puntos, palabras
                         en común, errores de tipeo) y bloquea la igual; el servidor compara con `_familia_norm`. "Pasar a otra
                         familia" muestra la familia de ORIGEN (`admin_maestro_familia_origen`) y "De: X ➜ A: Y".
    venta_servicio.py    salida a MAESTRANZA / TRANSFORMACIÓN que sale como VENTA (cliente, OC del cliente opcional y
                         editable después) y su vínculo con las Órdenes de Servicio (desde el movimiento, el Kardex o la OS)
  avisos/              CAMPANA Y AVISOS
    modelos.py           Notificacion, NotificacionConfig, PushSuscripcion
    notificaciones.py    tipos de aviso, configuración por usuario, API de la campana, aprobación rápida
    push.py              aviso de Windows con la página cerrada (Web Push, /sw.js)
    agente.py            PROGRAMA DE AVISOS de Windows: llega con el navegador CERRADO del todo. Instalador .cmd por PC
                         (Campana → Configurar), el programa (PowerShell) pregunta cada minuto a /notificaciones/agente/api
                         con su clave (tabla aviso_agente, solo la huella). "Quitar" → el programa se desinstala solo.
                         Mientras funciona, el Web Push y la campana no repiten el aviso de Windows de ese usuario.
  personal/            v40 · PERSONAL Y TICKETS DE PERMISO (ver "## Personal y permisos")
    modelos.py           tablas: RhArea (área + jefe + suplente), RhPermiso, RhPermisoEvento, RhPermisoDoc
    base.py              turnos, tipos de permiso, flujo jefe → Contabilidad, portal del trabajador (/permisos), Contabilidad del mes,
                         lista única de trabajadores (insumo_trabajador) y áreas/jefes. Se carga AL FINAL de MODULOS_EN_ARCHIVOS.
  cotizaciones/        v41 · COTIZACIONES RÁPIDAS por vendedor (ver "## Cotizaciones")
    modelos.py           tablas: Cotizacion, CotizacionItem, CotizacionKitComp, CotizacionEvento, CotizacionDoc, CotContactoBaja
    base.py              lista / formulario / guardar / detalle / PDF / estados / OC del cliente / duplicar / notas / contactos
  verificacion/        v43 · VERIFICACIÓN POR BULTO (ver "## Verificación por bulto")
    modelos.py           tablas: VerifCampana, VerifBulto, VerifFoto, VerifDoc
    base.py              verificaciones, verificar un bulto (búsqueda y ficha del producto), detalle (QR), anular, fotos,
                         packing lists adjuntos, resumen por producto y Excel
    etiquetas.py         ETIQUETAS adhesivas A4 con QR (reportlab, medidas en mm): 8 / 4 / 10 por hoja
    no_conformes.py      v48: REPORTES DE MATERIAL NO CONFORME con fotos y PDF (solo Gerencia; tablas y rutas en el mismo archivo)
templates/             plantillas (todas en una carpeta; prefijos: oc_*, insumos_*, notificaciones, _campana...)
                       _en_camino.html: panel, botones por producto y ventana de "En camino" (inventarios de Anclajes,
                       Import Bolts, Insumos y el Inventario General con los dos: `script_varios([ec1, ec2])`)
                       _graficos.html: BASE COMÚN DE GRÁFICOS (ver "Gráficos" más abajo)
                       _mov_venta_servicio.html: bloque "Sale como VENTA" del Movimiento de Kardex (los 2 inventarios)
                       _kardex_venta.html: cómo se ve la venta tras servicio en los 2 Kardex y su ventana de edición
```

## Cómo se cargan los archivos de `modulos/`

- **Modelos** (`modulos/*/modelos.py`): son módulos normales de Python. `models.py` los importa al final,
  así que `from models import OrdenCompra` sigue funcionando igual en todo el sistema.
- **Rutas y funciones** (todos los demás `.py` de `modulos/`): **no se importan**. `app.py` los carga, en el orden de la
  lista `MODULOS_EN_ARCHIVOS` (cerca del final de `app.py`), dentro de su propio espacio. Es exactamente como si su
  código estuviera escrito ahí: usan directamente `app`, `db`, los modelos y las funciones de `app.py`
  (`hora_peru`, `registrar_log`, `_borrar_de_s3`...) y de los archivos cargados antes.
  - Los nombres de las rutas no cambiaron (`url_for('oc_detalle')`, `url_for('insumos_inventario')`...).
  - Si se agrega un archivo nuevo, hay que sumarlo a `MODULOS_EN_ARCHIVOS` en el orden correcto.
  - El editor (VS Code) puede marcar nombres "no definidos" en esos archivos: es normal (vienen de `app.py`).
  - Los errores en Render muestran el archivo y la línea real (por ejemplo `modulos/compras/entregas.py`, línea 120).

## Lo que sigue en `app.py` (líneas aproximadas)

| Líneas | Contenido |
|---|---|
| 1–650 | imports, configuración, S3, utilidades, auditoría (períodos, fotos) |
| 650–1690 | dashboards de inicio (admin, ventas) |
| 1690–3320 | control de acceso de usuarios, login, actividad de usuarios y alertas |
| 3320–5910 | búsqueda flexible, inventario Anclajes (CRUD, kardex, movimientos) |
| 5910–7420 | maestro de productos (Excel MAESTROV2) |
| 7420–9360 | kardex: documentos adjuntos, procesos por OC, consumo interno |
| 9360–9620 | picking (salidas de almacén) |
| 9620–10400 | inventario ImportBolts (CRUD, exportar, categorías) |
| 10400–11640 | rotación de stock |
| 11640–14260 | auditorías (auditor, fotos, panel admin, catálogos, motivos, estado físico, campos, períodos, correcciones) |
| 14260–14720 | reset de datos de prueba y backups |
| 14720–15610 | dashboards de ventas por toneladas y gráficos PDF |
| 15610– | carga de `modulos/` y arranque |

Próximos candidatos para separar (cuando se trabajen): inventario Anclajes/ImportBolts, auditorías, usuarios/actividad.

## Roles

admin (Gerencia), administracion, logistica, almacen, almacen_visor (solo lectura del Inventario General), vendedor, chofer,
rrhh (v40 · "Contabilidad / RRHH": solo ve Personal y permisos; `_rh_antes` lo devuelve a /personal/permisos si entra a otra cosa).
- Compras: ven `ROLES_OC_VEN` (admin, logistica, administracion); editan admin y logistica; aprueba solo admin.
- Mejores precios: solo `ROLES_OC_VEN` (admin, logistica, administracion). En camino: `ROLES_EN_CAMINO` = admin, logistica, almacen (v35); Almacén no ve el enlace a la ficha de la OC (no tiene `ver`), sí el PDF y los documentos.

## Importaciones

- Precio por pieza (USD/PCS, hasta 7 decimales) como la factura comercial; se guarda también el precio por 1000 piezas (derivado).
  Las órdenes antiguas (por 1000 piezas) ya tienen su precio por pieza en `precio_unitario`.
- Certificado de calidad: opcional. En importaciones queda "pendiente" (aviso en la orden y lista "Certificados por subir").
- Proveedor del exterior sin Tax ID: se guarda con un código temporal `SINTAXID001...` y se completa desde la orden
  ("Completar Tax ID"); se corrige también en sus órdenes.
- Requerimientos: los crean admin, logistica, almacen y almacen_visor; los atienden admin y logistica.
- Insumos: editan admin, almacen y logistica.

## Insumos: inventario General, salida de varias bolsas y Herramientas (v30)

- **Inventario General** = tercera "empresa" de Insumos (`EMPRESAS_INSUMOS['GENERAL']`, `EMPRESA_GENERAL`, logo `static/img/logo_general.png`):
  lo antiguo del almacén sin empresa ni precio conocidos. Mismo maestro, lotes PEPS y Kardex. Ingresos SOLO manuales o por Excel
  (`_empresa_bloqueo_ingreso`: nunca con OC; las pantallas de OC solo muestran `EMPRESAS_CON_OC`); proveedor, factura y precio opcionales
  (sin proveedor = `PROVEEDOR_DESCONOCIDO_INSUMOS`). Lo usan los mismos roles que editan Insumos (admin, almacen, logistica).
  Cuando queda en 0 se CIERRA (`insumos_general_cerrar`, `SystemConfig('insumos_general_cerrado')`): ya no acepta ingresos; solo Gerencia
  lo vuelve a abrir. Gasto por área tiene columna General.
- **Nueva salida sin elegir empresa** (`insumos_salida_form.html`): se busca el insumo (catálogo único con el stock de cada bolsa), cada
  línea elige "Sale de" (`empresa_linea[]`), con recomendación: General si tiene; si no, la empresa con más stock. Si no alcanza, botón
  para sacar el resto de otra bolsa (otra línea). `insumos_salida_guardar` crea UNA `InsumoSalida` por bolsa (su correlativo, costo y PDF),
  con la misma firma y el mismo `grupo` (columna nueva); el detalle muestra las "hermanas". Formularios viejos con `empresa=` siguen sirviendo.
  `grupo` = "SAL-AAMMDDHHMM-xxxxx" (máx. 20 letras: la columna es VARCHAR(20); v38.2 arregló el de 21 que hacía fallar estas salidas).
- **Herramientas (activos)** (`modulos/insumos/herramientas.py`, tablas `herramienta` y `herramienta_movimiento`, plantillas `herramientas_*.html`,
  pestaña "Herramientas" en `_insumos_nav.html`): cada unidad con código HER-00001, empresa (incl. General), valor, compra, vida útil
  (`herr_vida`), garantía, serie y su OC (docs por `herramientas_doc_oc`, que Almacén puede abrir).
  · Alta a mano (`herramientas_nueva`, N iguales con sus series) o `herramientas_desde_insumos`: saca del stock de insumos (PEPS, Kardex
    concepto `A_HERRAMIENTAS`, no es consumo) y crea una por unidad con el precio de su lote, proveedor, factura y `orden_compra_id` del
    ingreso. En el inventario de insumos, los de categoría HERRAMIENTAS tienen botón 🔨; al ingresar una compra con herramientas sale aviso.
  · Estados `HERR_ESTADOS`: DISPONIBLE → ASIGNADA (prestar con firma, `herramientas_asignar`) → devolver con condición (`herramientas_devolver`,
    opción a reparación) / EN_REPARACION (`herramientas_reparacion`) / BAJA_PEDIDA (`herramientas_baja`, motivo + detalle + foto) → DE_BAJA
    (`herramientas_baja_resolver`: aprueba o rechaza ROLES_HERR_BAJA = admin, logistica; ellos pueden darla de baja directo). Aviso HERR_BAJA.
  · Historial en `HerramientaMovimiento` (firma / foto en S3, `herramientas_archivo`). "Vaciar datos" de Insumos también borra herramientas.
  · v32: `_herr_compra_de_lote(lote)` = ingreso, factura, OC (también la de ingresos antiguos, buscada por `insumo_ingreso_id`) y documentos
    (del ingreso `InsumoDocumento` + de la OC). "Pasar desde insumos" muestra debajo de cada insumo de qué compra(s) sale (PEPS, precio, factura,
    OC, n° de documentos, aviso si va sin precio o si la unidad es CAJA/JGO = 1 herramienta). La ficha muestra el ingreso y sus documentos.
    `_poner_precio_lote` (base.py) también actualiza el movimiento A_HERRAMIENTAS y el `valor` de las herramientas de ese lote (si no tenían
    o seguían con el precio anterior; si se editó a mano no se toca).
- **v42 · DOS TIPOS DE HERRAMIENTA y control completo** (ya NO se decide por el texto de la categoría):
  · Columna `insumo.control`: `CONSUMO` (se gasta: salida normal, tableta) / `ACTIVO` (herramienta con código HER) / vacío = POR CLASIFICAR.
    Constantes en base.py: `CATEGORIA_HERR_CONSUMO` = "HERRAMIENTAS MENORES", `CATEGORIA_HERR_ACTIVO` = "EQUIPOS Y HERRAMIENTAS",
    `CATEGORIA_HERR_ANTIGUA` = "HERRAMIENTAS", `_control_por_categoria()` (valor por defecto al crear / cambiar de categoría), `es_herr_activo`.
    El modal del maestro (`_insumo_modal.html`) tiene "¿Cómo se controla?" (lo marca la categoría; se puede cambiar). Badge en Maestro e Inventario.
  · Migración única `_herr_migrar_v42` (SystemConfig `herr_v42_clasif`): crea las 2 categorías, pone CONSUMO a todo lo demás, ACTIVO a lo de
    "HERRAMIENTAS" que ya tenía fichas, y deja el resto POR CLASIFICAR. `herramientas_clasificar` (plantilla `herramientas_clasificar.html`):
    sugerencia automática por nombre (`HERR_PALABRAS_ACTIVO`), un clic guarda todo; cuando ya no queda nada en "HERRAMIENTAS" se desactiva en el catálogo.
  · "Por codificar" = `herramientas_desde_insumos` (solo control ACTIVO), ahora con marca, modelo y series por unidad. El ingreso de la OC NO
    codifica: `insumos_ingreso_guardar` solo avisa y las herramientas con código quedan en "Por codificar" (dentro de Insumos → Herramientas;
    cuentan en el número de la pestaña). `ingreso_id` en la URL solo resalta las de un ingreso. Una SALIDA de un insumo ACTIVO se rechaza
    (`_salida_insumos_crear`). La tableta muestra las herramientas menores (no las ACTIVO ni las por clasificar).
  · Entrega: `tipo_asignacion` PRESTAMO (a una persona, `devolver_hasta` opcional → "vencido") o DOTACION (persona o SOLO un área).
    Parcial `_herr_entrega_campos.html`. Desde "En uso" se puede "Pasar a otro" (movimiento TRASPASO). Varias a la vez con una firma:
    `herramientas_entregar_varias` / `herramientas_recibir_varias` (checkboxes en la lista).
  · Estado nuevo `MALOGRADA` (por evaluar): al devolverla malograda, o "Está malograda" desde almacén (`herramientas_malograda`); de ahí a
    reparación, "Está bien" (REVISADA) o baja. Reparación con taller (`reparacion_taller`, `fecha_reparacion`) y al volver costo y resultado
    (OK / SIN_ARREGLO → malograda); `herramienta_movimiento.costo/taller`; la ficha suma lo gastado en reparaciones.
  · Lista: KPIs En uso / Préstamos vencidos / Malogradas, filtro por área, `herr_avisos_nav` (bajas + por clasificar + vencidos en la pestaña).
  · `herramientas_constancia` (página sola para imprimir/PDF): constancia de cargo por trabajador o área, con compromisos y firmas.
- IDEA GUARDADA (no hecha, a pedido del usuario): "unidades de inventario" en el carrito de la OC (no sale en la OC: 3 CAJAS → entran 18 UND,
  precio por unidad convertido; copia la cantidad por defecto; Almacén corrige al ingresar si llega incompleta con nota; recordar la
  equivalencia por insumo). Primero insumos y herramientas. Por ahora Logística pone siempre unidades finales.

## Insumos: salidas pendientes (v39, modulos/insumos/pendientes.py)
- Caso: el material ya llegó (la OC espera factura / falta registrar el ingreso) y se entrega, pero en el sistema no hay stock.
  En "Nueva salida" la línea que no alcanza queda en amarillo ("⏳ Faltan X…") y al registrar pide confirmar "Entregar sin stock"
  (`permitir_pendiente=1`; sin eso el servidor avisa como antes). La tableta YA NO frena: muestra el stock por empresa
  (Anclajes / Import Bolts siempre, General si tiene) y deja pedir lo agotado; la entrega rápida del globito manda `permitir_pendiente`.
- `_salida_insumos_crear`: por línea `disc` = lo que hay en la bolsa elegida (se descuenta con PEPS como siempre) y `pend` = el resto →
  InsumoSalidaDetalle.cantidad_pendiente (sin Kardex ni costo), `pendiente_empresa` = la empresa de la OC en camino con ese insumo
  (`_oc_en_camino_insumos`: OC aprobada/recibida/conforme, destino INSUMOS, sin ingresar) o GENERAL = "la primera bolsa que ingrese";
  `pendiente_oc_id`, `pendiente_nota` (historial). cantidad_despachada = lo DESCONTADO; lo entregado = despachada + pendiente +
  lo regularizado en otra bolsa (`_entregado_det`, es lo que sale en el PDF y en el detalle).
- `_regularizar_pendientes(insumo_id, empresa, fecha, ref)`: lo llama `insumos_ingreso_guardar` (manual y desde OC) por cada insumo
  ingresado, antes del commit. Primero las que esperan ESA bolsa, luego las de GENERAL; la más antigua primero. Misma bolsa que la
  salida → se completa la misma línea (mismo N° de consumo, `_recalcular_salida`). Otra bolsa → salida nueva en esa bolsa con
  `regulariza_detalle_id` y el mismo `grupo`. Movimiento CONSUMO "(pendiente)" con fecha = la mayor entre el ingreso y la entrega.
  La carga Excel (conteo) NO descuenta pendientes (el conteo ya refleja lo usado): ahí se cancelan a mano.
- Página `insumos_salidas_pendientes` (chip "Salidas pendientes" en la barra de Insumos): qué se debe, a quién, OC en camino, stock de hoy.
  Admin/Logística/Almacén: cambiar la bolsa o "Descontar ya" si ya hay stock (`insumos_pendiente_bolsa`) y "Cancelar pendiente" con motivo
  (`insumos_pendiente_cancelar`). Anular la salida = su pendiente deja de contar. Anular el ingreso que la regularizó se bloquea
  (ya salió parte del lote): primero se anula la salida.
- v39.1: `registrar_log` (app.py) corta el texto a 255 letras (antes un texto largo hacía fallar el guardado entero: pasó al
  ingresar una OC que descontaba 4 pendientes). En el ingreso, "Almacén donde se guarda" es obligatorio si el catálogo tiene almacenes.
- v39.3: Kardex de insumos, en cada CONSUMO: de dónde salió (TABLETA · pedido N° / registrada en almacén / regulariza un pendiente),
  quién pidió, quién aprobó y entregó (`pedidos_k` = `_pedidos_de_salidas`, que lee InsumoPedido.salida_ids), y "Ver PDF"
  (`insumos_salida_pdf?ver=1`, en el navegador) / "Descargar". El detalle y el PDF de la salida también dicen el pedido de la tableta
  (template global `insumos_pedido_de_salida`).

## Tableta de almacén (v37, modulos/insumos/tableta.py)

- Usuario con rol **'tableta'** ("Tableta de almacén" en Usuarios): al ingresar va a `/tableta`; `session.permanent` (cookie 400 días,
  `PERMANENT_SESSION_LIFETIME`), NO se cierra por inactividad (`_control_sesion` en app.py lo salta) y `_restringir_tableta` solo le deja
  `RUTAS_TABLETA`. Gerencia lo puede cerrar a distancia como a cualquiera (sesion_version).
- `insumos_tableta.html` (página sola, sin base.html, todo grande): ¿quién eres? (tarjetas con iniciales, buscador y letras) → PIN de 4
  (teclado) → materiales (categorías, buscador, Disponible/Agotado; sin las herramientas CON CÓDIGO, v42) → cantidades con +/−, motivo y área → enviar.
  v37.2: la tableta solo dice "Ingresa tu clave" (no menciona el DNI). Atajos arriba de las categorías: ⭐ "Lo que siempre pides"
  (lo que más sacó ese trabajador en 120 días) y 🔥 "Más pedidos" (`_insumos_frecuentes`: salidas + pedidos de 60 días); al buscar se busca en todo.
  v37.4 FIRMA: paso "Firma aquí con tu dedo" (static/js/firma.js) antes de enviar; Insumos → Configuración → pestaña Tableta:
  Obligatoria / Opcional / No pedir (SystemConfig 'insumos_tableta_firma', `_firma_tableta`). Se guarda en S3 (`InsumoPedido.firma_s3_key`)
  y al entregar se COPIA a cada salida (`_pedido_marcar_entregado`) → sale en el PDF. El globito y "Pedidos tableta" dan el PDF de la salida.
  Sin tocar 90 s vuelve al inicio. API: `tableta_datos`, `tableta_entrar` (PIN; 5 fallos = bloqueo 10 min), `tableta_pedido`
  (session['tab_t'] vale 10 min), `tableta_cancelar`, `tableta_salir`.
- PIN (`InsumoTrabajador.pin_hash`, `pin_fallos`, `pin_bloqueo_hasta`): si no tiene uno propio, los 4 primeros dígitos de su DNI/código
  (`_pin_por_defecto`). Se pone/quita en Insumos → Configuración → Trabajadores (columna "PIN tableta").
- `InsumoPedido` / `InsumoPedidoItem` (PENDIENTE / ENTREGADO / RECHAZADO / CANCELADO): NO descuentan stock.
- Almacén / Logística / Gerencia: globito abajo a la izquierda (`_pedidos_tableta_widget.html`, en base.html; consulta cada 30 s, sin
  sonido). "Entregar" (`insumos_pedido_entregar`) arma un MultiDict y llama a `_salida_insumos_crear` (movimientos.py: el núcleo de la
  Nueva salida, sacado de `insumos_salida_guardar`) con el inventario recomendado por línea (`_bolsa_para`: General si alcanza, si no la
  empresa con más stock que alcance). "Revisar" = `insumos_salida_nueva?pedido=` con todo cargado (pedido_id oculto → al guardar queda
  ENTREGADO, `_pedido_marcar_entregado`). "Rechazar" con motivo. Lista: `insumos_pedidos` (chip "Pedidos tableta" en el menú de Insumos).

## Compras: vista previa, Excel y stock al duplicar (v38, modulos/compras/vista_previa.py)
- Formulario de la orden → "Vista previa del PDF" / "Excel": arma la orden EN MEMORIA con lo escrito (`_oc_desde_form` usa
  `_leer_orden_form`, que solo lee) → NO guarda nada y NO gasta número. Ruta POST `oc_vista_previa` (formato_vista = html | pdf | xlsx).
  html = la misma plantilla pdf_orden_compra.html vista en el navegador (`vista_html=True`: se dibuja como hoja A4; en el celular se
  achica para que entre de ancho) dentro de un modal; "Abrir PDF real" = xhtml2pdf igual que oc_pdf. Si faltan datos, igual se arma y
  muestra arriba "Al guardar te pedirá corregir: …".
- NÚMERO: orden nueva sin guardar → N° AAAA-00000 + franja azul "VISTA PREVIA … el N° se asigna al guardar" (`vista_previa` en la
  plantilla). Editando → su número real (si cambia de empresa: 00000, porque al guardar toma el siguiente de la otra). Al guardar
  se toma el correlativo como siempre (`_siguiente_numero_oc`), así la vista previa nunca deja huecos.
- Excel de una orden guardada: GET `oc_excel` (/ordenes/<id>/excel, permiso 'docs' como el PDF), botón "Excel" en el detalle y en
  el menú 📎 de documentos. `_oc_excel_bytes(o, empresa, firma, banner)` = mismo contenido del PDF (logo, RUC/tipo/N°, proveedor,
  ítems, totales/detracción, condiciones, términos, horario, firma si está aprobada), A4 vertical ajustado a 1 hoja de ancho.
  Importación: columnas QUANTITY / KGS/1000PCS / TOTAL KGS / USD/PCS / AMOUNT/USD y condiciones de pago con %.
- DUPLICAR / EDITAR: `_stock_actual_items` (ordenes.py, desde `_orden_a_previo`) pone en cada ítem el stock de HOY
  (insumos: stock/mínimo/costo de la empresa de la orden; productos: stock Anclajes / Import Bolts) y oc_form.html lo pasa a
  `vincular()`. Antes salía 0 (y "por reponer") porque el ítem precargado no traía stock.

## Maestro: códigos y orden (v36, modulos/kardex/maestro_codigos.py)

- Los códigos ordenan todas las listas; dentro de una familia van por medida (ej. P18128I400A 5/8"×4 1/2" → P18128I420A 5/8"×5").
- Botón <i>upc</i> "Cambiar código" en cada fila del Maestro (`_maestro_cambiar_codigo.html`) → `admin_maestro_cambiar_codigo`:
  `_cambiar_codigo_maestro` cambia MaestroProducto, Product, ProductImportBolts, la sombra `IBT-` (+ `shadow_origen_sku`), ítems de OC
  (`codigo` / `sku_ingreso`, solo los que no son insumo), entregas, requerimientos, MaestroCambioLog y MovimientoEliminado; añade un log
  campo='codigo'. Kardex, ventas y fotos van por id: no se tocan. Bloquea si el código ya existe en cualquier lado.
- Vista previa en vivo (`_maestro_codigo_pos.html` + `/api/maestro/codigo/posicion`, `_codigo_posicion`): vecinos de arriba/abajo con la
  medida leída de la descripción (`_medidas_desc`: "5/8\" X 8\"", "#10 X 3/4", "M10 X 50"), avisos (no sigue el formato de la familia
  `_forma_codigo` A/9, queda al final, la medida no encaja) y un código libre sugerido entre los vecinos por medida (`_codigo_entre`).
  También en "Nuevo producto" (y pide confirmar al crear si hay avisos). Placeholder "PER-005" quitado.
- "Revisar orden" (`/admin/maestro/orden?familia=`): la familia por código con su medida; marca en naranja las que tienen medida menor que
  la anterior de su calidad o código con otro formato.

## Kardex: eliminar movimientos (v36)
- El Jefe de Almacén elimina los REGISTRADOS en los últimos 7 días aunque tengan fecha anterior (`_registrado_hace_poco`: id ≥ al primer
  movimiento con fecha de los últimos 7 días). Gerencia, cualquiera. Si solo lo puede Gerencia, sale "🔒 solo Gerencia" con el motivo.

## Buscador de órdenes de compra (v34, modulos/compras/ordenes.py → oc_lista)

- El buscador también busca por **código del ítem** (SKU / código de insumo, `codigo` y `sku_ingreso`), detalle, familia y calidad
  (`_oc_item_busqueda_txt`, `_oc_busqueda_txt`). Coincide aunque se escriba sin guiones ni espacios (`_busqueda_compacta`: PER0001 = PER-0001).
- Con búsqueda sale una franja con en qué pestañas hay órdenes que coinciden (`busq_vistas`) + "Ver todas juntas" / "Buscar en las dos
  empresas"; y en cada orden, debajo del proveedor, el/los ítem(s) que coincidieron (`items_match`).

## Novedades del inventario (v33, modulos/kardex/novedades.py)

- Botón "✨ Nuevos" en Inventario Anclajes, Import Bolts y General (con el numerito de cuántos ya llegaron en 30 días,
  `n_productos_nuevos(inv)` del context processor) → `/inventario/nuevos?inv=&dias=&ver=`: productos de `MaestroProducto` creados en
  los últimos N días (sin los de origen "backfill") y, por inventario, su stock y su 1er ENTRADA (fecha, cantidad, motivo, proveedor,
  referencia) + total ingresado. Filtros: Ya llegaron / Creados sin ingreso / Todos. El visor de inventario también lo puede ver.
- "Últimas salidas" (`_salidas_widget.html`, incluido en base.html junto a la campana) solo para `ROLES_SALIDAS_RECIENTES` = admin y
  vendedor: botoncito con numerito de las salidas no vistas (lo visto se guarda en localStorage por usuario), SIN sonido ni ventanas.
  Consulta `/api/salidas/recientes` cada minuto solo con la pestaña visible. "Ver más" → `/salidas/recientes` (1–30 días, empresa, búsqueda).
  Sin productos "sombra" (IBT-). El cliente y quién registró solo los ve Gerencia (entre vendedores no se muestran los clientes).

## Insumos: revertir movimientos del Kardex (v31)

- Botón "↩ Revertir" en cada fila del Kardex de insumos (Anclajes, Import Bolts y General) para **Gerencia, Logística y el Jefe de Almacén**
  (`ROLES_INSUMOS_REVIERTEN` en base.py). Sirve para errores: inventario o ítem equivocado, carga Excel mal hecha, algo que no era herramienta.
  El botón pregunta primero (`GET /insumos/kardex/movimiento/<id>/revertir`, JSON de `_plan_revertir_mov`) qué va a pasar o **por qué no se
  puede** (`_usos_lote_txt` dice qué salidas / ajustes sacaron del lote, para revertirlos antes); luego POST con motivo (mín. 5 letras).
  · COMPRA → anula el INGRESO completo (`_anular_ingreso` en movimientos.py, exige el lote completo; si vino de OC la orden vuelve a
    "Ingresos pendientes" con evento en la OC). CONSUMO → anula la SALIDA (`_anular_salida`; si fue de varias bolsas solo la de esa bolsa).
  · IMPORTACION entrada → lote ANULADO (si está completo); IMPORTACION salida → vuelve al mismo lote; A_HERRAMIENTAS → borra esas herramientas
    (`_herr_de_mov`: mismo insumo, lote y `fecha_creacion`; solo si siguen DISPONIBLE y sin préstamos) y vuelve al lote.
    Se registra un movimiento ANULACION con `anula_mov_id` (columna nueva) → el original y su reversión no cuentan en los totales.
  · No se revierten: VALORIZACION / AJUSTE_COSTO (el precio se corrige en el lote) ni las anulaciones. General cerrado: no se le devuelve stock.
- Los botones "Anular" del detalle de ingreso y de salida ahora también los ven Logística y Almacén (antes solo Gerencia).

## Insumos: lotes PEPS, precio pendiente y documentos de la OC

- **Sin promedios: cada compra es un LOTE** (`insumo_lote`) con su precio real (S/ o US$, sin convertir). Las salidas sacan
  **primero del lote más antiguo** (orden por `fecha`, `id`); si toman de dos lotes, cada parte va a su precio
  (`insumo_salida_lote` guarda de qué lote salió cada parte). `insumo_stock` solo guarda totales, recalculados desde los lotes
  (`_sincronizar_stock`); su `costo_promedio` es solo de referencia. El valor del inventario es la suma exacta de los lotes.
- **Paso a lotes (una vez, al arrancar):** `_migrar_a_lotes` convierte el stock que había en lotes "Saldo anterior" a su costo
  promedio (si era 0, quedan **sin precio**). Marca `SystemConfig('insumos_lotes')`. Con Postgres usa un candado para que lo haga un solo proceso.
- **# Factura opcional** en Nuevo ingreso (se agrega o corrige después en el detalle del ingreso).
- **Precio pendiente:** el lote entra con `costo_unitario = None`. Sale en su turno "sin precio" (movimiento `moneda='SC'`).
  Al ponerle el precio (`_poner_precio_lote`: en el ingreso, en la ficha del insumo o con "usar el precio de esta compra" en
  una reposición) **se recalculan todas sus salidas** y el gasto por área. Corregir un precio ya puesto: solo Gerencia, con motivo
  (Kardex: AJUSTE DE COSTO). Poner un precio pendiente: Kardex PRECIO COMPLETADO (`concepto='VALORIZACION'`).
- **Anulaciones:** anular un ingreso exige su lote completo (lote ANULADO). Anular una salida devuelve lo despachado a los mismos lotes.
  En el Kardex, lo anulado y su anulación se marcan y **no cuentan en los totales** (botón para ocultarlos).
- Carga desde Excel: lo que se agrega entra como lote "Carga Excel" con el costo del archivo (vacío = sin precio); lo que sobra se descuenta por PEPS.
- Ingresos pendientes de OC (`/insumos/pendientes-oc`, `_ordenes_pendientes_insumos`, contador global `n_oc_pendientes_insumos()`):
  se ven en el MENÚ LATERAL (badge rojo en "Insumos Internos" aunque esté cerrado + opción "Ingresos pendientes (OC)"), en la pestaña
  del módulo y con un aviso amarillo "N compras de insumos llegaron… Ingresarlas" arriba de todas las pantallas de Insumos.
  v29.2: también hay viñeta "Ingresos pendientes (Insumos)" en la barra de Órdenes de compra (`_oc_nav.html`, `oc_ins_emp` del context
  processor `_contador_ordenes` en vaciar_menu.py; abre la empresa con más pendientes).
- BARRA "POR HACER EN ALMACÉN" (solo rol `almacen`, `ROLES_BARRA_PENDIENTES` en vaciar_menu.py): arriba de TODAS las páginas
  (`templates/_barra_pendientes.html`, incluida en base.html debajo de la cabecera) con "Ingresos pendientes (OC)" (material, servicios,
  uso directo, contables) e "Insumos internos · Pendientes de OC", con el número por empresa (cada uno lleva a su pantalla).
  Datos: `_pendientes_almacen()` (context processor `pend_alm`; también da `oc_por_ingresar`) y `/almacen/pendientes/api` (cada minuto).
  Aviso de NUEVO: compara los ids pendientes (`oc_ids` / `ins_ids`) con los ya vistos (localStorage por usuario): late en rojo con
  "¡NUEVO!" hasta que hace clic o entra a esa pantalla. La primera vez no avisa de lo que ya había.
- La OC de cada ingreso se guarda en `insumo_ingreso.orden_compra_id` (los antiguos se encuentran por `orden_compra.insumo_ingreso_id`).
  Kardex, Ingresos y el detalle muestran la OC (PDF) y todos sus documentos con ver/descargar. Menú reutilizable: `templates/_oc_docs_menu.html`.
- `_oc_docs_menu.html`: `menu_docs_oc(o, docs, texto, icono, clase)` = la orden + sus documentos, cada uno con **Abrir** (pestaña nueva)
  y **Descargar**; `menu_archivo(etiqueta, url_ver, url_bajar, icono, formato, clase, cab)` = menú de UN archivo ("Abrir en una pestaña
  nueva" / "Descargar"; con `{% call %}` se agregan acciones, p. ej. "Quitar documento"). Kardex Anclajes e Import Bolts (columna
  Motivo / Referencia) usan los dos: el chip de la OC ya no descarga el PDF de golpe.
- Órdenes de compra (lista): muestra quién **creó** la orden, filtro "Creó", y el menú 📎 con todos los documentos.

## Compras: OC de TEMA CONTABLE (no suma al inventario)

- Se elige como **Motivo de la compra → "TEMA CONTABLE"** (motivo del sistema `MOTIVO_CONTABLE`: se crea solo, no se borra ni se
  renombra en Configuración). Al elegirlo el formulario explica qué hace. Marca `orden_compra.es_contable` y el "detalle o referencia"
  queda como `contable_nota`. Solo en OC (no en OS). Si el proveedor es la otra empresa (mismo RUC) el formulario sugiere elegirlo.
  Uso: compras solo para contabilidad, p. ej. Anclajes le compra a Import Bolts material que **ya está** en los inventarios.
- Sigue el flujo normal (aprobación, llegada, conformidad, pago). Al estar CONFORME **no se ingresa**: en "Ingresos pendientes" (y en
  el detalle) sale "Confirmar tema contable" (`oc_contable_confirmar`, roles `ROLES_OC_CONTABLE`: admin, logística, administración,
  almacén). Guarda quién/cuándo en `fecha_kardex` / `kardex_registrado_por_id` / `nota_seguimiento`. Gerencia puede quitar la confirmación.
- Se ve en todo el flujo: chip CONTABLE en la lista, detalle, aprobación rápida de Gerencia (campana), Ingresos pendientes; filtro
  "Tema contable" y botón "Contables" en la lista; columnas en el Excel. No entra en "En camino", en "Ingresos pendientes" para sumar,
  en Insumos pendientes ni en "Mejores precios" (no es precio de mercado). Sí cuenta en los reportes de gasto.

## Compras: destino USO DIRECTO (bienes que no van a ningún inventario)

- Tercer destino de una OC: **"Uso directo"** (`destino = 'DIRECTO'`, en `DESTINOS_OC`). Para bienes que la empresa compra para USARLOS
  (componentes de PC, celulares, muebles, herramientas, maquinaria...). No va al inventario general ni a insumos. Solo OC (no OS) y no
  se combina con TEMA CONTABLE. Los ítems se escriben a mano (no se enlazan a productos ni insumos). Se pueden jalar de un
  REQUERIMIENTO de "Uso directo" (ver abajo).
- Al crear la orden: **Categoría** (catálogo `OC_DIRECTO_CATEGORIA`) y **Ubicación / a dónde va** (catálogo `OC_DIRECTO_UBICACION`), obligatorias;
  "Para qué / detalle" y **Activo fijo** opcionales. Columnas `orden_compra.directo_categoria/_ubicacion/_detalle/_activo_fijo/_entregado_a`.
  Los dos catálogos están en Configuración (pestañas "Categorías de uso directo" y "Ubicaciones") y se siembran solos si están vacíos.
- Flujo normal (aprobación, llegada, conformidad, pago). Al estar CONFORME se **registra la entrega** (`modulos/compras/uso_directo.py`,
  ruta `oc_directo_entregar`, roles `ROLES_OC_CONTABLE`): a quién (obligatorio), ubicación final, nota y, por ítem, **N° de serie**
  (`orden_compra_item.serie`) y **garantía hasta** (`garantia_hasta`), ambos opcionales. Se hace desde el detalle (modal) o desde
  "Ingresos pendientes" (tarjeta naranja). Quién/cuándo en `fecha_kardex` / `kardex_registrado_por_id`; nota en `nota_seguimiento`.
  Después se puede **corregir** (queda en el historial `DIRECTO_EDITADO`); Gerencia puede quitar el registro (`oc_directo_deshacer`).
  Una vez entregada ya no se re-edita la orden (hay que deshacer la entrega).
- **Por ítem**: la categoría y la ubicación de la orden son el valor por defecto; cada ítem puede tener las suyas
  (`orden_compra_item.directo_categoria/_ubicacion`, selects `directo_cat_item[]` / `directo_ubi_item[]` en el formulario; '' = la de la
  orden). En la entrega también se elige a dónde queda cada ítem (`ubicacion_<id>`). Categoría "ÚTILES Y SUMINISTROS DE OFICINA" agregada
  una vez (SystemConfig `oc_directo_utiles_v1`).
- **Registro de uso directo** (`/ordenes/uso-directo`, `oc_registro_directo`, plantilla `oc_uso_directo.html`): un renglón por bien con
  categoría, ubicación, entregado a, serie, garantía (vigente / vence en ≤30 días / vencida), orden, proveedor y monto; filtros y Excel.
- Se ve en todo el flujo: chip USO DIRECTO (`templates/_oc_directo.html`), lista (filtro Destino, botón "Uso directo"), detalle,
  campana (aviso "Bien de uso directo por entregar"), Ingresos pendientes y contador del menú; columnas en el Excel de órdenes.
  En "Mejores precios" es la clase "Uso directo".
- Ingresos pendientes (`oc_ingresos.html`): cada tarjeta (de cualquier tipo) empieza con la FRANJA DE LA EMPRESA (logo + nombre completo +
  "entra al inventario de…" / "uso directo…") y quién CREÓ la orden. Uso directo: fichas iguales (categoría, va a, para qué, solicitó,
  ítems, activo fijo) y el formulario a todo el ancho: `campos_entrega_directo` = a quién / dónde / nota en una fila + TABLA de ítems
  (queda en, N° de serie, garantía con menú +6m/+1/+2/+3 años); con más de 6 ítems la tabla tiene scroll y cabecera fija; en celular
  cada ítem es una tarjeta. Lo entregado: `tabla_entrega_directo`.
  "Entregado a" es una LISTA como "Solicitó" (`_directo_responsables(o)`, uso_directo.py): viene elegido quien lo solicitó (+ área),
  luego las cuentas del sistema y los "Encargados (uso directo)" de Configuración (catálogo `OC_DIRECTO_RESPONSABLE`), y "Otra persona"
  para escribirlo. El botón ⚙ "Agregar encargado" lo guarda en ese catálogo sin salir (POST `/ordenes/uso-directo/encargado`,
  roles que entregan). El formulario manda `entregado_a_sel` (+ `entregado_a_otro`); se acepta aún `entregado_a`.
  Logo de la empresa: `empresa_pill(o)` (global `oc_empresas` = EMPRESAS_OC) en la ventana de entrega y en el Movimiento de Kardex.

## Compras: EN CAMINO en los inventarios (Gerencia, Logística y Almacén)

- `_en_camino_calcular` (modulos/compras/en_camino.py) arma por orden: quién la creó (`creo`), una frase clara de en qué va (`frase`:
  cuándo llega / atrasada / llegó y falta revisar / revisada y conforme en planta, falta sumar / TERMINADA con fecha, quién la sumó y
  cuándo se deja de mostrar), la línea de tiempo con el ENCARGADO de cada paso (`pasos[].quien`: aprobó, recibió, dio conformidad,
  sumó al inventario), el PDF y los documentos (`docs`) y la lista COMPLETA de ítems (`todos`). `ord_map` = órdenes por id.
- `_en_camino.html`: tarjetas con descripciones completas (ya no se cortan), "Ver los N ítems" / "Ver completa" abre el modal de la orden;
  clic en el estado de un producto abre sus órdenes con la lista completa y ESE producto en verde, más PDF y documentos para ver/descargar.
  Las terminadas (todo sumado) salen en verde y se ocultan a los `DIAS_INGRESO_RECIENTE` días.
- Inventario General: dos paneles (Anclajes e Import Bolts) y el estado en cada producto según su origen.
- Importaciones: el resumen del panel (antes de "Ver detalle") muestra un chip azul "N IMPORTACIONES (x en camino · y en planta ·
  z terminadas)" (`resumen.imp_total/imp_camino/imp_planta/imp_terminadas`); en tarjetas y modal la etiqueta `.ec-imp` es azul, grande y con 🌐.

## Requerimientos de USO DIRECTO y borrar códigos creados por error

- Requerimientos (`modulos/compras/requerimientos.py`, `DESTINOS_REQ`): tercer destino **"Uso directo"** (`destino='DIRECTO'`) para útiles,
  equipos, muebles... que no van a ningún inventario. Los bienes se escriben a mano (campo `descripcion[]`, `codigo=''`), con cantidad y U.M.
  Al cambiar un requerimiento a Uso directo se conservan descripciones y cantidades. Pide CATEGORÍA y A DÓNDE VA (obligatorios) y
  "para qué" (opcional): columnas `requerimiento_compra.directo_categoria/_ubicacion/_detalle`; al jalarlo a la OC se copian. Logística arma la OC con destino "Uso directo" y el
  avance termina en "Entregado" (cuando se registra la entrega de la OC).
- Si un requerimiento del Inventario General pide un código que ya no existe, el detalle avisa y pide pasarlo a Uso directo.
- Maestro (`admin_maestro_eliminar` en app.py): Logística también puede borrar un código (`ROLES_ELIMINAN_MAESTRO_ESTRICTO`), solo si tiene
  stock 0 en los dos inventarios, ningún ingreso ni salida (solo el Saldo Inicial en 0) y ningún conteo. Para TODOS los roles se bloquea si
  el código está en una OC activa. Si está en requerimientos pendientes se borra igual: quedan escritos y reciben un aviso en su historial.

## Compras: numeración al guardar (varios usuarios a la vez)

- v50 · NUMERACIÓN POR AÑO: `año-correlativo` (2027-00001), propio de cada empresa, tipo (OC/OS) y AÑO; cada año empieza en 00001.
  · `OrdenCompra.anio_num` = año de la numeración: se fija al CREAR la orden (`_oc_anio_serie`) y no cambia aunque se edite la fecha
    (antes el año salía de `orden.fecha`: una creada en enero con fecha de diciembre salía con el año viejo).
  · Configuración → Datos PDF → "Año de las órdenes nuevas", por empresa: Automático (año en curso, cambia solo el 1 de enero) o fijo
    (OCConfig `anio_num`). "Seguir desde el N°" es por año: `num_OC:2027` (`_oc_clave_num`; la clave sin año es la de 2026).
  · `_oc_preparar_numeracion_anual` (al arrancar, una transacción, SystemConfig `oc_numeracion_anual_v1`): cambia el índice único a
    (empresa, tipo, anio_num, numero); las registradas hasta 2026 conservan su número; las registradas desde 2027 se renumeran desde 00001
    en orden de creación → `numero_anterior` (se ve en el detalle y el buscador la encuentra), evento RENUMERADA, y corrige los avisos y
    observaciones del Kardex enlazados. Si no puede, sigue la numeración corrida y reintenta (`_oc_revisar_numeracion`).
- El número de una OC/OS se asigna AL GUARDAR (`_siguiente_numero_oc` = mayor número de esa empresa, tipo y año + 1, índice único
  `uq_orden_compra_emp_tipo_anio_num`). Si dos usuarios guardan en el mismo instante, `_oc_guardar_datos` reintenta solo (3 veces) con el
  siguiente libre. Si aun así falla, vuelve a mostrar el formulario CON lo escrito y un mensaje claro (`_oc_error_unico` distingue
  "número ocupado" de otro dato repetido, con el detalle técnico).
- El formulario consulta cada 20 s (y con el botón ↻ junto al número) `/ordenes/siguiente-numero` (`oc_siguiente_numero`): si otro
  usuario registró una orden de la misma empresa y tipo, actualiza solo el número mostrado y avisa quién fue. No recarga ni borra nada.
  Al guardar, si el número que se veía (`numero_visto`) lo tomó otro, el mensaje final dice cuál le tocó y quién tomó el otro.
- Cambiar de empresa al editar: la orden toma el siguiente número libre de la otra empresa (empresa y número se cambian juntos antes
  de guardar; antes se guardaba la empresa nueva con el número viejo y chocaba → salía "Otro usuario registró una orden al mismo tiempo").

## Compras: rechazo parcial (Gerencia marca ítems a QUITAR)

- Al **Rechazar** una orden (detalle, modal `mRechazar`) Gerencia puede marcar, además del motivo general, los ítems que hay que
  **quitar** (llegó mal, se devuelve, no es lo pedido, precio incorrecto, ya no se necesita, otro; `MOTIVOS_QUITAR_ITEM`) con un detalle.
  El modal muestra en vivo el total actual, cuánto se quita y el **total sin esos ítems**. No se pueden marcar todos (sería rechazo total).
- Se guarda en `orden_compra_item.rechazo_quitar` / `rechazo_item_motivo`; `_oc_quitar_resumen(orden)` calcula ítems y montos
  (en proporción al subtotal: mismo % de IGV). Va en el evento RECHAZADA y en el aviso a Logística.
- Es una RECOMENDACIÓN: en la orden rechazada sale el recuadro con los ítems y montos y las filas tachadas con "QUITAR (recomendado)".
  Al "Corregir y volver a enviar" esos ítems NO se quitan solos: salen en rojo en el formulario (`quitar_rec` en `_orden_a_previo`) y
  Logística decide. Al guardar, el evento CORREGIDA dice cuántos se quitaron y cuáles se mantuvieron. En la lista: "Recomienda quitar N ítem(s)". (Queda la ruta `oc_duplicar` con `sin_rechazados=1`
  para hacer una copia con número nuevo sin esos ítems; ya no tiene botón.)

## Compras: corregir una orden RECHAZADA (misma orden, mismo número)

- Una OC/OS RECHAZADA la corrige Logística (`_oc_permisos` → `corregir`; bloqueada si `_oc_bloqueo_reedicion`): botón
  "Corregir y volver a enviar" → `oc_editar` (abre el formulario con el aviso rojo, el motivo del rechazo y los ítems recomendados en rojo).
  El bloqueo se revisa con `_oc_bloqueo_correccion` (pagada, ingresada, etc.; NO con `_oc_bloqueo_reedicion`, que es para aprobadas).
  Una ANULADA ya no se corrige. "Duplicar (número nuevo)" sigue disponible.
- Es obligatorio escribir "¿Qué corregiste?" (campo `motivo_edicion`, mín. 10 letras). Al guardar (`_oc_guardar_datos(..., correccion=True)`):
  `rechazo_previo` = foto del rechazo (motivo, quién, cuándo, ítems a quitar), `correcciones` + 1, `correccion_nota`,
  `correccion_pendiente = True`, evento CORREGIDA, y queda en BORRADOR o se ENVÍA a Gerencia.
- Gerencia lo ve como CORRECCIÓN mientras `correccion_pendiente`: recuadro en el detalle (por qué se rechazó, qué se corrigió, cambios),
  chip "Corrección" en la lista y en la campana, aviso en la aprobación rápida y título "CORREGIDA · ..." en la notificación.
  Al aprobar o volver a rechazar, `correccion_pendiente` vuelve a False (la aprobada muestra "Aprobada después de N corrección(es)").

## Compras: DEVOLVER a Logística desde Ingresos pendientes (v25)

- Caso: la orden ya llegó y está conforme, pero al ir a ingresarla Almacén ve que no cuadra (cantidad, precio, producto).
  Botón "↩ Devolver a Logística (hay un error)" (`_oc_permisos` → `devolver`: rol en ROLES_OC_INGRESAN, no devuelta y `_oc_falta_ingresar`)
  en Ingresos pendientes (`oc_ingresos.html`), Insumos · Pendientes de OC (`insumos_pendientes_oc.html`) y el detalle de la orden.
  Modal (`templates/_oc_devolucion.html` → `modal`): qué está mal (MOTIVOS_DEVOLUCION_OC), explicación (mín. 10) y la cantidad REAL por ítem.
- `oc_devolver` (POST /ordenes/<id>/devolver): `devuelta_almacen=True`, `devolucion_motivo`, `devolucion_items` (JSON: oc / llegó / real / nota),
  `devuelta_por`, `fecha_devuelta`, `devoluciones`+1; evento DEVUELTA; aviso OC_DEVUELTA a Logística; se apagan sus avisos ING_PENDIENTE/INSUMO_PENDIENTE.
- Mientras está devuelta queda BLOQUEADA: fuera de `_entregas_por_ingresar`, `_contables_por_confirmar`, `_os_por_seguir`, `_directos_por_entregar`,
  `_oc_pendiente_insumos`, `_ordenes_pendientes_insumos` y de los contadores; `oc_item_ingresar`, `oc_kardex_ingresar` y `oc_os_seguimiento`
  revisan `_oc_bloqueo_devuelta`; permisos ingresar/insumos/confirmar_contable/entregar_directo = False. En Ingresos pendientes se ve con
  banner rojo y sin botones (`.oc-card.devuelta`), y arriba la lista "Devueltas a Logística para corregir" (en qué está cada una).
  La barra de Almacén muestra "N devuelta(s) a Logística" (`_pendientes_almacen()['dev']`).
  En Órdenes de compra: pestaña "↩ Devueltas por Almacén" (vista `devueltas` en VISTAS_OC_ORDEN/VISTAS_OC_EXTRA; `en_vista` usa
  `devuelta_almacen`), late en rojo si hay alguna, más la tarjeta KPI "Devueltas por Almacén" y un recuadro con motivo y en qué está cada una.
- Historial (v27.7): Ingresos pendientes → pestaña "Devueltas (historial)" (vista `devueltas` de `oc_ingresos_pendientes`).
  `_oc_devueltas_historial(emp)` (entregas.py): toda orden con `devoluciones > 0` (máx. DEV_HIST_LIMITE), sus ciclos desde los eventos
  DEVUELTA → DEVOLUCION_RESUELTA (motivo, quién, cuándo, cómo se corrigió, en cuántos días) y el resultado `_dev_hist_resultado`
  (DEV_HIST_ESTADOS: sigue en Logística / regresó · falta ingresar / ingresada en parte / regresó y se sumó / anulada / rechazada).
  Plantilla: macro `historial` de `_oc_devolucion.html` (recuadros-filtro + buscador).
- Logística (banner con acciones en el detalle, `banner` + `modales_logistica`):
  · Error en la ORDEN → "Editar la orden" (`reeditar`, vuelve a Gerencia; `oc_editar` precarga el motivo "Corrección pedida por … (Almacén)").
    Gerencia ve "corrección pedida por Almacén" en la notificación y el banner. `oc_aprobar` llama `_oc_devolucion_cerrar(orden, 'REAPROBADA')`.
    Con la orden devuelta se puede BAJAR la cantidad por debajo de lo registrado como llegado (mínimo: lo ya ingresado al inventario;
    `_leer_orden_form`): al guardar, `_aplicar_datos_orden` ajusta solo las entregas (última primero, sin tocar lo ingresado; borra las que
    quedan vacías) y deja el evento ENTREGA_CORREGIDA. Ej.: OC 3,000 registrada como llegada 3,000, real 1,820 → se edita a 1,820 y listo.
    v28.3: vale para CUALQUIER re-edición (devuelta o no) y también para QUITAR un ítem registrado como llegado: lo que manda es lo
    INGRESADO al inventario (no se quita ni se baja de eso; si se ingresó por error → "Revertir ingreso al Kardex"), no lo registrado como
    llegado (a veces se avanza el flujo sin contar). Al quitarlo, `_aplicar_datos_orden` borra sus entrega-ítems ("se quitó de la orden …").
  · Error en lo que se registró que LLEGÓ → "Corregir lo que llegó" (`oc_entrega_corregir`, POST /ordenes/entrega/<id>/corregir): solo ítems
    sin ingresar, tope = pedido − cancelado − lo de otras entregas; 0 quita el ítem; entrega vacía se borra (sus docs quedan sin entrega);
    recalcula estado con `_oc_etapa_por_entregas`; evento ENTREGA_CORREGIDA. No va a Gerencia.
  · "Listo, devolver a Almacén" (`oc_devolucion_resolver`, nota obligatoria) → `_oc_devolucion_cerrar(orden, 'LISTA', nota)`.
  Cerrar = `devuelta_almacen=False`, evento DEVOLUCION_RESUELTA y aviso OC_DEVOLUCION_LISTA a Almacén. Se conserva todo el historial.

## Compras: COMPARATIVO DE COTIZACIONES (v46) · `modulos/compras/comparador.py` y `lector_cotizaciones.py`

- Menú Órdenes de Compra → **Comparar cotizaciones**. Editan Gerencia y Logística; Administración solo mira.
- Se suben hasta 6 PDF (de uno en uno por detrás, por el límite de 5 MB por envío). Un escaneo no se puede leer: se usa "Escribir a mano".
- Tablas: `oc_comparativo` → `oc_comparativo_prov` (una cotización) → `oc_comparativo_item` (una línea) y `oc_comparativo_fila` (un producto
  del cuadro, junta las líneas iguales). Se crean solas.
- **Cálculo** (`_cmpq_calcular`, lo usan la pantalla, el Excel, el PDF y el detalle de la OC): siempre SIN IGV, en una moneda, y a la misma unidad
  (kg ↔ pieza con el peso declarado o el teórico; ciento, millar, docena, metro). Lo que no se puede convertir no compite y se avisa.
- **Misma medida pero distinta calidad, acabado o largo**: van en la misma fila como "por confirmar"; no hay ganador ni ahorro hasta pulsar
  "Me sirven igual" (o separarlas). Si después entra algo distinto a esa fila, se vuelve a pedir la confirmación.
- Interés mensual (opcional): trae los precios a crédito a su valor al contado. Solo sirve para elegir el mejor; los totales no cambian.
- El tipo de cambio sale del PDF más reciente; se puede escribir otro. La primera cotización dirigida a una de nuestras empresas define quién compra.
- Proveedor sin RUC en el PDF (ej. Aceros Arequipa): al guardar la OC se aprende y la próxima cotización de ese mismo dominio web ya lo trae.
- **Crear OC**: `/ordenes/nueva?comparativo=<id de la cotización>` precarga lo elegido a ese proveedor con sus precios y moneda. Al guardar queda
  enlazada (`orden_id`), se adjunta el PDF como documento COTIZACION y el detalle de la OC muestra el resumen (`_oc_comparativo_panel.html`).
  Un comparativo con OC no se puede borrar.
- Para que lea un formato nuevo de proveedor: `_cq_leer_pdf` (cabeceras de columnas y rótulos están al inicio del archivo).

## Compras: PLANILLA POR GASTO DE MOVILIDAD (v26) · `modulos/compras/movilidad.py`

- Tabla `orden_compra_movilidad` (modelo `OrdenCompraMovilidad`, se crea sola con `_asegurar_mov()`): una o varias por orden,
  en CUALQUIER estado. Una planilla = un trabajador + un día (fecha_gasto) + sus desplazamientos `filas` (JSON motivo/destino/monto).
- Empresa: por defecto la de la orden; se puede elegir la otra. Razón social, RUC y logo de `_oc_cfg(empresa)`; N° correlativo
  propio de cada empresa (`_mov_siguiente_numero`, formato `00-00015`). Creada, la empresa ya no se cambia (no deja huecos).
- No se borra: se ANULA con motivo (`oc_movilidad_anular`, admin/logística); el número no se reutiliza.
- Firma del trabajador: en pantalla (canvas `static/js/firma.js`, en el formulario o después `oc_movilidad_firmar`) o subiendo la
  hoja impresa y firmada a mano (`oc_movilidad_hoja`). Firmada = no se edita; para corregir: "Quitar firma" con motivo (`oc_movilidad_quitar_firma`).
  Todo queda en el historial de la orden (evento MOVILIDAD).
- Tope deducible: 4% de la RMV por trabajador y día (RMV en OCConfig `MOV_RMV`, defecto S/ 1,230 = D.S. 015-2026-TR; el admin la cambia
  desde el formulario, `oc_movilidad_rmv`). Solo AVISA (no bloquea); cada planilla guarda la RMV con que se hizo (`rmv`).
- Trabajador: "Elegir trabajador" = cuentas del sistema AGRUPADAS POR ROL (sin auditores: MOV_ROLES_FUERA) + "Otros trabajadores
  (sin cuenta)"; cada opción trae nombre y DNI guardados (✓). Tabla `oc_movilidad_trabajador` (modelo `OCMovilidadTrabajador`:
  nombre, dni, user_id opcional, cargo, activo). Botón "Guardar para la próxima" (`oc_movilidad_trabajador_guardar`) y ⚙ Trabajadores
  (modal: agregar / editar / desactivar, `oc_movilidad_trabajadores`, `oc_movilidad_trabajador_activo`). Al guardar una planilla, si
  su DNI no estaba guardado, se guarda solo. DNI por RENIEC (`oc_movilidad_dni`).
- APROBACIÓN del ENCARGADO (siempre Luis Carlos): campos aprobado_por_id/_nombre, fecha_aprobada, firma_aprob_s3_key (columnas con
  `_agregar_columnas_si_faltan`). Encargado = OCConfig `MOV_ENCARGADO` (el admin lo elige en 🚕 Movilidad; si no, la cuenta "Luis Carlos…",
  `_mov_encargado_id`, cache 60 s). Solo él aprueba (`oc_movilidad_aprobar`, también ve la lista y los PDF aunque su rol no sea de compras:
  `_ruta_mov(encargado=True)`). Se aprueba cuando el trabajador ya firmó; firma dibujada o la guardada (OCConfig `MOV_FIRMA_U<id>`,
  "Guardar mi firma" → luego un clic). Aviso arriba en todas las páginas (`mov_por_aprobar`, context processor) y filtro "Falta aprobación".
  Quitar la firma también quita la aprobación. PDF: "Firma del Trabajador" | "Aprobado por (Encargado)" con firma; "Elaborado por" abajo a la
  derecha, sin firma. Lista con mes=todos.
- Firma en pantalla (`static/js/firma.js` v2): "Borrar" limpia todo el lienzo también con zoom < 100% (antes quedaba la parte derecha/abajo).
- PDF `templates/pdf_movilidad.html` (formato del modelo + logo, referencia de la orden, total en letras, firma, base legal y nota).
- Vistas: panel "🚕 Planillas de movilidad" en el detalle (`_oc_movilidad.html` → `panel`) + botón arriba; en la lista de órdenes
  chip en Docs (`chip`: "🚕 n · S/ x", amarillo si falta firmar, "+ 🚕 Movilidad" si no tiene) y filtro Docs con/sin/sin firmar
  (`_mov_por_orden`); pestaña "🚕 Movilidad" en el menú de Órdenes = lista del mes por empresa (`oc_movilidad_lista`) con KPIs,
  excesos del tope, resumen por trabajador y "Ver todas en un PDF" (para contabilidad).
- Roles: ven/crean/editan/firman admin, logística, administración (`ROLES_MOV_VEN`); anulan y quitan firma admin, logística.
- PRUEBAS: en 🚕 Movilidad (solo admin) "Zona de pruebas: vaciar planillas" (`oc_movilidad_vaciar`, escribir BORRAR MOVILIDAD,
  las dos empresas o una): borra planillas de todas las fechas + firmas/hojas en S3 + sus eventos MOVILIDAD (`_mov_vaciar`); la
  numeración vuelve a 00-00001; no toca órdenes ni la RMV. "Vaciar datos del módulo" (oc_vaciar) también las borra (antes de las órdenes).

## Compras: POSIBLES ÓRDENES DUPLICADAS (v27) · `modulos/compras/duplicados.py`

- Solo se compara con órdenes del MISMO PROVEEDOR (RUC; si no hay, razón social) y no anuladas. Puntaje (`_dup_comparar`):
  misma factura +60 (`_dup_factura` → (serie, número); serie SUNAT completa = letras + número: F001 ≠ E001 ≠ FT01, sin ceros de relleno:
  F001-00003527 = F001-3527 = F0013527 = "Factura F001 N° 3527"; `_dup_misma_factura`: sin serie (FAC-0002555, 2555) o sin letras
  (001-2555 vs F001-2555) = mismo número +45; series distintas = otra factura),
  mismo monto +35 (parecido ±3% +15), mismos productos +30 (parecidos +15; `_dup_sim_items`: código o palabras, "5MT" = "5 MT"),
  misma empresa +5, misma semana +15 (≤30 días +8), +5 si se hizo con "Duplicar". Ventana DUP_VENTANA_DIAS = 90 días
  (más antiguas solo si coincide la factura, −15). Nivel (`DUP_NIVELES`): Alta ≥70, Media ≥45, Baja ≥25.
- v38 (`estricto=True`, lo normal): NO avisa si la OTRA orden está ANULADA o RECHAZADA (también en el cálculo, no solo en la búsqueda) y
  hace falta al menos una señal de CONTENIDO (factura, monto igual/parecido o productos iguales/parecidos): "mismo proveedor + misma
  semana" con otros productos y otro monto ya NO sale como "Baja". La pantalla "Comparar lado a lado" usa `estricto=False` (muestra todo).
- En vivo en `oc_form.html` (`_oc_duplicados.html` → caja_form + js_form; API `oc_duplicados_revisar`, los totales los calcula
  `_leer_orden_form`). Para ENVIAR a Gerencia con nivel Alta: "Revisé: no es duplicada" + motivo ≥10 (`_dup_control_envio` en oc_guardar,
  y en el navegador); se guarda en `duplicado_revision` y evento DUPLICADO_REVISADO (Gerencia lo ve en el detalle).
- Detalle (`panel_detalle`, id #duplicados): aviso con las parecidas (Alta/Media), "No es duplicada" (`oc_duplicado_descartar`: el par se
  guarda en `duplicado_descartes` de las dos y deja de avisar) y, para Gerencia, "Anular ESTA por duplicada" / botón "Anular por duplicada".
- `oc_anular_duplicada` (Gerencia y Logística, `ROLES_ANULAN_DUPLICADA`): anula aunque esté aprobada/conforme si NO está pagada y no ingresó nada a Kardex ni Insumos
  (`_dup_bloqueo_anular`); la entrega de uso directo, la confirmación contable o el seguimiento de OS no lo impiden (no mueven inventario).
  anulacion_categoria = 'DUPLICADA', `anulada_duplicada_de_id` = la original; evento en las dos; sale de Por pagar.
- Lista: chip "⚠ ¿Duplicada? Alta/Media" junto al estado (al hacer clic: con cuál se parece, qué coincide, "Comparar lado a lado",
  "Ver ↗" y "No es duplicada" ahí mismo) y pestaña "⚠ Posibles duplicadas" (`_dup_mapa`, mira las dos empresas). Las anuladas por
  duplicada muestran "↪ duplicada de OC …" (mapeo `anulada_duplicada_de_id`); la original muestra en su detalle cuáles se anularon.
- RECHAZADAS y ANULADAS no avisan ni se comparan (`DUP_ESTADOS_FUERA`); si una rechazada se corrige, vuelve a contar.
- Comparar lado a lado: `oc_duplicados_comparar` (?ids=23,19,24 hasta DUP_COMPARAR_MAX = 6, o ?a=&b=; `oc_dup_comparar.html`):
  una columna por orden; se marca cuál es la CORRECTA (radio; rechazadas/anuladas no pueden serlo) y lo que coincide con ella sale en
  verde (datos `_dup_claves`, productos emparejados por código o descripción, razones por par). "Anular" (checkbox) en las que sobran →
  `oc_anular_duplicadas_varias` (todas o ninguna; usa `_dup_anular`, el mismo de `oc_anular_duplicada`). "No es duplicada de …" por columna.
  Desde la lista ("Comparar las N", `comparar_todas` en `_dup_mapa`) y el detalle ("Comparar las N juntas").
  Diseño (v27.5): usa todo el ancho (con 2 órdenes máx. 1400px), letra .9rem; en pantallas ≥1400px la cabecera queda fija al bajar.
  La barra "Motivo + Anular" va debajo de la tabla en una línea y solo se queda fija abajo (`.cmp-acc.fija`) cuando hay algo marcado.
- Por qué NO se puede anular (v27.6): `_dup_bloqueos_lista(orden)` (global `oc_dup_bloqueos`) da TODAS las razones con qué hacer y enlace
  (💰 pagada → la orden; 📦 sumada a Insumos → ingreso #N, que solo Gerencia anula si no se sacó nada; 🏭 ingresada al Kardex → entregas).
  `_dup_bloqueo_anular` sigue dando una frase (para mensajes). En comparar: fila "¿Se puede anular?" y "🔒 No se puede anular" en la cabecera;
  la correcta propuesta es la vigente que ya no se puede anular. En el detalle, el botón "Anular por duplicada — ¿por qué no se puede?" abre la
  ventana con las razones (sin botón de anular).

## Kardex

- Salida con motivo que "Inicia una OC" (Catálogos → Motivos, ej. REQUERIMIENTO DE MAESTRANZA): por defecto **sale como VENTA**
  (no se abre proceso por OC). Pide el cliente; la OC del cliente y la Orden de Servicio son opcionales y se completan después
  desde el Kardex (lápiz). En el Kardex sale como VENTA y cuenta en los dashboards de ventas (toneladas).
  Filtros: `?oc_cliente=`, `?os=`, `?venta_srv=1`. Desmarcada, sigue el proceso por OC de siempre (salida → reingreso → venta final).
- **v49 · VENTA QUE PASÓ POR UN SERVICIO (F.N que se entrega galvanizado)**: con el motivo VENTA, casilla "Pasó por un servicio antes de
  entregarse" (apagada por defecto). UNA sola salida, del código que había; se anota `servicio_previo`, `entregado_como` y `entregado_sku`
  (informativos: el código galvanizado NO se mueve), el taller (datos de proveedor) y el cliente (`cliente_*`). `_vs_entregado` propone la
  descripción (F.N → GALV.) y el código si existe. "Usar los datos de la salida anterior" repite cliente, taller y servicio (sessionStorage).
  Venta ya registrada: "¿Pasó por galvanizado?" en el Kardex (y "No pasó por servicio" lo deshace). Filtro `?servicio=GALVANIZADO` y Excel
  (`/kardex/<origen>/ventas-servicio.xlsx`). Si el material VUELVE al almacén no se usa esto: ahí sí debe ingresar como GALV.
  v49.1: en los dos formularios el orden es servicio → TALLER → cómo se entregó → CLIENTE, y ambos se eligen con el mismo buscador
  (`templates/_elegir_empresa.html`, `/kardex/api/empresas?rol=taller|cliente`): lista de registrados, búsqueda y SUNAT.
- **Eliminar un movimiento registrado por error** (botón "Eliminar" en la columna Usuario de los dos Kardex): Gerencia cualquiera;
  Jefe de Almacén (rol `almacen`) solo de los últimos 7 días (`DIAS_ELIMINAR_ALMACEN`). Pide motivo; revierte el stock (salida vuelve,
  entrada se descuenta) y corrige el saldo de los posteriores; no deja stock negativo. No se eliminan los de OC, proceso por OC, pedidos (NP-),
  inter-empresa, saldo inicial ni auditorías. Auditoría completa en "Movimientos eliminados".
- **Pasar un movimiento a la otra empresa** (v44, `modulos/kardex/cambiar_empresa.py`, botón "⇄ Pasar a Import Bolts / Anclajes"
  debajo de "Eliminar" en los dos Kardex; mismos roles y bloqueos que Eliminar: `_bloqueo_eliminar_mov`). En un paso:
  · DESTINO: crea el MISMO movimiento (todas las columnas: fecha, tipo, cantidad, motivo, referencia, cliente/proveedor, venta tras
    servicio, observación + nota "[Pasado desde Kardex X (mov. #id) por … : motivo]") sobre el producto con el MISMO código y con
    SU stock: saldo en esa fecha = `stock_anterior` del primer movimiento posterior (o el stock actual si no hay), y los de fecha
    posterior corrigen su saldo. Los documentos adjuntos (MovimientoDocumento) se re-apuntan al movimiento nuevo.
  · ORIGEN: `_eliminar_mov_auditado` (stock revertido, saldos posteriores, copia en Movimientos eliminados con motivo
    "CAMBIO DE EMPRESA → …").
  · No deja si el código no existe/está inactivo en la otra empresa o si su stock (hoy, ese día o algún saldo posterior) quedaría
    negativo. Previa: `/kardex/<origen>/movimiento/<id>/cambiar_empresa/previa` (tabla stock hoy → queda en las dos empresas).
- Borrar un código del Maestro: el "Saldo Inicial" (carga del Excel) no cuenta como movimiento; si es el único, se borra con el código.
- **Revertir el ingreso de una OC** (v28, `modulos/kardex/revertir_oc.py`, plantilla `_oc_reversion.html`, tabla `oc_reversion_kardex`
  = OCReversionKardex): para una OC mal digitada (6 MT en vez de 1 UN) o DUPLICADA que ya sumó al Kardex.
  · Pide: ROLES_SOLICITAN_REVERSION (admin, almacen) desde Ingresos pendientes → "Ya ingresados" (botón en la tarjeta) o el detalle
    (`oc_reversion_solicitar`). Modo CORREGIR (ítems elegidos; la orden vuelve a Logística como DEVUELTA, entra al historial de devueltas)
    o DUPLICADA (todo; se elige la correcta y se anula con `_dup_anular` → mapeo). Vista previa del stock (`_rev_ingresados`, no deja si no alcanza).
    Mientras está PENDIENTE no cambia nada y `_oc_bloqueo_devuelta` impide ingresar más de esa orden. Aviso OC_REVERSION a Logística.
  · Confirma: ROLES_CONFIRMAN_REVERSION (solo logistica, por ahora) `oc_reversion_confirmar` (todo o nada): `_eliminar_mov_auditado`
    (eliminar.py, el mismo de "Eliminar") de cada movimiento → stock descontado, saldos posteriores corregidos, copia en MovimientoEliminado
    con `orden_compra_id` y `reversion_id`; quita la marca de ingresado (entrega-ítems e ítems, fecha_kardex). DUPLICADA pagada: no deja
    (Gerencia quita el pagado primero). `oc_reversion_rechazar` (Logística rechaza con nota; quien la pidió o Gerencia la cancela: cancelar=1).
  · Se ve: panel en el detalle y en la tarjeta de Ingresos (`rv.panel`), chip en la lista de OC ("Reversión por confirmar" /
    "Kardex revertido −6 SKU", `rv.chip` con `_rev_mapa` cacheado en `g`), eventos REVERSION_PEDIDA / REVERSION / REVERSION_NO, y en
    "Movimientos eliminados" la etiqueta "↩ Reversión de OC" + filtro `tipo=oc`. El Kardex ya no dice "deshacer" para los de OC: apunta aquí.
  · Desde los Kardex (v28.1): en cada ENTRADA de una OC (Anclajes e Import Bolts) `rv.kardex_link` muestra "↩ Revertir ingreso (OC)"
    (admin, almacen) o "Reversión por confirmar". Lleva a la página `oc_reversion_ver` (/ordenes/<id>/reversion, `oc_reversion.html`,
    roles de Ingresos): lo que entró, el pedido pendiente (Logística confirma ahí) o el formulario (se abre solo con ?abrir=1); ?desde= vuelve al Kardex.
    Los avisos OC_REVERSION / OC_REVERSION_LISTA llevan a esa página (Almacén no puede abrir el detalle de la OC).
  · Dónde lo ve Logística (v28.2): aviso amarillo arriba de TODAS las páginas ("N reversión(es) de ingreso al Kardex por confirmar",
    context processor `_rev_ctx` → `rev_por_confirmar`, en base.html) que lleva a la lista `oc_reversiones` (/ordenes/reversiones,
    `oc_reversiones.html`: pendientes con Confirmar/Rechazar + historial); también la campana (OC_REVERSION) y el link en Ingresos pendientes.
  · OJO modelos nuevos: app.py solo importa sus modelos; un módulo con modelo nuevo hace `from models import ...` arriba
    (v28 falló en producción por eso: NameError OCReversionKardex). `_asegurar_rev()` crea tabla/columnas al arrancar y reintenta
    en before_request (oc_reversion*, kardex_eliminar*, kardex_eliminados) si falló.

## Avisos de Windows

- Quién recibe qué (`TIPOS_NOTIF` en `notificaciones.py`; cada usuario lo cambia en Campana → Configurar):
  Gerencia: OC/OS por aprobar. Logística: aprobadas, rechazadas, requerimientos nuevos.
  **Jefe de Almacén (rol `almacen`)**: solo `ING_PENDIENTE` (material conforme por ingresar al inventario y OS terminadas,
  "Ingresos pendientes (OC)") e `INSUMO_PENDIENTE` (compras de insumos internos conformes, "Pendientes de Orden de Compra",
  Anclajes o Import Bolts). Se crean al dar la conformidad (`oc_conforme`) o al cerrar el saldo (`_notif_por_ingresar`).
  Salen en la sección "Por ingresar" de la campana, calculada de las órdenes (`_notif_por_ingresar_json`): desaparecen
  solas al ingresarlo y se recuerdan cada X min mientras sigan pendientes. Su aviso de Windows se queda hasta cerrarlo.
- Página abierta: la campana (cada 30 s). Pestaña cerrada pero navegador abierto: Web Push (`push.py`).
- Navegador cerrado del todo / PC recién prendida: Programa de avisos (`agente.py`). Se instala en
  `%LOCALAPPDATA%\AvisosImportBolts` y arranca con Windows (acceso directo en la carpeta Inicio del usuario).
  No necesita administrador. Usa la misma configuración del usuario (tipos, recordar cada X min).

## Gráficos: base común (`templates/_graficos.html`) y plan de mejora

- Uso: `{% import '_graficos.html' as gr %}`, `{{ gr.estilos() }}`, `{{ gr.botones_moneda('grMoneda', 'PEN') }}` y al final
  `{{ gr.librerias() }}` (carga Chart.js 4.4.0 UNA vez y crea `window.GR`). Sin plugins externos: las etiquetas de valor
  (plugin propio `grEtiquetas`, formato en `dataset.grFormato`) y la línea de promedio / mejor precio se dibujan ahí mismo.
- Colores fijos: soles azul `#0B3D91`, dólares verde azulado `#0f766e`; verde = mejor / a tiempo, ámbar = alerta / ahorro,
  rojo = solo lo malo. Categorías sin significado con `GR.CAT` (sin rojo ni verde). Montos cortos "S/ 125 mil" (`GR.fmtCorto`).
- Funciones: `GR.barras` (columnas + promedio), `GR.barrasH` (top N + "Otros", valor y %, nombre completo en el tooltip, clic),
  `GR.historial` (fechas a su distancia real + línea del mejor precio), `GR.monedaGlobal` (botones S/ | US$ que redibujan todo),
  `GR.vacio` (mensaje "sin datos"). Cada canvas guarda su gráfico y se destruye antes de redibujar.
- Mejores precios · CONSULTA RÁPIDA POR ÍTEM (`vista=rapido`): para trabajadores y Gerencia. Buscador grande; por defecto solo lo
  comprado MÁS DE UNA VEZ (`todos=1` = todo). Una tarjeta por producto (moneda + U.M.): MEJOR PRECIO (verde, proveedor, fecha, empresa
  que compró, OC), ÚLTIMA COMPRA (▲ % más caro o ✔ al mejor precio) y "PARA LA PRÓXIMA COMPRA" (a quién pedir precio, cuánto más se pagó,
  ahorro posible). "Ver todas las compras" = ranking + tabla. Cada OC abre `menu_docs_oc(..., detalle_url=...)`: abrir la orden en el
  sistema, PDF (abrir / descargar) y sus documentos. Sin indicadores arriba. Producto: `compras` (más nueva primero) y `empresas`.
  Chips "Qué ver": Todo / Solo OC (sin servicios) / Solo servicios (OS) / Productos del inventario / Insumos / Uso directo (tipo + clase).
- Filtros FAMILIA, CALIDAD y CÓDIGO (inventario general o insumos) en todas las vistas de Mejores precios: select con buscador
  (`select.filtro-s2` + `static/js/filtros.js`, como en los inventarios): se elige o se escribe y busca por coincidencia sin tildes.
  Calidades y códigos según la familia elegida (`opciones_familia/calidad/codigo`).
- Mejores precios (v16): resumen sin donas ni doble eje; moneda global; condición de pago por MONTO sin IGV (antes con IGV)
  y n° de órdenes en el tooltip; clic en un proveedor → vista "Por producto" filtrada por él (`res.prov_graf`).
- Más funciones (v17): `GR.mini` (mini tendencia de los KPIs), `GR.pareto`, `GR.proceso` (línea del proceso: mediana vs meta,
  rojo si pasa la meta), `GR.semaforo` (barra 100% por proveedor), `GR.burbujas` (matriz de riesgo con cuadrantes: `data.grCuadrantes`).
  En barras apiladas el valor va dentro del tramo (`dataset.grDentro`). Montos cortos propios: "850 · 12.5 mil · 1.2 M".
- Plan: Fase 3 (v18) precios finos (pesas, Pareto del ahorro, cascada precio/volumen,
  ahorro vs. compra anterior). Fase 4: dashboards de ventas / admin / insumos con esta base; PPV cuando exista precio estándar.

## Órdenes de compra (lista): botón "🌐 Importaciones" (solo importaciones) y filtro "Importación" (todas / solo importaciones /
   solo nacionales) = parámetro `importacion=si|no`; se mantiene al cambiar de pestaña.

## Reportes de compras: tablero (`modulos/compras/reportes.py`, `templates/oc_reportes.html`)

- Cuentan las órdenes APROBADAS (aprobada, llegó, conforme) por FECHA DE LA ORDEN. Montos SIN IGV (`_oc_monto` = subtotal) igual que
  Mejores precios; `?igv=1` = con IGV. Soles y dólares nunca se suman: botones S/ | US$ redibujan los gráficos.
- Comparación ▲▼: periodos de 6 a 12 meses contra las mismas fechas del año anterior; periodos cortos contra el periodo anterior del mismo largo.
- FILTRO CRUZADO (`FILTROS_CRUZADOS_OC`): clic en una barra (proveedor, empresa, área, motivo, cliente, solicitante) recarga con
  `?prov=...` (etc.) y TODO el tablero queda filtrado (chips con ✕ para quitar). Clic en un mes = solo ese mes.
- Pestañas (se recuerdan con `#operativa`), cada una se dibuja al abrirse. Modo presentación: pantalla completa sin menú ni filtros.
- Ejecutiva: resumen accionable (`_oc_insights`: gasto vs anterior, Pareto 80%, OTIF, proveedor más atrasado con botón de filtro,
  paso fuera de meta, órdenes detenidas con botón "Aprobarlas / Verlas"), KPIs (gasto S/ y US$, órdenes, OTIF), gasto por mes,
  por empresa, Pareto de proveedores, área / motivo / cliente / solicitó, y tablas exactas plegables.
- Operativa: órdenes DETENIDAS AHORA (`_oc_detenidas`, no dependen del periodo): por enviar, por aprobar, esperando al proveedor
  (fuera de meta si pasó la fecha prometida), falta conformidad, falta ingresar al inventario; clic = ventana con las órdenes.
  Línea del proceso (mediana vs meta), semáforo (desde `MIN_ORDENES_RANKING_OC` = 3 órdenes juzgadas), matriz de riesgo
  (alerta desde `ATRASO_ALERTA_PCT_OC` = 25%), OTIF por motivo y tabla de tiempos.
- OTIF (`_oc_otif_orden`): llegó TODO (sin saldo cerrado) a más tardar en la fecha prometida; las que aún están en plazo no se juzgan.
  Motivos: ok / tarde / incompleto / no_llego.
- Metas por paso: `METAS_PASOS_OC` (días); se pueden cambiar con SystemConfig `oc_metas_pasos` = JSON (p. ej. {"enviada_aprobada": 2}).
- Entregas de muchas órdenes en 2 consultas (`_oc_entregas_de`). Excel: gasto, atrasos, OTIF, tiempos con meta, detenidas y órdenes.

## Personal y permisos (v40, modulos/personal/)

- **Lista ÚNICA de trabajadores** = `insumo_trabajador` (InsumoTrabajador). v40 le agrega `codigo_marcador` (101–144, igual que ZKBio Time),
  `dni`, `fecha_ingreso`, `turno` (clave de `TURNOS_RH`), `rh_area_id` (área de planilla), `user_id` (su usuario del sistema) y `celular`
  (`_asegurar_rh` las crea al arrancar y reintenta en cada petición si falló: el modelo las lee en TODO el sistema).
  Se edita en Personal → Trabajadores (`rh_trabajadores`, `rh_trabajador_guardar`) o en Insumos → Configuración → Trabajadores: es la
  misma fila, sale en la tableta y en permisos. El PIN es el mismo (`_pin_por_defecto` ahora también mira el DNI). Insumos no deja borrar
  a quien tiene permisos (solo desactivar). "Cargar los 44 del marcador" (`rh_trabajadores_cargar`, lista `PERSONAL_MARCADOR_RH`):
  primero muestra con quién vincula cada uno (`_rh_buscar_coincidencia`: código, nombre igual o parecido) y no repite.
- **Áreas de planilla** (`RhArea`, 11 sembradas = departamentos del marcador) con `jefe_user_id` y `suplente_user_id` (`rh_areas`).
  Sin jefe, o si el permiso es del propio jefe y no hay suplente → aprueba Gerencia (`_rh_aprobadores`). Distintas de las áreas de GASTO de insumos.
- **Turnos** `TURNOS_RH` (los 8 del PDF de ZKBio Time + SIN_TURNO de Vigilancia). Refrigerio 13–14 L–V. `_rh_desglose` calcula día por
  día lo que toca un permiso (días de trabajo y horas de jornada; domingo y el sábado de los "sin sábado" no cuentan). Sin turno asignado = Oficina.
- **Tipos** `TIPOS_PERMISO` (modalidad DIAS/HORAS/AMBAS, tratamiento sugerido, sustento OBLIGATORIO/RECOMENDADO, `jefe` False = licencias con
  documento que no pasan por el jefe, `lugar` = comisión de servicio). **Tratamientos** `TRATAMIENTOS_RH`: CON_GOCE / SIN_GOCE (se descuenta) /
  A_CUENTA_VAC / COMPENSA. **Estados**: PENDIENTE_JEFE → PENDIENTE_RRHH → APROBADO, o RECHAZADO / ANULADO. Número `PER-AAAA-0001` (reintenta si choca).
- **Quién registra** (`_rh_crear_permiso`): PORTAL (trabajador sin usuario, `/permisos` con código o DNI + PIN, 15 min, 5 fallos = bloqueo; NO es la
  tableta), USUARIO (su propio permiso desde su sesión: siempre pasa por su jefe), JEFE (a nombre de su gente: su paso queda aprobado),
  RRHH (Gerencia aprueba al registrarlo; RRHH puede marcar "el jefe ya lo autorizó"). Nadie valida su propio permiso (salvo Gerencia).
  Valida: no se cruza con otro permiso vivo, cae en días/horas de su turno, regularizar hasta 60 días atrás (portal 30; RRHH sin límite).
- **Avisos**: tipos PER_POR_APROBAR (al jefe/suplente puntual, `_rh_avisar`), PER_POR_VALIDAR (rol rrhh; admin si lo activa) y PER_RESUELTO
  (al trabajador con usuario y a quien lo registró). Se agregan a `TIPOS_NOTIF` y se recalcula `ROLES_NOTIF` (la campana se activa para más roles).
- **Contabilidad del mes** (`rh_contabilidad`, `?excel=1`): permisos vivos recortados al mes, por trabajador (con goce / sin goce días y horas /
  vacaciones / compensa / comisión / sin decidir) y el detalle. Papeleta para imprimir (`rh_permiso_papeleta`). Documentos en S3 `personal/permisos/<N°>/`.
- Menú: `_rh_menu.html` (en base.html, para todos los roles salvo tableta/visor/auditor; contadores de "por aprobar" y "por validar") y `_rh_nav.html`.
- **Siguiente (Fase 2)**: importar las marcaciones de ZKBio Time (Excel o su API) por `codigo_marcador`, cruzarlas con los tickets: asistió /
  tardanza / falta justificada / falta SIN ticket. Fase 3: cierre del mes (descuentos y horas extra 25 %). Fase 4: saldo de vacaciones.

## Cotizaciones (v41, modulos/cotizaciones/)

Reemplaza EN EL MENÚ a "Nueva Cotización" (/nueva_venta) y "Gestión Comercial" (/historial_ventas). El módulo antiguo sigue
intacto (código, tablas Order/OrderDetail, picking, dashboards): solo salió del menú; Gerencia puede entrar por su dirección.

- **Para qué**: que cada vendedor arme rápido SUS cotizaciones y las ordene, SIN revisión de Gerencia y SIN Picking.
  Pasar a VENTA es solo un estado comercial: **no mueve stock** (las salidas siguen siendo de Almacén en el Kardex).
- **Quién**: `ROLES_COT` = vendedor, admin, administracion (cada uno arma las suyas). `ROLES_COT_VEN_TODO` = admin: Gerencia ve las de
  todos (filtro por vendedor) en solo lectura; solo el dueño edita, cambia el estado, adjunta la OC o anota.
- **Tablas propias** (se crean solas al arrancar, `_asegurar_cot`): `cotizacion`, `cotizacion_item`, `cotizacion_kit_comp`,
  `cotizacion_evento`, `cotizacion_doc`, `cot_contacto_baja`. Los nombres de columnas son los de Order/OrderDetail (el formulario y el PDF
  funcionan igual). Cliente (`client`), contactos (`client_contact`) y productos son los de siempre. Los ítems guardan copia de código,
  descripción y U.M. (el PDF no cambia si luego editan el producto).
- **Número**: único de la empresa por año, `COT-2026-0001` (`_cot_numerar`, con reintento si dos guardan a la vez). Se pone al guardar
  la primera vez (borrador). Como nada se borra, no quedan huecos. Si se corrige una que ya no es borrador → `revision` +1 y se muestra
  `COT-2026-0001-R1` (`numero_visual`); la versión anterior queda en el historial (evento EDITADA con su copia en JSON, "Ver versión anterior").
  No choca con los números viejos `COT-000NN` (= Order.id).
- **Estados** (`ESTADOS_COT`): BORRADOR → ENVIADA → APROBADA (el cliente aceptó; N° y archivo de su OC opcionales) → VENTA, o PERDIDA
  (motivo obligatorio) / ANULADA (motivo obligatorio; **Restaurar** vuelve a `estado_previo`). El vendedor los cambia libremente
  (`cot_estado`); todo queda en `cotizacion_evento`. Se edita en BORRADOR, ENVIADA y APROBADA (`ESTADOS_COT_EDITABLES`).
  Motivos (`MOTIVOS_COT`): los mismos grupos que usaba Gestión Comercial.
- **Nada se borra**: no hay botón de eliminar cotizaciones. La OC del cliente se reemplaza y la anterior queda NO vigente
  (`cotizacion_doc.vigente`, S3 `cotizaciones/<N°>/`). Los contactos se **desactivan** / reactivan desde el formulario
  (`cot_contacto_baja`, sin tocar `client_contact`; queda en ClientContactLog como DESACTIVADO / REACTIVADO).
- **Formulario** `templates/cot_form.html`: COPIA de `nueva_venta.html` (cliente + SUNAT, directorio, contactos, inventario Anclajes /
  Import Bolts, fabricación, armados, descuentos, moneda y T.C.) que guarda en `/cotizaciones/guardar` (`cotGuardar`; el servidor
  recalcula todos los montos). Botón "GUARDAR COTIZACIÓN" guarda directo; "Ver resumen antes de guardar" abre el resumen de siempre.
  Contactos: `/cotizaciones/api/contactos/<ruc>` (activos e inactivos) y `/cotizaciones/api/contacto/<id>/desactivar|reactivar`.
- **PDF**: la MISMA plantilla `pdf_cotizacion.html` (xhtml2pdf), ruta `cot_pdf` (`?ver=1` para verlo en el navegador).
- **Pantallas**: `cot_lista.html` (pestañas por estado con contadores, búsqueda, fechas, vendedor para Gerencia, montos por moneda,
  "Vence en / Vencida" según la validez, menú de estado), `cot_detalle.html` (datos, ítems, OC, historial y notas de seguimiento),
  `_cot_acciones.html` (JS de estado / OC / duplicar) y `_cot_menu_estado.html`. **Duplicar** crea un borrador nuevo con su número.
- **v41.1 · Armado rápido** (`cot_form.html`, bloque "v41.1" al inicio y script final): diseño compacto (moneda y T.C. en el encabezado,
  cliente / contacto / entrega y condiciones en la izquierda; ítems, detalle y movimientos en la derecha). Ya NO salen los avisos de
  "Inventario actualizado". El catálogo COMPLETO del inventario se carga una vez (`/cotizaciones/api/productos?inv=`, con el stock del mismo
  código en la otra empresa en `otro`) y se busca en el navegador: por palabras en cualquier orden y sin tildes (no hace falta elegir
  familia; Familia y Calidad son filtros opcionales con buscador). Al elegir un producto: stock en Anclajes e Import Bolts con sus 3 últimos
  movimientos y aviso "Tomarlo de la otra empresa" si allí hay más. Una cotización SÍ puede mezclar productos de Anclajes e
  Import Bolts (no mueve inventario): cada ítem guarda su empresa y la cabecera queda `origen_inventario = MIXTO`
  (`obtenerInventarioBloqueado()` devuelve null; al editar una MIXTA el selector abre en Anclajes).
  Panel "Stock y últimos movimientos de los ítems" del carrito (`/cotizaciones/api/movimientos?skus=&n=`, sin precios de compra).
  Atajos: Enter en cantidad o precio = Añadir; F2 = buscar producto. Las funciones antiguas se envuelven (aplicarProductoAlPanel,
  cambiarInventario) o se reemplazan (cargarProductos, cargarCalidadesVenta, buscarPorCodigoExacto); los IDs del formulario no cambiaron.
- **v41.1 · Stock informativo por ítem** (nunca bloquea): `templates/_cot_stock_fichas.html` (`CotFichas.render`, en el armado y en el
  detalle) muestra por código una pestaña con el stock en las dos empresas, la COBERTURA (OK = alcanza en su empresa / COMPLETA =
  alcanza sumando Anclajes + Import Bolts, con botón "Completar con …" que parte la línea al mismo precio / FALTA) y, por empresa, el
  resumen del Kardex (`_cot_ficha_empresa`): carga inicial por Excel ("Saldo Inicial…"), última entrada y salida REALES (sin saldo
  inicial ni ajustes "Conteo Físico"), último conteo físico (`ultimo_ajuste_auditoria_fecha` / `_conteo_por`), N° de movimientos y
  semáforo de frescura (≤30 d al día, ≤90 d revisar, más = sin movimiento hace tiempo; `COT_DIAS_RECIENTE/MEDIO`) + nota de confirmar
  el stock físico con Almacén. Al guardar ya NO se pregunta por el stock. Foto al cotizar: `cotizacion_item.stock_origen / stock_otro`
  y `cotizacion.alerta_stock` (OK / COMPLETA / FALTA, `_cot_alerta_stock`; columnas agregadas solas con `_agregar_columnas_si_faltan`);
  la lista muestra la empresa (ANC / IB / ANC+IB) y el icono de alerta; el detalle, "Stock al cotizar" y el stock actual.
- **v41.2 · Configuración (solo Gerencia)** `/cotizaciones/configuracion` (`cot_config.html`, tabla `cot_config` clave → JSON, `_cot_cfg()`
  la lee una vez por petición sobre `COT_CFG_DEFECTO`): listas de condición de pago, validez (debe tener el N° de días: calcula el
  vencimiento), motivos de perdida / anulación ("Otro" siempre se agrega), días del semáforo y **campos adicionales** (texto, número,
  lista, sí/no, fecha; obligatorio; sale en el PDF; sección Condiciones o Entrega; activo). Los campos no se borran: quitados o
  desmarcados quedan `activo=False`. Valor por cotización en `cotizacion.campos_extra` (JSON con copia de la etiqueta; `c.extras`),
  validado en `_cot_leer_campos`; en el PDF salen bajo OBSERVACION (`campos_extra`; el módulo antiguo no lo manda).
- **v41.2 · Clientes y contactos** `/cotizaciones/clientes` (`cot_clientes.html`): cartera (vendedor: clientes que cotizó o donde guardó
  contactos / rubro, o que creó, `_cot_ids_cartera`; Gerencia: todos, filtro por vendedor) con N° de cotizaciones por estado, cotizado
  y vendido (en su moneda y "equiv. USD" = soles ÷ T.C. de cada cotización, `_cot_metricas`), filtros (estado, fechas, búsqueda incl.
  contactos, orden) y **Excel** (`cot_clientes_excel`: hojas Clientes, Contactos, Cotizaciones). Ficha `/cotizaciones/clientes/<id>`
  (`cot_cliente.html`): cotizado / aprobado / vendido / tasa de cierre, contactos con lo vendido a cada uno (por `contacto_id`) y sus
  cotizaciones por estado. Pestañas del módulo: `_cot_nav.html`. Menú: "Clientes y Contactos" y "Config. Cotizaciones" (Gerencia).
- Semáforo explicado a los vendedores: leyenda "¿Qué significa?" en las fichas (`CotFichas.leyenda`) y ayuda en cada etiqueta.
- **v41.3 · Estados ORDENADOS** (`_cot_acciones(c)`, ruta `cot_estado` con `accion` + `hacia`): avanzar en orden Borrador → Enviada →
  Aprobada → Venta (se puede saltar hacia adelante); RETROCESO solo un paso y con motivo escrito; PERDIDA (antes de Venta) / REAPERTURA
  (vuelve al estado previo, con motivo); ANULACION desde cualquier estado (guarda `estado_previo` = desde dónde) / RESTAURACION (con
  motivo). Cada cambio queda en `cotizacion_evento` con `tipo_mov`, `estado_desde`, `estado_hacia`, `motivo_categoria` (columnas nuevas).
  Motivos agrupados con color y descripción (`MOTIVOS_DEFECTO`, los del módulo antiguo de Gestión Comercial; en Configuración se editan
  con "# Grupo" y "Motivo | descripción", claves `motivos_perdida_g` / `motivos_anulacion_g`). Modales en `_cot_acciones.html`
  (`cotAccion`), menú en `_cot_menu_estado.html`, línea de avance en `_cot_stepper.html` (importar `with context`).
  Lista rediseñada (tarjetas por estado con monto equiv. USD, "Anuladas estando en…", marcas de retroceso / restaurada / reabierta,
  botón del siguiente paso). Gerencia: pestaña **Movimientos de estado** `/cotizaciones/movimientos` (`cot_estados.html`): conteos,
  matriz "desde qué estado", motivos más usados y detalle filtrable.
- **v41.4 · Lista y aviso por ítem.** Filtros de `cot_lista`: periodos rápidos (`PERIODOS_COT` / `_cot_rango_periodo`: hoy, semana,
  mes, mes anterior, 30 días, 3 meses, año; o fechas a mano), **cliente cotizado** (select con buscador por RUC o nombre, solo clientes
  que el vendedor ya cotizó; Gerencia: todos), empresa (ANC / IB / mixta), moneda y en "Más": vencimiento (por vencer ≤3 días / vencidas),
  OC (con / sin), solo con alerta de stock y orden (recientes, antiguas, mayor monto en equiv. USD, próximas a vencer). Chips de filtros
  activos (se quitan con un clic) y total listado (`_cot_usd_q`). Montos de las tarjetas con 2 decimales (también en Clientes).
  Armado: el cuadro de stock de las 2 empresas ya no se desborda (`minmax(0,1fr)`); aviso por ítem `CotFichas.aviso(resumen, inv)`
  según el Kardex de la empresa desde donde se cotiza: **Sin movimientos** (rojo, recomienda revisar stock físico antes de cotizar),
  sin movimiento hace tiempo (naranja), revisar (amarillo), al día (gris, igual recuerda confirmar). Sale en el cuadro de stock, en cada
  fila del carrito (`pintarAvisos`, `#czAvisoResumen` con el conteo) y en las fichas (borde rojo/naranja; también en el detalle).
- **v41.4 · Ítem LIBRE** (botón "Libre" en Agregar ítem, `item_type='LIBRE'`): lo que no está en el inventario (a pedido, importación,
  fabricación especial, suministro, flete...). Título opcional en negrita (sugerencias), descripción libre de varias líneas (obligatoria,
  hasta 2000 caracteres; en el PDF los saltos de línea se respetan), código opcional (del cliente, plano o proveedor; en el PDF "-" si
  no hay) y U.M. libre (UND, JGO, KG, M, LOTE...). Sin stock ni Kardex, no genera alerta de stock. Fabricación: ahora también con U.M.
  elegible (antes siempre SRV). La cantidad sigue siendo entera (columna `cantidad` Integer).
- **v41.4 · Excel separado por vendedor.** El vendedor SIEMPRE descarga solo lo suyo (sus cotizaciones, su cartera y los contactos que
  él registró; el parámetro `vendedor` se ignora). Gerencia: botón con menú "General (todos los vendedores)" o "Solo un vendedor".
  Dos descargas con los filtros de la pantalla: `/cotizaciones/excel` (`cot_lista_excel`, usa `_cot_filtros_lista` = mismos filtros
  que la lista; hojas Resumen, Cotizaciones, Items) y `/cotizaciones/clientes/excel` (Resumen, Clientes, Contactos, Cotizaciones,
  Items). Helpers `_cot_xls_*`: tablas de Excel con filtro y orden por columna, fechas reales, montos con 2 decimales; hoja Resumen
  con de quién es la data, filtros, totales por estado y (general) resumen por vendedor con % de cierre. Se quitaron columnas que no
  sirven al vendedor (Estado SUNAT, Condición SUNAT, fecha de registro); se agregaron ubicación (departamento, provincia, distrito),
  rubro, empresa, valor venta / IGV / total, condición de pago, fechas de aprobación / venta y el detalle de ítems.
  Filtros por **departamento** en la lista (`dep`, en "Más") y por departamento y **rubro** en Clientes (la búsqueda también encuentra
  distrito / provincia). Gerencia "general" en Clientes muestra solo clientes del módulo (cotizados o con contactos), no toda la base.
- **v41.4 · Acceso:** solo `vendedor` y `admin` (Gerencia) — `ROLES_COT` y el bloque "Comercial" de `base.html` (antes también
  `administracion`). Vendedor: Nueva Cotización, Mis Cotizaciones, Clientes y Contactos. Gerencia además: Movimientos de estado y
  Config. Cotizaciones. Cualquier otro rol recibe 403 aunque escriba la dirección.
- **v41.4 · PDF en otra pestaña:** `cot_pdf?ver=1` lo abre en el navegador (inline, `Cache-Control: no-store` para ver siempre
  la última versión). Botón "Ver" en la lista, en la ficha del cliente, en el detalle y en el aviso al guardar; "Descargar" aparte.
- **v41.5 · 4 estados:** COTIZADA → APROBADA (el cliente aceptó; OC), más PERDIDA (desde Cotizada o Aprobada) y ANULADA (desde
  cualquiera). Se unieron Borrador + Enviada = Cotizada y Aprobada + Venta = Aprobada. `_cot_migrar_estados()` (en `_asegurar_cot`,
  se puede correr muchas veces) pasa `estado` y `estado_previo` de los datos antiguos y copia `fecha_venta` a `fecha_aprobada` si
  faltaba; el historial (`cotizacion_evento`) conserva los nombres antiguos y se muestra con `ESTADOS_HIST` (`ESTADOS_ANTIGUOS`,
  `ESTADO_AHORA`). Solo Cotizada se edita (Aprobada: "Regresar a Cotizada" con motivo). Revisión -R1: solo si se corrige otro día
  distinto al de la creación / última corrección (`_cot_crea_revision`); el mismo día es corrección sin revisión. "Todas" = sin
  anuladas (`ESTADOS_COT_VIVOS`); ya no existe "En curso". Enlaces antiguos con `vista=BORRADOR/VENTA/curso` siguen funcionando.
- **v41.5 · Montos SIN convertir:** tarjetas de la lista con S/ y $ por separado y cuántas cotizaciones en cada moneda (`por_mon`,
  `_cot_mon_q`); Clientes (cotizado / aprobado en S/ y $), ficha del cliente y Excel (Total S/ y Total US$, Cotizado / Aprobado S/ y
  US$, resumen por estado y moneda). "Vendido" pasó a llamarse "Aprobado". Solo el orden "Mayor monto" usa el T.C. internamente.
- **v41.6 · Vuelve VENTA, con comprobante:** COTIZADA → APROBADA → VENTA (+ PERDIDA antes de Venta, ANULADA). Para pasar a Venta
  hace falta al menos un comprobante vigente: OC, factura o voucher de pago (`TIPOS_DOC`, `_cot_tiene_comprobante`); el número
  (N° de OC / factura / operación) es recomendado. `cotizacion_doc.numero` (columna nueva). Varios archivos por cotización y por
  tipo; nada se borra: "Quitar" deja el documento NO vigente con motivo (una Venta no puede quedarse sin comprobante).
  Rutas: `POST /cotizaciones/<id>/documentos` (`cot_docs_subir`: tipo_doc, numero_doc, archivos[]), `POST /cotizaciones/documento/
  <id>/quitar`, `GET /cotizaciones/<id>/documentos.zip`; `cot_estado` acepta los mismos campos al pasar a Aprobada / Venta.
  Pantalla: componente `CotAdj` en `_cot_acciones.html` (pegar captura con Ctrl+V, arrastrar o elegir; vista previa; PDF/JPG/PNG/WEBP
  hasta 10 MB, máx. 10 a la vez; las capturas pegadas se renombran `captura_<fecha>_n.png`), `cotAdjuntar`, `cotQuitarDoc`.
  Detalle: tarjeta "Comprobantes" con miniaturas, ver en pestaña / descargar / .zip; pegar o soltar archivos en cualquier parte del
  detalle abre "Adjuntar". Lista: columna Comprobantes. Excel: Fecha venta y Comprobantes. "Aprobado (por concretar)" y "Vendido"
  vuelven a ir por separado. Migración: si v41.5 había pasado una Venta a Aprobada (tiene `fecha_venta`) vuelve a Venta, y el
  `estado_previo` de anuladas / perdidas se corrige con el historial.
- **v41.7 · Dos empresas que emiten (Anclajes / Import Bolts):** `cotizacion.empresa` (columna nueva; las de antes = ANCLAJES con
  su mismo número). Correlativo propio por empresa y año (mismo formato COT-AAAA-NNNN); unicidad (empresa, anio, correlativo) y
  (empresa, numero) — `_cot_migrar_empresa()` cambia los índices en Postgres. "Siguiente número" opcional por empresa (solo para ese
  año; debe ser mayor al último). Selector "Cotiza como" en el formulario (fijo al guardar; cambia logo e inventario si el carrito
  está vacío). Permisos: Gerencia marca en Configuración por qué empresa puede CREAR cada vendedor (`permisos_empresa`,
  `_cot_empresas_de`; sin configurar = solo Anclajes; Gerencia siempre las dos); quitar el permiso no toca lo ya hecho (se puede
  corregir, no crear ni duplicar). Datos editables por empresa en Configuración (`cfg['empresas']`: razón social, RUC, líneas de la
  cabecera, logo de static/img, correo por defecto, cuentas bancarias con banco / moneda / cuenta / CCI / nota y orden). El PDF
  (`pdf_cotizacion.html`, compartido con Nueva Venta) usa `empresa_pdf` si viene: cabecera y cuentas en tabla 2×2 con logos de
  `static/img/bancos/` (mismo diseño que la imagen de Anclajes). Anclajes sigue con la imagen `bancos.png` hasta que Gerencia pulse
  "Pasar la imagen a lista editable" (`CUENTAS_ANCLAJES_IMAGEN`, revisar antes de guardar). "Ver PDF de ejemplo"
  (`cot_config_pdf_prueba`). Lista: etiqueta y filtro "Emite" (`emisora`); el filtro de antes ahora se llama "Inventario". Excel:
  columnas Emite e Inventario. Perfil (`perfil_usuario` en app.py): cada usuario edita su **cargo** (`cargo_formal`, firma del PDF).
  Logos: `_cot_logo_rec(nombre)` recorta los márgenes blancos (Pillow) y guarda la copia en la carpeta temporal (`cot_logos/`);
  la usan el PDF (logo alargado → columna de 34% y 185pt; cuadrado → 20% y 95pt) y la pantalla (`/cotizaciones/logo/<emp>`,
  `cot_logo`). El formulario muestra el logo grande en un recuadro del color de la empresa y el borde del encabezado cambia de color.
  Import Bolts: el logo se separó en `logo_import_icono.png` (tuerca, izquierda) y `logo_import_texto.png` (nombre + "Fabricación e
  importación"); `logo_titulo` (Configuración → "Nombre en el PDF") reemplaza al título en texto para no repetir el nombre.
- **v41.8 · Logística también cotiza:** `ROLES_COT` = vendedor, logistica, admin (menú "Comercial" en `base.html` incluido).
  Logística funciona igual que un vendedor (ve y descarga solo lo suyo) y aparece en Configuración → permisos por empresa
  (`ROLES_COT_ARMAN`); si Gerencia nunca le configuró empresas, puede cotizar por las dos (el vendedor sin configurar: solo Anclajes).
- Pendiente / ideas: que la VENTA alimente los dashboards de toneladas, avisos de cotizaciones por vencer, exportar a Excel.

## Verificación por bulto (v43, modulos/verificacion/)

- Para revisar un almacén abierto (paletas y bultos sueltos; empezó por ALMACÉN 2). Es un conteo DIRECTO, no ciego: quien
  verifica VE lo que dice el sistema. **No cambia el stock** (las diferencias se ven en el Resumen y las corrige Gerencia).
- Roles: `VERIF_ROLES` = admin, almacen, auditor_stock (verifican); `VERIF_ROLES_GESTION` = admin, almacen (crean / cierran /
  editan la verificación, anulan cualquier bulto, quitan packing lists); `VERIF_ROLES_VER` suma logistica y administracion
  (solo abrir la ficha de un bulto por el QR). Menú: "Verificación por bulto" en el menú del auditor, en Auditoría
  (admin / almacén) y un botón en la pantalla de inicio del auditor.
- **Verificación** (`VerifCampana`): nombre + ubicación principal (`almacen`, se propone en cada bulto) + nota; ABIERTA / CERRADA.
- **Bulto** (`VerifBulto`) = UN producto en una paleta o un bulto suelto (una paleta con 3 productos = 3 bultos con la misma
  `ref_bulto`). N° de etiqueta = `V-<id 5 dígitos>` (`numero`). Ubicación y referencia en TEXTO LIBRE.
  Empresa: ANCLAJES / IMPORTBOLTS (con `product_id` / `product_importbolts_id`) o NINGUNO (material que no está en el
  sistema, con descripción libre). Conteo: cajas × pzas por caja + sueltas, o el total directo. Packing OPCIONAL
  (`packing_ref` + `cantidad_packing` → "cuadra / sobran / faltan"). Foto del sistema al verificar (`stock_sistema`,
  `stock_otra`, `ubicacion_sistema`). Hasta 3 fotos (S3 `verificacion/<campaña>/<bulto>/`). Historial en `historial_json`.
  Editar: quien lo verificó o Almacén/Gerencia, con la verificación abierta. Anular con motivo (nunca se borra).
  `reimprimir` = se editó después de su última impresión.
- Formulario (celular): 1) dónde (paleta/suelto, ref, ubicación, packing opcional con los PDF adjuntos a mano),
  2) producto: `/verificacion/api/buscar` busca en las DOS empresas (`_filtro_busqueda_flexible`) y dice lo ya verificado;
  `/verificacion/api/ficha` = stock, ubicación, estado y última auditoría en Anclajes e Import Bolts, bultos ya verificados
  del mismo producto y PARECIDOS (`_verif_relacionados`: misma familia, nombre parecido con difflib ≥ 0.72),
  3) cantidad. Al guardar: "Imprimir etiqueta", "Otro producto en esta paleta" (mismos datos de paleta) o "Siguiente bulto".
- Etiquetas (`/verificacion/etiquetas`, POST ids): `VERIF_FORMATOS_ETIQUETA` 8 (105×74, recomendada), 4 (105×148, apilada y
  grande) o 10 (105×57) por hoja A4; "empezar en la etiqueta N°" (el navegador recuerda dónde quedó la hoja, localStorage
  `verif_etq_*`), ajuste fino en mm y borde opcional. Imprimir al 100 % (tamaño real). Cada impresión suma `impresiones`.
  Contenido: EMPRESA en banda negra, N° V-, QR a `/verificacion/bulto/<id>`, producto, cantidad, paleta / packing,
  ubicación, fecha y quién verificó.
- Resumen por producto (`_verif_resumen`): suma de bultos vs stock del sistema HOY (el stock es el TOTAL de todos los
  almacenes) y "en el sistema con ubicación <almacén> y sin verificar" (regex sin tildes: ALMACÉN 2 = ALMACEN 2 - FILA B).
  Excel con 3 hojas: Bultos, Resumen por producto, Sin verificar.
- Tablas creadas al arrancar con `_asegurar_verif()` (no toca tablas existentes).
- v43.1 · Paso 2 con filtros FAMILIA y CALIDAD (inputs con datalist, se puede escribir; `_verif_familias()` = {familia:
  [calidades]} de las dos empresas). Con familia/calidad elegida lista todos sus productos sin escribir nada (hasta 150).
  La lista queda SIEMPRE a la vista (el elegido se marca en azul y su ficha sale debajo). `_verif_marcar_parecidos`:
  resultados de la misma familia con descripción casi igual (difflib ≥ 0.85 sobre `_verif_tokens`) → aviso "Parecido a X:
  este dice «…», ese dice «…», estado …" y las palabras que lo distinguen resaltadas. En la ficha, "Ojo: hay N productos
  casi iguales" con botón "elegir este".
- v43.1 · Packing lists con NOMBRE (`VerifDoc.titulo`, único por verificación) y relacionados a cada bulto
  (`VerifBulto.packing_doc_id`; `packing_txt` = nombre del PDF + referencia escrita). Se suben en la verificación o desde el
  formulario del bulto ("Subir otro packing list" → JSON, queda elegido). Lista de packing lists con N° de bultos (filtro
  `?doc=`), renombrar (`verif_doc_renombrar`). La etiqueta sale con "PL: <nombre>".
- v43.1 · "Corregir cantidad" (`verif_bulto_cantidad`, con motivo): mismo N° V-, queda en el historial y marcado para
  reimprimir. "Editar todo" sigue disponible.
- v43.2 · DEL CONTEO AL STOCK (Resumen por producto, `verif_enviar`): se marcan productos y
  · "Enviar a Revisión de Conteos" (admin, almacen): UN `RegistroAuditoria` por producto con la SUMA de sus bultos
    (sin anaquel/casillero → el panel de aplicar mantiene la ubicación del producto; observaciones = lista de V-),
    en el período elegido o en uno propio "Verificación · <nombre>" (`_verif_periodo`, queda en `VerifCampana.periodo_id`).
    Los bultos guardan `registro_auditoria_id`. Si el conteo sigue PENDIENTE, reenviar lo actualiza; si ya se aplicó o
    rechazó, crea otro. Se aplica en Revisión de Conteos como siempre (ahí se suma con conteos de otros almacenes).
  · "Aplicar al inventario" (SOLO admin): crea el conteo y lo aplica al toque con el "stock a registrar" que confirma en la
    ventana (por defecto el SUGERIDO) y el check "Revisé las cantidades". `_verif_aplicar_registro`: foto de antes,
    stock nuevo, movimiento Kardex "Ajuste por Conteo Físico #id (Verificación por bulto …)" y registro APLICADO.
    SOLO cambia el stock (no ubicación, precios ni estado).
  · Stock SUGERIDO = verificado + entradas − salidas del Kardex DESPUÉS del primer bulto contado (`_verif_mov_desde`,
    sin los ajustes por conteo físico): si se vendió de la paleta después de contarla, no se infla el stock.
  · Estado por producto (`_verif_estado_envio`): Sin enviar / En revisión #id / Aplicado #id / Rechazado / "Cambió
    después de enviar" (se editó, agregó o anuló un bulto: reenviar). NO REGISTRADO: crear el código en el Maestro y
    pasar el bulto a ese producto con "Editar todo".
- v43.3/43.4 · Paso 2: Familia y Calidad son SELECT2 (se abren con toda la lista y tienen buscador). Los resultados salen
  en una caja con título ("Productos de <familia> · <calidad>", N códigos) y UNA FILA POR CÓDIGO (`_verif_agrupar_codigos`:
  el código es el mismo en las dos empresas, viene del Maestro): dentro, un botón por empresa con su stock, ubicación,
  estado y lo ya verificado ("No está en Import Bolts" si no existe). Se toca la EMPRESA donde está registrado el bulto.
  Los parecidos de la ficha también van agrupados por código.
- v43.5 · Resultados ORDENADOS POR CÓDIGO (como todo el sistema; el exacto primero). Filtro ESTADO (select2): todos / "Buen
  estado (sin estado)" / cada estado (catálogo + los que tienen los productos). `_verif_estado` = `_normalizar_estado_producto`.
  También detecta el estado ESCRITO EN LA DESCRIPCIÓN (`estado_desc`, p. ej. "... (OXIDADO)") y lo muestra como
  "En la descripción: OXIDADO"; el filtro lo considera. La etiqueta imprime "ESTADO: X" si el producto tiene estado.
- v43.6 · Check "ES IMPORTACIÓN" en el paso 2 (switch al elegir el producto; viene marcado si ya lo está). Al guardar
  (`importacion_campo=1`) pone o quita la marca del PRODUCTO en su empresa: tabla propia `VerifImportacion` (empresa,
  product_id, sku, bulto_id, quién, fecha; NO cambia las tablas de productos) + log + historial del bulto. El bulto guarda
  `es_importacion`. Template global `es_importacion(origen, id)` (lee la tabla una vez por página, en `g`): etiqueta morada
  IMPORTACIÓN en inventario.html, inventario_importbolts.html e inventario_general.html (junto al estado), en los resultados
  de la búsqueda, en el bulto, en la lista de la verificación y en la etiqueta impresa.

- v43.7 · FOTOS de a una (cámara o galería) hasta 3: se van acumulando en `fotosNuevas` (JS) con su ×, se achican a 1600 px
  JPEG y se mandan en el FormData como `fotos`. Los inputs de cámara/galería NO tienen name.
- v43.8 · Etiqueta PDF: textos con `_parrafo`/`_medir` (parten en líneas y achican la letra); abajo a todo el ancho
  "PALETA #x" y "PL: <packing>" (máx. 2 líneas) para que nada se salga. Ventana de impresión: siempre empieza en la
  posición 1, los cuadros se tocan para elegir, y un enlace "Seguir en la hoja que usaste antes (desde la N)"
  (localStorage `verif_etq_*`).
- v43.9 · COMPARAR Y ACTUALIZAR INVENTARIO (por producto) · ruta `verif_actualizar` `/verificacion/<cid>/actualizar/<emp>/<pid>`,
  template `verif_actualizar.html`. Botón verde en el bulto (arriba y en el aviso de "Bulto guardado") y "Comparar" en cada
  fila del Resumen. Tabla "Hoy en el sistema" vs "Según la verificación" con un switch por dato:
  · STOCK: contado + Kardex después = sugerido (editable) → crea/usa el conteo (`_verif_registro_para`, el mismo que usa
    `verif_enviar`) y lo aplica (`_verif_aplicar_registro`, que deja el movimiento en `reg._mov_creado`).
  · UBICACIÓN: propuesta "ALMACEN 2 · PALETA 6#" armada con los bultos (`_verif_ubicacion_propuesta`), editable.
  · FOTOS: las de los bultos con check → copia en S3 a `productos/{anclajes|importbolts}/{sku}/` como ProductImage (máx. 5).
  · IMPORTACIÓN: pone/quita la marca (VerifImportacion).
  · PACKING LIST: copia del PDF adjunta con su nombre al movimiento del Kardex del ajuste, tipo `PACKING_LIST`
    (`TIPOS_DOCUMENTO_MOV.setdefault`); sin ajuste queda en el historial. Un doc ya registrado no se repite.
  Caja "Esto es lo que va a cambiar" (JS) + check "Revisé los datos" + confirmación. Solo admin actualiza; almacén ve y
  "Envía a Revisión de Conteos". Todo en una transacción; si una foto/PDF no está en S3 se salta con aviso.
  · Tabla `verif_cambio` (VerifCambio): empresa, product_id, sku, campaña, conteo, campo STOCK/UBICACION/FOTOS/IMPORTACION/
    PACKING, antes, después, detalle, bultos, usuario, fecha.
  · HISTORIAL DEL PRODUCTO `verif_producto` `/verificacion/producto/<emp>/<pid>` (`verif_producto.html`, `_verif_cambios.html`):
    cambios, bultos (con "Comparar"), packing lists y fotos. En los 3 inventarios, insignia verde "VERIFICADO" (template
    global `verif_historial_url`, solo roles VERIF_ROLES_VER) que abre ese historial.
  · Corregido: verif_resumen.html tenía el script pegado dentro de los bloques title y subtitle.

- v43.10 · DATOS DE IMPORTACIÓN A LA VISTA EN EL INVENTARIO. VerifDoc (packing list) tiene `proveedor`, `fecha_llegada`,
  `numero_importacion`. Al subirlo, si se dejan vacíos se SUGIEREN leyendo el nombre (`_verif_leer_titulo`: "ANCLAJES Y
  PERNOS -NINGBO GANGTONG ZHELI -20-03-2026 Nº20" → NINGBO GANGTONG ZHELI / 20-03-2026 / 20; salta nuestras empresas y "PL").
  Al crearse las columnas se llenan los packing lists que ya existían. Se corrigen en la verificación (lápiz del packing
  list → "Guardar datos", ruta `verif_doc_renombrar`; datalist con proveedores usados + Proveedor INTERNACIONAL).
  · Template global `verif_importacion_info(origen, id)` (una consulta por página, en `g`; solo roles VERIF_ROLES_VER): el
    packing list más reciente de los bultos del producto. En los 3 inventarios, COMPACTO (2 líneas bajo la descripción):
    insignias en una fila [IMPORTACIÓN Nº 20] [VERIFICADO] [PDF ⬇] y una línea "llegó 20/03/2026 · PROVEEDOR" (corta con …,
    completa al pasar el mouse; al tocarla abre el PDF). Las tres insignias salen de `_imp`, `_vh`, `_vi` en el template. La línea del proveedor va DESPUÉS de los íconos de
    historial (auditoría/edición manual) para que esos íconos queden en la fila de las insignias y no abran otro renglón.
  · Descarga con el nombre que le pusieron (`VerifDoc.nombre_descarga`), `?download=1`.

- v43.11 · FILTRAR LOS INVENTARIOS POR IMPORTACIÓN (packing list): `?importacion=<id de VerifDoc>` en /inventario,
  /inventario_importbolts y /inventario_general. En app.py UNA línea por ruta: `verif_filtro_importacion_query(query, emp,
  Modelo)` (después del filtro de stock bajo) y en general `verif_filtro_importacion_lista(resultados)`. Deja solo los
  productos con bultos vigentes relacionados a ese packing list (`_verif_doc_productos`). Solo roles VERIF_ROLES_VER; para
  los demás el parámetro se ignora.
  · Filtro "Importación" (select con "Imp. Nº 20 · PROVEEDOR · fecha (N)") en los 3 inventarios (template global
    `verif_importaciones_filtro(emp)`); la paginación conserva `importacion`.
  · Aviso morado "Mostrando solo la importación …" con PDF y "Quitar filtro" (`verif_importacion_activa()`, filtro de
    template `dict_sin_importacion`).
  · La insignia IMPORTACIÓN Nº del producto es un enlace que filtra por esa importación (ícono de embudo).
  · En la verificación, cada packing list tiene "Ver en inventario" (→ inventario general filtrado).

- v43.12 · HOJA A4 POR PALETA ("tarjeta de existencia", blanco y negro) · modulos/verificacion/hojas.py (exec después de
  etiquetas.py). Rutas: `verif_hojas` POST /verificacion/hojas (ids desde "Imprimir" → opción "Hoja A4 por paleta" en
  _verif_imprimir.html) y `verif_hoja` GET /verificacion/<cid>/hoja?bulto=ID | ?paleta=N.
  · PALETA EN DATOS SEPARADOS (VerifBulto): `ref_bulto` = solo el N° ("7"; SUELTO sigue texto libre), `lote_con` ("8" o
    "8,9": paletas contadas JUNTO), `estado_paleta` SELLADA/ABIERTA/FONDO, `nota_paleta`. Propiedades `paletas`, `es_lote`,
    `paleta_txt` ("#7 + #8"), `lugar_txt`, `estado_paleta_txt`. Al crearse las columnas se separó lo ya escrito
    (`_verif_separar_paleta`: "#2 #3(sellado)" → 2, lote 3, SELLADA; queda anotado "PALETA SEPARADA" en el historial). El
    form también separa si escriben "#4 #5 (sellado)" en el N°. El N° es obligatorio en PALETA.
  · Una hoja por PALETA FÍSICA = bultos vigentes de la verificación con ese N° o que lo cubren por lote
    (`_verif_bultos_paleta`). 1 medida: hoja completa · 2: apiladas · 3: cuadrícula 2×2 con 4.° cuadro NOTAS / RECUENTO ·
    4: 2×2 · 5+: varias hojas de 4 (letras siguen E, F...). Cada medida: letra, código, contado (no es stock), lote, "TAMBIÉN EN"
    (`_verif_tambien_en`: mismo producto en otras paletas/sueltos de cualquier verificación) y QR a su bulto.
  · `VerifHoja` (campana, paleta, firma, veces, impresa_en/por): firma = hash de lo impreso; `verif_hoja_estado(cid, n)` →
    NUNCA / OK / DESACTUALIZADA (se avisa en el bulto, en el aviso de guardado y en la lista de la verificación).
  · Formulario: N° de paleta grande, Estado, "La conté junto con otra paleta (lote)", Nota, y aviso en vivo "En la paleta #12
    ya hay N medida(s)…" (`verif_api_paleta`). Aviso de guardado: "Otra medida en esta misma paleta #N" (trae N°, ubicación,
    estado), "Siguiente paleta", "Terminé la paleta #N: hoja A4". Bulto: botón "Hoja A4" + Kardex desde el conteo.

- v43.13 · LA PALETA ES N° + PACKING LIST (picking/embarque): el N° se repite entre embarques (la #3 de HEBEI no es la #3 de la
  Importación Nº 20). `_verif_bultos_paleta(cid, num, doc_id)` filtra por packing_doc_id (None = sin packing). VerifHoja.paleta
  guarda la clave "N@doc" (`_verif_hoja_clave`; "3@0" = sin packing). `verif_hoja_estado(cid, num, doc_id)`. "También en"
  agrega "de <picking>" cuando la otra paleta es de otro packing. `verif_api_paleta` recibe `doc` y devuelve `picking` y
  `otros` (misma N° en otros packing: "es OTRA paleta, no se juntan"). Helper/global `verif_doc_corto(d)`.
  Form: ayuda del lote ("solo si NO se pudo contar cada paleta por separado; si cada una tiene su cantidad, un bulto por paleta").

- v43.14 · Bulto: tarjeta "Paleta #N de <picking> · N medidas" con botón "Agregar otra medida a esta paleta" (también
  después, p. ej. la paleta mixta que se revisa luego; la hoja avisa "reimprimir"). Ubicación propuesta agrupada
  (`_verif_ubicacion_propuesta`: "ALMACEN 2 · PALETAS #1, #3, #6, #7, #8"). Comparar: cada foto dice de qué paleta es.
  Hoja: "sin Nº todavía" si el packing no tiene Nº; "SEGÚN PACKING (todo el producto)" compara con la suma de los bultos
  del producto en ese packing ("3,168 · en 5 bultos se contó 1,856 · faltan 1,312").

- v43.15 · ¿SE PASÓ AL INVENTARIO? En la verificación, columna "Inventario" + KPIs (actualizados / en revisión / sin
  actualizar) + filtro `?inv=ACTUALIZADO|REVISION|PENDIENTE`; también en el detalle del bulto (fila "Inventario").
  `_verif_inv_por_bulto(c, bultos)`: ACTUALIZADO si algún VerifCambio de la campaña lista el N° del bulto (campo `bultos`)
  o su conteo quedó APLICADO en Revisión de Conteos; REVISION si su conteo está PENDIENTE/APROBADO; si no, PENDIENTE
  (un bulto agregado después de actualizar queda pendiente). NINGUNO → "—". Macro `vm.inv_estado` (_verif_macros.html):
  último cambio por dato en orden Stock (antes → después), Ubicación, Fotos, Importación, Packing; enlace al historial.

- v43.16 · Lista de bultos de la verificación compacta: 6 columnas (antes 10) para que entre en ~1,300 px con el menú
  abierto. "N° · etiqueta" (número, etiqueta, quién · fecha), "Paleta / ubicación" (paleta, ubicación · estado · nota, hoja
  A4), Producto, "Contado · packing" (cantidad, detalle, "PL 3,168 faltan …"), Inventario. `vm.inv_estado` en la lista
  muestra una fila de chips (stock antes→después, ubicación, fotos +N, importación, packing; detalle en el title);
  con detalle=True (ficha del bulto) sigue con las líneas completas.

- v44.2 · CAMBIAR DE EMPRESA CON HISTORIAL NEGATIVO (modulos/kardex/cambiar_empresa.py): si el movimiento deja el saldo
  del destino negativo en alguna fecha (p. ej. venta del 12/11 pasada a una empresa cuya importación se registró el 23/11)
  ya no se bloquea para Gerencia: `_plan_cambio_empresa(..., permitir_negativo)` devuelve `negativo` {desde, hasta, min, n,
  regulariza = primer movimiento que lo vuelve a positivo}. La previa lo muestra en rojo con la casilla "Estoy de acuerdo con
  que quede negativo en el historial" (obligatoria); el POST exige `permitir_negativo=1` y rol admin. Almacén sigue
  bloqueado ("Solo Gerencia puede pasarlo igual"). El stock de HOY negativo sigue bloqueado para todos. Queda anotado en la
  observación del movimiento y en el log ("Quedó negativo … se regulariza con …; lo aceptó …").

- v43.17 · LA PALETA LLEVA LA LLEGADA DE SU PACKING: "#15 (28-10)" (el N° 1–25 se repite en cada importación). VerifDoc
  `etiqueta_corta` (llegada dd-mm, si no "Nº30", si no "PL12") e `info_corta`; VerifBulto `paleta_tag`, `paleta_ref`
  ("#15 (28-10)") y `lugar_txt` ya lo incluye (etiquetas, hojas, API). Ubicación propuesta: "ALMACEN 2 · PALETAS #8 (02-09),
  #15 (02-09), #15 (28-10), #19 (28-10)". Hoja: título "PALETA #15 (28-10)" y "También en" con paleta_ref. Macro
  `vm.paleta(b)`: la "(28-10)" es enlace al PDF del packing (title con Imp. Nº · proveedor · llegó). En los 3 inventarios la
  ubicación pasa por `verif_ubic_links(u, origen, id)`: cada "(28-10)" de un packing relacionado al producto es enlace al
  PDF (solo roles VERIF_ROLES_VER; los demás ven el texto).

- v43.18 · Importación de cada bulto a la vista en la lista de la verificación (insignia morada "Imp. Nº 27" → PDF; sin Nº:
  "Imp. sin Nº · proveedor"; sin packing: insignia naranja "sin packing list"). Bulto PALETA sin packing: tarjeta
  "Esta paleta #15 no tiene packing list" con las paletas del mismo N° en los packing de la verificación
  (`_verif_pal_otros_picking`) y botón "Es esta: unir" → POST `verif_bulto_packing` /verificacion/bulto/<id>/packing
  (asigna packing_doc_id; no toca el inventario; queda en el historial "PACKING LIST").

- v43.19 · Inventarios: TODAS las importaciones del producto (`verif_importacion_info` → `docs` y `resumen`): insignia
  "IMPORTACIÓN Nº 30 · Nº 27" (cada Nº filtra), un PDF por importación ("PDF 30", "PDF 27") y línea "Nº30 llegó 28/10 ·
  Nº27 llegó 02/09 · proveedor". En la celda de Ubicación, "Por paleta · actualizado 18/12" (`verif_paletas_producto`,
  una consulta por página en g): lo CONTADO por paleta ("#15 (02-09) 11,950"), total y "desde entonces: −3,000" (Kardex
  del producto desde la fecha del último cambio de STOCK o, si no, del conteo). Informativo: no descuenta salidas por paleta.
  Ojo Jinja: la clave es `paletas`, no `items` (choca con dict.items).

- v43.20 · Inventarios más angostos: "Por paleta" plegable (`<details class="vpal">`: botón "4 paletas · 64,915 ▾" →
  tabla por paleta, total y "desde entonces"); los PDF de varias importaciones en una sola insignia "PDF 30 · 27" (cada
  número descarga el suyo; con una sola importación, "PDF").

- v43.21 · Hoja A4 con 5+ medidas: si en la última hoja queda UNA sola medida (la 5.ª, la 9.ª…), va en hoja entera
  (`_hoja_1(cv, pal, m, letra)`: con su letra E y "SALIDAS DE LA MEDIDA E"), no en media hoja. 5 = 4 en cuadros + E entera;
  6 = 4 + E/F apiladas; 7–8 = 4 + cuadros.

- v44.3 · CUADRE KARDEX ↔ INVENTARIO (modulos/kardex/cuadre.py, template kardex_cuadre.html; solo admin). Ruta
  `kardex_cuadre` /kardex/cuadre (?empresa=ANCLAJES|IMPORTBOLTS, ?q=): productos cuyo último saldo del Kardex (último
  movimiento por fecha, id; row_number) ≠ stock del inventario (incluye "sin movimientos" con stock). `kardex_cuadre_regularizar`
  POST: crea el movimiento que falta con fecha de hoy (stock_anterior = saldo Kardex, stock_nuevo = stock; SALIDA/ENTRADA según
  el signo) con el motivo elegido (MotivoMovimiento del tipo; en lote o si no coincide, "AJUSTE DE INVENTARIO"), referencia y
  observación "[Cuadre Kardex ↔ Inventario por … : Kardex X → inventario Y (±D); el stock no cambió …]". EL STOCK NO CAMBIA.
  Botón "Cuadre con inventario" en kardex.html y kardex_importbolts.html. v44.4: roles admin y almacen (`CUADRE_ROLES`). Causa típica: la carga por Excel
  (/producto/importar) reemplaza el stock de productos existentes sin crear movimiento (no se cambió, a pedido).

- v44.5 · KARDEX: SALDOS POR FECHA ATRASADA (modulos/kardex/cuadre.py). Los movimientos con "fecha del movimiento" elegida
  (ajustar_stock de las dos empresas) calculaban stock_anterior/stock_nuevo con el stock del momento en que se registran, y el
  Kardex los muestra por fecha: el saldo se veía desordenado (caso A08065I100A: VENTA 11/12 registrada antes que un AJUSTE
  fechado 08/12). `_kardex_resaldar(M, pid, desde=None)` rehace el saldo en orden (fecha, id) respetando lo que movió cada uno
  (stock_nuevo − stock_anterior); base = stock_anterior del primer movimiento registrado (menor id). Lo llama
  `_kardex_resaldar_atrasado` después de guardar un movimiento con fecha elegida (desde esa fecha). Cuadre: el saldo del Kardex
  ahora es base + Σ(lo que movió cada uno) (no el último saldo guardado, que daba una diferencia falsa y habría duplicado la
  salida), y también lista los que tienen saldos desordenados (columna "N saldo(s) desordenado(s)", botón "Rehacer saldos");
  Regularizar primero rehace saldos y solo crea movimiento si aún falta. Eliminar movimiento sigue corrigiendo los posteriores
  por id (sin cambios). La verificación por bulto ya creaba "Ajuste por Conteo Físico #N" cuando cambia el stock (sin cambios).

- v44.6 · VERIFICACIÓN ↔ KARDEX. En "Comparar y actualizar" (verif_actualizar.html) la columna "Hoy en el sistema" muestra el
  Kardex del producto (`_kardex_estado` en cuadre.py: saldo de la última fila por fecha, suma real, saldos desordenados y
  diferencia con el stock, con enlace a Cuadrar). Al actualizar, `verif_actualizar` ordena los saldos del Kardex por fecha
  (`_kardex_resaldar`, cuenta como un cambio "saldos del Kardex ordenados", VerifCambio campo KARDEX); si el stock es "igual
  que hoy" no se crea movimiento. Si el Kardex suma distinto del stock (falta un movimiento) solo avisa: eso se cuadra en
  /kardex/cuadre.

- v44.7 · EL KARDEX SIEMPRE CUADRA CON EL INVENTARIO. (1) Hook de sesión en cuadre.py (`_kx_after_flush` marca y
  `_kx_after_flush_postexec` rehace; registrado una sola vez con app.config['_KX_EVENTOS'] sobre sqlalchemy.orm.Session):
  en cualquier guardado, si se agregó un movimiento de Kardex con fecha anterior a hace 30 min (KX_ATRASADO_MIN) se
  rehacen los saldos de ese producto desde esa fecha; si se eliminó uno, todo el producto. Cubre salidas/ingresos con
  fecha, Eliminar movimiento (que sigue corrigiendo por id; el hook deja el orden por fecha), Revertir OC, Cambiar de
  empresa, verificación y auditoría. Los movimientos "de ahora" no cuestan nada. `_kardex_resaldar_atrasado` solo avisa
  (lee g.kx_resaldo). (2) Importar Excel (/producto/importar y /producto_importbolts/importar): si cambia el stock de un
  producto que ya existe crea "Ajuste por carga de Excel (Importar inventario)" (ENTRADA/SALIDA con la diferencia,
  stock_anterior/nuevo); el flash dice cuántos. Todas las demás rutas que cambian stock ya creaban movimiento.

- v45 · STOCK POR PALETA (modulos/verificacion/paletas.py, se carga después de hojas.py). Tablas propias (se crean solas,
  antes de cada petición): `StockPaleta` (stock_paleta: empresa, product_id, tipo PALETA/SUELTO, numero '18' o '2+3', doc_id
  → VerifDoc, almacen, cantidad, activo, clave 'P:18|doc' / 'B:bulto'), `MovPaleta` (mov_paleta: INICIO, SALIDA, ENTRADA,
  NUEVA, REVERSION, CORRECCION, VERIFICACION, EDICION, CIERRE, LIMPIEZA; movimiento_id = id del Kardex de esa empresa) y
  `PalMapeo` (pal_mapeo: foto JSON de ubicación, paletas, bultos, PDF y marca IMPORTACIÓN ANTES de limpiar o de cambiar la
  ubicación). Las paletas nacen de lo CONTADO en la verificación (`_pal_iniciar`, la 1ª vez que se consultan) y se
  recuentan al actualizar el inventario desde una verificación (`_pal_desde_verificacion`). Formulario "Movimiento de
  Kardex" del inventario (`_mov_paletas.html` en inventario.html / inventario_importbolts.html, API /api/paletas/<emp>/<id>):
  SALIDA → obligatorio repartir la cantidad entre las paletas; ENTRADA → sumar a una paleta o crear una nueva (N°, almacén,
  PDF ya subido o uno nuevo con Nº, fecha de llegada y proveedor, que queda en la verificación "Ingresos del inventario (PDF
  de importación)"); lo valida `_pal_preparar` (en _preparar_extras_movimiento, solo si viene pal_form=1) y lo aplica
  `_pal_aplicar` (en _aplicar_extras_movimiento). Avisos al quedar una paleta o el producto en 0. Eliminar movimiento →
  `_pal_revertir_mov`. Inventario: "N paletas · total" muestra las paletas EN VIVO (y ⚠ si no suman el stock) y la etiqueta
  IMPORTACIÓN / PDF sale de las paletas activas (si el producto tiene paletas registradas); el filtro por importación también.
  Páginas (Gerencia y Almacén): /paletas/<emp>/<id> `pal_producto` (corregir cantidades con motivo, editar N° / almacén /
  importación, cerrar, agregar con PDF nuevo, usar la ubicación de las paletas, mapeo "Cómo estaba antes" e historial) y
  /inventario/stock0 `pal_stock0` (productos en 0 con paletas / marca / PDF → Limpiar; paletas vacías → Cerrar); botón
  "Stock 0 con datos (N)" en los inventarios. "Editar Información del ítem" (`_editar_paletas.html`) muestra sus paletas y
  abre la página. Cuadre (cuadre.py): en Regularizar de un producto se puede elegir SALIDA/ENTRADA y otra cantidad; si el
  Kardex no termina en el stock, el INVENTARIO se ajusta a ese saldo (queda en la observación).

- v45.1 · CUADRE "EL KARDEX ESTÁ BIEN": en Regularizar de un producto se elige cuál es el correcto. Inventario → se crea el
  movimiento (como antes). Kardex → `modo=inventario_al_kardex`: el stock del inventario pasa a ser el saldo del Kardex SIN
  crear movimiento (no si el saldo es negativo); queda en el registro de actividad con la nota (caso Kardex 5,100 / inventario 0).

- v45.2 · IMPORTAR EXCEL SOLO GERENCIA: /producto/importar y /producto_importbolts/importar solo role admin (antes admin,
  almacen, logistica); el botón "Importar Excel" solo se ve para admin en inventario.html e inventario_importbolts.html.

- v45.3 · ELIMINAR / FECHA ATRASADA SIN DESCUADRE. Error: al eliminar, el hook rehacía todo el Kardex desde el stock_anterior
  del primer movimiento REGISTRADO (menor id), pero ese ya había sido reordenado por fecha → saldo final equivocado (caso
  P12156I740P: se eliminó una salida de 35, el inventario subió y el Kardex no). Ahora: (1) eliminar.py corrige los
  "posteriores" POR FECHA (fecha, id), no por id; (2) el hook (cuadre.py) solo actúa con movimientos NUEVOS con fecha atrasada:
  `_kardex_ubicar` pone su saldo en el de esa fecha y corre a los posteriores en lo que movió (varios del mismo producto en
  un guardado: en orden de registro); las eliminaciones ya no las toca; (3) cambiar_empresa marca su movimiento con
  `_kx_listo` (ya lo ubica él); (4) `_kardex_base` y el Cuadre: si los saldos ya están encadenados por fecha, el inicio es el
  stock_anterior del primero por fecha; si no (Kardex antiguo), el del primero registrado. Prueba t27: 150 casos al azar de
  altas con fecha atrasada + eliminaciones → el Kardex siempre termina en el stock y queda encadenado.

- v45.4 · CUADRE: CORREGIR EL INICIO Y AGREGAR UN MOVIMIENTO QUE FALTÓ (solo Gerencia, sin ajustes). (1) En Regularizar,
  opción "el Kardex empezó mal" (`modo=correr_inicio`): todos los saldos del producto se corren en la diferencia y termina en
  el stock, sin movimiento. (2) Formulario plegable "Agregar un movimiento que faltó en su fecha" (`kardex_cuadre_faltante`,
  POST /kardex/cuadre/faltante: empresa, código, ENTRADA/SALIDA, cantidad, fecha, hora opcional, motivo, referencia, nota):
  el movimiento se pone en su fecha, los saldos de ANTES se corren en lo que movió y el Kardex sigue terminando en el mismo
  stock; el stock NO cambia (el inventario ya lo reflejaba). Caso P12156I740P: el saldo inicial del 28/09 mostraba 318
  (empezaba en -35) por una salida borrada antes del arreglo; se agrega la SALIDA 35 del 29/09 → 0→353, 353→318, …, 117.

- v45.5 · "Movimiento que faltó" con CLIENTE / PROVEEDOR: RUC o DNI validado como en el formulario del inventario
  (/api/consultar_proveedor con «Buscar» o sugerencias de /api/buscar_proveedores_db → proveedor_id obligatorio si se escribe
  un RUC), razón social (solo lectura), precio unitario y presentación; se guardan en proveedor_id, tipo_proveedor,
  ruc_proveedor, razon_social_proveedor, precio_unitario y presentacion del movimiento.

- v47 · PACKING Y PALETAS DE LA OC (modulos/compras/packing.py, se carga después de verificacion/paletas.py; oc_packing.html,
  _oc_packing_panel.html). Tablas propias (se crean solas): `OCPacking` (oc_packing: orden_id, doc_id → VerifDoc = Nº, llegada,
  proveedor y PDF; una OC puede tener varios) y `OCPackingFila` (oc_packing_fila: un ítem dentro de una paleta o suelto, cajas,
  por_caja, cantidad; mov_id / paleta_id cuando ya ingresó). item_id SIN FK: al re-editar la OC sus ítems se recrean y
  `_pk_reenlazar` los une por código / descripción. Rutas: /ordenes/<id>/packing (Logística, Gerencia, Almacén), /ordenes/packing/
  <pk>/hojas (A4 por paleta, usa hojas.py), /ordenes/packing/qr/<fila>, /paletas/hojas?ids= (hojas del stock por paleta).
  OC form: "Nº de importación" (`imp_numero`, `_pk_desde_oc_form`) e `ir_packing`. VerifDoc puede quedar sin PDF (s3_key vacío):
  verif_doc lo avisa. INGRESO (entregas.py oc_kardex_ingresar): `_pk_para_ingreso` da las paletas al modal, `_pk_validar` exige
  que las marcadas sumen lo que entra (o pk_sin_<id>=1), `_pk_ingresar` las crea en StockPaleta. Eliminar / revertir el movimiento →
  `_pal_revertir_mov` llama a `_pk_revertir`: vuelven a pendientes. La importación sin fecha toma la de la llegada (el 2.º packing, la
  de la 2.ª entrega). `_pal_stock_anterior`: si el producto tenía stock sin paletas, lo viejo queda como "Stock anterior" en la ubicación
  que tenía registrada (v47.1: sin ubicación = suelto y ubicación vacía); se elige en las salidas como una paleta más.
  `_pal_por_importacion`: entró / queda por importación (paletas_producto.html y "N paletas" de los inventarios).
- v47.2 · TODO EN "NUEVA ORDEN": la sección "Packing y paletas" (debajo de los ítems de oc_form.html) sube el PDF, le pone nombre
  (VerifDoc.titulo, campo imp_titulo), Nº, fecha y arma las paletas con los ítems que se están escribiendo. Se guarda junto con la orden.
  El editor es UNO SOLO: templates/_packing_editor.html (crearEditorPacking), lo usan oc_form.html (en_oc=True) y oc_packing.html.
  En el formulario los ítems aún no tienen id: las paletas viajan con el N° de ítem (pk_datos.por_num). ordenes.py valida antes
  (_pk_revisar_oc_form) y guarda después del commit de la orden (_pk_guardar_oc_form). Solo OC a inventario general, no contable.
  Con paletas ya ingresadas o más de un packing, el formulario manda a la página del packing. _pk_abrir_limites: 25 MB y 20000 campos.
- v47.3 · NOMBRE DEL PDF AUTOMÁTICO: "ANCLAJES Y PERNOS - HEBEI CHENGYI ENGINEERING - 28-10-2026 N°30" (empresa que compra, proveedor de la
  orden sin CO., LTD, fecha y Nº). Regla en _pk_titulo_auto / _pk_prov_corto (packing.py) y, para verlo al escribir, en _packing_editor.html:
  cambiar LAS DOS. imp_titulo_auto=1 = lo arma el servidor; si se escribe otro nombre se respeta. Sin fecha, se completa con la llegada.
  oc_form.html: el contacto del proveedor se crea / edita en el modal #mContacto, la lista se pliega al elegir uno y las cuentas van plegadas.
- v47.4 · CAJAS CON OTRA CANTIDAD (saldo): en cada ítem de la paleta, además de "40 cajas x 100", filas de cajas menores. Se guardan en
  oc_packing_fila.saldo ('1x60+2x35', columna nueva que se crea sola); total = todas las cajas. total_cajas y cajas_txt salen en la hoja A4
  y en el ingreso. Si el total escrito no calza con cajas x piezas, el editor ofrece "La última caja trae N".
- v47.5 · PACKING LIST INTERNO (modulos/compras/packing_interno.py): PDF y Excel con el membrete de la empresa, datos de la importación,
  contenido por paleta y resumen por ítem (pedido / en packing / diferencia), SIN precios. GET .../packing/<pk>/interno.pdf|xlsx = lo guardado
  (panel de la OC); POST .../packing/interno/pdf|xlsx = lo escrito sin guardar (botones del editor, sale como BORRADOR). _pki_datos arma el
  contenido una vez para los dos formatos. En el resumen, "Pedido" = cantidad del ítem; si falta, el botón "poner N" la llena.
- v48 · MATERIAL NO CONFORME (modulos/verificacion/no_conformes.py, se carga después de packing_interno.py; nc_lista / nc_form / nc_ver.html).
  Solo role admin (`_nc_ruta`; menú Gestión de Inventarios → "Material no conforme"; botón en la página del packing de la OC → nc_nuevo?doc=).
  Caso: Importación Nº 28, el packing decía TUERCA 7/8 B8M pesada y llegó estándar. Se elige la importación (VerifDoc), se marcan los productos
  ("Llegó mal") y por cada uno: problema (NC_PROBLEMAS), según el packing / lo que llegó, paletas, cantidades, medidas comparadas y hasta 8 fotos
  con leyenda (40 por reporte; el navegador las achica a 1600 px). `_nc_productos(doc)` junta packing de la OC, bultos verificados (con sus fotos,
  que se pueden copiar al reporte) y stock por paleta. Tablas propias (se crean solas): `NCReporte` (nc_reporte, código NC-2026-001, numeración por
  año, datos de la importación COPIADOS), `NCItem` (nc_item), `NCFoto` (nc_foto, S3 `no_conformes/<id>/`). Guardar = POST JSON + archivos
  (`nc_guardar`); PDF con el membrete de la empresa (`_nc_pdf`, reportlab). Se edita o se ANULA con motivo (nunca se borra).
  NO cambia el stock, el Kardex, el packing ni la verificación: si hay que corregir el inventario se hace aparte.
- v48.1 · VERIFICACIÓN: LO QUE NO PASÓ AL INVENTARIO (modulos/verificacion/completar.py, después de paletas.py). Casos reales de dic-2026: 13 de 54
  bultos nunca se actualizaron (paletas con varias medidas: cada producto se pasa aparte) y el inventario parecía al día porque muestra lo
  CONTADO; y al actualizar por segunda vez se copiaban otra vez las fotos viejas hasta llenar la galería (5) y las nuevas no entraban.
  · Fotos: `VerifFotoHuella` (verif_foto_huella: s3_key → ETag) dice si una foto ya está en la galería; `_verif_fotos_estado` da pasadas /
    repetidas / sugeridas (una por bulto primero) y `_verif_pasar_fotos` nunca repite; las repetidas se ofrecen quitar (queda una).
  · `_verif_inv_por_bulto`: estado nuevo INCOMPLETO y lista `falta` (STOCK, UBICACION, FOTOS); solo cuentan los cambios y el conteo del
    producto que el bulto tiene HOY (`_verif_reg_es_de`). Al corregir el producto de un bulto ya pasado, avisa y suelta su conteo.
  · `verif_completar` /verificacion/<cid>/completar: ubicación y fotos de todos los productos de una vez (solo admin aplica; el stock, uno por
    uno en Comparar). Commit por producto; corta a los 20 s y avisa cuántos quedan.
  · Inventarios: etiqueta "contado, sin actualizar" (`sin_pasar` en verif_paletas_producto). Formulario del bulto: Guardar espera a que las
    fotos terminen de reducirse (antes podían quedarse fuera).
  · base.html: el color del aviso sale de la CATEGORÍA de flash (antes todo salía verde salvo que dijera "error"); se muestran uno tras otro y
    los errores / advertencias duran 10 s.
- v48.2 · ¿ESTÁ O NO EN EL INVENTARIO? Guardar un bulto NO toca la ficha: IMPORTACIÓN Nº, proveedor, fecha, PDF y las cantidades por paleta que se ven en
  el inventario salen de la verificación. Para que no parezca actualizado: etiqueta del inventario "CONTADO · FALTA PASAR: …" (ámbar, abre
  Comparar) o "VERIFICADO Y ACTUALIZADO" (`verif_al_dia` / `_verif_falta_productos`, una vez por página en g). En el bulto, tarjeta #vEstado
  "SÍ está" / "TODAVÍA NO está" con el botón "Pasar todo al inventario" (solo admin): `_verif_paquete` arma los mismos campos que Comparar trae
  marcados y los envía a verif_actualizar con `desde_bulto` y `visto` (si algo cambió con la página abierta, no guarda y avisa). Completar también deja el packing list en el historial (`_verif_packing_historial`).
- v48.3 · UBICACIÓN COMPACTA en los 3 inventarios: `templates/_inv_celdas.html` (macros `ubicacion` y `verificado`, un solo lugar para los tres) +
  `.ubx*` en enterprise.css. Una línea por lugar en corto (`verif_ubic_corta`) y botón con el N° de paletas; el detalle es un desplegable de
  Bootstrap con strategy fixed: flota, no agranda la fila. El General también muestra si falta pasar. Etiquetas cortas: "ACTUALIZADO" o "FALTA PASAR: …".
- v48.3.1 · `.imp-res` (línea del proveedor): ya no ensancha la Descripción; el Stock queda a la vista sin desplazar la tabla. No usar
  max-width con % dentro de una celda: la tabla lo ignora al calcular el ancho.
- v48.4 · MATERIAL NO CONFORME: el buscador del reporte busca a la vez en el picking y en el INVENTARIO (`nc_api_inventario`, las dos empresas, uno
  por código; trae fotos y paletas de bultos verificados sin packing). Si la importación no está registrada: opción "No está en la lista" →
  Nº / proveedor / llegada escritos a mano (`doc_id=sin`, NCReporte.doc_id vacío); después se puede editar y elegir la importación real.
- v48.5 · MATERIAL NO CONFORME: el paso 2 usa los filtros de la Vista General (texto, inventario, familia, calidad, orden; se puede elegir solo por
  familia o calidad). Las medidas y la observación van en cada FOTO (`NCFoto.medidas/observacion`; las del ítem quedan solo para reportes viejos).
  Packing list dentro del PDF (`NCReporte.anexo`): COMPLETO = hojas originales al final (pypdf), CAPTURAS = imágenes (pypdfium2, con candado porque no
  admite dos usos a la vez); se eligen las hojas y se guarda una copia del archivo con el reporte. Si algo falla, el PDF sale igual y lo dice.
- v48.5.1 · Medidas por foto: basta con «qué se midió»; los dos valores son opcionales y la columna que nadie llenó no sale en el PDF.

## Pruebas (en el entorno de Claude)

- `test/oc/test_oc.py` (compras, requerimientos, avisos, push) y `test/insumos/test_insumos.py`:
  cargan los archivos de `modulos/` en el mismo orden que `app.py`, con una base de datos simulada.
- Revisión visual con un navegador automático sobre un servidor de demostración.

## Subir cambios

```
git add .
git commit -m "..."
git push
```
Render vuelve a desplegar solo. Los archivos nuevos de `modulos/` tienen que subirse (con `git add .` se incluyen).
