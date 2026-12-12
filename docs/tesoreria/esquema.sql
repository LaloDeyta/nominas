-- =============================================================================
-- Zada ERP — Módulo de Bancos, Tesorería y Contabilidad — Esquema PostgreSQL 16
-- Paso 1 (arquitectura y modelo de datos). Agnóstico al framework:
-- los modelos Django de app/empresas, app/contabilidad y app/tesoreria generan
-- estas mismas tablas (db_table idéntico); los triggers se instalan con RunSQL.
--
-- Convenciones
--   * MULTIEMPRESA: cada tabla raíz lleva empresa_id. Catálogo de cuentas,
--     folios de pólizas, periodos, categorías y reglas son por empresa (RFC).
--     Un trigger impide mezclar cuentas o pólizas de empresas distintas.
--   * Toda la contabilidad vive en Zada: no depende de sistemas externos.
--   * Montos numeric(14,2) SIEMPRE positivos; el sentido lo da el tipo
--     (INGRESO/EGRESO, CARGO/ABONO, debe/haber).
--   * Documentos de Zada (ventas, compras, clientes...) se referencian con
--     origen_sistema + origen_tipo + origen_id (texto) hasta conocer su esquema.
--   * Del módulo de Personal (Django, mismo PostgreSQL) sí hay FK reales:
--     personal_periodonomina, personal_empleado, personal_prestamo.
--   * Nada se borra: se cancela o se reversa. Las pólizas contabilizadas
--     son inmutables.
-- =============================================================================

-- --------------------------------------------------------- EMPRESAS Y FORMATOS

-- Cada razón social (RFC) que opera en Zada.
CREATE TABLE empresas (
    id                  bigserial PRIMARY KEY,
    rfc                 varchar(13)  NOT NULL UNIQUE,
    razon_social        varchar(254) NOT NULL,
    nombre_comercial    varchar(120) NOT NULL DEFAULT '',
    regimen_fiscal      varchar(3)   NOT NULL DEFAULT '',     -- c_RegimenFiscal SAT, ej. 601
    codigo_postal       varchar(5)   NOT NULL DEFAULT '',     -- lugar de expedición
    registro_patronal   varchar(11)  NOT NULL DEFAULT '',     -- IMSS
    prefijo             varchar(6)   NOT NULL UNIQUE,         -- va en folios y nombres de archivo, ej. ZAD
    logo_ruta           varchar(255) NOT NULL DEFAULT '',
    color_primario      varchar(9)   NOT NULL DEFAULT '',
    color_secundario    varchar(9)   NOT NULL DEFAULT '',
    activa              boolean      NOT NULL DEFAULT true,
    creado_en           timestamptz  NOT NULL DEFAULT now(),
    CHECK (char_length(rfc) IN (12, 13))
);

-- Diseño de cada formato impreso o almacenado. empresa_id NULL = diseño base de Zada;
-- una empresa puede tener el suyo (logo y colores propios) sin perder la estructura.
CREATE TABLE plantillas_documento (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint      REFERENCES empresas(id) ON DELETE RESTRICT,
    tipo_documento      varchar(30) NOT NULL CHECK (tipo_documento IN
                        ('POLIZA','AUXILIAR_BANCOS','CONCILIACION','ORDEN_PAGO','RECIBO_INGRESO',
                         'TRASPASO','CORTE_CAJA_CHICA','DISPERSION_NOMINA','POLIZA_NOMINA',
                         'SALDOS_TESORERIA','BALANZA','AUXILIAR_CONTABLE','ESTADO_RESULTADOS','BALANCE_GENERAL')),
    codigo_formato      varchar(12) NOT NULL,          -- impreso en el documento, ej. ZD-TES-03
    nombre              varchar(120) NOT NULL,
    version             smallint    NOT NULL DEFAULT 1,
    salida              varchar(4)  NOT NULL CHECK (salida IN ('PDF','XLSX','CSV')),
    plantilla_ruta      varchar(255) NOT NULL,         -- plantilla HTML/CSS que se convierte a PDF
    estilos             jsonb       NOT NULL DEFAULT '{}'::jsonb,   -- color de acento, orientación, márgenes
    patron_archivo      varchar(120) NOT NULL DEFAULT '{prefijo}_{codigo}_{folio}_{fecha}',
    vigente             boolean     NOT NULL DEFAULT true,
    creado_en           timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX plantillas_base_uq    ON plantillas_documento (tipo_documento, salida, version)
    WHERE empresa_id IS NULL;
CREATE UNIQUE INDEX plantillas_empresa_uq ON plantillas_documento (empresa_id, tipo_documento, salida, version)
    WHERE empresa_id IS NOT NULL;

-- Archivo de todo documento generado: qué plantilla y versión lo produjo, su
-- huella y un código corto impreso para verificar que es auténtico.
CREATE TABLE documentos_generados (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint      NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    plantilla_id        bigint      NOT NULL REFERENCES plantillas_documento(id) ON DELETE RESTRICT,
    folio               varchar(30) NOT NULL DEFAULT '',
    origen_sistema      varchar(20) NOT NULL DEFAULT '',
    origen_tipo         varchar(40) NOT NULL DEFAULT '',
    origen_id           varchar(64) NOT NULL DEFAULT '',
    archivo_ruta        varchar(255) NOT NULL,
    archivo_sha256      varchar(64) NOT NULL,
    codigo_verificacion varchar(12) NOT NULL UNIQUE,
    generado_por_id     integer     REFERENCES auth_user(id) ON DELETE RESTRICT,
    generado_en         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX documentos_origen_idx ON documentos_generados (origen_sistema, origen_tipo, origen_id);
CREATE INDEX documentos_empresa_idx ON documentos_generados (empresa_id, generado_en);

-- ----------------------------------------------------------------- CONTABILIDAD

CREATE TABLE catalogo_cuentas (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint       NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    codigo              varchar(30)  NOT NULL,                 -- 102.01.001
    nombre              varchar(150) NOT NULL,
    codigo_agrupador_sat varchar(10) NOT NULL DEFAULT '',      -- Anexo 24, ej. 102.01
    naturaleza          varchar(1)      NOT NULL CHECK (naturaleza IN ('D','A')),  -- Deudora / Acreedora
    tipo                varchar(10)  NOT NULL CHECK (tipo IN
                        ('ACTIVO','PASIVO','CAPITAL','INGRESO','COSTO','GASTO','ORDEN')),
    nivel               smallint     NOT NULL DEFAULT 1 CHECK (nivel BETWEEN 1 AND 9),
    padre_id            bigint       REFERENCES catalogo_cuentas(id) ON DELETE RESTRICT,
    afectable           boolean      NOT NULL DEFAULT true,     -- solo las de último nivel reciben movimientos
    activa              boolean      NOT NULL DEFAULT true,
    creado_en           timestamptz  NOT NULL DEFAULT now(),
    UNIQUE (empresa_id, codigo)
);
CREATE INDEX catalogo_cuentas_padre_idx ON catalogo_cuentas (padre_id);

CREATE TABLE periodos_contables (
    id          bigserial PRIMARY KEY,
    empresa_id  bigint   NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    ejercicio   smallint NOT NULL,
    mes         smallint NOT NULL CHECK (mes BETWEEN 1 AND 13),  -- 13 = periodo de ajustes de cierre
    cerrado     boolean  NOT NULL DEFAULT false,
    cerrado_en  timestamptz,
    cerrado_por_id integer REFERENCES auth_user(id) ON DELETE RESTRICT,
    UNIQUE (empresa_id, ejercicio, mes)
);

-- CFDI recibidos o emitidos (XML). Se guarda la ruta del XML, no el binario.
-- (empresa, uuid): una factura entre dos empresas del grupo existe en las dos.
CREATE TABLE comprobantes_fiscales (
    id              bigserial PRIMARY KEY,
    empresa_id      bigint       NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    uuid            uuid         NOT NULL,
    tipo            varchar(1)      NOT NULL CHECK (tipo IN ('I','E','P','N','T')),  -- c_TipoDeComprobante
    rfc_emisor      varchar(13)  NOT NULL,
    rfc_receptor    varchar(13)  NOT NULL,
    nombre_emisor   varchar(254) NOT NULL DEFAULT '',
    fecha           timestamptz  NOT NULL,
    subtotal        numeric(14,2) NOT NULL DEFAULT 0,
    iva             numeric(14,2) NOT NULL DEFAULT 0,
    total           numeric(14,2) NOT NULL,
    moneda          varchar(3)      NOT NULL DEFAULT 'MXN',
    tipo_cambio     numeric(12,6) NOT NULL DEFAULT 1,
    xml_ruta        varchar(255) NOT NULL DEFAULT '',
    origen_sistema  varchar(20)  NOT NULL DEFAULT '',
    origen_tipo     varchar(40)  NOT NULL DEFAULT '',
    origen_id       varchar(64)  NOT NULL DEFAULT '',
    creado_en       timestamptz  NOT NULL DEFAULT now(),
    UNIQUE (empresa_id, uuid)
);
CREATE INDEX comprobantes_rfc_fecha_idx ON comprobantes_fiscales (rfc_emisor, fecha);

-- Categorías de negocio que ve el usuario ("Gasolina", "Comisión bancaria").
-- Son el puente entre el lenguaje operativo y el catálogo de cuentas.
CREATE TABLE categorias_movimiento (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint       NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    nombre              varchar(80)  NOT NULL,
    tipo                varchar(1)      NOT NULL CHECK (tipo IN ('I','E')),   -- ingreso / egreso
    cuenta_contable_id  bigint       NOT NULL REFERENCES catalogo_cuentas(id) ON DELETE RESTRICT,
    requiere_cfdi       boolean      NOT NULL DEFAULT false,
    tasa_iva            numeric(5,4) NOT NULL DEFAULT 0,                    -- 0.1600
    icono               varchar(30)  NOT NULL DEFAULT '',
    activa              boolean      NOT NULL DEFAULT true,
    UNIQUE (empresa_id, nombre, tipo)
);

-- Una regla por evento de negocio (y opcionalmente por condición).
CREATE TABLE reglas_contables (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint       NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    evento              varchar(40)  NOT NULL,      -- DISPERSION_NOMINA, NOMINA_PROVISION, COBRO, GASTO, TRASPASO...
    nombre              varchar(120) NOT NULL,
    condiciones         jsonb        NOT NULL DEFAULT '{}'::jsonb,   -- {"categoria_id": 7} / {"forma_pago": "01"}
    prioridad           smallint     NOT NULL DEFAULT 100,          -- menor = se evalúa primero
    tipo_poliza         varchar(1)      NOT NULL CHECK (tipo_poliza IN ('I','E','D')),
    concepto_plantilla  varchar(200) NOT NULL,      -- "Dispersión nómina {periodo}"
    vigente_desde       date         NOT NULL DEFAULT CURRENT_DATE,
    vigente_hasta       date,
    activa              boolean      NOT NULL DEFAULT true,
    CHECK (vigente_hasta IS NULL OR vigente_hasta >= vigente_desde)
);
CREATE INDEX reglas_evento_idx ON reglas_contables (empresa_id, evento, prioridad) WHERE activa;

-- Cada renglón de la regla dice a qué cuenta va qué importe y de qué lado.
CREATE TABLE reglas_contables_lineas (
    id              bigserial PRIMARY KEY,
    regla_id        bigint      NOT NULL REFERENCES reglas_contables(id) ON DELETE CASCADE,
    orden           smallint    NOT NULL,
    lado            varchar(1)     NOT NULL CHECK (lado IN ('D','H')),        -- Debe / Haber
    fuente_cuenta   varchar(20) NOT NULL CHECK (fuente_cuenta IN
                    ('FIJA','CUENTA_BANCARIA','CUENTA_DESTINO','CATEGORIA')),
    cuenta_id       bigint      REFERENCES catalogo_cuentas(id) ON DELETE RESTRICT,
    campo_importe   varchar(60) NOT NULL DEFAULT 'monto',  -- monto | iva | nomina.percepciones.sueldo | nomina.deducciones.isr ...
    factor          numeric(8,6) NOT NULL DEFAULT 1,
    concepto_plantilla varchar(200) NOT NULL DEFAULT '',
    UNIQUE (regla_id, orden),
    CHECK ((fuente_cuenta = 'FIJA') = (cuenta_id IS NOT NULL))
);

CREATE TABLE polizas_contables (
    id              bigserial PRIMARY KEY,
    empresa_id      bigint      NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    tipo            varchar(1)     NOT NULL CHECK (tipo IN ('I','E','D')),     -- Ingreso / Egreso / Diario
    ejercicio       smallint    NOT NULL,
    mes             smallint    NOT NULL CHECK (mes BETWEEN 1 AND 13),
    folio           integer     NOT NULL,
    fecha           date        NOT NULL,
    concepto        varchar(300) NOT NULL,
    estatus         varchar(14) NOT NULL DEFAULT 'BORRADOR'
                    CHECK (estatus IN ('BORRADOR','CONTABILIZADA','CANCELADA')),
    generada_por    varchar(10) NOT NULL DEFAULT 'REGLA' CHECK (generada_por IN ('REGLA','MANUAL')),
    regla_id        bigint      REFERENCES reglas_contables(id) ON DELETE RESTRICT,
    origen_sistema  varchar(20) NOT NULL DEFAULT '',
    origen_tipo     varchar(40) NOT NULL DEFAULT '',
    origen_id       varchar(64) NOT NULL DEFAULT '',
    reversa_de_id   bigint      UNIQUE REFERENCES polizas_contables(id) ON DELETE RESTRICT,
    total_debe      numeric(16,2) NOT NULL DEFAULT 0,   -- lo mantiene el trigger
    total_haber     numeric(16,2) NOT NULL DEFAULT 0,
    creado_por_id   integer     REFERENCES auth_user(id) ON DELETE RESTRICT,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    contabilizada_en timestamptz,
    UNIQUE (empresa_id, tipo, ejercicio, mes, folio),
    CHECK (estatus = 'BORRADOR' OR total_debe = total_haber)
);
CREATE INDEX polizas_fecha_idx  ON polizas_contables (fecha);
CREATE INDEX polizas_origen_idx ON polizas_contables (origen_sistema, origen_tipo, origen_id);

CREATE TABLE poliza_detalles (
    id              bigserial PRIMARY KEY,
    poliza_id       bigint      NOT NULL REFERENCES polizas_contables(id) ON DELETE CASCADE,
    renglon         smallint    NOT NULL,
    cuenta_id       bigint      NOT NULL REFERENCES catalogo_cuentas(id) ON DELETE RESTRICT,
    debe            numeric(14,2) NOT NULL DEFAULT 0 CHECK (debe  >= 0),
    haber           numeric(14,2) NOT NULL DEFAULT 0 CHECK (haber >= 0),
    concepto        varchar(200) NOT NULL DEFAULT '',
    referencia      varchar(60)  NOT NULL DEFAULT '',
    rfc_tercero     varchar(13)  NOT NULL DEFAULT '',
    sucursal_id     bigint       REFERENCES personal_sucursal(id) ON DELETE RESTRICT,  -- centro de costo
    UNIQUE (poliza_id, renglon),
    CHECK ((debe > 0 AND haber = 0) OR (haber > 0 AND debe = 0))       -- un solo lado por renglón
);
CREATE INDEX poliza_detalles_cuenta_idx ON poliza_detalles (cuenta_id);

-- Vínculo CFDI ↔ renglón de póliza (nodo CompNal de la contabilidad electrónica).
CREATE TABLE poliza_comprobantes (
    id                  bigserial PRIMARY KEY,
    poliza_detalle_id   bigint NOT NULL REFERENCES poliza_detalles(id) ON DELETE CASCADE,
    comprobante_id      bigint NOT NULL REFERENCES comprobantes_fiscales(id) ON DELETE RESTRICT,
    monto               numeric(14,2) NOT NULL,
    UNIQUE (poliza_detalle_id, comprobante_id)
);
CREATE INDEX poliza_comprobantes_cfdi_idx ON poliza_comprobantes (comprobante_id);

-- ------------------------------------------------------------------- TESORERÍA

CREATE TABLE cuentas_bancarias (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint       NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    nombre              varchar(80) NOT NULL,                     -- "BBVA Operativa", "Caja chica Apodaca"
    tipo                varchar(12) NOT NULL CHECK (tipo IN ('BANCO','CAJA_CHICA','TARJETA','INVERSION')),
    banco               varchar(20) NOT NULL DEFAULT '' CHECK (banco IN
                        ('','BBVA','BANORTE','SANTANDER','BANAMEX','HSBC','SCOTIABANK','BANBAJIO','INBURSA','AFIRME','OTRO')),
    clave_banco_sat     varchar(3)     NOT NULL DEFAULT '',          -- 012 BBVA, 072 Banorte, 014 Santander, 002 Banamex
    numero_cuenta       varchar(20) NOT NULL DEFAULT '',
    clabe               varchar(18),
    moneda              varchar(3)     NOT NULL DEFAULT 'MXN',
    saldo_inicial       numeric(14,2) NOT NULL DEFAULT 0,
    fecha_saldo_inicial date        NOT NULL,
    cuenta_contable_id  bigint      NOT NULL UNIQUE REFERENCES catalogo_cuentas(id) ON DELETE RESTRICT,
    sucursal_id         bigint      REFERENCES personal_sucursal(id) ON DELETE RESTRICT,  -- cajas chicas
    responsable_id      integer     REFERENCES auth_user(id) ON DELETE SET NULL,
    formato_extracto    varchar(20) NOT NULL DEFAULT '',          -- parser: BBVA_CSV, BANORTE_XLSX...
    limite_caja         numeric(14,2),                             -- fondo fijo de caja chica
    color               varchar(9)  NOT NULL DEFAULT '',
    activa              boolean     NOT NULL DEFAULT true,
    creado_en           timestamptz NOT NULL DEFAULT now(),
    UNIQUE (empresa_id, nombre),
    CHECK (clabe IS NULL OR clabe ~ '^[0-9]{18}$')
);
CREATE UNIQUE INDEX cuentas_bancarias_clabe_uq ON cuentas_bancarias (clabe) WHERE clabe IS NOT NULL;

-- Lote de dispersión de nómina: el pago de un periodo, desde la nómina aprobada
-- en Zada (o, mientras dura la migración, desde un archivo externo).
CREATE TABLE lotes_dispersion (
    id                  bigserial PRIMARY KEY,
    periodo_nomina_id   bigint      NOT NULL REFERENCES personal_periodonomina(id) ON DELETE RESTRICT,
    cuenta_bancaria_id  bigint      NOT NULL REFERENCES cuentas_bancarias(id) ON DELETE RESTRICT,
    fuente              varchar(10) NOT NULL CHECK (fuente IN ('NOMINA','ARCHIVO')),
    archivo_nombre      varchar(255) NOT NULL DEFAULT '',
    archivo_sha256      varchar(64),
    fecha_pago          date        NOT NULL,
    total               numeric(14,2) NOT NULL DEFAULT 0,
    empleados           integer     NOT NULL DEFAULT 0,
    estatus             varchar(10) NOT NULL DEFAULT 'BORRADOR'
                        CHECK (estatus IN ('BORRADOR','APROBADO','PAGADO','CANCELADO')),
    aprobado_por_id     integer     REFERENCES auth_user(id) ON DELETE RESTRICT,
    aprobado_en         timestamptz,
    creado_en           timestamptz NOT NULL DEFAULT now()
);
-- Un solo lote vivo por periodo y cuenta (evita pagar dos veces la misma nómina).
CREATE UNIQUE INDEX lotes_dispersion_vivo_uq
    ON lotes_dispersion (periodo_nomina_id, cuenta_bancaria_id) WHERE estatus <> 'CANCELADO';

CREATE TABLE detalle_dispersion (
    id              bigserial PRIMARY KEY,
    lote_id         bigint      NOT NULL REFERENCES lotes_dispersion(id) ON DELETE CASCADE,
    empleado_id     bigint      NOT NULL REFERENCES personal_empleado(id) ON DELETE RESTRICT,
    prenomina_id    bigint      REFERENCES personal_prenomina(id) ON DELETE RESTRICT,
    neto            numeric(14,2) NOT NULL CHECK (neto >= 0),
    neto_prenomina  numeric(14,2),                     -- para mostrar diferencias si el lote viene de archivo
    descuento_prestamos numeric(14,2) NOT NULL DEFAULT 0,
    UNIQUE (lote_id, empleado_id)
);

-- El LIBRO AUXILIAR ÚNICO: todo ingreso o egreso de dinero cae aquí.
CREATE TABLE movimientos_tesoreria (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint      NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,  -- = la de la cuenta (trigger)
    cuenta_bancaria_id  bigint      NOT NULL REFERENCES cuentas_bancarias(id) ON DELETE RESTRICT,
    fecha               date        NOT NULL,
    tipo                varchar(1)     NOT NULL CHECK (tipo IN ('I','E')),     -- Ingreso (abono) / Egreso (cargo)
    monto               numeric(14,2) NOT NULL CHECK (monto > 0),
    importe_firmado     numeric(14,2) GENERATED ALWAYS AS
                        (CASE WHEN tipo = 'I' THEN monto ELSE -monto END) STORED,
    operacion           varchar(20) NOT NULL CHECK (operacion IN
                        ('COBRO','PAGO_PROVEEDOR','GASTO','DISPERSION_NOMINA','PRESTAMO_EMPLEADO',
                         'ABONO_PRESTAMO','TRASPASO_SALIDA','TRASPASO_ENTRADA','COMISION_BANCARIA',
                         'INTERES','IMPUESTOS','AJUSTE','OTRO')),
    estatus             varchar(12) NOT NULL DEFAULT 'pendiente'
                        CHECK (estatus IN ('pendiente','en_transito','conciliado','cancelado')),
    categoria_id        bigint      REFERENCES categorias_movimiento(id) ON DELETE RESTRICT,
    subtotal            numeric(14,2),
    iva                 numeric(14,2),
    retencion_isr       numeric(14,2),
    referencia          varchar(60) NOT NULL DEFAULT '',   -- folio / referencia SPEI / número de cheque
    descripcion         varchar(300) NOT NULL DEFAULT '',
    forma_pago          varchar(2)     NOT NULL DEFAULT '03', -- c_FormaPago SAT: 01 efectivo, 02 cheque, 03 transferencia, 04 tarjeta
    contraparte_nombre  varchar(254) NOT NULL DEFAULT '',
    contraparte_rfc     varchar(13) NOT NULL DEFAULT '',
    contraparte_clabe   varchar(18) NOT NULL DEFAULT '',
    comprobante_id      bigint      REFERENCES comprobantes_fiscales(id) ON DELETE RESTRICT,
    -- Origen: documento que lo provocó (para no recapturar y para auditar)
    origen_sistema      varchar(20) NOT NULL DEFAULT 'TESORERIA',   -- TESORERIA | PERSONAL | ZADA
    origen_tipo         varchar(40) NOT NULL DEFAULT '',            -- venta, compra, prestamo, lote_dispersion...
    origen_id           varchar(64) NOT NULL DEFAULT '',
    lote_dispersion_id  bigint      REFERENCES lotes_dispersion(id) ON DELETE RESTRICT,
    prestamo_id         bigint      REFERENCES personal_prestamo(id) ON DELETE RESTRICT,
    traspaso_par_id     bigint      UNIQUE REFERENCES movimientos_tesoreria(id) ON DELETE RESTRICT,
    poliza_id           bigint      REFERENCES polizas_contables(id) ON DELETE SET NULL,
    clave_idempotencia  varchar(80) UNIQUE,      -- ej. 'PERSONAL:lote_dispersion:15' → nunca se duplica
    creado_por_id       integer     REFERENCES auth_user(id) ON DELETE RESTRICT,
    creado_en           timestamptz NOT NULL DEFAULT now(),
    actualizado_en      timestamptz NOT NULL DEFAULT now(),
    CHECK ((operacion IN ('TRASPASO_SALIDA','TRASPASO_ENTRADA')) OR traspaso_par_id IS NULL),
    CHECK (operacion <> 'DISPERSION_NOMINA' OR lote_dispersion_id IS NOT NULL)
);
CREATE INDEX mov_cuenta_fecha_idx  ON movimientos_tesoreria (cuenta_bancaria_id, fecha);
CREATE INDEX mov_empresa_fecha_idx ON movimientos_tesoreria (empresa_id, fecha);
-- Lo que busca el motor de conciliación: no conciliados por cuenta, tipo, monto y fecha.
CREATE INDEX mov_por_conciliar_idx ON movimientos_tesoreria (cuenta_bancaria_id, tipo, monto, fecha)
    WHERE estatus IN ('pendiente','en_transito');
CREATE INDEX mov_origen_idx        ON movimientos_tesoreria (origen_sistema, origen_tipo, origen_id);
CREATE INDEX mov_referencia_idx    ON movimientos_tesoreria (cuenta_bancaria_id, referencia) WHERE referencia <> '';

-- Archivo del banco importado (.csv/.xlsx). El mismo archivo no entra dos veces.
CREATE TABLE extractos_bancarios (
    id                  bigserial PRIMARY KEY,
    cuenta_bancaria_id  bigint      NOT NULL REFERENCES cuentas_bancarias(id) ON DELETE RESTRICT,
    archivo_nombre      varchar(255) NOT NULL,
    archivo_sha256      varchar(64)    NOT NULL,
    formato             varchar(20) NOT NULL,          -- parser usado
    fecha_inicio        date,
    fecha_fin           date,
    saldo_inicial       numeric(14,2),
    saldo_final         numeric(14,2),
    filas_leidas        integer     NOT NULL DEFAULT 0,
    filas_nuevas        integer     NOT NULL DEFAULT 0,
    filas_duplicadas    integer     NOT NULL DEFAULT 0,
    importado_por_id    integer     REFERENCES auth_user(id) ON DELETE RESTRICT,
    importado_en        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cuenta_bancaria_id, archivo_sha256)
);

-- Renglón del estado de cuenta. "huella" = sha256 de los datos normalizados;
-- si suben un periodo que se traslapa, los renglones ya conocidos se saltan.
CREATE TABLE detalle_extracto (
    id                  bigserial PRIMARY KEY,
    extracto_id         bigint      NOT NULL REFERENCES extractos_bancarios(id) ON DELETE RESTRICT,
    cuenta_bancaria_id  bigint      NOT NULL REFERENCES cuentas_bancarias(id) ON DELETE RESTRICT,
    fecha               date        NOT NULL,
    tipo                varchar(1)     NOT NULL CHECK (tipo IN ('C','A')),    -- Cargo / Abono (visto por el banco)
    monto               numeric(14,2) NOT NULL CHECK (monto > 0),
    saldo               numeric(14,2),                 -- saldo corrido si el banco lo trae
    descripcion         varchar(300) NOT NULL DEFAULT '',
    referencia          varchar(60)  NOT NULL DEFAULT '',
    ocurrencia          smallint    NOT NULL DEFAULT 1, -- n-ésimo renglón idéntico del mismo día
    huella              varchar(64)    NOT NULL,
    estatus             varchar(12) NOT NULL DEFAULT 'sin_cruce'
                        CHECK (estatus IN ('sin_cruce','sugerido','conciliado','ignorado')),
    datos_originales    jsonb       NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (cuenta_bancaria_id, huella)
);
CREATE INDEX det_ext_por_conciliar_idx ON detalle_extracto (cuenta_bancaria_id, tipo, monto, fecha)
    WHERE estatus IN ('sin_cruce','sugerido');
CREATE INDEX det_ext_extracto_idx ON detalle_extracto (extracto_id);

-- Conciliación = grupo que cruza renglones del banco con movimientos del libro.
-- 1:1, N:1 (varios cobros de terminal = un depósito) y 1:N (una dispersión
-- partida en varios cargos) son el mismo modelo: un grupo con N partidas.
CREATE TABLE conciliaciones (
    id                  bigserial PRIMARY KEY,
    cuenta_bancaria_id  bigint      NOT NULL REFERENCES cuentas_bancarias(id) ON DELETE RESTRICT,
    nivel               smallint    NOT NULL CHECK (nivel IN (0,1,2,3)),  -- 0 manual, 1 exacto, 2 probable, 3 agrupado
    confianza           numeric(5,2) NOT NULL DEFAULT 100,
    estatus             varchar(12) NOT NULL DEFAULT 'sugerida'
                        CHECK (estatus IN ('sugerida','confirmada','rechazada','deshecha')),
    total_banco         numeric(14,2) NOT NULL DEFAULT 0,
    total_libros        numeric(14,2) NOT NULL DEFAULT 0,
    motivo              varchar(200) NOT NULL DEFAULT '',   -- "Monto exacto, 2 días hábiles de diferencia"
    sugerida_en         timestamptz NOT NULL DEFAULT now(),
    confirmada_por_id   integer     REFERENCES auth_user(id) ON DELETE RESTRICT,
    confirmada_en       timestamptz,
    CHECK (estatus <> 'confirmada' OR total_banco = total_libros)
);
CREATE INDEX conciliaciones_estatus_idx ON conciliaciones (cuenta_bancaria_id, estatus);

CREATE TABLE conciliacion_partidas (
    id                  bigserial PRIMARY KEY,
    conciliacion_id     bigint  NOT NULL REFERENCES conciliaciones(id) ON DELETE CASCADE,
    detalle_extracto_id bigint  REFERENCES detalle_extracto(id) ON DELETE RESTRICT,
    movimiento_id       bigint  REFERENCES movimientos_tesoreria(id) ON DELETE RESTRICT,
    importe             numeric(14,2) NOT NULL CHECK (importe > 0),
    vigente             boolean NOT NULL DEFAULT true,   -- copia de (estatus IN sugerida/confirmada)
    CHECK ((detalle_extracto_id IS NULL) <> (movimiento_id IS NULL))  -- exactamente un lado
);
-- Un renglón del banco o del libro solo puede estar en UNA conciliación vigente.
CREATE UNIQUE INDEX conc_part_extracto_uq ON conciliacion_partidas (detalle_extracto_id)
    WHERE vigente AND detalle_extracto_id IS NOT NULL;
CREATE UNIQUE INDEX conc_part_mov_uq      ON conciliacion_partidas (movimiento_id)
    WHERE vigente AND movimiento_id IS NOT NULL;
CREATE INDEX conc_part_conc_idx ON conciliacion_partidas (conciliacion_id);

-- Bandeja de entrada de eventos de negocio (Zada, Personal). Idempotente.
CREATE TABLE eventos_integracion (
    id                  bigserial PRIMARY KEY,
    empresa_id          bigint      NOT NULL REFERENCES empresas(id) ON DELETE RESTRICT,
    clave_idempotencia  varchar(80) NOT NULL UNIQUE,   -- 'ZADA:venta:F-1023:cobro:1'
    sistema_origen      varchar(20) NOT NULL,
    evento              varchar(40) NOT NULL,           -- COBRO_VENTA, PAGO_COMPRA, NOMINA_AUTORIZADA, NOMINA_PAGADA...
    payload             jsonb       NOT NULL,
    estatus             varchar(10) NOT NULL DEFAULT 'RECIBIDO'
                        CHECK (estatus IN ('RECIBIDO','PROCESADO','ERROR','IGNORADO')),
    error               text        NOT NULL DEFAULT '',
    movimiento_id       bigint      REFERENCES movimientos_tesoreria(id) ON DELETE SET NULL,
    poliza_id           bigint      REFERENCES polizas_contables(id) ON DELETE SET NULL,
    recibido_en         timestamptz NOT NULL DEFAULT now(),
    procesado_en        timestamptz
);
CREATE INDEX eventos_pendientes_idx ON eventos_integracion (recibido_en) WHERE estatus IN ('RECIBIDO','ERROR');

-- ---------------------------------------------------------------------- VISTAS

-- Saldo en libros vs saldo del banco (último saldo corrido del extracto).
CREATE VIEW v_saldos_cuentas AS
SELECT c.id AS cuenta_bancaria_id, c.empresa_id, c.nombre,
       c.saldo_inicial + COALESCE(SUM(m.importe_firmado) FILTER (WHERE m.estatus <> 'cancelado'), 0) AS saldo_libros,
       c.saldo_inicial + COALESCE(SUM(m.importe_firmado) FILTER (WHERE m.estatus = 'conciliado'), 0) AS saldo_conciliado,
       (SELECT d.saldo FROM detalle_extracto d
         WHERE d.cuenta_bancaria_id = c.id AND d.saldo IS NOT NULL
         ORDER BY d.fecha DESC, d.id DESC LIMIT 1) AS saldo_banco,
       COUNT(m.id) FILTER (WHERE m.estatus IN ('pendiente','en_transito')) AS movimientos_por_conciliar
FROM cuentas_bancarias c
LEFT JOIN movimientos_tesoreria m ON m.cuenta_bancaria_id = c.id AND m.fecha >= c.fecha_saldo_inicial
GROUP BY c.id;

-- -------------------------------------------------------------------- TRIGGERS

-- 1) Totales de la póliza y cuadre Debe = Haber al contabilizar.
CREATE OR REPLACE FUNCTION fn_poliza_totales() RETURNS trigger AS $$
DECLARE pid bigint := COALESCE(NEW.poliza_id, OLD.poliza_id);
BEGIN
    UPDATE polizas_contables p
       SET total_debe  = COALESCE((SELECT SUM(debe)  FROM poliza_detalles WHERE poliza_id = pid), 0),
           total_haber = COALESCE((SELECT SUM(haber) FROM poliza_detalles WHERE poliza_id = pid), 0)
     WHERE p.id = pid;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_poliza_totales
AFTER INSERT OR UPDATE OR DELETE ON poliza_detalles
FOR EACH ROW EXECUTE FUNCTION fn_poliza_totales();

-- 2) Pólizas contabilizadas o canceladas son inmutables; periodo cerrado bloquea.
CREATE OR REPLACE FUNCTION fn_poliza_inmutable() RETURNS trigger AS $$
DECLARE pol polizas_contables%ROWTYPE;
BEGIN
    IF TG_TABLE_NAME = 'poliza_detalles' THEN
        SELECT * INTO pol FROM polizas_contables WHERE id = COALESCE(NEW.poliza_id, OLD.poliza_id);
        IF pol.estatus <> 'BORRADOR' AND pg_trigger_depth() = 1 THEN
            RAISE EXCEPTION 'La póliza %-% ya está %; se corrige con una póliza de reversa',
                pol.tipo, pol.folio, pol.estatus;
        END IF;
        RETURN COALESCE(NEW, OLD);
    END IF;
    -- polizas_contables
    IF TG_OP = 'DELETE' AND OLD.estatus <> 'BORRADOR' THEN
        RAISE EXCEPTION 'No se borra una póliza contabilizada';
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.estatus = 'CANCELADA' THEN
        RAISE EXCEPTION 'La póliza está cancelada';
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.estatus = 'CONTABILIZADA' AND pg_trigger_depth() = 1
       AND (NEW.estatus <> 'CANCELADA' OR NEW.fecha <> OLD.fecha OR NEW.tipo <> OLD.tipo
            OR NEW.concepto <> OLD.concepto) THEN
        RAISE EXCEPTION 'Una póliza contabilizada solo puede cancelarse';
    END IF;
    IF TG_OP IN ('INSERT','UPDATE') AND EXISTS (
        SELECT 1 FROM periodos_contables pc
         WHERE pc.ejercicio = NEW.ejercicio AND pc.mes = NEW.mes AND pc.cerrado) THEN
        RAISE EXCEPTION 'El periodo %/% está cerrado', NEW.mes, NEW.ejercicio;
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_poliza_inmutable BEFORE INSERT OR UPDATE OR DELETE ON polizas_contables
FOR EACH ROW EXECUTE FUNCTION fn_poliza_inmutable();
CREATE TRIGGER trg_poliza_det_inmutable BEFORE INSERT OR UPDATE OR DELETE ON poliza_detalles
FOR EACH ROW EXECUTE FUNCTION fn_poliza_inmutable();

-- 3) Al contabilizar: al menos dos renglones, Debe = Haber > 0 y solo cuentas afectables.
CREATE OR REPLACE FUNCTION fn_poliza_validar() RETURNS trigger AS $$
BEGIN
    IF NEW.estatus = 'CONTABILIZADA' AND OLD.estatus = 'BORRADOR' THEN
        IF (SELECT COUNT(*) FROM poliza_detalles WHERE poliza_id = NEW.id) < 2 THEN
            RAISE EXCEPTION 'La póliza necesita al menos dos renglones';
        END IF;
        -- Se recalcula desde los renglones: no se confía en los totales que traiga el UPDATE.
        SELECT COALESCE(SUM(debe), 0), COALESCE(SUM(haber), 0) INTO NEW.total_debe, NEW.total_haber
          FROM poliza_detalles WHERE poliza_id = NEW.id;
        IF NEW.total_debe <> NEW.total_haber OR NEW.total_debe = 0 THEN
            RAISE EXCEPTION 'Póliza descuadrada: Debe % ≠ Haber %', NEW.total_debe, NEW.total_haber;
        END IF;
        IF EXISTS (SELECT 1 FROM poliza_detalles d JOIN catalogo_cuentas c ON c.id = d.cuenta_id
                    WHERE d.poliza_id = NEW.id AND NOT (c.afectable AND c.activa)) THEN
            RAISE EXCEPTION 'La póliza usa una cuenta acumulativa o inactiva';
        END IF;
        NEW.contabilizada_en := now();
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_poliza_validar BEFORE UPDATE OF estatus ON polizas_contables
FOR EACH ROW EXECUTE FUNCTION fn_poliza_validar();

-- 4) La partida copia si su conciliación sigue vigente (para los índices únicos parciales).
CREATE OR REPLACE FUNCTION fn_conciliacion_vigente() RETURNS trigger AS $$
BEGIN
    UPDATE conciliacion_partidas SET vigente = NEW.estatus IN ('sugerida','confirmada')
     WHERE conciliacion_id = NEW.id;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_conciliacion_vigente AFTER UPDATE OF estatus ON conciliaciones
FOR EACH ROW EXECUTE FUNCTION fn_conciliacion_vigente();

-- 5) Multiempresa: nada se cruza entre RFC distintos.
CREATE OR REPLACE FUNCTION fn_misma_empresa() RETURNS trigger AS $$
DECLARE e bigint;
BEGIN
    IF TG_TABLE_NAME = 'movimientos_tesoreria' THEN
        SELECT empresa_id INTO NEW.empresa_id FROM cuentas_bancarias WHERE id = NEW.cuenta_bancaria_id;
        IF NEW.categoria_id IS NOT NULL AND NEW.empresa_id <>
           (SELECT empresa_id FROM categorias_movimiento WHERE id = NEW.categoria_id) THEN
            RAISE EXCEPTION 'La categoría es de otra empresa';
        END IF;
        IF NEW.poliza_id IS NOT NULL AND NEW.empresa_id <>
           (SELECT empresa_id FROM polizas_contables WHERE id = NEW.poliza_id) THEN
            RAISE EXCEPTION 'La póliza es de otra empresa';
        END IF;
    ELSIF TG_TABLE_NAME = 'poliza_detalles' THEN
        IF (SELECT empresa_id FROM catalogo_cuentas WHERE id = NEW.cuenta_id) <>
           (SELECT empresa_id FROM polizas_contables WHERE id = NEW.poliza_id) THEN
            RAISE EXCEPTION 'La cuenta contable es de otra empresa que la póliza';
        END IF;
    ELSIF TG_TABLE_NAME = 'reglas_contables_lineas' THEN
        IF NEW.cuenta_id IS NOT NULL AND (SELECT empresa_id FROM catalogo_cuentas WHERE id = NEW.cuenta_id) <>
           (SELECT empresa_id FROM reglas_contables WHERE id = NEW.regla_id) THEN
            RAISE EXCEPTION 'La cuenta contable es de otra empresa que la regla';
        END IF;
    ELSIF TG_TABLE_NAME = 'polizas_contables' THEN
        IF NEW.regla_id IS NOT NULL AND NEW.empresa_id <>
           (SELECT empresa_id FROM reglas_contables WHERE id = NEW.regla_id) THEN
            RAISE EXCEPTION 'La regla es de otra empresa que la póliza';
        END IF;
    ELSE  -- cuentas_bancarias, categorias_movimiento, catalogo_cuentas (padre)
        IF TG_TABLE_NAME = 'catalogo_cuentas' THEN
            SELECT empresa_id INTO e FROM catalogo_cuentas WHERE id = NEW.padre_id;
        ELSE
            SELECT empresa_id INTO e FROM catalogo_cuentas WHERE id = NEW.cuenta_contable_id;
        END IF;
        IF e IS NOT NULL AND e <> NEW.empresa_id THEN
            RAISE EXCEPTION 'La cuenta contable ligada es de otra empresa';
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON movimientos_tesoreria
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON poliza_detalles
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON reglas_contables_lineas
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON polizas_contables
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON cuentas_bancarias
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON categorias_movimiento
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON catalogo_cuentas
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
