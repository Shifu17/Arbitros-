"""Firmas Ed25519 en Python puro (implementación de referencia del RFC 8032, sección 6).

Se usa para las licencias: la app solo trae la llave pública y verifica; la llave privada
vive únicamente en la computadora de quien emite las licencias. No es de tiempo constante,
lo cual no importa aquí (verificar no maneja secretos y firmar se hace en una computadora
de confianza). Va en Python puro para no agregar binarios que el Control de aplicaciones
de Windows pueda bloquear.
"""

import hashlib

_P = 2**255 - 19
_Q = 2**252 + 27742317777372353535851937790883648493


def _sha512(datos: bytes) -> bytes:
    return hashlib.sha512(datos).digest()


def _inv(x: int) -> int:
    return pow(x, _P - 2, _P)


_D = -121665 * _inv(121666) % _P
_RAIZ_M1 = pow(2, (_P - 1) // 4, _P)


def _sumar(a, b):
    aa, bb = (a[1] - a[0]) * (b[1] - b[0]) % _P, (a[1] + a[0]) * (b[1] + b[0]) % _P
    c, d = 2 * a[3] * b[3] * _D % _P, 2 * a[2] * b[2] % _P
    e, f, g, h = bb - aa, d - c, d + c, bb + aa
    return (e * f, g * h, f * g, e * h)


def _multiplicar(s: int, punto):
    r = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            r = _sumar(r, punto)
        punto = _sumar(punto, punto)
        s >>= 1
    return r


def _iguales(a, b) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _recuperar_x(y: int, signo: int) -> int | None:
    if y >= _P:
        return None
    x2 = (y * y - 1) * _inv(_D * y * y + 1) % _P
    if x2 == 0:
        return None if signo else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _RAIZ_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != signo:
        x = _P - x
    return x


_GY = 4 * _inv(5) % _P
_GX: int = _recuperar_x(_GY, 0)  # type: ignore[assignment]
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _comprimir(punto) -> bytes:
    zinv = _inv(punto[2])
    x, y = punto[0] * zinv % _P, punto[1] * zinv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _descomprimir(datos: bytes):
    if len(datos) != 32:
        return None
    y = int.from_bytes(datos, "little")
    signo = y >> 255
    y &= (1 << 255) - 1
    x = _recuperar_x(y, signo)
    return None if x is None else (x, y, 1, x * y % _P)


def _expandir(secreto: bytes) -> tuple[int, bytes]:
    if len(secreto) != 32:
        raise ValueError("La llave privada debe tener 32 bytes")
    h = _sha512(secreto)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def _modq(datos: bytes) -> int:
    return int.from_bytes(_sha512(datos), "little") % _Q


def llave_publica(secreto: bytes) -> bytes:
    a, _ = _expandir(secreto)
    return _comprimir(_multiplicar(a, _G))


def firmar(secreto: bytes, mensaje: bytes) -> bytes:
    a, prefijo = _expandir(secreto)
    publica = _comprimir(_multiplicar(a, _G))
    r = _modq(prefijo + mensaje)
    rs = _comprimir(_multiplicar(r, _G))
    s = (r + _modq(rs + publica + mensaje) * a) % _Q
    return rs + int.to_bytes(s, 32, "little")


def verificar(publica: bytes, mensaje: bytes, firma: bytes) -> bool:
    if len(publica) != 32 or len(firma) != 64:
        return False
    a = _descomprimir(publica)
    r = _descomprimir(firma[:32])
    if a is None or r is None:
        return False
    s = int.from_bytes(firma[32:], "little")
    if s >= _Q:
        return False
    h = _modq(firma[:32] + publica + mensaje)
    return _iguales(_multiplicar(s, _G), _sumar(r, _multiplicar(h, a)))
