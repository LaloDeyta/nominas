import re

from django import forms
from django.contrib.auth.hashers import make_password

from .models import Ausencia, Empleado, PeriodoNomina, SolicitudHorasExtra
from .servicios import parametros as P
from .servicios.importacion import RE_CURP, RE_NSS, RE_RFC


class Fecha(forms.DateInput):
    input_type = "date"

    def __init__(self, **kw):
        super().__init__(format="%Y-%m-%d", **kw)


class EmpleadoForm(forms.ModelForm):
    pin_kiosco_nuevo = forms.CharField(label="PIN kiosco (4 a 6 dígitos)", required=False, max_length=6,
                                       widget=forms.PasswordInput(render_value=False))

    class Meta:
        model = Empleado
        fields = ["nombre", "apellidos", "fecha_nacimiento", "curp", "rfc", "nss", "telefono_whatsapp", "email",
                  "fecha_ingreso", "fecha_antiguedad", "departamento", "puesto", "sucursal", "modalidad",
                  "sitio_campo", "horario", "supervisor", "salario_diario", "sdi", "esquema_pago", "isr_tipo", "isr_valor",
                  "imss_cuota", "caja_ahorro_tipo", "caja_ahorro_valor", "contpaqi_codigo", "pin_reloj",
                  # Datos fiscales para timbrar (CFDI 4.0 + Nómina 1.2)
                  "empresa", "nombre_fiscal", "codigo_postal_fiscal", "regimen_fiscal", "tipo_contrato", "tipo_regimen",
                  "tipo_jornada", "sindicalizado", "riesgo_puesto", "entidad_federativa", "zona_salario",
                  "factor_integracion", "sdi_manual", "banco_sat", "cuenta_bancaria", "clabe"]
        widgets = {"fecha_nacimiento": Fecha(), "fecha_ingreso": Fecha(), "fecha_antiguedad": Fecha()}

    FISCALES = ("empresa", "nombre_fiscal", "codigo_postal_fiscal", "regimen_fiscal", "tipo_contrato", "tipo_regimen",
                "tipo_jornada", "sindicalizado", "riesgo_puesto", "entidad_federativa", "zona_salario", "esquema_pago",
                "factor_integracion", "sdi", "sdi_manual", "banco_sat", "cuenta_bancaria", "clabe", "caja_ahorro_tipo",
                "caja_ahorro_valor")
    CON_DEFAULT = ("regimen_fiscal", "tipo_contrato", "tipo_regimen", "tipo_jornada", "zona_salario")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["esquema_pago"].required = False
        for f in self.CON_DEFAULT:
            self.fields[f].required = False

    def clean(self):
        d = super().clean()
        for f in self.CON_DEFAULT:  # vacío = el valor por defecto del SAT (605, 01, 02, 01, zona general)
            if not d.get(f):
                d[f] = Empleado._meta.get_field(f).default
        return d

    def clean_esquema_pago(self):
        return self.cleaned_data.get("esquema_pago") or "QUINCENAL"

    def clean_curp(self):
        v = self.cleaned_data["curp"].upper().strip()
        if v and not RE_CURP.match(v):
            raise forms.ValidationError("Formato de CURP inválido")
        if v and Empleado.objects.filter(curp=v).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ya existe un empleado con esa CURP")
        return v

    def clean_rfc(self):
        v = self.cleaned_data["rfc"].upper().strip()
        if v and not RE_RFC.match(v):
            raise forms.ValidationError("Formato de RFC inválido")
        return v

    def clean_nss(self):
        v = re.sub(r"\D", "", self.cleaned_data["nss"])
        if v and not RE_NSS.match(v):
            raise forms.ValidationError("El NSS tiene 11 dígitos")
        return v

    def clean_pin_kiosco_nuevo(self):
        v = self.cleaned_data["pin_kiosco_nuevo"]
        if v and not re.fullmatch(r"\d{4,6}", v):
            raise forms.ValidationError("De 4 a 6 dígitos")
        return v

    def clean(self):
        d = super().clean()
        sal, ing = d.get("salario_diario"), d.get("fecha_ingreso")
        if sal is not None and ing and sal < P.salario_minimo(max(ing.year, 2026)):
            self.add_error("salario_diario", f"Menor al salario mínimo (${P.salario_minimo(max(ing.year, 2026))})")
        if d.get("modalidad") == "CAMPO" and not d.get("sitio_campo"):
            self.add_error("sitio_campo", "El personal de campo necesita un sitio asignado (geocerca)")
        return d

    def save(self, commit=True):
        emp = super().save(commit=False)
        if self.cleaned_data.get("pin_kiosco_nuevo"):
            emp.pin_kiosco = make_password(self.cleaned_data["pin_kiosco_nuevo"])
        if commit:
            emp.save()
        return emp


class ImportarForm(forms.Form):
    archivo = forms.FileField(label="Archivo .xlsx o .csv")

    def clean_archivo(self):
        f = self.cleaned_data["archivo"]
        if not f.name.lower().endswith((".xlsx", ".xlsm", ".csv", ".txt")):
            raise forms.ValidationError("Sube un archivo .xlsx o .csv")
        return f


class AusenciaForm(forms.ModelForm):
    class Meta:
        model = Ausencia
        fields = ["empleado", "tipo", "fecha_inicio", "fecha_fin", "motivo", "folio_incapacidad"]
        widgets = {"fecha_inicio": Fecha(), "fecha_fin": Fecha()}

    def clean(self):
        d = super().clean()
        if d.get("fecha_inicio") and d.get("fecha_fin") and d["fecha_fin"] < d["fecha_inicio"]:
            self.add_error("fecha_fin", "Debe ser posterior al inicio")
        if d.get("tipo") == "INC" and not d.get("folio_incapacidad"):
            self.add_error("folio_incapacidad", "La incapacidad requiere folio del IMSS")
        return d


class HorasExtraForm(forms.ModelForm):
    class Meta:
        model = SolicitudHorasExtra
        fields = ["empleado", "fecha", "horas_solicitadas", "motivo"]
        widgets = {"fecha": Fecha()}


class PeriodoForm(forms.ModelForm):
    class Meta:
        model = PeriodoNomina
        fields = ["ejercicio", "numero", "fecha_inicio", "fecha_fin", "periodicidad", "fecha_pago", "empresa"]
        widgets = {"fecha_inicio": Fecha(), "fecha_fin": Fecha(), "fecha_pago": Fecha()}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["periodicidad"].required = False

    def clean_periodicidad(self):
        return self.cleaned_data.get("periodicidad") or "04"

    def clean(self):
        d = super().clean()
        # "tipo" no está en el formulario, así que Django no revisa solo la llave única (ejercicio, número, tipo)
        if d.get("ejercicio") and d.get("numero") and PeriodoNomina.objects.filter(
                ejercicio=d["ejercicio"], numero=d["numero"], tipo=self.instance.tipo).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(f"Ya existe el periodo {d['numero']:02d} de {d['ejercicio']}")
        if d.get("fecha_inicio") and d.get("fecha_fin") and d["fecha_fin"] < d["fecha_inicio"]:
            self.add_error("fecha_fin", "Debe ser posterior al inicio")
        return d


class RelojArchivoForm(forms.Form):
    archivo = forms.FileField(label="Archivo attlog.dat del reloj (USB)")
