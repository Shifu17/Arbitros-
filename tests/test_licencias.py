import io
import urllib.error
from datetime import date, datetime, timedelta

import pytest

from arbitros import colegios
from arbitros.services import ed25519
from arbitros.services.errores import ErrorValidacion
from arbitros.services.licencias import (
    ACTIVA, LIBRE, OTRO_EQUIPO, POR_VENCER, SIN_LICENCIA, SUSPENDIDA, VENCIDA,
    LLAVE_PUBLICA, LicenciaService, firmar, leer_codigo, normalizar_equipo,
)

SECRETO = bytes(range(32))
LLAVE = ed25519.llave_publica(SECRETO)
EQUIPO = "AAAA-BBBB-CCCC-DDDD"
OTRO = "ZZZZ-YYYY-XXXX-WWWW"
HOY = date(2027, 3, 10)


def codigo(colegio="coahuila", equipos=(EQUIPO,), vence=date(2027, 4, 30), emitida=datetime(2027, 3, 1, 12),
           suspendida=False, mensaje="", secreto=SECRETO) -> str:
    return firmar({"colegio": colegio, "equipos": list(equipos), "vence": vence.isoformat(),
                   "emitida": emitida.isoformat(), "suspendida": suspendida, "mensaje": mensaje}, secreto)


class Reloj:
    def __init__(self, hoy):
        self.valor = hoy

    def __call__(self):
        return self.valor


def servicio(tmp_path, hoy=HOY, equipo=EQUIPO, abrir=None) -> LicenciaService:
    return LicenciaService(tmp_path, "dueño/repo", equipo=equipo, activas=True, llave=LLAVE,
                           abrir=abrir or (lambda *a, **k: (_ for _ in ()).throw(OSError("sin red"))),
                           hoy=hoy if callable(hoy) else Reloj(hoy))


def test_ed25519_vector_rfc8032():
    secreto = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    publica = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    firma = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    assert ed25519.llave_publica(secreto) == publica
    assert ed25519.firmar(secreto, b"") == firma
    assert ed25519.verificar(publica, b"", firma)
    assert not ed25519.verificar(publica, b"x", firma)


def test_codigo_firmado_y_alterado():
    lic = leer_codigo(codigo(), LLAVE)
    assert lic.colegio == "coahuila" and lic.vence == date(2027, 4, 30) and lic.autoriza(EQUIPO.lower())
    prefijo, cuerpo, firma = codigo().split(".")
    alterado = ".".join([prefijo, cuerpo[:-2] + ("A" if cuerpo[-2] != "A" else "B") + cuerpo[-1], firma])
    for malo in (alterado, "basura", "", codigo(secreto=bytes(32))):
        with pytest.raises(ErrorValidacion):
            leer_codigo(malo, LLAVE)
    # Con la llave real de la app, una licencia firmada con otra llave no sirve
    with pytest.raises(ErrorValidacion):
        leer_codigo(codigo(), LLAVE_PUBLICA)


def test_estados(tmp_path):
    s = servicio(tmp_path)
    sal = colegios.COAHUILA
    assert s.estado(sal).estado == SIN_LICENCIA
    s.instalar(codigo())
    e = s.estado(sal)
    assert e.estado == ACTIVA and e.permitido and e.dias_restantes == 51
    assert s.estado(colegios.SALTILLO).estado == LIBRE
    assert s.colegios_visibles() == [sal]  # el otro colegio no aparece

    s.instalar(codigo(vence=HOY + timedelta(days=3), emitida=datetime(2027, 3, 2)))
    assert s.estado(sal).estado == POR_VENCER and s.estado(sal).permitido
    s.instalar(codigo(vence=HOY - timedelta(days=1), emitida=datetime(2027, 3, 3)))
    assert s.estado(sal).estado == VENCIDA and not s.estado(sal).permitido
    s.instalar(codigo(suspendida=True, mensaje="Pago pendiente", emitida=datetime(2027, 3, 4)))
    e = s.estado(sal)
    assert e.estado == SUSPENDIDA and "Pago pendiente" in e.explicacion(sal)
    assert s.colegios_visibles() == [sal]  # visible, para que vean el motivo


def test_instalar_valida_equipo_y_antiguedad(tmp_path):
    s = servicio(tmp_path)
    with pytest.raises(ErrorValidacion, match="no incluye esta computadora"):
        s.instalar(codigo(equipos=(OTRO,)))
    s.instalar(codigo(emitida=datetime(2027, 3, 5)))
    with pytest.raises(ErrorValidacion, match="más viejo"):
        s.instalar(codigo(emitida=datetime(2027, 3, 1), vence=date(2030, 1, 1)))


def test_atrasar_el_reloj_no_revive_la_licencia(tmp_path):
    reloj = Reloj(HOY)
    s = servicio(tmp_path, hoy=reloj)
    s.instalar(codigo(vence=HOY))
    assert s.estado(colegios.COAHUILA).permitido
    reloj.valor = HOY + timedelta(days=1)
    assert s.estado(colegios.COAHUILA).estado == VENCIDA
    reloj.valor = HOY - timedelta(days=30)
    assert s.estado(colegios.COAHUILA).estado == VENCIDA
    # Tampoco antes de la fecha en que se emitió
    s2 = servicio(tmp_path / "otra", hoy=date(2020, 1, 1))
    (tmp_path / "otra").mkdir()
    s2.instalar(codigo(vence=date(2027, 3, 2), emitida=datetime(2027, 3, 3)))
    assert s2.estado(colegios.COAHUILA).estado == VENCIDA


def crear_datos(base, usuarios=1):
    """Base de un colegio ya usado (con usuarios)."""
    import sqlite3

    base.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(base / "arbitros.db")
    con.execute("CREATE TABLE usuarios (id INTEGER PRIMARY KEY)")
    con.executemany("INSERT INTO usuarios DEFAULT VALUES", [()] * usuarios)
    con.commit()
    con.close()


def test_solo_coahuila_requiere_licencia(tmp_path):
    s = servicio(tmp_path)
    assert s.estado(colegios.SALTILLO).estado == LIBRE
    assert s.estado(colegios.COAHUILA).estado == SIN_LICENCIA
    # Computadora nueva: solo ve el colegio que no pide licencia
    assert s.colegios_visibles() == [colegios.SALTILLO]
    with pytest.raises(ErrorValidacion):
        s.instalar(codigo("saltillo"))


def test_computadora_de_coahuila_no_ve_saltillo(tmp_path):
    s = servicio(tmp_path)
    crear_datos(tmp_path, usuarios=0)  # base vacía (alguien solo abrió el colegio): no cuenta
    assert s.colegios_visibles() == [colegios.SALTILLO]
    (tmp_path / "arbitros.db").unlink()
    crear_datos(tmp_path)  # Coahuila ya usado aquí, sin licencia: aparece bloqueado y Saltillo se oculta
    assert s.colegios_visibles() == [colegios.COAHUILA]
    assert not s.estado(colegios.COAHUILA).permitido
    # Si esta computadora también tiene datos propios de Saltillo, los sigue viendo
    crear_datos(tmp_path / "colegios" / "saltillo")
    assert s.colegios_visibles() == [colegios.COAHUILA, colegios.SALTILLO]


def test_con_licencia_de_coahuila_no_ve_saltillo(tmp_path):
    s = servicio(tmp_path)
    s.instalar(codigo())
    assert s.colegios_visibles() == [colegios.COAHUILA]


def test_desactivadas_todo_permitido(tmp_path):
    s = LicenciaService(tmp_path, "dueño/repo", equipo=EQUIPO, activas=False, llave=LLAVE)
    assert s.estado(colegios.COAHUILA).estado == LIBRE
    assert s.colegios_visibles() == list(colegios.COLEGIOS)


class Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def red(publicadas: dict[str, str | None]):
    """Simula GitHub: clave -> código publicado (None = 404). Claves ausentes = sin conexión."""
    pedidas = []

    def abrir(peticion, timeout=None):
        url = peticion.full_url
        pedidas.append(url)
        assert url.startswith("https://github.com/dueño/repo/releases/download/licencias/")
        clave = url.rsplit("/", 1)[1].removesuffix(".lic")
        if clave not in publicadas:
            raise urllib.error.URLError("sin red")
        if publicadas[clave] is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return Respuesta(publicadas[clave].encode())

    abrir.pedidas = pedidas
    return abrir


def test_actualizar_en_linea(tmp_path):
    # Primera vez: toma la licencia de su colegio e ignora la del otro (no incluye esta computadora)
    s = servicio(tmp_path, abrir=red({"coahuila": codigo(equipos=(OTRO,))}))
    assert s.actualizar_en_linea() == []  # licencia de otras computadoras: no se guarda
    s._abrir = red({"coahuila": codigo()})
    assert s.actualizar_en_linea() == ["coahuila"]
    assert set(s.guardadas()) == {"coahuila"}
    # Sin cambios: nada que guardar
    assert s.actualizar_en_linea() == []

    # Suspensión publicada después
    s._abrir = red({"coahuila": codigo(suspendida=True, emitida=datetime(2027, 3, 5))})
    assert s.actualizar_en_linea() == ["coahuila"]
    assert s.estado(colegios.COAHUILA).estado == SUSPENDIDA

    # Una licencia publicada más vieja no reemplaza a la guardada
    s._abrir = red({"coahuila": codigo(emitida=datetime(2027, 3, 4))})
    assert s.actualizar_en_linea() == []

    # Se retira esta computadora de la licencia: queda bloqueada
    s._abrir = red({"coahuila": codigo(equipos=(OTRO,), emitida=datetime(2027, 3, 6))})
    assert s.actualizar_en_linea() == ["coahuila"]
    assert s.estado(colegios.COAHUILA).estado == OTRO_EQUIPO

    # Renovación
    s._abrir = red({"coahuila": codigo(emitida=datetime(2027, 3, 7), vence=date(2027, 6, 30))})
    assert s.actualizar_en_linea() == ["coahuila"]
    assert s.estado(colegios.COAHUILA).estado == ACTIVA


def test_actualizar_sin_conexion(tmp_path):
    s = servicio(tmp_path, abrir=red({}))
    with pytest.raises(OSError):
        s.actualizar_en_linea()
    s._abrir = red({"coahuila": codigo()})
    assert s.actualizar_en_linea() == ["coahuila"]
    assert len(s._abrir.pedidas) == 1  # Saltillo no usa licencia: no se consulta


def test_licencia_de_otro_colegio_publicada_con_otro_nombre(tmp_path):
    # Un archivo coahuila.lic que en realidad es de otro colegio no se acepta
    s = servicio(tmp_path, abrir=red({"coahuila": codigo("saltillo")}))
    assert s.actualizar_en_linea() == []


def test_normalizar_equipo():
    assert normalizar_equipo(" aaaabbbb cccc-dddd ") == EQUIPO
