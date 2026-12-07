# Licencias por colegio (bloqueo por falta de pago)

Solo los colegios con `requiere_licencia=True` en `src/arbitros/colegios.py` la usan: hoy
**solo Coahuila (Árbitros Elite)**. Saltillo funciona sin licencia. La licencia es firmada, con
la lista de computadoras autorizadas y una fecha de vencimiento. La app instalada:

- muestra Coahuila solo en computadoras con su licencia (o que ya tenían sus datos, bloqueado);
- una computadora ligada a Coahuila no ve Saltillo (salvo que ya tenga datos propios de Saltillo);
- al abrirse con internet descarga la licencia más reciente (renovación o suspensión);
- sin internet sigue funcionando **hasta la fecha de vencimiento**;
- vencida, suspendida o con la computadora retirada: el colegio queda bloqueado. **No se borra
  nada**: al renovar todo vuelve tal cual.

La llave privada está en `%USERPROFILE%\.arbitros-licencias\llave_privada.txt`, junto con
`registro.json` (qué se emitió a quién). **Respáldala** (USB, nube privada). Si se pierde no se
pueden emitir licencias y habría que publicar una versión con una llave nueva. Nunca la subas
al repositorio ni la compartas.

Los comandos usan GitHub CLI (`gh auth login`) y publican en el release `licencias`
(pre-release) de `REPO_ACTUALIZACIONES`. Con `--sin-publicar` solo imprimen el código para
mandarlo por WhatsApp (se pega en la app → "Activar con este código").

## Alta de un colegio

1. El colegio abre la app; si no tiene licencia ve **"Activa tu licencia"** con el
   *código de esta computadora* (XXXX-XXXX-XXXX-XXXX). Te lo manda.
2. Emites su licencia:
   ```powershell
   .\.venv\Scripts\python packaging\licencias.py renovar coahuila --hasta 2027-01-31 --equipo XXXX-XXXX-XXXX-XXXX
   ```
3. El colegio presiona **"Buscar mi licencia en línea"** (o reinicia la app).

Otra computadora del mismo colegio: repite el paso 2 con su `--equipo` (se suman).

## Cada pago

```powershell
.\.venv\Scripts\python packaging\licencias.py renovar coahuila --hasta 2027-02-28
```

Conviene vencer cada mes (o cada periodo de pago): si no pagan, basta con no renovar.

## Bloquear ya

```powershell
.\.venv\Scripts\python packaging\licencias.py suspender coahuila --mensaje "Servicio suspendido por falta de pago. Tel. 844..."
```

Se aplica la próxima vez que la app se abra con internet (o en ese momento si está abierta al
arrancar). Una computadora que nunca se conecta sigue hasta su fecha de vencimiento. Para
reactivar: `renovar`.

## Otros

```powershell
.\.venv\Scripts\python packaging\licencias.py estado                      # lo emitido a cada colegio
.\.venv\Scripts\python packaging\licencias.py quitar-equipo coahuila XXXX-XXXX-XXXX-XXXX
```

- El código de equipo sale del identificador de Windows: cambia si se formatea la computadora
  (hay que darla de alta de nuevo).
- Atrasar el reloj no alarga la licencia (la app recuerda la fecha más alta que ha visto) y un
  código viejo no reemplaza a uno más nuevo.
- Sin periodo de gracia: al actualizar a la 0.12.0, una computadora de Coahuila sin licencia
  queda bloqueada y muestra su código de equipo.
- Una computadora **nueva** sin datos ni licencia de Coahuila ve solo Saltillo (la app no puede
  distinguirla de una de Saltillo). Para cerrar también eso habría que pedir licencia a Saltillo
  (`requiere_licencia=True`) y emitirle la suya.
- Las actualizaciones se instalan solas al abrir la app (sin "Más tarde") a partir de la 0.12.0.
  Las computadoras con una versión anterior tienen que aceptar esa actualización una vez.
- Desde el código fuente las licencias están desactivadas; para probarlas:
  `$env:ARBITROS_LICENCIAS="1"`.
- Es una app de Python empaquetada: alguien con conocimientos técnicos podría saltarse el
  bloqueo. Esto evita el uso sin pago por parte de usuarios normales.
