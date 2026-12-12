-- Esquema PostgreSQL de la nómina fiscal (generado con: python manage.py sqlmigrate ...).
-- Para integrar con un ERP que no use Django. Fuente de verdad: las migraciones de Django.
-- Los valores 2026 (tarifas ISR, UMA, subsidio, IMSS, conceptos SAT) están en app/nomina_fiscal/datos_2026.py.

-- ===== empresas 0003_plantilla_recibo_nomina
BEGIN;
--
-- Alter field tipo_documento on plantilladocumento
--
-- (no-op)
COMMIT;

-- ===== personal 0003_datos_fiscales_y_cierre
BEGIN;
--
-- Add field banco_sat to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "banco_sat" varchar(3) DEFAULT '' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "banco_sat" DROP DEFAULT;
--
-- Add field clabe to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "clabe" varchar(18) DEFAULT '' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "clabe" DROP DEFAULT;
--
-- Add field codigo_postal_fiscal to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "codigo_postal_fiscal" varchar(5) DEFAULT '' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "codigo_postal_fiscal" DROP DEFAULT;
--
-- Add field cuenta_bancaria to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "cuenta_bancaria" varchar(20) DEFAULT '' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "cuenta_bancaria" DROP DEFAULT;
--
-- Add field empresa to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "empresa_id" bigint NULL CONSTRAINT "personal_empleado_empresa_id_838d5cd7_fk_empresas_id" REFERENCES "empresas"("id") DEFERRABLE INITIALLY DEFERRED; SET CONSTRAINTS "personal_empleado_empresa_id_838d5cd7_fk_empresas_id" IMMEDIATE;
--
-- Add field entidad_federativa to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "entidad_federativa" varchar(3) DEFAULT '' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "entidad_federativa" DROP DEFAULT;
--
-- Add field factor_integracion to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "factor_integracion" numeric(7, 4) NULL;
--
-- Add field nombre_fiscal to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "nombre_fiscal" varchar(254) DEFAULT '' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "nombre_fiscal" DROP DEFAULT;
--
-- Add field regimen_fiscal to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "regimen_fiscal" varchar(3) DEFAULT '605' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "regimen_fiscal" DROP DEFAULT;
--
-- Add field riesgo_puesto to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "riesgo_puesto" varchar(1) DEFAULT '' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "riesgo_puesto" DROP DEFAULT;
--
-- Add field sdi_manual to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "sdi_manual" boolean DEFAULT false NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "sdi_manual" DROP DEFAULT;
--
-- Add field sindicalizado to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "sindicalizado" boolean DEFAULT false NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "sindicalizado" DROP DEFAULT;
--
-- Add field tipo_contrato to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "tipo_contrato" varchar(2) DEFAULT '01' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "tipo_contrato" DROP DEFAULT;
--
-- Add field tipo_jornada to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "tipo_jornada" varchar(2) DEFAULT '01' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "tipo_jornada" DROP DEFAULT;
--
-- Add field tipo_regimen to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "tipo_regimen" varchar(2) DEFAULT '02' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "tipo_regimen" DROP DEFAULT;
--
-- Add field zona_salario to empleado
--
ALTER TABLE "personal_empleado" ADD COLUMN "zona_salario" varchar(8) DEFAULT 'GENERAL' NOT NULL;
ALTER TABLE "personal_empleado" ALTER COLUMN "zona_salario" DROP DEFAULT;
--
-- Add field cerrado_en to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "cerrado_en" timestamp with time zone NULL;
--
-- Add field cerrado_por to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "cerrado_por_id" integer NULL CONSTRAINT "personal_periodonomina_cerrado_por_id_66ec0f46_fk_auth_user_id" REFERENCES "auth_user"("id") DEFERRABLE INITIALLY DEFERRED; SET CONSTRAINTS "personal_periodonomina_cerrado_por_id_66ec0f46_fk_auth_user_id" IMMEDIATE;
--
-- Add field empresa to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "empresa_id" bigint NULL CONSTRAINT "personal_periodonomina_empresa_id_d4fd626f_fk_empresas_id" REFERENCES "empresas"("id") DEFERRABLE INITIALLY DEFERRED; SET CONSTRAINTS "personal_periodonomina_empresa_id_d4fd626f_fk_empresas_id" IMMEDIATE;
--
-- Add field fecha_pago to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "fecha_pago" date NULL;
--
-- Add field modalidad_cierre to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "modalidad_cierre" varchar(8) DEFAULT '' NOT NULL;
ALTER TABLE "personal_periodonomina" ALTER COLUMN "modalidad_cierre" DROP DEFAULT;
--
-- Add field periodicidad to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "periodicidad" varchar(2) DEFAULT '04' NOT NULL;
ALTER TABLE "personal_periodonomina" ALTER COLUMN "periodicidad" DROP DEFAULT;
--
-- Add field revision to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "revision" smallint DEFAULT 0 NOT NULL CHECK ("revision" >= 0);
ALTER TABLE "personal_periodonomina" ALTER COLUMN "revision" DROP DEFAULT;
--
-- Add field tipo_nomina to periodonomina
--
ALTER TABLE "personal_periodonomina" ADD COLUMN "tipo_nomina" varchar(1) DEFAULT 'O' NOT NULL;
ALTER TABLE "personal_periodonomina" ALTER COLUMN "tipo_nomina" DROP DEFAULT;
--
-- Add field ajuste_neto to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "ajuste_neto" numeric(8, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "ajuste_neto" DROP DEFAULT;
--
-- Add field desglose_imss to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "desglose_imss" jsonb DEFAULT '{}'::jsonb NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "desglose_imss" DROP DEFAULT;
--
-- Add field dias_cotizados to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "dias_cotizados" numeric(6, 3) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "dias_cotizados" DROP DEFAULT;
--
-- Add field factor_integracion to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "factor_integracion" numeric(7, 4) NULL;
--
-- Add field imss_obrero to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "imss_obrero" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "imss_obrero" DROP DEFAULT;
--
-- Add field imss_patronal to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "imss_patronal" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "imss_patronal" DROP DEFAULT;
--
-- Add field infonavit_patronal to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "infonavit_patronal" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "infonavit_patronal" DROP DEFAULT;
--
-- Add field isr_retenido to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "isr_retenido" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "isr_retenido" DROP DEFAULT;
--
-- Add field isr_tarifa to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "isr_tarifa" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "isr_tarifa" DROP DEFAULT;
--
-- Add field neto to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "neto" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "neto" DROP DEFAULT;
--
-- Add field notas_fiscales to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "notas_fiscales" jsonb DEFAULT '[]'::jsonb NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "notas_fiscales" DROP DEFAULT;
--
-- Add field sbc to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "sbc" numeric(10, 2) NULL;
--
-- Add field sdi to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "sdi" numeric(10, 2) NULL;
--
-- Add field subsidio_causado to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "subsidio_causado" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "subsidio_causado" DROP DEFAULT;
--
-- Add field total_exento to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "total_exento" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "total_exento" DROP DEFAULT;
--
-- Add field total_gravado to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "total_gravado" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "total_gravado" DROP DEFAULT;
--
-- Add field total_otros_pagos to prenomina
--
ALTER TABLE "personal_prenomina" ADD COLUMN "total_otros_pagos" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenomina" ALTER COLUMN "total_otros_pagos" DROP DEFAULT;
--
-- Add field clave_concepto to prenominalinea
--
ALTER TABLE "personal_prenominalinea" ADD COLUMN "clave_concepto" varchar(30) DEFAULT '' NOT NULL;
ALTER TABLE "personal_prenominalinea" ALTER COLUMN "clave_concepto" DROP DEFAULT;
--
-- Add field importe_exento to prenominalinea
--
ALTER TABLE "personal_prenominalinea" ADD COLUMN "importe_exento" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenominalinea" ALTER COLUMN "importe_exento" DROP DEFAULT;
--
-- Add field importe_gravado to prenominalinea
--
ALTER TABLE "personal_prenominalinea" ADD COLUMN "importe_gravado" numeric(12, 2) DEFAULT 0 NOT NULL;
ALTER TABLE "personal_prenominalinea" ALTER COLUMN "importe_gravado" DROP DEFAULT;
--
-- Alter field estatus on periodonomina
--
ALTER TABLE "personal_periodonomina" ALTER COLUMN "estatus" TYPE varchar(16);
--
-- Alter field total_deducciones on prenomina
--
-- (no-op)
--
-- Alter field tipo on prenominalinea
--
-- (no-op)
--
-- Raw Python operation
--
-- THIS OPERATION CANNOT BE WRITTEN AS SQL
CREATE INDEX "personal_empleado_empresa_id_838d5cd7" ON "personal_empleado" ("empresa_id");
CREATE INDEX "personal_periodonomina_cerrado_por_id_66ec0f46" ON "personal_periodonomina" ("cerrado_por_id");
CREATE INDEX "personal_periodonomina_empresa_id_d4fd626f" ON "personal_periodonomina" ("empresa_id");
COMMIT;

-- ===== nomina_fiscal 0001_initial
BEGIN;
--
-- Create model ConceptoNomina
--
CREATE TABLE "conceptos_nomina" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "clave_interna" varchar(30) NOT NULL UNIQUE, "tipo" varchar(1) NOT NULL, "clave_sat" varchar(3) NOT NULL, "clave" varchar(15) NOT NULL, "nombre" varchar(100) NOT NULL, "exencion" varchar(20) NOT NULL, "contpaqi_numero" varchar(6) NOT NULL, "orden" smallint NOT NULL CHECK ("orden" >= 0));
--
-- Create model ParametroFiscal
--
CREATE TABLE "parametros_fiscales" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "vigente_desde" date NOT NULL UNIQUE, "uma_diaria" numeric(10, 2) NOT NULL, "salario_minimo_general" numeric(10, 2) NOT NULL, "salario_minimo_frontera" numeric(10, 2) NOT NULL, "subsidio_porcentaje_uma" numeric(6, 4) NOT NULL, "subsidio_tope_mensual" numeric(12, 2) NOT NULL, "dias_mes" numeric(5, 2) NOT NULL, "tope_sbc_umas" smallint NOT NULL CHECK ("tope_sbc_umas" >= 0), "fuente" varchar(300) NOT NULL);
--
-- Create model TramoCEAV
--
CREATE TABLE "tramos_ceav_patronal" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "ejercicio" smallint NOT NULL CHECK ("ejercicio" >= 0), "desde_umas" numeric(6, 2) NOT NULL, "hasta_umas" numeric(6, 2) NULL, "porcentaje" numeric(7, 4) NOT NULL, "solo_salario_minimo" boolean NOT NULL);
--
-- Create model ConfiguracionNomina
--
CREATE TABLE "configuracion_nomina" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "dias_aguinaldo" smallint NOT NULL CHECK ("dias_aguinaldo" >= 0), "prima_vacacional" numeric(5, 4) NOT NULL, "prima_riesgo_trabajo" numeric(8, 5) NOT NULL, "riesgo_puesto_default" varchar(1) NOT NULL, "entidad_federativa" varchar(3) NOT NULL, "modalidad_cierre_default" varchar(8) NOT NULL, "redondeo_neto" varchar(8) NOT NULL, "cuenta_dispersion_id" bigint NULL, "empresa_id" bigint NOT NULL UNIQUE);
--
-- Create model ConfiguracionTimbrado
--
CREATE TABLE "configuracion_timbrado" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "pac" varchar(12) NOT NULL, "ambiente" varchar(10) NOT NULL, "usuario_pac" varchar(120) NOT NULL, "variable_secreto_pac" varchar(60) NOT NULL, "csd_cer_ruta" varchar(255) NOT NULL, "csd_key_ruta" varchar(255) NOT NULL, "variable_password_csd" varchar(60) NOT NULL, "xslt_cadena_original" varchar(255) NOT NULL, "serie" varchar(10) NOT NULL, "folio_siguiente" integer NOT NULL CHECK ("folio_siguiente" >= 0), "empresa_id" bigint NOT NULL UNIQUE);
--
-- Create model TarifaISR
--
CREATE TABLE "tarifas_isr" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "ejercicio" smallint NOT NULL CHECK ("ejercicio" >= 0), "periodicidad" varchar(10) NOT NULL, "fuente" varchar(300) NOT NULL);
--
-- Create model TasaIMSS
--
CREATE TABLE "tasas_imss" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "vigente_desde" date NOT NULL, "rama" varchar(14) NOT NULL, "base" varchar(14) NOT NULL, "patron" numeric(7, 4) NULL, "obrero" numeric(7, 4) NOT NULL, "dias_por_ausentismo" boolean NOT NULL);
--
-- Create model AbonoPrestamo
--
CREATE TABLE "abonos_prestamo" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "importe" numeric(12, 2) NOT NULL, "saldo_anterior" numeric(12, 2) NOT NULL, "saldo_nuevo" numeric(12, 2) NOT NULL, "reversado" boolean NOT NULL, "creado_en" timestamp with time zone NOT NULL, "prenomina_id" bigint NOT NULL, "prestamo_id" bigint NOT NULL, CONSTRAINT "abono_prestamo_positivo" CHECK ("importe" > 0));
--
-- Create model ReciboNomina
--
CREATE TABLE "recibos_nomina" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "origen" varchar(20) NOT NULL, "estatus" varchar(10) NOT NULL, "serie" varchar(10) NOT NULL, "folio" varchar(20) NOT NULL, "uuid" uuid NULL, "fecha_timbrado" timestamp with time zone NULL, "no_certificado_sat" varchar(20) NOT NULL, "total" numeric(12, 2) NOT NULL, "xml_ruta" varchar(255) NOT NULL, "pdf_ruta" varchar(255) NOT NULL, "pac" varchar(12) NOT NULL, "simulado" boolean NOT NULL, "diferencia_neto" numeric(12, 2) NOT NULL, "error" text NOT NULL, "creado_en" timestamp with time zone NOT NULL, "actualizado_en" timestamp with time zone NOT NULL, "comprobante_id" bigint NULL, "empresa_id" bigint NOT NULL, "prenomina_id" bigint NOT NULL UNIQUE);
--
-- Create model TarifaISRRenglon
--
CREATE TABLE "tarifas_isr_renglones" ("id" bigint NOT NULL PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY, "limite_inferior" numeric(14, 2) NOT NULL, "limite_superior" numeric(14, 2) NULL, "cuota_fija" numeric(14, 2) NOT NULL, "porcentaje" numeric(6, 2) NOT NULL, "tarifa_id" bigint NOT NULL);
CREATE INDEX "conceptos_nomina_clave_interna_26bcfcac_like" ON "conceptos_nomina" ("clave_interna" varchar_pattern_ops);
ALTER TABLE "configuracion_nomina" ADD CONSTRAINT "configuracion_nomina_cuenta_dispersion_id_94dbd085_fk_cuentas_b" FOREIGN KEY ("cuenta_dispersion_id") REFERENCES "cuentas_bancarias" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "configuracion_nomina" ADD CONSTRAINT "configuracion_nomina_empresa_id_1d05b496_fk_empresas_id" FOREIGN KEY ("empresa_id") REFERENCES "empresas" ("id") DEFERRABLE INITIALLY DEFERRED;
CREATE INDEX "configuracion_nomina_cuenta_dispersion_id_94dbd085" ON "configuracion_nomina" ("cuenta_dispersion_id");
ALTER TABLE "configuracion_timbrado" ADD CONSTRAINT "configuracion_timbrado_empresa_id_b664f835_fk_empresas_id" FOREIGN KEY ("empresa_id") REFERENCES "empresas" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "tarifas_isr" ADD CONSTRAINT "tarifas_isr_ejercicio_periodicidad_1f9e0b2b_uniq" UNIQUE ("ejercicio", "periodicidad");
ALTER TABLE "tasas_imss" ADD CONSTRAINT "tasas_imss_vigente_desde_rama_d50bac75_uniq" UNIQUE ("vigente_desde", "rama");
ALTER TABLE "abonos_prestamo" ADD CONSTRAINT "abonos_prestamo_prenomina_id_6571871d_fk_personal_prenomina_id" FOREIGN KEY ("prenomina_id") REFERENCES "personal_prenomina" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "abonos_prestamo" ADD CONSTRAINT "abonos_prestamo_prestamo_id_86dc5332_fk_personal_prestamo_id" FOREIGN KEY ("prestamo_id") REFERENCES "personal_prestamo" ("id") DEFERRABLE INITIALLY DEFERRED;
CREATE INDEX "abonos_prestamo_prenomina_id_6571871d" ON "abonos_prestamo" ("prenomina_id");
CREATE INDEX "abonos_prestamo_prestamo_id_86dc5332" ON "abonos_prestamo" ("prestamo_id");
ALTER TABLE "recibos_nomina" ADD CONSTRAINT "recibos_nomina_comprobante_id_98042189_fk_comproban" FOREIGN KEY ("comprobante_id") REFERENCES "comprobantes_fiscales" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "recibos_nomina" ADD CONSTRAINT "recibos_nomina_empresa_id_8117efc2_fk_empresas_id" FOREIGN KEY ("empresa_id") REFERENCES "empresas" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "recibos_nomina" ADD CONSTRAINT "recibos_nomina_prenomina_id_a0b9ef27_fk_personal_prenomina_id" FOREIGN KEY ("prenomina_id") REFERENCES "personal_prenomina" ("id") DEFERRABLE INITIALLY DEFERRED;
CREATE UNIQUE INDEX "recibos_nomina_uuid_uq" ON "recibos_nomina" ("empresa_id", "uuid") WHERE "uuid" IS NOT NULL;
CREATE INDEX "recibos_nomina_comprobante_id_98042189" ON "recibos_nomina" ("comprobante_id");
CREATE INDEX "recibos_nomina_empresa_id_8117efc2" ON "recibos_nomina" ("empresa_id");
ALTER TABLE "tarifas_isr_renglones" ADD CONSTRAINT "tarifas_isr_renglones_tarifa_id_limite_inferior_fb3fc48a_uniq" UNIQUE ("tarifa_id", "limite_inferior");
ALTER TABLE "tarifas_isr_renglones" ADD CONSTRAINT "tarifas_isr_renglones_tarifa_id_cf1fcdeb_fk_tarifas_isr_id" FOREIGN KEY ("tarifa_id") REFERENCES "tarifas_isr" ("id") DEFERRABLE INITIALLY DEFERRED;
CREATE INDEX "tarifas_isr_renglones_tarifa_id_cf1fcdeb" ON "tarifas_isr_renglones" ("tarifa_id");
COMMIT;
