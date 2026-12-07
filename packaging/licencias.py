"""Herramienta del administrador para las licencias de cada colegio. Ver docs/licencias.md.

    .\\.venv\\Scripts\\python packaging\\licencias.py estado
    .\\.venv\\Scripts\\python packaging\\licencias.py renovar coahuila --hasta 2027-01-31 [--equipo XXXX-XXXX-XXXX-XXXX]
    .\\.venv\\Scripts\\python packaging\\licencias.py suspender coahuila [--mensaje "Comunícate al 844..."]
    .\\.venv\\Scripts\\python packaging\\licencias.py quitar-equipo coahuila XXXX-XXXX-XXXX-XXXX

Cada cambio firma una licencia nueva con la llave privada y la publica (GitHub CLI) en el
release `licencias` del repositorio de actualizaciones; las apps la descargan al abrirse.
Con --sin-publicar solo imprime el código, para mandarlo por WhatsApp a quien no tiene internet.

La llave privada y el registro viven en %USERPROFILE%\\.arbitros-licencias (fuera del
repositorio). RESPÁLDALA: sin ella no se pueden emitir licencias para las apps ya instaladas.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from arbitros.colegios import COLEGIOS, por_clave  # noqa: E402
from arbitros.config import REPO_ACTUALIZACIONES  # noqa: E402
from arbitros.services import ed25519  # noqa: E402
from arbitros.services.licencias import LLAVE_PUBLICA, TAG_RELEASE, firmar, leer_codigo, normalizar_equipo  # noqa: E402

CARPETA = Path(os.environ.get("ARBITROS_LLAVES_DIR") or Path.home() / ".arbitros-licencias")
LLAVE = CARPETA / "llave_privada.txt"
REGISTRO = CARPETA / "registro.json"


def leer_llave() -> bytes:
    if not LLAVE.exists():
        sys.exit(f"No existe la llave privada en {LLAVE}. Créala con:  licencias.py nueva-llave")
    secreto = bytes.fromhex(LLAVE.read_text(encoding="ascii").strip())
    if ed25519.llave_publica(secreto) != LLAVE_PUBLICA:
        sys.exit("La llave privada no corresponde a LLAVE_PUBLICA de src/arbitros/services/licencias.py.")
    return secreto


def leer_registro() -> dict:
    return json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}


def guardar_registro(registro: dict) -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    REGISTRO.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")


def colegio_valido(clave: str) -> str:
    c = por_clave(clave)
    opciones = ", ".join(x.clave for x in COLEGIOS if x.requiere_licencia)
    if c is None or not c.requiere_licencia:
        sys.exit(f"{clave} no usa licencia. Colegios con licencia: {opciones} "
                 "(se activa con requiere_licencia=True en src/arbitros/colegios.py)")
    return clave


def gh(*args: str, revisar: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=revisar)


def publicar(clave: str, codigo: str) -> None:
    repo = REPO_ACTUALIZACIONES
    if gh("release", "view", TAG_RELEASE, "--repo", repo, revisar=False).returncode != 0:
        # Pre-release: así /releases/latest (las actualizaciones) lo ignora
        gh("release", "create", TAG_RELEASE, "--repo", repo, "--prerelease", "--latest=false",
           "--title", "Licencias", "--notes", "Licencias de uso por colegio. No es una versión de la app.")
    with tempfile.TemporaryDirectory() as tmp:
        archivo = Path(tmp) / f"{clave}.lic"
        archivo.write_text(codigo, encoding="ascii")
        gh("release", "upload", TAG_RELEASE, str(archivo), "--repo", repo, "--clobber")
    print(f"Publicada en https://github.com/{repo}/releases/tag/{TAG_RELEASE}")


def emitir(clave: str, datos: dict, sin_publicar: bool) -> None:
    if not datos.get("equipos"):
        sys.exit("La licencia no tiene computadoras. Agrega una con --equipo XXXX-XXXX-XXXX-XXXX "
                 "(el código aparece en la app, en la pantalla de licencia).")
    if not datos.get("vence"):
        sys.exit("Falta la fecha de vencimiento: --hasta AAAA-MM-DD")
    contenido = {
        "colegio": clave,
        "equipos": sorted(datos["equipos"]),
        "vence": datos["vence"],
        "suspendida": bool(datos.get("suspendida")),
        "mensaje": datos.get("mensaje") or "",
        "emitida": datetime.now().isoformat(timespec="seconds"),
    }
    codigo = firmar(contenido, leer_llave())
    lic = leer_codigo(codigo)  # verificación con la llave pública de la app
    registro = leer_registro()
    registro[clave] = {k: v for k, v in contenido.items() if k != "colegio"}
    guardar_registro(registro)
    estado = "SUSPENDIDA" if lic.suspendida else f"vence {lic.vence.strftime('%d/%m/%Y')}"
    print(f"\nLicencia de {por_clave(clave).nombre}: {estado}; {len(lic.equipos)} computadora(s).")
    print(f"\nCódigo (por si hay que capturarlo a mano):\n\n{codigo}\n")
    if not sin_publicar:
        publicar(clave, codigo)


def cmd_nueva_llave(_args) -> None:
    if LLAVE.exists():
        sys.exit(f"Ya existe {LLAVE}. No la reemplaces: invalidaría todas las licencias.")
    CARPETA.mkdir(parents=True, exist_ok=True)
    secreto = secrets.token_bytes(32)
    LLAVE.write_text(secreto.hex(), encoding="ascii")
    print(f"Llave privada creada en {LLAVE} (respáldala en un lugar seguro).")
    print(f'Pon esto en src/arbitros/services/licencias.py:\nLLAVE_PUBLICA = bytes.fromhex("{ed25519.llave_publica(secreto).hex()}")')


def cmd_estado(_args) -> None:
    registro = leer_registro()
    hoy = date.today()
    for c in [x for x in COLEGIOS if x.requiere_licencia]:
        d = registro.get(c.clave)
        if not d:
            print(f"- {c.nombre} [{c.clave}]: sin licencia emitida")
            continue
        vence = date.fromisoformat(d["vence"])
        situacion = "SUSPENDIDA" if d.get("suspendida") else (
            f"VENCIDA desde {vence:%d/%m/%Y}" if vence < hoy else f"vence {vence:%d/%m/%Y} ({(vence - hoy).days} días)")
        print(f"- {c.nombre} [{c.clave}]: {situacion}; emitida {d['emitida']}")
        for e in d.get("equipos", []):
            print(f"    equipo {e}")
        if d.get("mensaje"):
            print(f"    mensaje: {d['mensaje']}")


def cmd_renovar(args) -> None:
    clave = colegio_valido(args.colegio)
    datos = leer_registro().get(clave, {})
    equipos = set(datos.get("equipos", []))
    for e in args.equipo or []:
        e = normalizar_equipo(e)
        if len(e) != 19:
            sys.exit(f"Código de equipo no válido: {e} (debe ser XXXX-XXXX-XXXX-XXXX)")
        equipos.add(e)
    datos["equipos"] = sorted(equipos)
    if args.hasta:
        datos["vence"] = date.fromisoformat(args.hasta).isoformat()
    datos["suspendida"] = False
    datos["mensaje"] = args.mensaje or ""
    emitir(clave, datos, args.sin_publicar)


def cmd_suspender(args) -> None:
    clave = colegio_valido(args.colegio)
    datos = leer_registro().get(clave)
    if not datos:
        sys.exit(f"{clave} no tiene licencia emitida.")
    datos["suspendida"] = True
    datos["mensaje"] = args.mensaje if args.mensaje is not None else "Comunícate con el administrador del sistema."
    emitir(clave, datos, args.sin_publicar)


def cmd_quitar_equipo(args) -> None:
    clave = colegio_valido(args.colegio)
    datos = leer_registro().get(clave)
    if not datos:
        sys.exit(f"{clave} no tiene licencia emitida.")
    e = normalizar_equipo(args.equipo)
    if e not in datos.get("equipos", []):
        sys.exit(f"{e} no está en la licencia de {clave}.")
    datos["equipos"] = [x for x in datos["equipos"] if x != e]
    emitir(clave, datos, args.sin_publicar)


def main() -> None:
    p = argparse.ArgumentParser(description="Licencias de Árbitros por colegio")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("nueva-llave", help="Crea la llave privada (solo una vez)").set_defaults(f=cmd_nueva_llave)
    sub.add_parser("estado", help="Muestra las licencias emitidas").set_defaults(f=cmd_estado)

    r = sub.add_parser("renovar", help="Emite/renueva (y reactiva) la licencia de un colegio")
    r.add_argument("colegio")
    r.add_argument("--hasta", help="Fecha de vencimiento AAAA-MM-DD")
    r.add_argument("--equipo", action="append", help="Código de equipo a autorizar (se puede repetir)")
    r.add_argument("--mensaje", help="Texto opcional que ve el colegio")
    r.add_argument("--sin-publicar", action="store_true")
    r.set_defaults(f=cmd_renovar)

    s = sub.add_parser("suspender", help="Bloquea el colegio en cuanto la app se abra con internet")
    s.add_argument("colegio")
    s.add_argument("--mensaje", help="Texto que ve el colegio en la pantalla de bloqueo")
    s.add_argument("--sin-publicar", action="store_true")
    s.set_defaults(f=cmd_suspender)

    q = sub.add_parser("quitar-equipo", help="Retira una computadora de la licencia")
    q.add_argument("colegio")
    q.add_argument("equipo")
    q.add_argument("--sin-publicar", action="store_true")
    q.set_defaults(f=cmd_quitar_equipo)

    args = p.parse_args()
    try:
        args.f(args)
    except subprocess.CalledProcessError as e:
        sys.exit(f"Falló GitHub CLI ({' '.join(e.cmd)}):\n{e.stderr}\n¿Hiciste gh auth login?")


if __name__ == "__main__":
    main()
