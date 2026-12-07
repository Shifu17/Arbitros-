"""Licencias por colegio: quién puede usar la app y hasta cuándo.

Los colegios con `requiere_licencia` (hoy solo Coahuila / Árbitros Elite) tienen una licencia firmada (Ed25519) con la lista de computadoras autorizadas
("códigos de equipo"), la fecha de vencimiento y si está suspendida. La app solo trae la
llave pública (`LLAVE_PUBLICA`): nadie puede crear o alargar una licencia sin la llave
privada, que vive en la computadora del administrador (`packaging/licencias.py`).

- Un colegio con licencia solo aparece en las computadoras autorizadas. Una computadora
  ligada a él (con su licencia o con sus datos) no muestra los colegios sin licencia, salvo
  que ya tenga datos propios de ese otro colegio: así no se "brinca" al otro programa.
- Al abrir la app (con internet) se descarga la licencia más reciente de cada colegio desde
  el release `licencias` del repositorio de actualizaciones; renovar es publicar una nueva.
  Sin internet la app sigue funcionando hasta la fecha de vencimiento.
- Vencida, suspendida o retirada esta computadora: el colegio queda bloqueado (no se puede
  iniciar sesión). Los datos no se tocan: vuelven a estar disponibles al renovar.
- Una licencia solo reemplaza a otra más reciente (`emitida`), y la fecha que se toma como
  "hoy" nunca retrocede, para que atrasar el reloj o reinstalar un código viejo no sirva.

Solo aplica en la app instalada (o con ARBITROS_LICENCIAS=1); desde el código fuente todo
está permitido.
"""

import base64
import binascii
import hashlib
import json
import logging
import os
import sqlite3
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

from arbitros.colegios import COLEGIOS, Colegio
from arbitros.config import es_instalada
from arbitros.services import ed25519
from arbitros.services.errores import ErrorValidacion

log = logging.getLogger(__name__)

# Llave pública con la que se verifican las licencias (la privada la tiene solo el administrador)
LLAVE_PUBLICA = bytes.fromhex("d01553e35f999b616f620ccc79ee183b0f4e38970bfa17301c719dc3616e5c70")
PREFIJO = "ARB1"
ARCHIVO_ESTADO = "licencia.json"
TAG_RELEASE = "licencias"
URL_LICENCIA = "https://github.com/{repo}/releases/download/" + TAG_RELEASE + "/{clave}.lic"
HOSTS_PERMITIDOS = {"github.com"}
DIAS_AVISO = 7

ACTIVA = "activa"
POR_VENCER = "por_vencer"
LIBRE = "libre"  # colegio sin licencia obligatoria, o licencias desactivadas (código fuente)
VENCIDA = "vencida"
SUSPENDIDA = "suspendida"
OTRO_EQUIPO = "otro_equipo"
SIN_LICENCIA = "sin_licencia"
PERMITIDOS = {ACTIVA, POR_VENCER, LIBRE}


def licencias_activas() -> bool:
    return es_instalada() or os.environ.get("ARBITROS_LICENCIAS") == "1"


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).decode("ascii").rstrip("=")


def _desde_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def normalizar_equipo(codigo: str) -> str:
    limpio = "".join(c for c in codigo.upper() if c.isalnum())
    return "-".join(limpio[i:i + 4] for i in range(0, len(limpio), 4))


def codigo_equipo() -> str:
    """Identificador de esta computadora (derivado del MachineGuid de Windows)."""
    base = None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            base = str(winreg.QueryValueEx(k, "MachineGuid")[0])
    except OSError:
        log.warning("No se pudo leer el MachineGuid; se usa la dirección MAC")
    except ImportError:
        pass
    if not base:
        base = f"mac:{uuid.getnode():012x}"
    resumen = hashlib.sha256(f"arbitros-equipo:{base}".encode()).digest()
    return normalizar_equipo(base64.b32encode(resumen[:10]).decode("ascii"))


@dataclass(frozen=True)
class Licencia:
    colegio: str
    equipos: tuple[str, ...]
    vence: date
    emitida: datetime
    suspendida: bool
    mensaje: str
    codigo: str

    def autoriza(self, equipo: str) -> bool:
        return normalizar_equipo(equipo) in self.equipos


def firmar(datos: dict, secreto: bytes) -> str:
    """Crea el código de licencia (lo usa la herramienta del administrador)."""
    cuerpo = json.dumps(datos, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"{PREFIJO}.{_b64(cuerpo)}.{_b64(ed25519.firmar(secreto, cuerpo))}"


def leer_codigo(codigo: str, llave: bytes = LLAVE_PUBLICA) -> Licencia:
    """Valida la firma del código y devuelve la licencia. Lanza ErrorValidacion si no es válido."""
    codigo = "".join(codigo.split())
    invalido = ErrorValidacion("El código de licencia no es válido. Cópialo completo, tal como te lo enviaron.",
                               {"codigo": "Código no válido"})
    partes = codigo.split(".")
    if len(partes) != 3 or partes[0] != PREFIJO:
        raise invalido
    try:
        cuerpo, firma = _desde_b64(partes[1]), _desde_b64(partes[2])
    except (binascii.Error, ValueError):
        raise invalido from None
    if not ed25519.verificar(llave, cuerpo, firma):
        raise invalido
    try:
        d = json.loads(cuerpo.decode("utf-8"))
        return Licencia(
            colegio=str(d["colegio"]),
            equipos=tuple(normalizar_equipo(e) for e in d.get("equipos", [])),
            vence=date.fromisoformat(d["vence"]),
            emitida=datetime.fromisoformat(d["emitida"]),
            suspendida=bool(d.get("suspendida", False)),
            mensaje=str(d.get("mensaje") or ""),
            codigo=codigo,
        )
    except (KeyError, TypeError, ValueError):
        raise invalido from None


@dataclass(frozen=True)
class EstadoLicencia:
    estado: str
    licencia: Licencia | None = None
    dias_restantes: int | None = None

    @property
    def permitido(self) -> bool:
        return self.estado in PERMITIDOS

    @property
    def visible(self) -> bool:
        return self.estado != SIN_LICENCIA

    def explicacion(self, colegio: Colegio) -> str:
        extra = f" {self.licencia.mensaje}" if self.licencia and self.licencia.mensaje else ""
        if self.estado == VENCIDA:
            assert self.licencia is not None
            return (f"La licencia de {colegio.nombre} venció el "
                    f"{self.licencia.vence.strftime('%d/%m/%Y')}.{extra}")
        if self.estado == SUSPENDIDA:
            return f"El acceso a {colegio.nombre} está suspendido.{extra}"
        if self.estado == OTRO_EQUIPO:
            return f"Esta computadora ya no está autorizada para {colegio.nombre}.{extra}"
        if self.estado == SIN_LICENCIA:
            return f"Esta computadora no tiene licencia para {colegio.nombre}."
        if self.estado == POR_VENCER:
            dias = self.dias_restantes
            cuando = "hoy" if dias == 0 else "mañana" if dias == 1 else f"en {dias} días"
            return f"La licencia de {colegio.nombre} vence {cuando}.{extra}"
        return ""


class LicenciaService:
    def __init__(self, raiz: Path, repo: str, equipo: str | None = None, activas: bool | None = None,
                 llave: bytes = LLAVE_PUBLICA, abrir=urllib.request.urlopen, hoy=date.today):
        self.raiz = raiz
        self.repo = repo
        self.equipo = normalizar_equipo(equipo) if equipo else codigo_equipo()
        self.activas = licencias_activas() if activas is None else activas
        self.llave = llave
        self._abrir = abrir  # inyectables en pruebas
        self._hoy = hoy

    # --- Estado guardado ---------------------------------------------------

    @property
    def _archivo(self) -> Path:
        return self.raiz / ARCHIVO_ESTADO

    def _leer(self) -> dict:
        try:
            datos = json.loads(self._archivo.read_text(encoding="utf-8"))
            return datos if isinstance(datos, dict) else {}
        except (OSError, ValueError):
            return {}

    def _escribir(self, datos: dict) -> None:
        temporal = self._archivo.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(self._archivo)

    def guardadas(self) -> dict[str, Licencia]:
        resultado = {}
        for clave, codigo in (self._leer().get("licencias") or {}).items():
            try:
                lic = leer_codigo(codigo, self.llave)
            except ErrorValidacion:
                log.warning("Licencia guardada inválida para %s", clave)
                continue
            if lic.colegio == clave:
                resultado[clave] = lic
        return resultado

    def hoy(self) -> date:
        """Fecha de hoy que nunca retrocede (por si se atrasa el reloj de la computadora)."""
        datos = self._leer()
        hoy = self._hoy()
        try:
            ultima = date.fromisoformat(datos.get("ultima_fecha", ""))
        except ValueError:
            ultima = None
        if ultima and ultima > hoy:
            return ultima
        if ultima != hoy and self._archivo.parent.exists():
            datos["ultima_fecha"] = hoy.isoformat()
            try:
                self._escribir(datos)
            except OSError:
                log.exception("No se pudo guardar la fecha de licencias")
        return hoy

    # --- Consultas -----------------------------------------------------------

    def estado(self, colegio: Colegio, guardadas: dict[str, Licencia] | None = None) -> EstadoLicencia:
        if not self.activas or not colegio.requiere_licencia:
            return EstadoLicencia(LIBRE)
        guardadas = self.guardadas() if guardadas is None else guardadas
        lic = guardadas.get(colegio.clave)
        if lic is None:
            return EstadoLicencia(SIN_LICENCIA)
        hoy = max(self.hoy(), lic.emitida.date())
        if not lic.autoriza(self.equipo):
            return EstadoLicencia(OTRO_EQUIPO, lic)
        if lic.suspendida:
            return EstadoLicencia(SUSPENDIDA, lic)
        dias = (lic.vence - hoy).days
        if dias < 0:
            return EstadoLicencia(VENCIDA, lic, dias)
        return EstadoLicencia(POR_VENCER if dias < DIAS_AVISO else ACTIVA, lic, dias)

    def colegios_visibles(self) -> list[Colegio]:
        if not self.activas:
            return list(COLEGIOS)
        guardadas = self.guardadas()
        con_licencia = [c for c in COLEGIOS if c.requiere_licencia]
        ligada = any(c.clave in guardadas or self._tiene_datos(c) for c in con_licencia)
        visibles = []
        for c in COLEGIOS:
            if c.requiere_licencia:
                if self.estado(c, guardadas).visible or self._tiene_datos(c):
                    visibles.append(c)  # con datos pero sin licencia: aparece bloqueado
            elif not ligada or self._tiene_datos(c):
                visibles.append(c)
        return visibles

    def _tiene_datos(self, colegio: Colegio) -> bool:
        """El colegio ya se usó en esta computadora (su base tiene al menos un usuario)."""
        base = self.raiz / "colegios" / colegio.carpeta if colegio.carpeta else self.raiz
        archivo = base / "arbitros.db"
        if not archivo.exists():
            return False
        try:
            con = sqlite3.connect(f"{archivo.as_uri()}?mode=ro", uri=True)
            try:
                return con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] > 0
            finally:
                con.close()
        except sqlite3.Error:
            return False

    # --- Instalar / descargar --------------------------------------------------

    def instalar(self, codigo: str) -> Licencia:
        """Guarda una licencia escrita a mano. Debe ser para esta computadora y no más vieja que la actual."""
        lic = leer_codigo(codigo, self.llave)
        if not any(c.clave == lic.colegio and c.requiere_licencia for c in COLEGIOS):
            raise ErrorValidacion("La licencia es de un colegio que esta versión de la app no conoce. Actualiza la app.")
        if not lic.autoriza(self.equipo):
            raise ErrorValidacion(f"Esta licencia no incluye esta computadora (código de equipo {self.equipo}).",
                                  {"codigo": "No es para esta computadora"})
        actual = self.guardadas().get(lic.colegio)
        if actual and lic.emitida < actual.emitida:
            raise ErrorValidacion("Ese código es más viejo que la licencia que ya tienes.",
                                  {"codigo": "Código anterior al actual"})
        self._guardar(lic)
        return lic

    def _guardar(self, lic: Licencia) -> None:
        datos = self._leer()
        datos.setdefault("licencias", {})[lic.colegio] = lic.codigo
        self._escribir(datos)
        log.info("Licencia de %s guardada (vence %s, suspendida=%s)", lic.colegio, lic.vence, lic.suspendida)

    def descargar(self, clave: str, timeout: float = 8) -> Licencia | None:
        """Licencia publicada de un colegio, o None si no hay. Lanza OSError si no hay conexión."""
        url = URL_LICENCIA.format(repo=self.repo, clave=clave)
        if urlparse(url).hostname not in HOSTS_PERMITIDOS:
            raise OSError(f"Dirección no permitida: {url}")
        try:
            with self._abrir(urllib.request.Request(url, headers={"User-Agent": "Arbitros-licencias"}),
                             timeout=timeout) as r:
                texto = r.read(64 * 1024).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        try:
            lic = leer_codigo(texto, self.llave)
        except ErrorValidacion:
            log.warning("Licencia publicada inválida para %s", clave)
            return None
        return lic if lic.colegio == clave else None

    def actualizar_en_linea(self) -> list[str]:
        """Descarga las licencias publicadas y guarda las que son nuevas para esta computadora.

        Devuelve las claves de los colegios cuya licencia cambió. Lanza OSError si no hubo
        conexión con ningún colegio.
        """
        if not self.activas:
            return []
        guardadas = self.guardadas()
        cambios, errores = [], 0
        con_licencia = [c for c in COLEGIOS if c.requiere_licencia]
        for colegio in con_licencia:
            try:
                lic = self.descargar(colegio.clave)
            except OSError as e:
                log.info("No se pudo descargar la licencia de %s: %s", colegio.clave, e)
                errores += 1
                continue
            if lic is None:
                continue
            actual = guardadas.get(colegio.clave)
            if actual is None and not lic.autoriza(self.equipo):
                continue  # licencia de otro colegio: no se guarda ni se muestra
            if actual is not None and lic.emitida <= actual.emitida:
                continue
            self._guardar(lic)
            cambios.append(colegio.clave)
        if con_licencia and errores == len(con_licencia):
            raise OSError("Sin conexión")
        return cambios
