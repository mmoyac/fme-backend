
"""
Modelos de la base de datos con SQLAlchemy ORM.
"""
from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, ForeignKey, UniqueConstraint, Index, Text, Table, Numeric, Enum, Date, LargeBinary, Time
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import JSON, JSONB, UUID as PG_UUID
from .database import Base
import enum

# --------------------------------------------------
# PALETAS DE COLORES (THEMES)
# --------------------------------------------------

class PaletaColores(Base):
    """
    Paletas de colores reutilizables para branding y temas visuales.
    Permite asociar una paleta a uno o varios tenants/configuraciones.
    """
    __tablename__ = "paleta_colores"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(100), unique=True, nullable=False, index=True)
    descripcion = Column(String(255), nullable=True)

    # Colores principales y avanzados (igual que en ConfiguracionLanding.colores)
    primario = Column(String(10), nullable=False)
    primario_light = Column(String(10), nullable=True)
    primario_dark = Column(String(10), nullable=True)
    secundario = Column(String(10), nullable=False)
    secundario_light = Column(String(10), nullable=True)
    secundario_dark = Column(String(10), nullable=True)
    acento = Column(String(10), nullable=True)
    fondo_hero_inicio = Column(String(10), nullable=True)
    fondo_hero_fin = Column(String(10), nullable=True)
    fondo_seccion = Column(String(10), nullable=True)

    es_publica = Column(Boolean, default=True, nullable=False)
    creado_por = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())
    fecha_actualizacion = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones (opcional: si quieres asociar a tenants/configuraciones)
    # configuraciones = relationship("ConfiguracionLanding", back_populates="paleta_colores")


# --------------------------------------------------
# 0. MULTI-TENANT
# --------------------------------------------------

class Tenant(Base):
    """
    Tenants del sistema (Multi-tenant SaaS).
    Cada cliente tiene su propio tenant con configuraciÃƒÂ³n independiente.
    """
    __tablename__ = "tenants"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String(50), unique=True, nullable=False, index=True)  # 'masas-estacion', 'los-alpes'
    nombre = Column(String(100), nullable=False, index=True)  # 'Masas EstaciÃƒÂ³n'
    dominio_principal = Column(String(100), unique=True, nullable=True)  # 'masasestacion.cl'
    subdomain = Column(String(50), unique=True, nullable=True)  # 'masasestacion' para *.tuapp.cl
    activo = Column(Boolean, default=True, nullable=False)
    correlativo_pedido = Column(Integer, default=0, nullable=False)  # Correlativo para numero_pedido por tenant
    correlativo_cotizacion = Column(Integer, default=0, nullable=False)  # Correlativo para cotizaciones
    correlativo_ot = Column(Integer, default=0, nullable=False)  # Correlativo para órdenes de trabajo
    google_sheet_id = Column(String(200), nullable=True)  # ID del Google Sheet para importación de datos
    # add-preventa-clientes-masas: hora de corte de pre-ventas (America/Santiago) y local donde se producen
    preventa_hora_corte = Column(Time, nullable=False, server_default="14:00")
    # Sin FK a propósito: una segunda FK tenants<->locales vuelve ambiguas las relaciones Tenant/Local. Se valida en código.
    preventa_local_produccion_id = Column(Integer, nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    configuracion_landing = relationship(
        "ConfiguracionLanding",
        back_populates="tenant",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True
    )
    productos = relationship("Producto", back_populates="tenant", passive_deletes=True)
    locales = relationship("Local", back_populates="tenant", passive_deletes=True)
    clientes = relationship("Cliente", back_populates="tenant", passive_deletes=True)
    pedidos = relationship("Pedido", back_populates="tenant", passive_deletes=True)
    usuarios = relationship(
        "User",
        back_populates="tenant",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
    proveedores = relationship("Proveedor", back_populates="tenant", passive_deletes=True)
    cobros_pendientes = relationship("CobroPendiente", back_populates="tenant", passive_deletes=True)
    ot_etapas = relationship("OtEtapaTipo", back_populates="tenant", passive_deletes=True)
    cotizaciones = relationship("Cotizacion", back_populates="tenant", passive_deletes=True)
    ordenes_trabajo = relationship("OrdenTrabajo", back_populates="tenant", passive_deletes=True)


class ConfiguracionLanding(Base):
    """
    ConfiguraciÃƒÂ³n dinÃƒÂ¡mica de la landing page por tenant (White-label).
    Permite personalizar colores, textos, logo y contenido sin cambiar cÃƒÂ³digo.
    """
    __tablename__ = "configuracion_landing"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False)
    
    # Branding
    logo_url = Column(String(255), nullable=True)
    favicon_url = Column(String(255), nullable=True)
    nombre_comercial = Column(String(100), nullable=True)
    
    # Paleta de colores (FK opcional a tabla paleta_colores)
    paleta_id = Column(Integer, ForeignKey("paleta_colores.id", ondelete="SET NULL"), nullable=True)
    
    # Colores (JSON: {primario, secundario, fondo_hero_inicio, etc.})
    # NOTA: Si paleta_id estÃƒÂ¡ definido, estos colores se sobrescriben por los de la paleta
    colores = Column(JSON, nullable=False, server_default='{}')
    
    # Hero Section
    hero_titulo = Column(Text, nullable=True)
    hero_subtitulo = Column(Text, nullable=True)
    hero_imagen_url = Column(String(255), nullable=True)
    hero_cta_texto = Column(String(50), nullable=True)
    hero_cta_link = Column(String(100), nullable=True)
    hero_badges = Column(JSON, nullable=False, server_default='[]')  # [{icono, texto}]
    
    # Beneficios (JSON array: [{icono, titulo, descripcion}])
    beneficios = Column(JSON, nullable=False, server_default='[]')
    
    # Footer / Contacto
    redes_sociales = Column(JSON, nullable=False, server_default='{}')  # {facebook, instagram, whatsapp}
    telefono = Column(String(20), nullable=True)
    email = Column(String(100), nullable=True)
    direccion = Column(Text, nullable=True)
    texto_footer_descripcion = Column(Text, nullable=True)
    texto_copyright = Column(String(200), nullable=True)
    razon_social = Column(String(200), nullable=True)
    resolucion_sanitaria = Column(String(200), nullable=True)
    # Datos para etiquetas (change add-formato-etiqueta-75x62)
    etiqueta_origen = Column(String(100), nullable=True)
    etiqueta_comuna = Column(String(100), nullable=True)
    etiqueta_logo_url = Column(String(255), nullable=True)

    # SEO Metadata
    meta_title = Column(String(100), nullable=True)
    meta_description = Column(Text, nullable=True)
    
    # ConfiguraciÃƒÂ³n de visualizaciÃƒÂ³n (E-commerce vs CatÃƒÂ¡logo)
    mostrar_precios = Column(Boolean, nullable=False, server_default='true')
    mostrar_stock = Column(Boolean, nullable=False, server_default='true')
    habilitar_carrito = Column(Boolean, nullable=False, server_default='true')
    # Checkout: permitir "Solicitar pedido sin pagar ahora" (change add-interruptor-pedido-sin-pago)
    permitir_pedido_sin_pago = Column(Boolean, nullable=False, server_default='true')

    # Configuración de Delivery
    costo_fijo_delivery = Column(Numeric(10, 2), nullable=True, default=None)
    costo_por_km_delivery = Column(Numeric(10, 2), nullable=True, default=None)
    costo_por_kilo_delivery = Column(Numeric(10, 2), nullable=True, default=None)
    monto_minimo_delivery_gratis = Column(Numeric(10, 2), nullable=True, default=None)
    max_km_delivery = Column(Numeric(6, 2), nullable=True, default=None)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    tenant = relationship("Tenant", back_populates="configuracion_landing")
    paleta = relationship("PaletaColores", foreign_keys=[paleta_id])


# --------------------------------------------------
# 1. TABLAS MAESTRAS
# --------------------------------------------------

class TipoPedido(Base):
    """Tipos de pedido para distinguir manejo de inventario."""
    __tablename__ = "tipos_pedido"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False, index=True)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)
    local_despacho_default_id = Column(Integer, ForeignKey("locales.id", ondelete="SET NULL"), nullable=True)

    # Relaciones
    pedidos = relationship("Pedido", back_populates="tipo_pedido")
    local_despacho_default = relationship("Local", foreign_keys=[local_despacho_default_id])


class TipoLocal(Base):
    """Tipos de locales: VENTA, FRIGORIFICO, etc."""
    __tablename__ = "tipos_local"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False, index=True)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)

    # Relaciones
    locales = relationship("Local", back_populates="tipo_local")


class CategoriaProducto(Base):
    """CategorÃƒÂ­as de productos para clasificaciÃƒÂ³n y puntos de fidelidad."""
    __tablename__ = "categorias_producto"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False, index=True)
    descripcion = Column(String)
    puntos_fidelidad = Column(Integer, default=0)
    tipo_venta_id = Column(Integer, ForeignKey("tipos_venta.id", ondelete="SET NULL"), nullable=True)
    activo = Column(Boolean, default=True)

    # Relaciones
    tipo_venta = relationship("TipoVenta", back_populates="categorias")
    productos = relationship("Producto", back_populates="categoria")


class TipoProducto(Base):
    """Tipos de producto: Materia Prima, Producto Elaborado, Insumo, etc."""
    __tablename__ = "tipos_producto"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)
    # True: los productos de este tipo afectan inventario (insumos fisicos).
    # False: operacionales (arriendo, electricidad, HH); se costean pero no manejan stock.
    afecta_inventario = Column(Boolean, nullable=False, default=True, server_default='true')

    # Relaciones
    productos = relationship("Producto", back_populates="tipo_producto")



class TipoDocumento(Base):
    """Tipos de documento tributario (Factura, Boleta, GuÃƒÂ­a, etc)."""
    __tablename__ = "tipos_documento_tributario"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)

    # Relaciones
    compras = relationship("Compra", back_populates="tipo_documento_rel")
    pedidos = relationship("Pedido", back_populates="tipo_documento_tributario")
    notas_credito = relationship("NotaCredito", back_populates="tipo_documento")


class TipoVenta(Base):
    """Tipos de venta: UNITARIO, PESO_SUELTO, CAJA_VARIABLE."""
    __tablename__ = "tipos_venta"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)

    # Relaciones
    categorias = relationship("CategoriaProducto", back_populates="tipo_venta")


class TipoProveedor(Base):
    """Tipos de proveedor: CARNES, LACTEOS, PANADERIA, etc."""
    __tablename__ = "tipos_proveedor"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)

    # Relaciones
    proveedores = relationship("Proveedor", back_populates="tipo_proveedor")


class TipoVehiculo(Base):
    """Tipos de vehÃƒÂ­culo para enrolamiento: CAMION, FURGON, CAMIONETA."""
    __tablename__ = "tipos_vehiculo"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)

    # Relaciones
    enrolamientos = relationship("Enrolamiento", back_populates="tipo_vehiculo")


class EstadoEnrolamiento(Base):
    """Estados del proceso de enrolamiento: PENDIENTE, EN_PROCESO, FINALIZADO."""
    __tablename__ = "estados_enrolamiento"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    activo = Column(Boolean, default=True)

    # Relaciones
    enrolamientos = relationship("Enrolamiento", back_populates="estado")


class Ubicacion(Base):
    """Ubicaciones fÃƒÂ­sicas dentro del almacÃƒÂ©n para trazabilidad de lotes."""
    __tablename__ = "ubicaciones"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)  # P1-A-01, P1-B-02, etc.
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    capacidad_maxima = Column(Integer, default=0)  # NÃƒÂºmero mÃƒÂ¡ximo de cajas
    activo = Column(Boolean, default=True)

    # Relaciones
    lotes = relationship("Lote", back_populates="ubicacion")


class UnidadMedida(Base):
    """Unidades de medida con soporte para conversiones."""
    __tablename__ = "unidades_medida"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    simbolo = Column(String, nullable=False)
    tipo = Column(String)  # CANTIDAD, PESO, VOLUMEN
    factor_conversion = Column(Numeric(10, 4))
    unidad_base_id = Column(Integer, ForeignKey("unidades_medida.id", ondelete="SET NULL"), nullable=True)
    activo = Column(Boolean, default=True)

    # Relaciones
    unidad_base = relationship("UnidadMedida", remote_side=[id])
    productos = relationship("Producto", back_populates="unidad_medida")
    recetas_rendimiento = relationship("Receta", back_populates="unidad_rendimiento", foreign_keys="Receta.unidad_rendimiento_id")
    ingredientes = relationship("IngredienteReceta", back_populates="unidad_medida")


class MedioPago(Base):
    """Medios de pago disponibles en el sistema."""
    __tablename__ = "medios_pago"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    permite_cheque = Column(Boolean, default=False)  # Si permite ingresar datos de cheque
    es_contado = Column(Boolean, default=False, nullable=False, server_default='false')  # Si aplica descuento contado
    plazo_dias = Column(Integer, default=0, nullable=False, server_default='0')  # Días de plazo de pago (0 = contado, >0 = crédito diferido)
    activo = Column(Boolean, default=True)

    # Relaciones
    pedidos = relationship("Pedido", back_populates="medio_pago")
    operaciones_caja = relationship("OperacionCaja", back_populates="medio_pago")


class EstadoCheque(Base):
    """Estados posibles de los cheques (Pendiente, Cobrado, Rechazado, etc.)."""
    __tablename__ = "estados_cheque"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    es_final = Column(Boolean, default=False)  # Si es un estado final (no cambia mÃƒÂ¡s)
    activo = Column(Boolean, default=True)

    # Relaciones
    cheques = relationship("Cheque", back_populates="estado")


class Banco(Base):
    """Bancos para gestiÃƒÂ³n de cheques."""
    __tablename__ = "bancos"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    nombre_corto = Column(String, nullable=True)
    activo = Column(Boolean, default=True)

    # Relaciones
    cheques = relationship("Cheque", back_populates="banco_rel")


# --------------------------------------------------
# 2. CatÃƒÂ¡logos Base
# --------------------------------------------------

class Producto(Base):
    """CatÃƒÂ¡logo de productos."""
    __tablename__ = "productos"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre = Column(String, nullable=False, index=True)
    descripcion = Column(Text)
    sku = Column(String, nullable=False, index=True)  # ÃƒÅ¡nico por tenant, no global
    imagen_url = Column(String, nullable=True)
    codigo_barra = Column(String(50), nullable=True, index=True)  # NÃƒÂºmero para generar cÃƒÂ³digos de barra
    
    # Referencias a tablas maestras
    categoria_id = Column(Integer, ForeignKey("categorias_producto.id", ondelete="RESTRICT"), nullable=False)
    tipo_producto_id = Column(Integer, ForeignKey("tipos_producto.id", ondelete="RESTRICT"), nullable=False)
    unidad_medida_id = Column(Integer, ForeignKey("unidades_medida.id", ondelete="RESTRICT"), nullable=False)
    
    # Logística
    peso_bruto = Column(Numeric(8, 3), nullable=True)  # Peso bruto en kg (producto + empaque). Usado para asignación de vehículos en delivery.

    # Costos y precios
    precio_compra = Column(Numeric(12, 2), nullable=True)  # Para materias primas
    costo_fabricacion = Column(Numeric(10, 2), nullable=True)  # Calculado automáticamente
    costo_promedio = Column(Numeric(12, 4), nullable=True)  # Promedio ponderado neto global (add-valorizacion-inventario)
    
    # Stock
    stock_minimo = Column(Numeric(10, 3), default=0)
    stock_critico = Column(Numeric(10, 3), default=0)

    # Unidad de compra (para materias primas a granel)
    # Ej: unidad_compra_descripcion="Saco 25 kg", factor_conversion_compra=25
    # → el usuario compra en sacos, el stock se acumula en kg automáticamente
    unidad_compra_descripcion = Column(String(100), nullable=True)
    factor_conversion_compra = Column(Numeric(10, 4), nullable=True, default=1)
    
    # Configuración tributaria
    precio_incluye_iva = Column(Boolean, default=True, nullable=False, server_default='true')  # True: precio ya incluye IVA (calcular neto hacia atrás). False: precio es neto (agregar IVA 19%)
    descuento_contado = Column(Numeric(5, 2), default=0, nullable=True)  # % de descuento cuando el pago es al contado

    # Flags de comportamiento
    es_vendible = Column(Boolean, default=True)
    es_vendible_web = Column(Boolean, default=False)
    es_ingrediente = Column(Boolean, default=False)
    tiene_receta = Column(Boolean, default=False)
    
    activo = Column(Boolean, default=True)
    
    # Relaciones
    categoria = relationship("CategoriaProducto", back_populates="productos")
    tipo_producto = relationship("TipoProducto", back_populates="productos")
    unidad_medida = relationship("UnidadMedida", back_populates="productos")
    tenant = relationship("Tenant", back_populates="productos", passive_deletes=True)
    
    inventarios = relationship("Inventario", back_populates="producto", cascade="all, delete-orphan")
    precios = relationship("Precio", back_populates="producto", cascade="all, delete-orphan")
    items_pedido = relationship("ItemPedido", back_populates="producto")
    stock_cajas = relationship("StockCajasProveedor", back_populates="producto", cascade="all, delete-orphan")
    
    # Relaciones de producciÃƒÂ³n
    recetas = relationship("Receta", back_populates="producto", cascade="all, delete-orphan")
    usado_en_recetas = relationship("IngredienteReceta", back_populates="producto_ingrediente")
    
    # Relaciones de compras
    detalles_compra = relationship("DetalleCompra", back_populates="producto")
    
    # Relaciones de etiquetado
    informacion_nutricional = relationship("InformacionNutricional", back_populates="producto", uselist=False, cascade="all, delete-orphan")
    sellos = relationship("ProductoSello", back_populates="producto", cascade="all, delete-orphan")
    
    # Constraints: SKU ÃƒÂºnico por tenant
    __table_args__ = (
        UniqueConstraint('tenant_id', 'sku', name='uq_producto_tenant_sku'),
    )


class SelloAdvertencia(Base):
    """Sellos de advertencia para productos (Alto en azÃƒÂºcares, Alto en sodio, etc.)."""
    __tablename__ = "sellos_advertencia"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    descripcion = Column(String)
    color = Column(String, default="#000000")  # Color hexadecimal para el diseÃƒÂ±o
    icono = Column(String)  # Emoji o cÃƒÂ³digo de icono
    orden = Column(Integer, default=0)  # Para ordenar en la UI
    activo = Column(Boolean, default=True)

    # Relaciones
    productos = relationship("ProductoSello", back_populates="sello")


class ProductoSello(Base):
    """RelaciÃƒÂ³n many-to-many entre productos y sellos de advertencia."""
    __tablename__ = "producto_sellos"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    sello_id = Column(Integer, ForeignKey("sellos_advertencia.id", ondelete="CASCADE"), nullable=False)

    # Relaciones
    producto = relationship("Producto", back_populates="sellos")
    sello = relationship("SelloAdvertencia", back_populates="productos")

    __table_args__ = (
        # Un producto no puede tener el mismo sello dos veces
        UniqueConstraint('producto_id', 'sello_id', name='uk_producto_sello'),
    )


class InformacionNutricional(Base):
    """InformaciÃƒÂ³n nutricional por cada 100g/100ml de producto."""
    __tablename__ = "informacion_nutricional"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False, unique=True)
    
    # Valores por 100g o 100ml
    porcion_referencia = Column(String, default="100g")  # "100g", "100ml", "1 unidad", etc.
    energia_kcal = Column(Numeric(10, 2))  # EnergÃƒÂ­a en kcal
    proteinas_g = Column(Numeric(10, 2))  # ProteÃƒÂ­nas en gramos
    carbohidratos_g = Column(Numeric(10, 2))  # Carbohidratos totales en gramos
    azucares_g = Column(Numeric(10, 2))  # AzÃƒÂºcares en gramos
    grasas_totales_g = Column(Numeric(10, 2))  # Grasas totales en gramos
    grasas_saturadas_g = Column(Numeric(10, 2))  # Grasas saturadas en gramos
    grasas_trans_g = Column(Numeric(10, 2))  # Grasas trans en gramos
    fibra_g = Column(Numeric(10, 2))  # Fibra dietÃƒÂ©tica en gramos
    sodio_mg = Column(Numeric(10, 2))  # Sodio en miligramos
    
    # Grasas adicionales
    grasas_monoinsaturadas_g = Column(Numeric(10, 2))
    grasas_poliinsaturadas_g = Column(Numeric(10, 2))

    # Campos adicionales opcionales
    colesterol_mg = Column(Numeric(10, 2))  # Colesterol en miligramos
    calcio_mg = Column(Numeric(10, 2))  # Calcio en miligramos
    hierro_mg = Column(Numeric(10, 2))  # Hierro en miligramos
    vitamina_a_mcg = Column(Numeric(10, 2))  # Vitamina A en microgramos
    vitamina_c_mg = Column(Numeric(10, 2))  # Vitamina C en miligramos

    # Porción y envase
    porciones_por_envase = Column(Integer, nullable=True)
    porcion_peso_g = Column(Numeric(10, 2), nullable=True)  # Peso de la porción en gramos
    contenido_neto = Column(String(50), nullable=True)  # Ej: "1.400g"

    # Texto etiqueta
    ingredientes = Column(Text, nullable=True)
    alergenos = Column(Text, nullable=True)
    modo_uso = Column(Text, nullable=True)
    condiciones_almacenamiento = Column(Text, nullable=True)
    plazo_duracion = Column(Text, nullable=True)

    # Metadata
    fecha_actualizacion = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relaciones
    producto = relationship("Producto", back_populates="informacion_nutricional")


class Local(Base):
    """Locales o sucursales."""
    __tablename__ = "locales"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    codigo = Column(String, nullable=False, index=True)  # ÃƒÅ¡nico por tenant, no global
    nombre = Column(String, nullable=False, index=True)  # ÃƒÅ¡nico por tenant, no global
    direccion = Column(String)
    activo = Column(Boolean, default=True)
    tipo_local_id = Column(Integer, ForeignKey("tipos_local.id", ondelete="SET NULL"), nullable=True)
    es_local_fabricacion = Column(Boolean, default=False, nullable=False)  # Local de producción/fabricación del tenant

    # Relaciones
    tenant = relationship("Tenant", back_populates="locales", passive_deletes=True)
    tipo_local = relationship("TipoLocal", back_populates="locales")
    inventarios = relationship("Inventario", back_populates="local", cascade="all, delete-orphan")
    precios = relationship("Precio", back_populates="local", cascade="all, delete-orphan")
    pedidos = relationship("Pedido", back_populates="local", foreign_keys="Pedido.local_id")
    compras = relationship("Compra", back_populates="local")
    turnos_caja = relationship("TurnoCaja", back_populates="local", cascade="all, delete-orphan")
    # Medios de pago aceptados (add-medios-pago-por-local). Sin filas = acepta todos los activos.
    medios_pago_permitidos = relationship("MedioPago", secondary="locales_medios_pago", lazy="selectin")

    @property
    def medios_pago_ids(self):
        """None = sin restricción (todos los medios activos); lista = solo esos."""
        ids = sorted(m.id for m in self.medios_pago_permitidos)
        return ids or None
    
    # Constraints: codigo y nombre ÃƒÂºnicos por tenant
    __table_args__ = (
        UniqueConstraint('tenant_id', 'codigo', name='uq_local_tenant_codigo'),
        UniqueConstraint('tenant_id', 'nombre', name='uq_local_tenant_nombre'),
    )

# --------------------------------------------------
# 11. SOLICITUDES DE TRANSFERENCIA ENTRE LOCALES
# --------------------------------------------------

class SolicitudTransferencia(Base):
    """Solicitud de productos entre locales."""
    __tablename__ = "solicitudes_transferencia"

    solicitud_id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    local_origen_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    local_destino_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    usuario_solicitante_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    usuario_finalizador_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    estado_id = Column(Integer, ForeignKey("estados_enrolamiento.id", ondelete="RESTRICT"), nullable=False)
    nota = Column(Text, nullable=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    fecha_actualizacion = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    recibido = Column(Boolean, default=False, nullable=False)
    usuario_receptor_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    fecha_recepcion = Column(DateTime(timezone=True), nullable=True)
    requiere_delivery = Column(Boolean, default=False, nullable=False)

    # Relaciones
    items = relationship("ItemSolicitudTransferencia", back_populates="solicitud", cascade="all, delete-orphan")
    local_origen = relationship("Local", foreign_keys=[local_origen_id])
    local_destino = relationship("Local", foreign_keys=[local_destino_id])
    usuario_solicitante = relationship("User", foreign_keys=[usuario_solicitante_id])
    usuario_finalizador = relationship("User", foreign_keys=[usuario_finalizador_id])
    usuario_receptor = relationship("User", foreign_keys=[usuario_receptor_id])
    estado = relationship("EstadoEnrolamiento")
    tenant = relationship("Tenant")


class ItemSolicitudTransferencia(Base):
    """Detalle de productos solicitados en una solicitud de transferencia."""
    __tablename__ = "items_solicitud_transferencia"

    solicitud_item_id = Column(Integer, primary_key=True, index=True)
    solicitud_id = Column(Integer, ForeignKey("solicitudes_transferencia.solicitud_id", ondelete="CASCADE"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    cantidad_solicitada = Column(Numeric(10, 3), nullable=False)
    cantidad_aprobada = Column(Numeric(10, 3), nullable=True)
    cantidad_recibida = Column(Numeric(10, 3), nullable=True)
    movimiento_inventario_id = Column(Integer, ForeignKey("movimientos_inventario.id", ondelete="SET NULL"), nullable=True)

    # Relaciones
    solicitud = relationship("SolicitudTransferencia", back_populates="items")
    producto = relationship("Producto")
    movimiento_inventario = relationship("MovimientoInventario")


# --------------------------------------------------
# LOCALCLIENTE: Locales propios de cada cliente
# --------------------------------------------------
class LocalCliente(Base):
    """Locales propios de un cliente (sucursales de cliente)."""
    __tablename__ = "locales_cliente"

    id = Column(Integer, primary_key=True, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre = Column(String(100), nullable=False)
    direccion = Column(String(255), nullable=False)
    telefono = Column(String(50), nullable=True)
    email = Column(String(100), nullable=True)
    activo = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    cliente = relationship("Cliente", back_populates="locales_cliente")


# Agregar relaciÃƒÂ³n en Cliente
class Cliente(Base):
    """Clientes del sistema."""
    __tablename__ = "clientes"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre = Column(String, nullable=False)
    apellido = Column(String)
    email = Column(String, nullable=True)
    __table_args__ = (
        UniqueConstraint('tenant_id', 'email', name='uq_cliente_tenant_email'),
    )
    telefono = Column(String)
    direccion = Column(String)
    comuna = Column(String(100), nullable=True)  # comuna de la dirección (despacho de pre-ventas)
    
    # Campos tributarios
    rut = Column(String, nullable=True, index=True)  # RUT para facturas
    razon_social = Column(String, nullable=True)  # Nombre empresarial
    giro = Column(String, nullable=True)  # Actividad comercial
    es_empresa = Column(Boolean, default=False)  # Si requiere factura
    
    # Campos de crÃƒÂ©dito
    limite_credito = Column(Numeric(10, 2), nullable=False, default=0.00)
    credito_usado = Column(Numeric(10, 2), nullable=False, default=0.00)
    
    # Relaciones
    tenant = relationship("Tenant", back_populates="clientes")
    pedidos = relationship("Pedido", back_populates="cliente")
    cotizaciones = relationship("Cotizacion", back_populates="cliente")
    puntos_cliente = relationship("PuntosCliente", back_populates="cliente", cascade="all, delete-orphan")
    movimientos_puntos = relationship("MovimientoPuntos", back_populates="cliente", cascade="all, delete-orphan")
    locales_cliente = relationship("LocalCliente", back_populates="cliente", cascade="all, delete-orphan")
    notification_preferences = relationship("ClienteNotificationPreference", back_populates="cliente", cascade="all, delete-orphan")


class ClienteNotificationPreference(Base):
    """Preferencias de notificación por canal para cada cliente."""
    __tablename__ = "cliente_notification_preferences"

    id = Column(Integer, primary_key=True, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id", ondelete="CASCADE"), nullable=False, index=True)
    canal = Column(String(20), nullable=False)   # 'email', 'whatsapp', 'telegram', 'sms'
    activo = Column(Boolean, default=True, nullable=False)
    token_unsub = Column(String(64), nullable=False, unique=True, index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint('cliente_id', 'canal', name='uq_cliente_canal'),
    )

    cliente = relationship("Cliente", back_populates="notification_preferences")


class TipoMovimientoPuntos(enum.Enum):
    """Tipos de movimientos de puntos."""
    GANADOS = "GANADOS"      # Puntos ganados por compras
    USADOS = "USADOS"        # Puntos usados en compras
    VENCIDOS = "VENCIDOS"    # Puntos vencidos por tiempo
    AJUSTE = "AJUSTE"        # Ajustes manuales


class EstadoSII(enum.Enum):
    """Estados de procesamiento SII para facturas."""
    PENDIENTE = "PENDIENTE"        # Factura creada, pendiente de envÃƒÂ­o al SII
    ENVIADO = "ENVIADO"           # Enviado al SII, esperando respuesta
    APROBADO = "APROBADO"         # Aprobado por el SII (factura vÃƒÂ¡lida)
    RECHAZADO = "RECHAZADO"       # Rechazado por el SII
    ERROR_ENVIO = "ERROR_ENVIO"   # Error tÃƒÂ©cnico al enviar
    NO_APLICA = "NO_APLICA"       # No requiere SII (boletas)


class PuntosCliente(Base):
    """Saldo actual de puntos por cliente."""
    __tablename__ = "puntos_cliente"

    id = Column(Integer, primary_key=True, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id", ondelete="CASCADE"), nullable=False)
    puntos_disponibles = Column(Integer, default=0, nullable=False)
    puntos_totales_ganados = Column(Integer, default=0, nullable=False)
    puntos_totales_usados = Column(Integer, default=0, nullable=False)
    fecha_actualizacion = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relaciones
    cliente = relationship("Cliente", back_populates="puntos_cliente")
    
    # ÃƒÂndices
    __table_args__ = (
        UniqueConstraint('cliente_id', name='uq_puntos_cliente_id'),
        Index('ix_puntos_cliente_disponibles', 'puntos_disponibles'),
    )


class MovimientoPuntos(Base):
    """Historial de movimientos de puntos por cliente."""
    __tablename__ = "movimientos_puntos"

    id = Column(Integer, primary_key=True, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id", ondelete="CASCADE"), nullable=False)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="SET NULL"), nullable=True)
    categoria_id = Column(Integer, ForeignKey("categorias_producto.id", ondelete="SET NULL"), nullable=True)
    
    tipo_movimiento = Column(Enum(TipoMovimientoPuntos), nullable=False)
    puntos = Column(Integer, nullable=False)  # Positivo para ganados, negativo para usados
    descripcion = Column(String, nullable=True)
    fecha_movimiento = Column(DateTime, default=func.now(), nullable=False)
    
    # Relaciones
    cliente = relationship("Cliente", back_populates="movimientos_puntos")
    pedido = relationship("Pedido")
    categoria = relationship("CategoriaProducto")
    
    # ÃƒÂndices
    __table_args__ = (
        Index('ix_movimientos_puntos_cliente_fecha', 'cliente_id', 'fecha_movimiento'),
        Index('ix_movimientos_puntos_tipo', 'tipo_movimiento'),
        Index('ix_movimientos_puntos_pedido', 'pedido_id'),
    )


# --------------------------------------------------
# 2. Tablas de Inventario y Precios
# --------------------------------------------------

class Inventario(Base):
    """Stock de productos por local."""
    __tablename__ = "inventario"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="CASCADE"), nullable=False)
    cantidad_stock = Column(Numeric(10, 3), nullable=False, default=0)
    
    # Relaciones
    producto = relationship("Producto", back_populates="inventarios")
    local = relationship("Local", back_populates="inventarios")
    
    # Constraint: Un producto solo puede tener una entrada por local
    __table_args__ = (
        UniqueConstraint('producto_id', 'local_id', name='uix_inventario_producto_local'),
    )


class MovimientoInventario(Base):
    """Historial de movimientos de inventario entre locales."""
    __tablename__ = "movimientos_inventario"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    local_origen_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=True)  # NULL = entrada inicial
    local_destino_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=True)  # NULL = salida/ajuste
    cantidad = Column(Numeric(10, 3), nullable=False)
    tipo_movimiento = Column(String, nullable=False)  # TRANSFERENCIA, AJUSTE, PEDIDO, ENTRADA_INICIAL
    referencia_id = Column(Integer, nullable=True)  # ID del pedido si es por pedido
    notas = Column(String)
    usuario = Column(String, default="admin")  # Nombre/email (texto, compatibilidad)
    usuario_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # Auditoría con FK (conteos, etc.)
    fecha_movimiento = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    
    # Relaciones
    producto = relationship("Producto")
    local_origen = relationship("Local", foreign_keys=[local_origen_id])
    local_destino = relationship("Local", foreign_keys=[local_destino_id])


class ConteoInventario(Base):
    """Conteo físico de inventario de un local (completo o parcial). Change: add-conteo-inventario."""
    __tablename__ = "conteos_inventario"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False, index=True)
    tipo = Column(String(10), nullable=False)  # COMPLETO | PARCIAL
    estado = Column(String(15), nullable=False, default="EN_PROCESO", index=True)  # EN_PROCESO | FINALIZADO | CANCELADO
    observacion = Column(Text, nullable=True)
    usuario_creador_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    fecha_inicio = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    usuario_cierre_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    fecha_cierre = Column(DateTime(timezone=True), nullable=True)

    local = relationship("Local")
    usuario_creador = relationship("User", foreign_keys=[usuario_creador_id])
    usuario_cierre = relationship("User", foreign_keys=[usuario_cierre_id])
    items = relationship("ConteoInventarioItem", back_populates="conteo", cascade="all, delete-orphan",
                         order_by="ConteoInventarioItem.id")

    __table_args__ = (
        # Un solo conteo EN_PROCESO por local (índice único parcial en PostgreSQL)
        Index("uq_conteo_local_en_proceso", "local_id", unique=True,
              postgresql_where=(estado == "EN_PROCESO")),
    )


class ConteoInventarioItem(Base):
    """Línea de un conteo: stock del sistema vs cantidad contada, con auditoría de captura."""
    __tablename__ = "conteo_inventario_items"

    id = Column(Integer, primary_key=True, index=True)
    conteo_id = Column(Integer, ForeignKey("conteos_inventario.id", ondelete="CASCADE"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    stock_sistema = Column(Numeric(10, 3), nullable=True)
    cantidad_contada = Column(Numeric(10, 3), nullable=True)
    diferencia = Column(Numeric(10, 3), nullable=True)
    ajuste_aplicado = Column(Numeric(10, 3), nullable=True)
    usuario_captura_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    fecha_captura = Column(DateTime(timezone=True), nullable=True)

    conteo = relationship("ConteoInventario", back_populates="items")
    producto = relationship("Producto")
    usuario_captura = relationship("User", foreign_keys=[usuario_captura_id])

    __table_args__ = (
        UniqueConstraint("conteo_id", "producto_id", name="uq_conteo_item_producto"),
    )


class Precio(Base):
    """Precios de productos por local y unidad de medida."""
    __tablename__ = "precios"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="CASCADE"), nullable=False)
    unidad_medida_id = Column(Integer, ForeignKey("unidades_medida.id", ondelete="RESTRICT"), nullable=False)
    monto_precio = Column(Float, nullable=False)
    fecha_vigencia = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relaciones
    producto = relationship("Producto", back_populates="precios")
    local = relationship("Local", back_populates="precios")
    unidad_medida = relationship("UnidadMedida")
    
    # Constraint: Un producto solo puede tener un precio activo por local y unidad de medida
    __table_args__ = (
        UniqueConstraint('producto_id', 'local_id', 'unidad_medida_id', name='uix_precio_producto_local_unidad'),
    )


class PrecioProveedor(Base):
    """Precios de productos por proveedor (para cajas variables)."""
    __tablename__ = "precios_proveedor"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="CASCADE"), nullable=False)
    precio_kg = Column(Numeric(10, 2), nullable=False)  # Precio por kilogramo
    precio_minimo_kg = Column(Numeric(10, 2), nullable=True)  # Precio piso que puede ofrecer el vendedor
    fecha_vigencia = Column(DateTime(timezone=True), server_default=func.now())
    activo = Column(Boolean, default=True)
    notas = Column(String, nullable=True)  # Notas sobre el precio (temporal, promocional, etc.)
    
    # Relaciones
    producto = relationship("Producto")
    proveedor = relationship("Proveedor")
    
    # Constraint: Un producto solo puede tener un precio activo por proveedor
    __table_args__ = (
        UniqueConstraint('producto_id', 'proveedor_id', name='uix_precio_producto_proveedor'),
    )


# --------------------------------------------------
# 3. Tablas de Venta (Transaccionales)
# --------------------------------------------------

class EstadoPedido(Base):
    """Estados configurables para pedidos."""
    __tablename__ = "estados_pedido"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String(50), unique=True, nullable=False, index=True)  # 'PENDIENTE', 'CONFIRMADO'
    nombre = Column(String(100), nullable=False)  # 'Pendiente de Pago'
    descripcion = Column(Text, nullable=True)
    color = Column(String(20), nullable=False, default='gray-500')  # 'yellow-500', 'blue-500'
    orden = Column(Integer, nullable=False, default=0)  # Para ordenar en filtros/UI
    es_final = Column(Boolean, default=False)  # True para ENTREGADO, CANCELADO
    activo = Column(Boolean, default=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relaciones
    pedidos = relationship("Pedido", back_populates="estado_pedido")


class CanalVenta(Base):
    """Canales de origen de una venta: POS, LANDING, WHATSAPP, TELEFONO, etc."""
    __tablename__ = "canales_venta"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String, unique=True, nullable=False, index=True)
    nombre = Column(String, nullable=False)
    activo = Column(Boolean, default=True)
    entrega_inmediata = Column(Boolean, nullable=False, default=False)
    visible_en_pos = Column(Boolean, nullable=False, default=True)

    pedidos = relationship("Pedido", back_populates="canal_venta")
    cotizaciones = relationship("Cotizacion", back_populates="canal_venta")


class Pedido(Base):
    """Encabezado de pedidos/ventas."""
    __tablename__ = "pedidos"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    numero_pedido = Column(String(50), unique=True, nullable=False, index=True)  # ME-2026-00001, EO-2026-00042
    cliente_id = Column(Integer, ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    local_despacho_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=True)  # Local de donde se despacha
    medio_pago_id = Column(Integer, ForeignKey("medios_pago.id", ondelete="RESTRICT"), nullable=True)  # Medio de pago utilizado
    tipo_pedido_id = Column(Integer, ForeignKey("tipos_pedido.id", ondelete="RESTRICT"), nullable=False, default=1)  # Tipo de inventario a usar
    tipo_documento_tributario_id = Column(Integer, ForeignKey("tipos_documento_tributario.id", ondelete="RESTRICT"), nullable=True, default=2)  # BOLETA por defecto (ID 2 = BOL)
    usuario_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # Usuario que creó el pedido
    canal_venta_id = Column(Integer, ForeignKey("canales_venta.id", ondelete="SET NULL"), nullable=True)  # Canal de origen de la venta
    fecha_pedido = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    monto_total = Column(Float, default=0.00)
    estado_id = Column(Integer, ForeignKey("estados_pedido.id", ondelete="RESTRICT"), nullable=False, default=1)  # FK a estados_pedido
    es_pagado = Column(Boolean, default=False)
    token_seguimiento = Column(String(64), nullable=True, unique=True, index=True)  # Token público para consulta de estado
    costo_delivery = Column(Numeric(10, 2), nullable=True, default=None)  # Costo de delivery (cobro aparte, no suma al total)
    inventario_descontado = Column(Boolean, default=False)  # Flag para evitar doble descuento

    # Entrega (change add-modalidad-entrega-pedido)
    modalidad_entrega = Column(String(10), nullable=False, default="RETIRO", server_default="RETIRO")  # RETIRO | DESPACHO
    fecha_entrega = Column(DateTime(timezone=True), nullable=True)
    fecha_compromiso = Column(DateTime(timezone=True), nullable=True, index=True)  # Pre-venta a cliente: fecha y hora comprometida (add-preventa-clientes-masas)
    entregado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    retirado_por_nombre = Column(String(120), nullable=True)
    retirado_por_rut = Column(String(12), nullable=True)
    comuna_entrega = Column(String(100), nullable=True)  # Snapshot de la comuna del delivery (add-delivery-por-comuna)
    nota_entrega = Column(Text, nullable=True)
    cotizacion_id = Column(Integer, ForeignKey("cotizaciones.id", ondelete="SET NULL"), nullable=True)  # Cotización que originó este pedido
    notas = Column(Text, nullable=True)
    notas_admin = Column(Text, nullable=True)

    # Ventas offline / idempotencia (change add-ventas-offline-backoffice)
    client_uuid = Column(String(36), nullable=True)  # Clave de idempotencia generada por el POS; único por tenant
    fecha_venta_cliente = Column(DateTime(timezone=True), nullable=True)  # Momento real de la venta (si se registró offline)
    origen = Column(String(10), nullable=False, default="ONLINE", server_default="ONLINE")  # ONLINE | OFFLINE
    turno_caja_id = Column(Integer, ForeignKey("turnos_caja.id", ondelete="SET NULL"), nullable=True, index=True)
    numero_provisorio = Column(String(50), nullable=True)  # Número impreso en el comprobante offline
    diferencia_precio = Column(Boolean, nullable=False, default=False, server_default="false")

    # Campos de puntos
    puntos_ganados = Column(Integer, default=0)    # Puntos ganados en este pedido
    puntos_usados = Column(Integer, default=0)     # Puntos usados como descuento
    descuento_puntos = Column(Numeric(10, 2), default=0.00)  # Monto descontado por puntos
    
    # Mercado Pago Fields
    mp_preference_id = Column(String, nullable=True)  # ID de la preferencia de pago
    mp_payment_id = Column(String, nullable=True)     # ID ÃƒÂºnico del pago en MP
    mp_status = Column(String, nullable=True)         # Estado del pago (approved, pending, etc)
    mp_external_reference = Column(String, nullable=True) # Referencia externa (nuestro ID de pedido)
    
    # Control SII (FacturaciÃƒÂ³n ElectrÃƒÂ³nica)
    estado_sii = Column(String, nullable=True, default="PENDIENTE")  # PENDIENTE, ENVIADO, APROBADO, RECHAZADO
    folio_sii = Column(String, nullable=True, index=True)  # NÃƒÂºmero oficial del SII
    numero_dte = Column(String, nullable=True, index=True)  # NÃƒÂºmero DTE (Documento Tributario ElectrÃƒÂ³nico)
    fecha_envio_sii = Column(DateTime(timezone=True), nullable=True)  # CuÃƒÂ¡ndo se enviÃƒÂ³ al SII
    fecha_respuesta_sii = Column(DateTime(timezone=True), nullable=True)  # Respuesta del SII
    xml_sii = Column(Text, nullable=True)  # XML generado para el SII
    respuesta_sii = Column(Text, nullable=True)  # Respuesta completa del SII
    observaciones_sii = Column(Text, nullable=True)  # Notas sobre el proceso SII

    # Relaciones
    tenant = relationship("Tenant", back_populates="pedidos")
    cliente = relationship("Cliente", back_populates="pedidos")
    usuario = relationship("User", foreign_keys=[usuario_id])
    entregado_por = relationship("User", foreign_keys=[entregado_por_id])
    estado_pedido = relationship("EstadoPedido", back_populates="pedidos")
    local = relationship("Local", back_populates="pedidos", foreign_keys=[local_id])
    local_despacho = relationship("Local", foreign_keys=[local_despacho_id])
    medio_pago = relationship("MedioPago", back_populates="pedidos")
    tipo_pedido = relationship("TipoPedido", back_populates="pedidos")
    tipo_documento_tributario = relationship("TipoDocumento", back_populates="pedidos")
    canal_venta = relationship("CanalVenta", back_populates="pedidos")
    items = relationship("ItemPedido", back_populates="pedido", cascade="all, delete-orphan")
    cheques = relationship("Cheque", back_populates="pedido", cascade="all, delete-orphan")
    cobros_pendientes = relationship("CobroPendiente", back_populates="pedido", cascade="all, delete-orphan")
    operacion_caja = relationship("OperacionCaja", back_populates="pedido", uselist=False)
    comision = relationship("Comision", back_populates="pedido", uselist=False, cascade="all, delete-orphan")
    despacho = relationship("Despacho", back_populates="pedido", uselist=False)
    notas_credito = relationship("NotaCredito", back_populates="pedido")
    devoluciones = relationship("Devolucion", back_populates="pedido")
    cotizacion = relationship("Cotizacion", back_populates="pedidos")
    pagos = relationship("PagoPedido", back_populates="pedido", cascade="all, delete-orphan", order_by="PagoPedido.id")


class PagoPedido(Base):
    """Pagos de un pedido: abonos, saldo y devoluciones (add-preventa-clientes-masas)."""
    __tablename__ = "pagos_pedido"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="CASCADE"), nullable=False, index=True)
    tipo = Column(String(12), nullable=False)  # ABONO | SALDO | DEVOLUCION
    monto = Column(Numeric(12, 2), nullable=False)  # Negativo en DEVOLUCION
    medio_pago_id = Column(Integer, ForeignKey("medios_pago.id", ondelete="RESTRICT"), nullable=False)
    turno_caja_id = Column(Integer, ForeignKey("turnos_caja.id", ondelete="SET NULL"), nullable=True)
    usuario_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    fecha = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    observaciones = Column(Text, nullable=True)

    pedido = relationship("Pedido", back_populates="pagos")
    medio_pago = relationship("MedioPago")
    usuario = relationship("User")


class PreventaOrdenProduccion(Base):
    """Vínculo entre pre-ventas a clientes y las OP que las cubren (add-preventa-clientes-masas)."""
    __tablename__ = "preventa_orden_produccion"

    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="CASCADE"), primary_key=True)
    orden_produccion_id = Column(Integer, ForeignKey("ordenes_produccion.id", ondelete="CASCADE"), primary_key=True, index=True)


class Cheque(Base):
    """Cheques asociados a pedidos para gestiÃƒÂ³n de cobros."""
    __tablename__ = "cheques"

    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="CASCADE"), nullable=False)
    estado_id = Column(Integer, ForeignKey("estados_cheque.id", ondelete="RESTRICT"), nullable=False)
    banco_id = Column(Integer, ForeignKey("bancos.id", ondelete="RESTRICT"), nullable=False)
    
    # Datos del cheque
    numero_cheque = Column(String, nullable=False, index=True)
    monto = Column(Numeric(10, 2), nullable=False)
    fecha_emision = Column(DateTime(timezone=True), nullable=False)
    fecha_vencimiento = Column(DateTime(timezone=True), nullable=False)
    
    # Datos del librador
    librador_nombre = Column(String, nullable=False)
    librador_rut = Column(String, nullable=True)
    
    # Fechas de gestiÃƒÂ³n
    fecha_recepcion = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    fecha_deposito = Column(DateTime(timezone=True), nullable=True)
    fecha_cobro = Column(DateTime(timezone=True), nullable=True)
    
    # Observaciones
    observaciones = Column(Text, nullable=True)
    
    # Relaciones
    pedido = relationship("Pedido", back_populates="cheques")
    estado = relationship("EstadoCheque", back_populates="cheques")
    banco_rel = relationship("Banco", back_populates="cheques")

class CobroPendiente(Base):
    """Cobros pendientes para medios de pago diferidos no-cheque (ej: transferencia 30 días)."""
    __tablename__ = "cobros_pendientes"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="CASCADE"), nullable=False)

    monto = Column(Numeric(10, 2), nullable=False)
    fecha_vencimiento = Column(DateTime(timezone=True), nullable=False)  # fecha_pedido + plazo_dias

    # Estado: PENDIENTE | RECIBIDO | VENCIDO | ANULADO
    estado = Column(String, default="PENDIENTE", nullable=False)

    fecha_recepcion = Column(DateTime(timezone=True), nullable=True)  # Cuando llegó el pago
    observaciones = Column(Text, nullable=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    pedido = relationship("Pedido", back_populates="cobros_pendientes")
    tenant = relationship("Tenant", back_populates="cobros_pendientes")


class ItemPedido(Base):
    """Detalle de items en cada pedido."""
    __tablename__ = "items_pedido"

    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="CASCADE"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    lote_id = Column(Integer, ForeignKey("lotes.id", ondelete="RESTRICT"), nullable=True)  # Para productos con trazabilidad
    cantidad = Column(Float, nullable=False)  # Cambiado a Float para permitir decimales (ej: 0.5 kg)
    precio_unitario_venta = Column(Float, nullable=False)
    local_cliente_id = Column(Integer, ForeignKey("locales_cliente.id", ondelete="SET NULL"), nullable=True)  # Local de despacho del cliente para este ÃƒÂ­tem
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="RESTRICT"), nullable=True)

    # Relaciones
    pedido = relationship("Pedido", back_populates="items")
    producto = relationship("Producto", back_populates="items_pedido")
    lote = relationship("Lote", back_populates="items_pedido")
    local_cliente = relationship("LocalCliente")
    proveedor = relationship("Proveedor", foreign_keys=[proveedor_id])
    asignaciones_picking = relationship("AsignacionPicking", back_populates="item_pedido", cascade="all, delete-orphan")

    # Constraint: Un producto no puede repetirse en el mismo pedido (excepto si tiene lotes o locales diferentes)
    __table_args__ = (
        UniqueConstraint('pedido_id', 'producto_id', 'lote_id', 'local_cliente_id', name='uix_item_pedido_producto_lote_local'),
    )


# --------------------------------------------------
# 4. AutenticaciÃƒÂ³n y Usuarios
# --------------------------------------------------

class TenantModulo(Base):
    """Módulo contratado por un tenant (catálogo en utils/modulos.py)."""
    __tablename__ = "tenant_modulos"

    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    modulo = Column(String(30), primary_key=True)
    activado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    activado_por = Column(String(255), nullable=True)  # email del admin de plataforma o 'migracion'


class Role(Base):
    """Roles de usuario (e.g., admin, vendedor). Scoped por tenant."""
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre = Column(String, nullable=False, index=True)
    descripcion = Column(String)

    __table_args__ = (
        UniqueConstraint('tenant_id', 'nombre', name='uq_role_tenant_nombre'),
    )

    # Relaciones
    tenant = relationship("Tenant", foreign_keys=[tenant_id])
    users = relationship("User", back_populates="role")
    menus = relationship("MenuItem", secondary="role_menu_permissions", back_populates="roles")


# Tabla Intermedia para RBAC de MenÃƒÂºs
# Medios de pago aceptados por local (add-medios-pago-por-local)
locales_medios_pago = Table(
    "locales_medios_pago",
    Base.metadata,
    Column("local_id", Integer, ForeignKey("locales.id", ondelete="CASCADE"), primary_key=True),
    Column("medio_pago_id", Integer, ForeignKey("medios_pago.id", ondelete="CASCADE"), primary_key=True),
)

role_menu_permissions = Table(
    "role_menu_permissions",
    Base.metadata,
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("menu_item_id", Integer, ForeignKey("menu_items.id", ondelete="CASCADE"), primary_key=True),
)


class MenuItem(Base):
    """Items del menÃƒÂº lateral configurables por rol."""
    __tablename__ = "menu_items"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, nullable=False)
    href = Column(String, nullable=False)
    icon = Column(String)  # Emoji o identificador de icono
    orden = Column(Integer, default=0)
    modulo = Column(String(30), nullable=True)  # utils/modulos.py; NULL = núcleo

    # Relaciones
    roles = relationship("Role", secondary=role_menu_permissions, back_populates="menus")


class User(Base):
    """Usuarios del sistema."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=True)  # Nullable para usuarios OAuth (sin contraseña)
    nombre_completo = Column(String)
    is_active = Column(Boolean, default=True)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    local_defecto_id = Column(Integer, ForeignKey("locales.id", ondelete="SET NULL"), nullable=True)
    porcentaje_comision = Column(Numeric(5, 2), nullable=True, default=None)  # % comisión sobre neto; NULL = sin comisión
    is_superadmin = Column(Boolean, default=False, nullable=False, server_default='false')

    # Relaciones
    tenant = relationship("Tenant", back_populates="usuarios")
    role = relationship("Role", back_populates="users")
    local_defecto = relationship("Local", foreign_keys=[local_defecto_id])
    turnos_caja = relationship("TurnoCaja", back_populates="vendedor", cascade="all, delete-orphan")
    comisiones = relationship("Comision", back_populates="vendedor", cascade="all, delete-orphan")
    oauth_accounts = relationship("UserOAuthAccount", back_populates="user", cascade="all, delete-orphan")


class UserOAuthAccount(Base):
    """Cuentas OAuth vinculadas a un usuario (Google, Microsoft, etc.)."""
    __tablename__ = "user_oauth_accounts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(50), nullable=False)       # 'google', 'microsoft', 'github'
    provider_id = Column(String(255), nullable=False)   # ID estable del proveedor (Google sub)
    email = Column(String(255), nullable=True)          # Email reportado por el proveedor
    created_at = Column(DateTime, nullable=False, default=func.now())

    __table_args__ = (
        UniqueConstraint("provider", "provider_id", name="uq_oauth_provider_id"),
    )

    user = relationship("User", back_populates="oauth_accounts")


# --------------------------------------------------
# 5. Sistema de ProducciÃƒÂ³n y Recetas
# --------------------------------------------------

class Receta(Base):
    """Recetas de producciÃƒÂ³n para productos elaborados."""
    __tablename__ = "recetas"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    nombre = Column(String, nullable=False)
    version = Column(Integer, default=1)
    
    # Rendimiento
    rendimiento = Column(Numeric(10, 3), nullable=False)
    unidad_rendimiento_id = Column(Integer, ForeignKey("unidades_medida.id", ondelete="RESTRICT"), nullable=False)
    
    # Costos calculados automÃƒÂ¡ticamente
    costo_total_calculado = Column(Numeric(10, 2))
    costo_unitario_calculado = Column(Numeric(10, 2))
    
    # Metadata
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())
    fecha_actualizacion = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    activa = Column(Boolean, default=True)
    notas = Column(Text)
    
    # Relaciones
    producto = relationship("Producto", back_populates="recetas")
    unidad_rendimiento = relationship("UnidadMedida", back_populates="recetas_rendimiento", foreign_keys=[unidad_rendimiento_id])
    ingredientes = relationship("IngredienteReceta", back_populates="receta", cascade="all, delete-orphan")


class IngredienteReceta(Base):
    """Ingredientes que componen una receta."""
    __tablename__ = "ingredientes_receta"

    id = Column(Integer, primary_key=True, index=True)
    receta_id = Column(Integer, ForeignKey("recetas.id", ondelete="CASCADE"), nullable=False)
    producto_ingrediente_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    
    # Cantidad del ingrediente (se usa como FACTOR de costeo; alta precision)
    cantidad = Column(Numeric(18, 8), nullable=False)
    unidad_medida_id = Column(Integer, ForeignKey("unidades_medida.id", ondelete="RESTRICT"), nullable=False)
    
    # Costos
    costo_unitario_referencia = Column(Numeric(10, 2))
    costo_total_calculado = Column(Numeric(10, 2))
    
    orden = Column(Integer, default=0)
    notas = Column(String)
    
    # Relaciones
    receta = relationship("Receta", back_populates="ingredientes")
    producto_ingrediente = relationship("Producto", back_populates="usado_en_recetas")
    unidad_medida = relationship("UnidadMedida", back_populates="ingredientes")


# --------------------------------------------------
# 6. Ordenes de ProducciÃƒÂ³n
# --------------------------------------------------

class OrdenProduccion(Base):
    """Orden de producciÃƒÂ³n de productos elaborados."""
    __tablename__ = "ordenes_produccion"

    id = Column(Integer, primary_key=True, index=True)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    fecha_programada = Column(DateTime(timezone=True), nullable=False)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())
    fecha_finalizacion = Column(DateTime(timezone=True), nullable=True)
    estado = Column(String, default="PLANIFICADA") # PLANIFICADA, FINALIZADA, CANCELADA
    notas = Column(Text)
    solicitado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    producido_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Control manual de impresión de etiquetas (change add-control-etiquetas-op)
    etiquetas_impresas_at = Column(DateTime(timezone=True), nullable=True)
    etiquetas_impresas_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    # Relaciones
    local = relationship("Local")
    detalles = relationship("DetalleOrdenProduccion", back_populates="orden", cascade="all, delete-orphan")
    solicitado_por = relationship("User", foreign_keys=[solicitado_por_id])
    producido_por = relationship("User", foreign_keys=[producido_por_id])
    etiquetas_impresas_por = relationship("User", foreign_keys=[etiquetas_impresas_por_id])


class DetalleOrdenProduccion(Base):
    """Detalle de productos a producir."""
    __tablename__ = "detalles_orden_produccion"

    id = Column(Integer, primary_key=True, index=True)
    orden_id = Column(Integer, ForeignKey("ordenes_produccion.id", ondelete="CASCADE"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    unidad_medida_id = Column(Integer, ForeignKey("unidades_medida.id", ondelete="RESTRICT"), nullable=False)
    
    cantidad_programada = Column(Numeric(10, 3), nullable=False)
    cantidad_producida = Column(Numeric(10, 3), nullable=True) # Se llena al finalizar
    motivo_diferencia = Column(Text, nullable=True)  # Motivo opcional si se produjo distinto a lo programado

    # Relaciones
    orden = relationship("OrdenProduccion", back_populates="detalles")
    producto = relationship("Producto")
    unidad_medida = relationship("UnidadMedida")

    @property
    def producto_nombre(self):
        return self.producto.nombre if self.producto else None

# --------------------------------------------------
# 7. Compras y Proveedores (Nuevo)
# --------------------------------------------------

class Proveedor(Base):
    """Proveedores para compras de insumos."""
    __tablename__ = "proveedores"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre = Column(String, nullable=False, index=True)
    rut = Column(String, index=True)  # Único por tenant (ver UniqueConstraint)
    contacto = Column(String)
    email = Column(String)
    telefono = Column(String)
    direccion = Column(String)
    tipo_proveedor_id = Column(Integer, ForeignKey("tipos_proveedor.id", ondelete="SET NULL"), nullable=True)
    activo = Column(Boolean, default=True)
    # Días de plazo para pagar sus facturas (vencimiento = fecha de la compra + plazo)
    plazo_pago_dias = Column(Integer, nullable=False, default=30, server_default='30')

    # Relaciones
    tenant = relationship("Tenant", back_populates="proveedores")
    tipo_proveedor = relationship("TipoProveedor", back_populates="proveedores")
    compras = relationship("Compra", back_populates="proveedor")
    enrolamientos = relationship("Enrolamiento", back_populates="proveedor")
    stock_cajas = relationship("StockCajasProveedor", back_populates="proveedor", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint('tenant_id', 'rut', name='uix_proveedor_tenant_rut'),
    )


class Enrolamiento(Base):
    """Sistema de enrolamiento de vehÃƒÂ­culos para recepciÃƒÂ³n de mercaderÃƒÂ­a."""
    __tablename__ = "enrolamientos"

    id = Column(Integer, primary_key=True, index=True)
    
    # Datos del vehÃƒÂ­culo
    tipo_vehiculo_id = Column(Integer, ForeignKey("tipos_vehiculo.id", ondelete="RESTRICT"), nullable=False)
    patente = Column(String, nullable=False, index=True)
    chofer = Column(String, nullable=False)
    
    # Datos del proveedor y documento
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="RESTRICT"), nullable=False)
    numero_documento = Column(String, nullable=False)  # NÃƒÂºmero de guÃƒÂ­a o factura
    
    # Control de proceso
    estado_id = Column(Integer, ForeignKey("estados_enrolamiento.id", ondelete="RESTRICT"), nullable=False)
    usuario_registro_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    fecha_inicio = Column(DateTime(timezone=True), server_default=func.now())
    fecha_termino = Column(DateTime(timezone=True), nullable=True)
    
    # Observaciones
    notas = Column(Text)
    
    # Relaciones
    tipo_vehiculo = relationship("TipoVehiculo", back_populates="enrolamientos")
    proveedor = relationship("Proveedor", back_populates="enrolamientos")
    estado = relationship("EstadoEnrolamiento", back_populates="enrolamientos")
    usuario_registro = relationship("User", foreign_keys=[usuario_registro_id])
    lotes = relationship("Lote", back_populates="enrolamiento")


class Lote(Base):
    """Lotes individuales para trazabilidad de productos con caja variable (especialmente carnes)."""
    __tablename__ = "lotes"

    id = Column(Integer, primary_key=True, index=True)
    codigo_lote = Column(String, unique=True, nullable=False, index=True)  # CÃƒÂ³digo generado ÃƒÂºnico
    
    # RelaciÃƒÂ³n con enrolamiento (cuando estÃƒÂ¡ finalizado)
    enrolamiento_id = Column(Integer, ForeignKey("enrolamientos.id", ondelete="RESTRICT"), nullable=False)
    
    # Datos del producto y ubicaciÃƒÂ³n
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    ubicacion_id = Column(Integer, ForeignKey("ubicaciones.id", ondelete="RESTRICT"), nullable=False)
    
    # InformaciÃƒÂ³n de trazabilidad
    qr_original = Column(String, nullable=True)  # QR extraÃƒÂ­do de la etiqueta original
    lote_proveedor = Column(String, nullable=True)  # NÃƒÂºmero de lote del proveedor
    qr_propio = Column(String, unique=True, nullable=False, index=True)  # QR generado por nosotros
    
    # Pesos y fechas
    peso_original = Column(Numeric(8, 3), nullable=False)  # Peso neto extraído de la etiqueta
    peso_actual = Column(Numeric(8, 3), nullable=False)    # Peso neto actual (puede cambiar)
    peso_bruto_kg = Column(Numeric(8, 3), nullable=True)   # Peso bruto del frigorífico (para carga de camión)
    fecha_vencimiento = Column(DateTime(timezone=True), nullable=False)
    fecha_fabricacion = Column(DateTime(timezone=True), nullable=True)
    fecha_registro = Column(DateTime(timezone=True), server_default=func.now())
    
    # Estado del lote
    disponible_venta = Column(Boolean, default=False)  # Solo True cuando enrolamiento estÃƒÂ¡ FINALIZADO
    vendido = Column(Boolean, default=False)
    reservado = Column(Boolean, default=False, nullable=False, server_default='false')  # Reservado en preventa
    
    # Archivos e imÃƒÂ¡genes
    foto_etiqueta = Column(String, nullable=True)  # Ruta de la foto de la etiqueta original
    
    # Relaciones
    enrolamiento = relationship("Enrolamiento", back_populates="lotes")
    producto = relationship("Producto", foreign_keys=[producto_id])
    ubicacion = relationship("Ubicacion", back_populates="lotes")
    items_pedido = relationship("ItemPedido", back_populates="lote")


class Compra(Base):
    """Cabecera de compras de mercaderÃƒÂ­a."""
    __tablename__ = "compras"

    id = Column(Integer, primary_key=True, index=True)
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="RESTRICT"), nullable=False)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    
    # Cambiado de String a FK
    tipo_documento_id = Column(Integer, ForeignKey("tipos_documento_tributario.id", ondelete="RESTRICT"), nullable=False)
    
    fecha_compra = Column(DateTime(timezone=True), server_default=func.now())
    numero_documento = Column(String)  # Fac/Bol/Guia
    monto_total = Column(Numeric(12, 2), default=0)
    notas = Column(Text)
    estado = Column(String, default="RECIBIDA") # RECIBIDA, ANULADA

    # Cuenta por pagar (add-cuentas-por-pagar-compras). El estado de pago se calcula
    # (services/cuentas_por_pagar.py), no se persiste.
    total_documento = Column(Numeric(12, 2), nullable=True)  # Total de la factura (con IVA)
    fecha_vencimiento = Column(Date, nullable=True)
    pago_historico = Column(Boolean, nullable=False, default=False, server_default='false')

    # Origen en una orden de compra y conciliación de la factura (add-ordenes-de-compra).
    # La diferencia contra la OC se calcula (services/ordenes_compra.py), no se persiste.
    orden_compra_id = Column(Integer, ForeignKey("ordenes_compra.id", ondelete="SET NULL"), nullable=True, index=True)
    factura_registrada_at = Column(DateTime(timezone=True), nullable=True)  # El admin ingresó la factura real
    conciliada = Column(Boolean, nullable=False, default=False, server_default='false')
    conciliacion_nota = Column(Text, nullable=True)
    conciliada_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    conciliada_at = Column(DateTime(timezone=True), nullable=True)

    # Compra con boleta pagada con caja chica (add-compras-boleta-caja-chica): los precios
    # incluyen IVA y ese monto es el costo (IVA de boleta no recuperable).
    caja_chica_id = Column(Integer, ForeignKey("cajas_chicas.id", ondelete="SET NULL"), nullable=True, index=True)
    precios_con_iva = Column(Boolean, nullable=False, default=False, server_default='false')

    # Relaciones
    caja_chica = relationship("CajaChica", foreign_keys=[caja_chica_id])
    orden_compra = relationship("OrdenCompra", foreign_keys=[orden_compra_id])
    proveedor = relationship("Proveedor", back_populates="compras")
    local = relationship("Local", back_populates="compras")
    tipo_documento_rel = relationship("TipoDocumento", back_populates="compras")
    detalles = relationship("DetalleCompra", back_populates="compra", cascade="all, delete-orphan")
    pagos = relationship("PagoCompra", back_populates="compra", cascade="all, delete-orphan",
                         order_by="(PagoCompra.fecha, PagoCompra.id)")
    # Notas de crédito y devoluciones a proveedor (add-devolucion-nota-credito-proveedor)
    notas_credito_proveedor = relationship("NotaCreditoProveedor", back_populates="compra",
                                           cascade="all, delete-orphan", order_by="NotaCreditoProveedor.id")
    devoluciones_proveedor = relationship("DevolucionProveedor", back_populates="compra",
                                          cascade="all, delete-orphan", order_by="DevolucionProveedor.id")

    # --- Campos calculados expuestos en CompraRead ---
    @property
    def proveedor_nombre(self):
        return self.proveedor.nombre if self.proveedor else None

    @property
    def tipo_documento_codigo(self):
        return self.tipo_documento_rel.codigo if self.tipo_documento_rel else None

    def _resumen_pago(self):
        from services.cuentas_por_pagar import resumen_pago
        return resumen_pago(self)

    @property
    def estado_pago(self):
        return self._resumen_pago().estado

    @property
    def monto_pagado(self):
        return float(self._resumen_pago().pagado)

    @property
    def saldo(self):
        return float(self._resumen_pago().saldo)

    # --- Notas de crédito de proveedor (add-devolucion-nota-credito-proveedor) ---
    @property
    def total_factura(self):
        return float(self._resumen_pago().total_factura)

    @property
    def total_nc(self):
        return float(self._resumen_pago().total_nc)

    @property
    def saldo_a_favor(self):
        return float(self._resumen_pago().saldo_a_favor)

    @property
    def nc_pendientes(self):
        return sum(1 for nc in (self.notas_credito_proveedor or []) if nc.estado == "PENDIENTE")

    @property
    def monto_nc_pendiente(self):
        return float(sum(float(nc.monto_esperado or 0) for nc in (self.notas_credito_proveedor or [])
                         if nc.estado == "PENDIENTE"))

    # --- Orden de compra de origen y conciliación (add-ordenes-de-compra) ---
    @property
    def caja_chica_nombre(self):
        return self.caja_chica.nombre if self.caja_chica_id and self.caja_chica else None

    @property
    def orden_compra_codigo(self):
        return self.orden_compra.codigo if self.orden_compra_id and self.orden_compra else None

    @property
    def diferencia_oc(self):
        from services.ordenes_compra import diferencia_oc
        return diferencia_oc(self)

    @property
    def total_esperado_oc(self):
        """Lo aceptado a precio de la OC con IVA, menos lo devuelto (add-devolucion-nota-credito-proveedor)."""
        if not self.orden_compra_id:
            return None
        from services.ordenes_compra import total_esperado
        return float(total_esperado(self))

    @property
    def estado_conciliacion(self):
        from services.ordenes_compra import estado_conciliacion
        return estado_conciliacion(self)


class PagoCompra(Base):
    """Pagos (abonos) a proveedor de una compra con factura. No afectan la caja."""
    __tablename__ = "pagos_compra"

    id = Column(Integer, primary_key=True, index=True)
    compra_id = Column(Integer, ForeignKey("compras.id", ondelete="CASCADE"), nullable=False, index=True)
    fecha = Column(Date, nullable=False)
    monto = Column(Numeric(12, 2), nullable=False)
    medio_pago_id = Column(Integer, ForeignKey("medios_pago.id", ondelete="RESTRICT"), nullable=False)
    referencia = Column(String, nullable=True)  # N° transferencia, cheque, etc.
    notas = Column(Text, nullable=True)
    creado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    anulado = Column(Boolean, nullable=False, default=False, server_default='false')
    anulado_at = Column(DateTime(timezone=True), nullable=True)
    anulado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    compra = relationship("Compra", back_populates="pagos")
    medio_pago = relationship("MedioPago")

    @property
    def medio_pago_nombre(self):
        return self.medio_pago.nombre if self.medio_pago else None


class DetalleCompra(Base):
    """Detalle de productos comprados."""
    __tablename__ = "detalles_compra"

    id = Column(Integer, primary_key=True, index=True)
    compra_id = Column(Integer, ForeignKey("compras.id", ondelete="CASCADE"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    cantidad = Column(Numeric(10, 3), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False) # Precio Costo Unitario
    
    # Relaciones
    compra = relationship("Compra", back_populates="detalles")
    producto = relationship("Producto", back_populates="detalles_compra")

    @property
    def cantidad_devuelta(self) -> float:
        """Devuelto al proveedor (unidad de compra), sin devoluciones anuladas."""
        total = 0.0
        for dv in (self.compra.devoluciones_proveedor if self.compra else []) or []:
            if dv.estado != EstadoDevolucionProveedor.REGISTRADA:
                continue
            total += sum(float(d.cantidad) for d in dv.detalles if d.producto_id == self.producto_id)
        return total


# --- Caja chica por local (add-compras-boleta-caja-chica) ---

class CajaChica(Base):
    """Fondo de caja chica de un local. El saldo se calcula (services/caja_chica.py):
    cargas y ajustes vigentes menos el monto_total de las compras pagadas con ella."""
    __tablename__ = "cajas_chicas"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False, unique=True)
    nombre = Column(String(100), nullable=False)
    fondo_asignado = Column(Numeric(12, 2), nullable=False, default=0, server_default='0')
    activa = Column(Boolean, nullable=False, default=True, server_default='true')
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    local = relationship("Local")
    movimientos = relationship("MovimientoCajaChica", back_populates="caja_chica", cascade="all, delete-orphan",
                               order_by="(MovimientoCajaChica.fecha, MovimientoCajaChica.id)")

    @property
    def local_nombre(self):
        return self.local.nombre if self.local else None


class TipoMovimientoCajaChica:
    CARGA = "CARGA"
    AJUSTE = "AJUSTE"
    TODOS = (CARGA, AJUSTE)


class MovimientoCajaChica(Base):
    """Carga (fondo inicial o reposición) o ajuste de una caja chica. Las compras no son
    movimientos: se descuentan por Compra.caja_chica_id."""
    __tablename__ = "movimientos_caja_chica"

    id = Column(Integer, primary_key=True, index=True)
    caja_chica_id = Column(Integer, ForeignKey("cajas_chicas.id", ondelete="CASCADE"), nullable=False, index=True)
    tipo = Column(String(10), nullable=False)  # CARGA | AJUSTE
    fecha = Column(Date, nullable=False)
    monto = Column(Numeric(12, 2), nullable=False)  # CARGA > 0; AJUSTE puede ser negativo
    descripcion = Column(Text, nullable=False)
    creado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    anulado = Column(Boolean, nullable=False, default=False, server_default='false')
    anulado_motivo = Column(Text, nullable=True)
    anulado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    anulado_at = Column(DateTime(timezone=True), nullable=True)

    caja_chica = relationship("CajaChica", back_populates="movimientos")


# --- Órdenes de compra y recepción de mercadería (add-ordenes-de-compra) ---

class EstadoOrdenCompra:
    BORRADOR = "BORRADOR"
    EMITIDA = "EMITIDA"
    RECIBIDA_PARCIAL = "RECIBIDA_PARCIAL"
    RECIBIDA = "RECIBIDA"
    CERRADA = "CERRADA"
    ANULADA = "ANULADA"
    PENDIENTES_RECEPCION = (EMITIDA, RECIBIDA_PARCIAL)


class OrdenCompra(Base):
    """Lo que se le pide a un proveedor. Solo el admin la gestiona; el local la recibe."""
    __tablename__ = "ordenes_compra"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    numero = Column(Integer, nullable=False)  # Correlativo por tenant, se muestra como OC-000001
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="RESTRICT"), nullable=False, index=True)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False, index=True)
    estado = Column(String(20), nullable=False, default=EstadoOrdenCompra.BORRADOR,
                    server_default=EstadoOrdenCompra.BORRADOR, index=True)
    fecha_entrega_esperada = Column(Date, nullable=True)
    notas = Column(Text, nullable=True)
    monto_total = Column(Numeric(14, 2), nullable=False, default=0, server_default='0')  # Neto
    creado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    emitida_at = Column(DateTime(timezone=True), nullable=True)
    cerrada_at = Column(DateTime(timezone=True), nullable=True)  # Cierre con saldo o anulación
    cerrada_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    motivo_cierre = Column(Text, nullable=True)

    proveedor = relationship("Proveedor")
    local = relationship("Local")
    creado_por = relationship("User", foreign_keys=[creado_por_id])
    detalles = relationship("DetalleOrdenCompra", back_populates="orden_compra",
                            cascade="all, delete-orphan", order_by="DetalleOrdenCompra.id")
    recepciones = relationship("RecepcionOC", back_populates="orden_compra",
                               order_by="RecepcionOC.id")

    __table_args__ = (
        UniqueConstraint('tenant_id', 'numero', name='uix_orden_compra_tenant_numero'),
    )

    @property
    def codigo(self) -> str:
        return f"OC-{self.numero:06d}"

    @property
    def proveedor_nombre(self):
        return self.proveedor.nombre if self.proveedor else None

    @property
    def local_nombre(self):
        return self.local.nombre if self.local else None


class DetalleOrdenCompra(Base):
    """Línea de la OC: cantidad en unidad de compra y precio neto acordado."""
    __tablename__ = "detalles_orden_compra"

    id = Column(Integer, primary_key=True, index=True)
    orden_compra_id = Column(Integer, ForeignKey("ordenes_compra.id", ondelete="CASCADE"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)

    orden_compra = relationship("OrdenCompra", back_populates="detalles")
    producto = relationship("Producto")

    __table_args__ = (
        UniqueConstraint('orden_compra_id', 'producto_id', name='uix_detalle_oc_producto'),
    )


class EstadoRecepcionOC:
    EN_REVISION = "EN_REVISION"
    CONFIRMADA = "CONFIRMADA"


class RecepcionOC(Base):
    """Recepción a ciegas de mercadería contra una OC, hecha en el local de entrega."""
    __tablename__ = "recepciones_oc"

    id = Column(Integer, primary_key=True, index=True)
    orden_compra_id = Column(Integer, ForeignKey("ordenes_compra.id", ondelete="RESTRICT"), nullable=False, index=True)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    estado = Column(String(20), nullable=False, default=EstadoRecepcionOC.EN_REVISION,
                    server_default=EstadoRecepcionOC.EN_REVISION)
    reconteo_usado = Column(Boolean, nullable=False, default=False, server_default='false')
    tipo_documento_id = Column(Integer, ForeignKey("tipos_documento_tributario.id", ondelete="RESTRICT"), nullable=False)
    numero_documento = Column(String, nullable=True)
    notas = Column(Text, nullable=True)
    recibido_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    confirmada_at = Column(DateTime(timezone=True), nullable=True)
    compra_id = Column(Integer, ForeignKey("compras.id", ondelete="SET NULL"), nullable=True)

    orden_compra = relationship("OrdenCompra", back_populates="recepciones")
    recibido_por = relationship("User", foreign_keys=[recibido_por_id])
    tipo_documento_rel = relationship("TipoDocumento")
    detalles = relationship("DetalleRecepcionOC", back_populates="recepcion",
                            cascade="all, delete-orphan", order_by="DetalleRecepcionOC.id")


class DetalleRecepcionOC(Base):
    """Lo contado de un producto. `detalle_oc_id` NULL = producto que no estaba en la OC."""
    __tablename__ = "detalles_recepcion_oc"

    id = Column(Integer, primary_key=True, index=True)
    recepcion_id = Column(Integer, ForeignKey("recepciones_oc.id", ondelete="CASCADE"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    detalle_oc_id = Column(Integer, ForeignKey("detalles_orden_compra.id", ondelete="SET NULL"), nullable=True)
    cantidad_recibida = Column(Numeric(12, 3), nullable=False)
    cantidad_rechazada = Column(Numeric(12, 3), nullable=False, default=0, server_default='0')
    motivo_rechazo = Column(Text, nullable=True)
    motivo_fuera_oc = Column(Text, nullable=True)
    marcado_reconteo = Column(Boolean, nullable=False, default=False, server_default='false')

    recepcion = relationship("RecepcionOC", back_populates="detalles")
    producto = relationship("Producto")

    @property
    def cantidad_aceptada(self) -> float:
        return float(self.cantidad_recibida or 0) - float(self.cantidad_rechazada or 0)


# --------------------------------------------------
# Notas de crédito y devoluciones a proveedor (add-devolucion-nota-credito-proveedor)
# --------------------------------------------------

class EstadoNCProveedor:
    PENDIENTE = "PENDIENTE"
    REGISTRADA = "REGISTRADA"
    DESCARTADA = "DESCARTADA"


class OrigenNCProveedor:
    RECHAZO_RECEPCION = "RECHAZO_RECEPCION"
    DEVOLUCION = "DEVOLUCION"
    OTRO = "OTRO"


class NotaCreditoProveedor(Base):
    """NC que emite el proveedor sobre una factura de compra. Solo las REGISTRADA descuentan
    la deuda; el total de la factura (Compra.total_documento) nunca se modifica."""
    __tablename__ = "notas_credito_proveedor"
    __table_args__ = (
        Index("uq_nc_proveedor_numero_registrada", "tenant_id", "proveedor_id", "numero_documento",
              unique=True, postgresql_where="estado = 'REGISTRADA'"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    compra_id = Column(Integer, ForeignKey("compras.id", ondelete="CASCADE"), nullable=False, index=True)
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="RESTRICT"), nullable=False, index=True)
    devolucion_id = Column(Integer, ForeignKey("devoluciones_proveedor.id", ondelete="SET NULL"), nullable=True)
    recepcion_oc_id = Column(Integer, ForeignKey("recepciones_oc.id", ondelete="SET NULL"), nullable=True)
    origen = Column(String(20), nullable=False)
    estado = Column(String(20), nullable=False, default=EstadoNCProveedor.PENDIENTE,
                    server_default=EstadoNCProveedor.PENDIENTE, index=True)
    monto_esperado = Column(Numeric(12, 2), nullable=True)
    monto_total = Column(Numeric(12, 2), nullable=True)  # real, con IVA; NULL mientras está pendiente
    numero_documento = Column(String, nullable=True)
    fecha_emision = Column(Date, nullable=True)
    motivo = Column(Text, nullable=True)
    motivo_descarte = Column(Text, nullable=True)
    creado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    registrada_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    registrada_at = Column(DateTime(timezone=True), nullable=True)
    descartada_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    descartada_at = Column(DateTime(timezone=True), nullable=True)

    compra = relationship("Compra", back_populates="notas_credito_proveedor")
    proveedor = relationship("Proveedor")
    devolucion = relationship("DevolucionProveedor", back_populates="nota_credito", foreign_keys=[devolucion_id])

    @property
    def proveedor_nombre(self):
        return self.proveedor.nombre if self.proveedor else None

    @property
    def compra_numero_documento(self):
        return self.compra.numero_documento if self.compra else None


class EstadoDevolucionProveedor:
    REGISTRADA = "REGISTRADA"
    ANULADA = "ANULADA"


class DevolucionProveedor(Base):
    """Devolución al proveedor de mercadería de una compra ya recibida. No modifica la compra."""
    __tablename__ = "devoluciones_proveedor"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    compra_id = Column(Integer, ForeignKey("compras.id", ondelete="CASCADE"), nullable=False, index=True)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    estado = Column(String(20), nullable=False, default=EstadoDevolucionProveedor.REGISTRADA,
                    server_default=EstadoDevolucionProveedor.REGISTRADA)
    motivo = Column(Text, nullable=False)
    motivo_anulacion = Column(Text, nullable=True)
    creado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    anulada_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    anulada_at = Column(DateTime(timezone=True), nullable=True)

    compra = relationship("Compra", back_populates="devoluciones_proveedor")
    detalles = relationship("DetalleDevolucionProveedor", back_populates="devolucion",
                            cascade="all, delete-orphan", order_by="DetalleDevolucionProveedor.id")
    nota_credito = relationship("NotaCreditoProveedor", back_populates="devolucion", uselist=False,
                                foreign_keys="NotaCreditoProveedor.devolucion_id")
    creado_por = relationship("User", foreign_keys=[creado_por_id])

    @property
    def creado_por_nombre(self):
        u = self.creado_por
        return (getattr(u, "email", None) or getattr(u, "username", None)) if u else None


class DetalleDevolucionProveedor(Base):
    __tablename__ = "detalles_devolucion_proveedor"

    id = Column(Integer, primary_key=True, index=True)
    devolucion_id = Column(Integer, ForeignKey("devoluciones_proveedor.id", ondelete="CASCADE"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    detalle_compra_id = Column(Integer, ForeignKey("detalles_compra.id", ondelete="SET NULL"), nullable=True)
    cantidad = Column(Numeric(12, 3), nullable=False)  # en unidad de compra
    precio_unitario = Column(Numeric(12, 2), nullable=False)  # neto, copiado de la línea de compra
    cantidad_inventario = Column(Numeric(12, 3), nullable=False)  # cantidad × factor de conversión

    devolucion = relationship("DevolucionProveedor", back_populates="detalles")
    producto = relationship("Producto")

    @property
    def producto_nombre(self):
        return self.producto.nombre if self.producto else None


# --------------------------------------------------
# 8. Sistema de Caja (Flujo de Caja para Vendedores)
# --------------------------------------------------

class EstadoTurnoCaja(enum.Enum):
    """Estados posibles de un turno de caja."""
    ABIERTO = "ABIERTO"
    CERRADO = "CERRADO"


class TipoOperacionCaja(enum.Enum):
    """Tipos de operaciones de caja."""
    APERTURA = "APERTURA"          # Monto inicial al abrir caja
    VENTA = "VENTA"                # Venta realizada (automÃƒÂ¡tica desde pedidos)
    INGRESO = "INGRESO"            # Ingreso manual (pagos, otros)
    EGRESO = "EGRESO"              # Egreso manual (gastos, cambio)
    DEVOLUCION = "DEVOLUCION"      # DevoluciÃƒÂ³n de dinero
    CIERRE = "CIERRE"              # Registro del cierre de caja


class TurnoCaja(Base):
    """Turnos de caja por vendedor - Control de apertura y cierre."""
    __tablename__ = "turnos_caja"

    id = Column(Integer, primary_key=True, index=True)
    vendedor_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    
    # Control de turno
    fecha_apertura = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    fecha_cierre = Column(DateTime(timezone=True), nullable=True, index=True)
    estado = Column(Enum(EstadoTurnoCaja), nullable=False, default=EstadoTurnoCaja.ABIERTO, index=True)
    
    # Montos de control
    monto_inicial = Column(Numeric(10, 2), nullable=False, default=0.00)  # Efectivo al abrir
    efectivo_esperado = Column(Numeric(10, 2), nullable=True)  # Calculado automÃƒÂ¡ticamente
    efectivo_real = Column(Numeric(10, 2), nullable=True)  # Contado fÃƒÂ­sicamente al cerrar
    diferencia = Column(Numeric(10, 2), nullable=True)  # efectivo_real - efectivo_esperado
    
    # Observaciones
    observaciones_apertura = Column(Text, nullable=True)
    observaciones_cierre = Column(Text, nullable=True)
    
    # Relaciones
    vendedor = relationship("User", back_populates="turnos_caja")
    local = relationship("Local", back_populates="turnos_caja")
    operaciones = relationship("OperacionCaja", back_populates="turno", cascade="all, delete-orphan")

    # RestricciÃƒÂ³n: Solo un turno abierto por vendedor-local
    __table_args__ = (
        Index("idx_turno_vendedor_abierto", "vendedor_id", "local_id", "estado"),
    )


class OperacionCaja(Base):
    """Registro de operaciones individuales en caja."""
    __tablename__ = "operaciones_caja"

    id = Column(Integer, primary_key=True, index=True)
    turno_caja_id = Column(Integer, ForeignKey("turnos_caja.id", ondelete="CASCADE"), nullable=False)
    
    # Datos de la operaciÃƒÂ³n
    tipo_operacion = Column(Enum(TipoOperacionCaja), nullable=False, index=True)
    fecha_operacion = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    monto = Column(Numeric(10, 2), nullable=False)
    descripcion = Column(String, nullable=False)
    observaciones = Column(Text, nullable=True)
    
    # Referencias opcionales
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="SET NULL"), nullable=True)  # Si viene de una venta
    medio_pago_id = Column(Integer, ForeignKey("medios_pago.id", ondelete="RESTRICT"), nullable=True)  # Efectivo, tarjeta, etc.
    
    # Relaciones
    turno = relationship("TurnoCaja", back_populates="operaciones")
    pedido = relationship("Pedido", back_populates="operacion_caja")
    medio_pago = relationship("MedioPago", back_populates="operaciones_caja")


# --------------------------------------------------
# 10. STOCK CAJAS PROVEEDOR
# --------------------------------------------------

class StockCajasProveedor(Base):
    """Stock de cajas por proveedor para productos de peso variable."""
    __tablename__ = "stock_cajas_proveedor"

    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="CASCADE"), nullable=False)
    
    # Stock
    cajas_disponibles = Column(Integer, nullable=False, default=0)
    cajas_totales_recibidas = Column(Integer, nullable=False, default=0)
    cajas_totales_vendidas = Column(Integer, nullable=False, default=0)
    
    # MÃƒÂ©tricas
    peso_promedio_caja_kg = Column(Float, nullable=True)  # Peso promedio por caja
    
    # Control temporal
    fecha_ultima_actualizacion = Column(DateTime(timezone=True), server_default=func.now(), nullable=True)
    
    # Relaciones
    producto = relationship("Producto", back_populates="stock_cajas")
    proveedor = relationship("Proveedor", back_populates="stock_cajas")
    movimientos = relationship("MovimientoStockCajas", back_populates="stock_cajas", cascade="all, delete-orphan")

    # Restricci\u00f3n \u00fanica por producto-proveedor
    __table_args__ = (
        UniqueConstraint('producto_id', 'proveedor_id', name='uix_stock_cajas_producto_proveedor'),
    )


# --------------------------------------------------
# 11. COMISIONES DE VENDEDORES
# --------------------------------------------------

class LiquidacionComision(Base):
    """Liquidación mensual de comisiones para un vendedor."""
    __tablename__ = "liquidaciones_comisiones"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    vendedor_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    periodo = Column(String(7), nullable=False, index=True)           # "2026-03" (YYYY-MM)
    fecha_inicio = Column(Date, nullable=False)                        # 2026-03-01
    fecha_fin = Column(Date, nullable=False)                           # 2026-03-30
    fecha_pago_prevista = Column(Date, nullable=False)                 # 2026-04-05
    total_ventas_neto = Column(Numeric(12, 2), nullable=False, default=0)
    total_comision = Column(Numeric(12, 2), nullable=False, default=0)
    cantidad_pedidos = Column(Integer, nullable=False, default=0)
    estado = Column(String(20), nullable=False, default="PENDIENTE")  # PENDIENTE, PAGADA
    notas = Column(Text, nullable=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())
    fecha_pago_real = Column(DateTime(timezone=True), nullable=True)

    # Relaciones
    vendedor = relationship("User", foreign_keys=[vendedor_id])
    comisiones = relationship("Comision", back_populates="liquidacion")

    __table_args__ = (
        UniqueConstraint("tenant_id", "vendedor_id", "periodo", name="uq_liquidacion_vendedor_periodo"),
    )


class Comision(Base):
    """Registro de comisión generada al pagar un pedido."""
    __tablename__ = "comisiones"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    vendedor_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="RESTRICT"), nullable=False, unique=True)
    liquidacion_id = Column(Integer, ForeignKey("liquidaciones_comisiones.id", ondelete="SET NULL"), nullable=True)
    numero_pedido = Column(String(50), nullable=False)
    porcentaje = Column(Numeric(5, 2), nullable=False)   # % aplicado al momento de generar
    monto_bruto = Column(Numeric(12, 2), nullable=False)  # monto_total del pedido
    monto_neto = Column(Numeric(12, 2), nullable=False)   # monto_bruto / 1.19
    monto_comision = Column(Numeric(12, 2), nullable=False)  # monto_neto * porcentaje / 100
    periodo = Column(String(7), nullable=False, index=True)   # "2026-03"
    fecha_pedido = Column(DateTime(timezone=True), nullable=True)
    fecha_generacion = Column(DateTime(timezone=True), server_default=func.now())
    estado = Column(String(20), nullable=False, default="PENDIENTE")  # PENDIENTE, LIQUIDADA

    # Relaciones
    vendedor = relationship("User", back_populates="comisiones")
    pedido = relationship("Pedido", back_populates="comision")
    liquidacion = relationship("LiquidacionComision", back_populates="comisiones")


class MovimientoStockCajas(Base):
    """Historial de movimientos de stock de cajas por proveedor."""
    __tablename__ = "movimientos_stock_cajas"

    id = Column(Integer, primary_key=True, index=True)
    
    # Referencias principales
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="RESTRICT"), nullable=False)
    stock_cajas_id = Column(Integer, ForeignKey("stock_cajas_proveedor.id", ondelete="CASCADE"), nullable=True)
    
    # Referencias opcionales
    lote_id = Column(Integer, ForeignKey("lotes.id", ondelete="SET NULL"), nullable=True)
    enrolamiento_id = Column(Integer, ForeignKey("enrolamientos.id", ondelete="SET NULL"), nullable=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="SET NULL"), nullable=True)
    
    # Datos del movimiento
    tipo_movimiento = Column(String, nullable=False, index=True)  # ENTRADA_ENROLAMIENTO, VENTA_LOTE, DEVOLUCION_LOTE, etc.
    cajas_movimiento = Column(Integer, nullable=False)  # Cantidad de cajas (positivo=entrada, negativo=salida)
    peso_total_kg = Column(Float, nullable=True)  # Peso total movido
    
    # Estado antes y despuÃƒÂ©s
    cajas_antes = Column(Integer, nullable=False, default=0)
    cajas_despues = Column(Integer, nullable=False, default=0)
    
    # Metadatos
    descripcion = Column(String, nullable=True)
    usuario = Column(String, nullable=True)
    fecha_movimiento = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    
    # Referencias adicionales para trazabilidad
    lote_codigo = Column(String, nullable=True)  # Código del lote específico (índice en __table_args__)
    referencia_tipo = Column(String, nullable=True)  # PEDIDO, AJUSTE, etc.
    referencia_id = Column(Integer, nullable=True)  # ID de la referencia
    notas = Column(Text, nullable=True)
    
    # Relaciones
    producto = relationship("Producto")
    proveedor = relationship("Proveedor")
    stock_cajas = relationship("StockCajasProveedor", back_populates="movimientos")
    lote = relationship("Lote")
    enrolamiento = relationship("Enrolamiento")
    pedido = relationship("Pedido")
    
    # ÃƒÂndices para performance
    __table_args__ = (
        Index('ix_movimientos_stock_cajas_fecha', 'fecha_movimiento'),
        Index('ix_movimientos_stock_cajas_tipo', 'tipo_movimiento'),
        Index('ix_movimientos_stock_cajas_producto_proveedor', 'producto_id', 'proveedor_id'),
        Index('ix_movimientos_stock_cajas_lote_codigo', 'lote_codigo'),
    )


# --------------------------------------------------
# 10. SISTEMA DE DESPACHOS
# --------------------------------------------------

class EstadoDespacho(enum.Enum):
    """Estados del proceso de despacho."""
    ASIGNADO = "ASIGNADO"
    EN_PICKING = "EN_PICKING"
    LISTO_EMPAQUE = "LISTO_EMPAQUE"
    EN_RUTA = "EN_RUTA"
    ENTREGADO = "ENTREGADO"
    CANCELADO = "CANCELADO"


class Despacho(Base):
    """GestiÃƒÂ³n de despachos de pedidos."""
    __tablename__ = "despachos"

    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="CASCADE"), nullable=True)
    solicitud_id = Column(Integer, ForeignKey("solicitudes_transferencia.solicitud_id", ondelete="CASCADE"), nullable=True)
    despachador_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    estado_despacho = Column(Enum(EstadoDespacho), default=EstadoDespacho.ASIGNADO, nullable=False)
    
    # Timestamps del proceso
    fecha_asignacion = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    fecha_inicio_picking = Column(DateTime(timezone=True), nullable=True)
    fecha_fin_picking = Column(DateTime(timezone=True), nullable=True)
    fecha_inicio_ruta = Column(DateTime(timezone=True), nullable=True)
    fecha_entrega = Column(DateTime(timezone=True), nullable=True)
    
    # InformaciÃƒÂ³n adicional
    notas_despacho = Column(Text, nullable=True)
    ubicacion_actual = Column(String, nullable=True)  # GPS coords "lat,lng"
    hora_estimada_entrega = Column(DateTime(timezone=True), nullable=True)
    
    # Relaciones
    pedido = relationship("Pedido", back_populates="despacho")
    solicitud = relationship("SolicitudTransferencia")
    despachador = relationship("User")
    picking_items = relationship("PickingItem", back_populates="despacho", cascade="all, delete-orphan")


class PickingItem(Base):
    """Items individuales del proceso de picking."""
    __tablename__ = "picking_items"

    id = Column(Integer, primary_key=True, index=True)
    despacho_id = Column(Integer, ForeignKey("despachos.id", ondelete="CASCADE"), nullable=False)
    item_pedido_id = Column(Integer, ForeignKey("items_pedido.id", ondelete="CASCADE"), nullable=False)
    usuario_picking_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    
    # Cantidades para productos regulares
    cantidad_solicitada = Column(Numeric(10, 3), nullable=True)
    cantidad_pickeada = Column(Numeric(10, 3), nullable=True)
    
    # Datos especÃƒÂ­ficos para cajas variables
    lote_codigo = Column(String, nullable=True)  # Para cajas variables
    peso_solicitado = Column(Numeric(10, 3), nullable=True)  # kg estimado
    peso_real = Column(Numeric(10, 3), nullable=True)  # kg real pickeado
    fecha_vencimiento = Column(DateTime(timezone=True), nullable=True)
    
    # InformaciÃƒÂ³n de ubicaciÃƒÂ³n y proceso
    ubicacion_picking = Column(String, nullable=True)  # "FRIGORIFICO-F1-A2"
    codigo_barras_escaneado = Column(String, nullable=True)
    fecha_picking = Column(DateTime(timezone=True), nullable=True)
    notas_picking = Column(Text, nullable=True)
    completado = Column(Boolean, default=False, nullable=False)
    
    # Relaciones
    despacho = relationship("Despacho", back_populates="picking_items")
    item_pedido = relationship("ItemPedido")
    usuario_picking = relationship("User")

    # ÃƒÂndices
    __table_args__ = (
        Index('ix_picking_items_despacho', 'despacho_id'),
        Index('ix_picking_items_item_pedido', 'item_pedido_id'),
        Index('ix_picking_items_lote', 'lote_codigo'),
    )


# --------------------------------------------------
# AsignacionPicking (Pre-venta picking flow)
# --------------------------------------------------

class AsignacionPicking(Base):
    """Asignacion de una caja (lote) a un item de pre-venta durante picking en anden."""
    __tablename__ = "asignaciones_picking"

    id = Column(Integer, primary_key=True, index=True)
    lote_id = Column(Integer, ForeignKey("lotes.id", ondelete="RESTRICT"), nullable=False, unique=True)
    item_pedido_id = Column(Integer, ForeignKey("items_pedido.id", ondelete="CASCADE"), nullable=False)
    peso_real = Column(Numeric(8, 3), nullable=False)
    precio_kg = Column(Numeric(10, 2), nullable=False)
    monto_real = Column(Numeric(10, 2), nullable=False)
    fecha_asignacion = Column(DateTime(timezone=True), server_default=func.now())
    usuario_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    # Relaciones
    lote = relationship("Lote")
    item_pedido = relationship("ItemPedido", back_populates="asignaciones_picking")
    usuario = relationship("User")

    __table_args__ = (
        Index('ix_asignaciones_picking_item', 'item_pedido_id'),
        Index('ix_asignaciones_picking_lote', 'lote_id'),
    )


# --------------------------------------------------
# Vehículos
# --------------------------------------------------

class Vehiculo(Base):
    """Vehículos disponibles para despacho (usa TipoVehiculo de enrolamiento)."""
    __tablename__ = "vehiculos"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    patente = Column(String(20), nullable=False)
    marca = Column(String(100), nullable=True)
    modelo = Column(String(100), nullable=True)
    anio = Column(Integer, nullable=True)
    capacidad_kg = Column(Numeric(10, 3), nullable=True)
    activo = Column(Boolean, default=True, nullable=False)
    tipo_vehiculo_id = Column(Integer, ForeignKey("tipos_vehiculo.id", ondelete="RESTRICT"), nullable=True)

    tenant = relationship("Tenant")
    tipo_vehiculo = relationship("TipoVehiculo")

    __table_args__ = (
        UniqueConstraint("tenant_id", "patente", name="uq_vehiculo_patente_tenant"),
    )


class EstadoHojaRuta(str, enum.Enum):
    PENDIENTE = "PENDIENTE"    # Creada, aún no ha salido
    EN_RUTA = "EN_RUTA"        # Camión en camino
    COMPLETADA = "COMPLETADA"  # Todos los pedidos entregados / cerrada


class HojaRuta(Base):
    """Hoja de ruta: agrupa múltiples pedidos en una salida de camión."""
    __tablename__ = "hojas_ruta"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("users.id"), nullable=False)  # quién la creó

    # Vehículo y chofer (usuario del sistema)
    vehiculo_id = Column(Integer, ForeignKey("vehiculos.id", ondelete="RESTRICT"), nullable=True)
    chofer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    # Campos legacy (mantenidos para compatibilidad, nullable)
    chofer_nombre = Column(String(200), nullable=True)
    capacidad_kg = Column(Numeric(10, 3), nullable=True)  # copia de vehiculo.capacidad_kg al crear

    # Estado y fechas
    estado = Column(Enum(EstadoHojaRuta), default=EstadoHojaRuta.PENDIENTE, nullable=False)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    fecha_salida = Column(DateTime(timezone=True), nullable=True)
    fecha_retorno = Column(DateTime(timezone=True), nullable=True)

    notas = Column(Text, nullable=True)

    # Cobro al chofer
    tipo_cobro_chofer = Column(String(10), nullable=True)          # 'FIJO' o 'POR_KG'
    tarifa_chofer = Column(Numeric(10, 2), nullable=True)          # monto fijo o tarifa por kg
    monto_cobro_chofer = Column(Numeric(10, 2), nullable=True)     # monto total calculado
    cobro_chofer_pagado = Column(Boolean, default=False, nullable=False, server_default='false')
    fecha_pago_chofer = Column(DateTime(timezone=True), nullable=True)

    # Relaciones
    tenant = relationship("Tenant")
    creado_por = relationship("User", foreign_keys=[usuario_id])
    chofer = relationship("User", foreign_keys=[chofer_id])
    vehiculo = relationship("Vehiculo")
    items = relationship("HojaRutaItem", back_populates="hoja_ruta", cascade="all, delete-orphan")


class HojaRutaItem(Base):
    """Pedido o solicitud de transferencia dentro de una hoja de ruta."""
    __tablename__ = "hoja_ruta_items"

    id = Column(Integer, primary_key=True, index=True)
    hoja_ruta_id = Column(Integer, ForeignKey("hojas_ruta.id", ondelete="CASCADE"), nullable=False)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="RESTRICT"), nullable=True)
    solicitud_id = Column(Integer, ForeignKey("solicitudes_transferencia.solicitud_id", ondelete="RESTRICT"), nullable=True)
    orden = Column(Integer, default=0)  # orden de entrega sugerido

    entregado = Column(Boolean, default=False, nullable=False)
    fecha_entrega = Column(DateTime(timezone=True), nullable=True)
    notas_entrega = Column(Text, nullable=True)

    # Relaciones
    hoja_ruta = relationship("HojaRuta", back_populates="items")
    pedido = relationship("Pedido")
    solicitud = relationship("SolicitudTransferencia")


class Devolucion(Base):
    """Devolución parcial o total de un pedido entregado."""
    __tablename__ = "devoluciones"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="RESTRICT"), nullable=False, index=True)
    nota_credito_id = Column(Integer, ForeignKey("notas_credito.id", ondelete="SET NULL"), nullable=True)
    usuario_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    motivo = Column(Text, nullable=True)
    fecha_devolucion = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    estado = Column(String, nullable=False, default="APROBADA")  # PENDIENTE, APROBADA, RECHAZADA

    # Relaciones
    tenant = relationship("Tenant")
    pedido = relationship("Pedido", back_populates="devoluciones")
    nota_credito = relationship("NotaCredito", back_populates="devolucion")
    usuario = relationship("User", foreign_keys=[usuario_id])
    items = relationship("ItemDevolucion", back_populates="devolucion", cascade="all, delete-orphan")


class ItemDevolucion(Base):
    """Detalle de productos devueltos en una devolución."""
    __tablename__ = "items_devolucion"

    id = Column(Integer, primary_key=True, index=True)
    devolucion_id = Column(Integer, ForeignKey("devoluciones.id", ondelete="CASCADE"), nullable=False, index=True)
    item_pedido_id = Column(Integer, ForeignKey("items_pedido.id", ondelete="RESTRICT"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    cantidad_devuelta = Column(Numeric(10, 3), nullable=False)
    local_destino_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)

    # Relaciones
    devolucion = relationship("Devolucion", back_populates="items")
    item_pedido = relationship("ItemPedido")
    producto = relationship("Producto")
    local_destino = relationship("Local", foreign_keys=[local_destino_id])


class NotaCredito(Base):
    """Nota de crédito asociada a un pedido cancelado que tenía boleta o factura emitida."""
    __tablename__ = "notas_credito"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="RESTRICT"), nullable=False, index=True)
    tipo_documento_id = Column(Integer, ForeignKey("tipos_documento_tributario.id", ondelete="RESTRICT"), nullable=False)
    monto = Column(Numeric(12, 2), nullable=False)
    motivo = Column(Text, nullable=True)
    folio_sii = Column(String, nullable=True, index=True)
    fecha_emision = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    estado_sii = Column(String, nullable=False, default="PENDIENTE")  # PENDIENTE, ENVIADO, APROBADO, RECHAZADO

    # Relaciones
    tenant = relationship("Tenant")
    pedido = relationship("Pedido", back_populates="notas_credito")
    tipo_documento = relationship("TipoDocumento", back_populates="notas_credito")
    devolucion = relationship("Devolucion", back_populates="nota_credito", uselist=False)


# --------------------------------------------------
# NOTIFICACIONES
# --------------------------------------------------

class Notification(Base):
    """Notificaciones internas del sistema."""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)  # NULL = broadcast al tenant
    type = Column(String(50), nullable=False)          # 'solicitud_creada', 'pedido_pagado', etc.
    title = Column(String(255), nullable=False)
    body = Column(Text, nullable=True)
    payload = Column(JSON, nullable=True)              # datos extra: {solicitud_id: 5, local: "..."}
    action_url = Column(String(500), nullable=True)    # link directo al recurso
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relaciones
    tenant = relationship("Tenant")
    user = relationship("User")


# --------------------------------------------------
# COTIZACIONES Y ÓRDENES DE TRABAJO
# --------------------------------------------------

class TipoOT(Base):
    """Tipos de Orden de Trabajo: OP (Producción), OS (Servicio), etc. Maestra global extensible."""
    __tablename__ = "tipos_ot"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String(20), unique=True, nullable=False, index=True)   # 'OP', 'OS'
    nombre = Column(String(100), nullable=False)                            # 'Orden de Producción'
    descripcion = Column(String(255), nullable=True)
    activo = Column(Boolean, default=True)

    # Relaciones
    etapas = relationship("OtEtapaTipo", back_populates="tipo_ot")


class EstadoCotizacion(Base):
    """Estados configurables para cotizaciones."""
    __tablename__ = "estados_cotizacion"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String(50), unique=True, nullable=False, index=True)   # 'BORRADOR', 'ENVIADA', 'ACEPTADA'
    nombre = Column(String(100), nullable=False)                            # 'Borrador', 'Enviada al cliente'
    descripcion = Column(Text, nullable=True)
    color = Column(String(20), nullable=False, default='gray-500')          # Para UI: 'green-500', 'red-500'
    orden = Column(Integer, nullable=False, default=0)
    es_final = Column(Boolean, default=False)                               # True para ACEPTADA, RECHAZADA, VENCIDA
    activo = Column(Boolean, default=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    cotizaciones = relationship("Cotizacion", back_populates="estado_cotizacion")


class EstadoOT(Base):
    """Estados configurables para Órdenes de Trabajo."""
    __tablename__ = "estados_ot"

    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String(50), unique=True, nullable=False, index=True)   # 'PENDIENTE', 'EN_PROCESO', 'CERRADA'
    nombre = Column(String(100), nullable=False)                            # 'Pendiente', 'En proceso'
    descripcion = Column(Text, nullable=True)
    color = Column(String(20), nullable=False, default='gray-500')
    orden = Column(Integer, nullable=False, default=0)
    es_final = Column(Boolean, default=False)                               # True para CERRADA, CANCELADA
    activo = Column(Boolean, default=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    ordenes_trabajo = relationship("OrdenTrabajo", back_populates="estado_ot")


class OtEtapaTipo(Base):
    """Etapas parametrizables por tenant y tipo de OT. Define el flujo de trabajo de cada tipo."""
    __tablename__ = "ot_etapas_tipo"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    tipo_ot_id = Column(Integer, ForeignKey("tipos_ot.id", ondelete="RESTRICT"), nullable=False)
    nombre = Column(String(100), nullable=False)                            # 'En proceso', 'Control de calidad'
    orden = Column(Integer, nullable=False, default=0)                      # Para ordenar el stepper
    es_etapa_final = Column(Boolean, default=False)                         # La etapa que cierra la OT
    color = Column(String(10), nullable=True)                               # Hex para UI: '#22c55e'
    activo = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    tenant = relationship("Tenant", back_populates="ot_etapas")
    tipo_ot = relationship("TipoOT", back_populates="etapas")


# --------------------------------------------------
# COTIZACIONES
# --------------------------------------------------

class CotizacionVersion(Base):
    """Versión de una cotización. La versión 1 es siempre la solicitud original del cliente."""
    __tablename__ = "cotizacion_versiones"

    id = Column(Integer, primary_key=True, index=True)
    cotizacion_id = Column(Integer, ForeignKey("cotizaciones.id", ondelete="CASCADE"), nullable=False, index=True)
    numero_version = Column(Integer, nullable=False)                         # 1, 2, 3...
    items = Column(JSON, nullable=False)                                     # [{producto_id, nombre, cantidad, precio_unitario, subtotal}]
    monto_total = Column(Numeric(10, 2), nullable=False, default=0)
    motivo_cambio = Column(Text, nullable=True)                              # Razón de la nueva versión
    creado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    es_version_aceptada = Column(Boolean, default=False)                     # True solo en la versión que fue aceptada
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    cotizacion = relationship("Cotizacion", back_populates="versiones", foreign_keys=[cotizacion_id])
    creado_por = relationship("User", foreign_keys=[creado_por_id])


class Cotizacion(Base):
    """Cotización madre. Contiene todas las versiones y el log de cambios."""
    __tablename__ = "cotizaciones"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False)
    canal_venta_id = Column(Integer, ForeignKey("canales_venta.id", ondelete="SET NULL"), nullable=True)
    numero_cotizacion = Column(String(50), unique=True, nullable=False, index=True)  # ME-COT-2026-00001
    estado_cotizacion_id = Column(Integer, ForeignKey("estados_cotizacion.id", ondelete="RESTRICT"), nullable=False)
    fecha_vencimiento = Column(Date, nullable=True)
    version_activa_id = Column(Integer, ForeignKey("cotizacion_versiones.id", ondelete="SET NULL"), nullable=True)
    notas = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    tenant = relationship("Tenant", back_populates="cotizaciones")
    cliente = relationship("Cliente", back_populates="cotizaciones")
    canal_venta = relationship("CanalVenta", back_populates="cotizaciones")
    estado_cotizacion = relationship("EstadoCotizacion", back_populates="cotizaciones")
    versiones = relationship("CotizacionVersion", back_populates="cotizacion",
                             foreign_keys="CotizacionVersion.cotizacion_id",
                             cascade="all, delete-orphan", order_by="CotizacionVersion.numero_version")
    version_activa = relationship("CotizacionVersion", foreign_keys=[version_activa_id], post_update=True)
    log = relationship("CotizacionLog", back_populates="cotizacion", cascade="all, delete-orphan",
                       order_by="CotizacionLog.created_at")
    pedidos = relationship("Pedido", back_populates="cotizacion")


class CotizacionLog(Base):
    """Registro de auditoría de todos los eventos sobre una cotización."""
    __tablename__ = "cotizacion_log"

    id = Column(Integer, primary_key=True, index=True)
    cotizacion_id = Column(Integer, ForeignKey("cotizaciones.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id = Column(Integer, ForeignKey("cotizacion_versiones.id", ondelete="SET NULL"), nullable=True)
    accion = Column(String(50), nullable=False)   # CREADA, VERSION_CREADA, ENVIADA, ACEPTADA, RECHAZADA, VENCIDA
    usuario_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    detalle = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    cotizacion = relationship("Cotizacion", back_populates="log")
    version = relationship("CotizacionVersion", foreign_keys=[version_id])
    usuario = relationship("User", foreign_keys=[usuario_id])


# --------------------------------------------------
# ÓRDENES DE TRABAJO
# --------------------------------------------------

class OrdenTrabajo(Base):
    """
    Orden de Trabajo (OT). Contenedor para producción (OP) o servicios (OS).
    Tiene etapas parametrizables por tenant y tipo.
    """
    __tablename__ = "ordenes_trabajo"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    numero_ot = Column(String(50), unique=True, nullable=False, index=True)  # ME-OT-2026-00001
    tipo_ot_id = Column(Integer, ForeignKey("tipos_ot.id", ondelete="RESTRICT"), nullable=False)
    estado_ot_id = Column(Integer, ForeignKey("estados_ot.id", ondelete="RESTRICT"), nullable=False)
    etapa_actual_id = Column(Integer, ForeignKey("ot_etapas_tipo.id", ondelete="SET NULL"), nullable=True)
    local_id = Column(Integer, ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="SET NULL"), nullable=True)
    cotizacion_id = Column(Integer, ForeignKey("cotizaciones.id", ondelete="SET NULL"), nullable=True)
    op_id = Column(Integer, ForeignKey("ordenes_produccion.id", ondelete="SET NULL"), nullable=True)
    fecha_programada = Column(DateTime(timezone=True), nullable=True)
    fecha_inicio = Column(DateTime(timezone=True), nullable=True)
    fecha_cierre = Column(DateTime(timezone=True), nullable=True)
    notas = Column(Text, nullable=True)
    creado_por_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    tenant = relationship("Tenant", back_populates="ordenes_trabajo")
    tipo_ot = relationship("TipoOT")
    estado_ot = relationship("EstadoOT", back_populates="ordenes_trabajo")
    etapa_actual = relationship("OtEtapaTipo", foreign_keys=[etapa_actual_id])
    local = relationship("Local")
    pedido = relationship("Pedido")
    cotizacion = relationship("Cotizacion")
    op = relationship("OrdenProduccion")
    creado_por = relationship("User", foreign_keys=[creado_por_id])
    items = relationship("OtItem", back_populates="ot", cascade="all, delete-orphan",
                         order_by="OtItem.id")
    log = relationship("OtLog", back_populates="ot", cascade="all, delete-orphan",
                       order_by="OtLog.created_at")

    @property
    def op_estado(self):
        return self.op.estado if self.op else None


class OtItem(Base):
    """Ítem de una Orden de Trabajo: producto + cantidad a producir/ejecutar."""
    __tablename__ = "ot_items"

    id = Column(Integer, primary_key=True, index=True)
    ot_id = Column(Integer, ForeignKey("ordenes_trabajo.id", ondelete="CASCADE"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    unidad_medida_id = Column(Integer, ForeignKey("unidades_medida.id", ondelete="RESTRICT"), nullable=True)
    cantidad = Column(Numeric(10, 3), nullable=False)
    cantidad_ejecutada = Column(Numeric(10, 3), nullable=True)   # Se llena al cierre
    notas = Column(Text, nullable=True)

    # Relaciones
    ot = relationship("OrdenTrabajo", back_populates="items")
    producto = relationship("Producto")
    unidad_medida = relationship("UnidadMedida")


class OtLog(Base):
    """Auditoría de eventos sobre una Orden de Trabajo."""
    __tablename__ = "ot_log"

    id = Column(Integer, primary_key=True, index=True)
    ot_id = Column(Integer, ForeignKey("ordenes_trabajo.id", ondelete="CASCADE"), nullable=False, index=True)
    accion = Column(String(50), nullable=False)   # CREADA, ETAPA_AVANZADA, CERRADA, CANCELADA
    etapa_id = Column(Integer, ForeignKey("ot_etapas_tipo.id", ondelete="SET NULL"), nullable=True)
    usuario_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    detalle = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    ot = relationship("OrdenTrabajo", back_populates="log")
    etapa = relationship("OtEtapaTipo", foreign_keys=[etapa_id])
    usuario = relationship("User", foreign_keys=[usuario_id])


# ---------------------------------------------------------------------------
# Tarifas de delivery por comuna (change add-delivery-por-comuna)
# ---------------------------------------------------------------------------
class TarifaDelivery(Base):
    """Costo de delivery de la tienda online para una comuna del tenant."""
    __tablename__ = "tarifas_delivery"
    __table_args__ = (
        UniqueConstraint("tenant_id", "comuna_normalizada", name="uq_tarifas_delivery_tenant_comuna"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    comuna = Column(String(100), nullable=False)
    comuna_normalizada = Column(String(100), nullable=False)  # minúsculas, sin tildes ni espacios extremos
    costo = Column(Numeric(10, 0), nullable=False, default=0)
    activo = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---------------------------------------------------------------------------
# Pasarelas de pago (change add-pasarelas-pago; arquitectura portada de EffiCheck)
# ---------------------------------------------------------------------------
class PasarelaPago(Base):
    """Pasarela de pago configurada por tenant. Las credenciales se guardan cifradas (AES-256-GCM) y nunca se devuelven."""
    __tablename__ = "pasarelas_pago"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    proveedor = Column(String(20), nullable=False)          # SIMULADA | MERCADOPAGO | FLOW | KHIPU
    nombre_visible = Column(String(60), nullable=False)     # lo que ve el cliente en el checkout
    ambiente = Column(String(12), nullable=False, default="INTEGRACION", server_default="INTEGRACION")  # INTEGRACION | PRODUCCION
    credenciales_cifradas = Column(LargeBinary, nullable=True)
    credenciales_actualizadas_en = Column(DateTime(timezone=True), nullable=True)
    orden = Column(Integer, nullable=False, default=0, server_default="0")
    activo = Column(Boolean, nullable=False, default=False, server_default="false")
    ultima_prueba_en = Column(DateTime(timezone=True), nullable=True)
    ultima_prueba_ok = Column(Boolean, nullable=True)
    ultima_prueba_mensaje = Column(String(300), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PagoOnline(Base):
    """Intención de pago en línea de un pedido. El resultado lo decide siempre el backend consultando al proveedor."""
    __tablename__ = "pagos_online"
    __table_args__ = (
        UniqueConstraint("orden_comercio", name="uq_pagos_online_orden_comercio"),
        Index("ix_pagos_online_pasarela_token", "pasarela_id", "token_pasarela"),
        Index("ix_pagos_online_estado", "estado", "iniciado_en"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id", ondelete="RESTRICT"), nullable=False, index=True)
    pasarela_id = Column(Integer, ForeignKey("pasarelas_pago.id", ondelete="RESTRICT"), nullable=False)
    monto = Column(Numeric(12, 0), nullable=False)
    estado = Column(String(12), nullable=False, default="INICIADO")  # INICIADO | CONFIRMADO | RECHAZADO | EXPIRADO | EN_REVISION
    iniciado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expira_en = Column(DateTime(timezone=True), nullable=False)
    orden_comercio = Column(String(26), nullable=False)      # UUID en base32 sin relleno (máximo de Webpay)
    email_pagador = Column(String(255), nullable=True)
    url_sitio = Column(String(255), nullable=True)           # origen de la landing a la que vuelve el cliente
    url_pago = Column(Text, nullable=True)                   # redirección al proveedor (para reintentar)
    token_pasarela = Column(String(200), nullable=True)
    id_transaccion_proveedor = Column(String(100), nullable=True)
    codigo_autorizacion = Column(String(60), nullable=True)
    ultimos_digitos = Column(String(8), nullable=True)
    respuesta_proveedor = Column(JSONB, nullable=True)       # filtrada a lista blanca (sin datos sensibles)
    monto_confirmado = Column(Numeric(12, 0), nullable=True)
    confirmado_en = Column(DateTime(timezone=True), nullable=True)
    motivo_revision = Column(String(300), nullable=True)

    pedido = relationship("Pedido")
    pasarela = relationship("PasarelaPago")


class RestablecimientoContrasena(Base):
    """Código para restablecer la contraseña de un usuario del backoffice (se guarda solo el hash)."""
    __tablename__ = "restablecimientos_contrasena"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    codigo_hash = Column(String(64), nullable=False)          # HMAC-SHA256(código)
    expira_en = Column(DateTime(timezone=True), nullable=False)
    intentos = Column(Integer, nullable=False, default=0, server_default="0")
    usado_en = Column(DateTime(timezone=True), nullable=True)
    anulado = Column(Boolean, nullable=False, default=False, server_default="false")
    ip = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class VerificacionEmail(Base):
    """Código de verificación del correo del cliente anónimo de la tienda (se guarda solo el hash)."""
    __tablename__ = "verificaciones_email"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    email = Column(String(255), nullable=False)               # en minúsculas
    codigo_hash = Column(String(64), nullable=False)          # HMAC-SHA256(código)
    expira_en = Column(DateTime(timezone=True), nullable=False)
    intentos = Column(Integer, nullable=False, default=0, server_default="0")
    verificado_en = Column(DateTime(timezone=True), nullable=True)
    anulado = Column(Boolean, nullable=False, default=False, server_default="false")
    ip = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
