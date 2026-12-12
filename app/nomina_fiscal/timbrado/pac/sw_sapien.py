"""SW Sapien (REST). Autenticación por token y timbrado del XML sellado (stamp v4).

Documentación: https://developers.sw.com.mx/ . Implementado contra la documentación pública y
sin probar contra su sandbox desde aquí: haga la primera prueba en ambiente PRUEBAS. El secreto
configurado es el token de API (o la contraseña si se usa usuario_pac).
"""
import json
import urllib.request
import uuid as uuidlib

from .base import ErrorTimbrado, ProveedorTimbrado, ResultadoTimbrado


class SWSapien(ProveedorTimbrado):
    clave = "SW_SAPIEN"
    URLS = {"PRUEBAS": "https://services.test.sw.com.mx", "PRODUCCION": "https://services.sw.com.mx"}

    def token(self):
        secreto = self.secreto()
        if not self.config.usuario_pac:
            return secreto
        req = urllib.request.Request(f"{self.url}/security/authenticate", method="POST",
                                     headers={"user": self.config.usuario_pac, "password": secreto})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["data"]["token"]

    def timbrar(self, xml_sellado):
        frontera = uuidlib.uuid4().hex
        cuerpo = (f"--{frontera}\r\nContent-Disposition: form-data; name=xml; filename=xml\r\n"
                  f"Content-Type: text/xml\r\n\r\n").encode() + xml_sellado + f"\r\n--{frontera}--\r\n".encode()
        req = urllib.request.Request(f"{self.url}/cfdi33/stamp/v4", data=cuerpo, method="POST", headers={
            "Authorization": f"bearer {self.token()}", "Content-Type": f"multipart/form-data; boundary={frontera}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                resp = json.load(r)
        except urllib.error.HTTPError as e:
            resp = json.loads(e.read() or b"{}")
        if resp.get("status") != "success":
            raise ErrorTimbrado(f"{resp.get('message', '')} {resp.get('messageDetail', '')}".strip() or "Error de SW")
        d = resp["data"]
        return ResultadoTimbrado(uuid=d["uuid"], xml=d["cfdi"].encode(), fecha_timbrado=d["fechaTimbrado"],
                                 no_certificado_sat=d.get("noCertificadoSAT", ""), sello_sat=d.get("selloSAT", ""))
