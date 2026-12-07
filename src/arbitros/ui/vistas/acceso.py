"""Pantallas previas a la sesión: elegir colegio, configuración inicial, login y recuperación."""

import flet as ft

from arbitros.ui import filtros

from arbitros import __version__
from arbitros.colegios import COLEGIOS, Colegio
from arbitros.config import APP_NOMBRE
from arbitros.ui import tema
from arbitros.services.errores import ErrorAutenticacion, ErrorValidacion
from arbitros.services.licencias import EstadoLicencia
from arbitros.ui.comunes import ANCHO_DIALOGO, avisar, campo_password, mostrar_errores

ANCHO_TARJETA = 420
# Gris un poco más claro que el fondo de cada colegio, para que sus tarjetas resalten
FONDO_COLEGIOS = "#2A2A2A"


def _marco(titulo: str, subtitulo: str, controles: list[ft.Control], app=None) -> ft.Control:
    """Tarjeta centrada con el logo de la app."""
    cabecera = [
        ft.Text(titulo, size=22, weight=ft.FontWeight.BOLD),
        ft.Text(subtitulo, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.CENTER),
    ]
    tarjeta = ft.Card(
        ft.Container(
            ft.Column(
                [*cabecera, ft.Container(height=8), *controles],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
                tight=True,
            ),
            padding=32,
            width=ANCHO_TARJETA,
        ),
        elevation=4,
    )
    m = tema.marca()
    marca = [
        tema.logo(120),
        ft.Text(m.nombre.upper(), size=20, weight=ft.FontWeight.BOLD, color="#FFFFFF",
                text_align=ft.TextAlign.CENTER),
        tema.franja(4, 160),
        ft.Container(height=8),
    ]
    pie = [ft.Text(f"{APP_NOMBRE} · versión {__version__}", size=12, color=tema.TEXTO_MENU)]
    if app is not None:
        pie.insert(0, ft.TextButton("Cambiar de colegio", icon=ft.Icons.SWAP_HORIZ,
                                    style=ft.ButtonStyle(color=m.acento), on_click=lambda _: app.ir_a_colegios()))
    return ft.Container(
        ft.Column(
            [*marca, tarjeta, *pie],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            tight=True,
            scroll=ft.ScrollMode.AUTO,
        ),
        alignment=ft.Alignment.CENTER,
        expand=True,
        padding=24,
        bgcolor=m.fondo,
    )


def _fondo_general(controles: list[ft.Control]) -> ft.Control:
    """Pantalla con la marca general de la app (sin colegio elegido)."""
    return ft.Container(
        ft.Column(
            [*controles, ft.Container(height=12),
             ft.Text(f"{APP_NOMBRE} · versión {__version__}", size=12, color=tema.TEXTO_MENU)],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            tight=True,
            scroll=ft.ScrollMode.AUTO,
        ),
        alignment=ft.Alignment.CENTER,
        expand=True,
        padding=24,
        bgcolor=FONDO_COLEGIOS,
    )


def pantalla_licencia(app, colegio: Colegio | None = None, estado: EstadoLicencia | None = None) -> ft.Control:
    """Activar una licencia, o explicar por qué un colegio está bloqueado (vencida, suspendida...)."""
    lic = app.licencias
    bloqueado = colegio is not None and estado is not None and not estado.permitido
    if bloqueado:
        assert colegio is not None and estado is not None
        titulo = "Acceso suspendido"
        texto = estado.explicacion(colegio)
        detalle = ("Tus datos están guardados y no se borran: vuelven a estar disponibles en cuanto se "
                   "renueve la licencia. Comunícate con el administrador del sistema.")
    else:
        titulo = "Activa tu licencia"
        texto = "Esta computadora todavía no tiene licencia para usar la app."
        detalle = ("Envía el código de esta computadora al administrador del sistema. Cuando te avise, "
                   "presiona «Buscar mi licencia» (necesitas internet) o pega el código de licencia que te mande.")
    codigo = ft.TextField(label="Código de licencia (opcional)", prefix_icon=ft.Icons.KEY, multiline=True,
                          min_lines=1, max_lines=4, text_size=12)
    error = _mensaje_error()
    buscar = ft.FilledButton("Buscar mi licencia en línea", icon=ft.Icons.CLOUD_DOWNLOAD, width=ANCHO_TARJETA)
    progreso = ft.ProgressBar(visible=False, color=ft.Colors.PRIMARY)

    async def copiar(_):
        await app.portapapeles.set(lic.equipo)
        avisar(app.page, "Código de equipo copiado.")

    def activar(_):
        _mostrar_error(error, None)
        try:
            nueva = lic.instalar(codigo.value or "")
        except ErrorValidacion as e:
            _mostrar_error(error, e.mensaje)
            app.page.update()
            return
        app.ir_a_colegios()
        avisar(app.page, f"Licencia guardada (vence el {nueva.vence.strftime('%d/%m/%Y')}).")

    def descargar() -> None:
        try:
            cambios = lic.actualizar_en_linea()
        except OSError:
            cambios = None
        progreso.visible = False
        buscar.disabled = False
        if cambios is None:
            _mostrar_error(error, "No se pudo consultar. Revisa tu conexión a internet.")
            app.page.update()
        elif not cambios:
            _mostrar_error(error, "Todavía no hay una licencia nueva para esta computadora.")
            app.page.update()
        else:
            app.ir_a_colegios()
            avisar(app.page, "Licencia actualizada.")

    def al_buscar(_):
        _mostrar_error(error, None)
        progreso.visible = True
        buscar.disabled = True
        app.page.update()
        app.page.run_thread(descargar)

    buscar.on_click = al_buscar
    controles = [
        ft.Text(texto, text_align=ft.TextAlign.CENTER, weight=ft.FontWeight.W_600),
        ft.Text(detalle, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.CENTER, size=13),
        ft.Text("Código de esta computadora", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
        ft.Container(
            ft.Text(lic.equipo, size=22, weight=ft.FontWeight.BOLD, font_family="Consolas", selectable=True),
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST, border_radius=8, padding=12, alignment=ft.Alignment.CENTER,
        ),
        ft.OutlinedButton("Copiar código de equipo", icon=ft.Icons.CONTENT_COPY, on_click=copiar),
        ft.Divider(),
        buscar,
        progreso,
        codigo,
        ft.OutlinedButton("Activar con este código", icon=ft.Icons.VERIFIED, on_click=activar, width=ANCHO_TARJETA),
        error,
    ]
    if lic.colegios_visibles():
        controles.append(ft.TextButton("Volver a elegir colegio", icon=ft.Icons.ARROW_BACK,
                                       on_click=lambda _: app.ir_a_colegios()))
    tarjeta = ft.Card(
        ft.Container(
            ft.Column(controles, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12, tight=True),
            padding=32, width=ANCHO_TARJETA + 60,
        ),
        elevation=4,
    )
    cabecera = tema.logo(110, colegio) if colegio else tema.logo_app(96)
    return _fondo_general([
        cabecera,
        ft.Text(titulo, size=26, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
        ft.Container(height=8),
        tarjeta,
    ])


def pantalla_colegios(app, visibles: list[Colegio] | None = None) -> ft.Control:
    """Primera pantalla: cada colegio con su logo y colores; al elegirlo se abre su login.

    Solo aparecen los colegios para los que esta computadora tiene licencia.
    """
    visibles = list(COLEGIOS) if visibles is None else visibles

    def tarjeta(c: Colegio) -> ft.Control:
        estado = app.licencias.estado(c)
        aviso = []
        if not estado.permitido:
            aviso = [ft.Container(
                ft.Text("Acceso suspendido", size=12, weight=ft.FontWeight.BOLD, color=tema.PELIGRO_TEXTO),
                bgcolor=tema.PELIGRO_FONDO, border_radius=12, padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            )]
        return ft.Container(
            ft.Column(
                [
                    tema.logo(150, c),
                    ft.Text(c.titulo, size=16, weight=ft.FontWeight.BOLD, color="#FFFFFF",
                            text_align=ft.TextAlign.CENTER),
                    ft.Text(c.subtitulo, size=15, weight=ft.FontWeight.W_600, color=c.acento,
                            text_align=ft.TextAlign.CENTER),
                    tema.franja(4, 120, c),
                    *aviso,
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                tight=True,
            ),
            bgcolor=c.fondo,
            border=ft.Border.all(2, c.acento),
            border_radius=16,
            padding=24,
            width=280,
            height=320,
            alignment=ft.Alignment.CENTER,
            ink=True,
            tooltip=f"Entrar a {c.nombre}",
            on_click=lambda _, c=c: app.abrir_colegio(c),
        )

    controles = [
        tema.logo_app(96),
        ft.Text("Elige tu colegio", size=26, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
        ft.Container(height=12),
        ft.Row([tarjeta(c) for c in visibles], wrap=True, spacing=24, run_spacing=24,
               alignment=ft.MainAxisAlignment.CENTER),
    ]
    if app.licencias.activas:
        controles.append(ft.TextButton("Licencia y código de esta computadora", icon=ft.Icons.KEY,
                                       style=ft.ButtonStyle(color=tema.TEXTO_MENU),
                                       on_click=lambda _: app.ir_a_licencia()))
    return _fondo_general(controles)


def _mensaje_error() -> ft.Text:
    return ft.Text("", color=ft.Colors.ERROR, visible=False, text_align=ft.TextAlign.CENTER)


def _mostrar_error(texto: ft.Text, mensaje: str | None) -> None:
    texto.value = mensaje or ""
    texto.visible = bool(mensaje)


def pantalla_login(app, mensaje: str | None = None) -> ft.Control:
    usuario = ft.TextField(label="Usuario", prefix_icon=ft.Icons.PERSON, autofocus=True, input_filter=filtros.USUARIO)
    password = campo_password("Contraseña", prefix_icon=ft.Icons.LOCK)
    error = _mensaje_error()

    def entrar(_):
        try:
            u = app.auth.autenticar(usuario.value or "", password.value or "")
        except ErrorAutenticacion as e:
            _mostrar_error(error, str(e))
            password.value = ""
            app.page.update()
            return
        app.entrar(u)

    usuario.on_submit = entrar
    password.on_submit = entrar
    controles = [
        usuario,
        password,
        error,
        ft.FilledButton("Entrar", icon=ft.Icons.LOGIN, on_click=entrar, width=ANCHO_TARJETA),
        ft.TextButton("¿Olvidaste tu contraseña?", on_click=lambda _: app.ir_a_recuperar()),
    ]
    if mensaje:
        controles.insert(0, ft.Text(mensaje, color=ft.Colors.PRIMARY, text_align=ft.TextAlign.CENTER))
    return _marco("Iniciar sesión", "Escribe tu usuario y contraseña.", controles, app)


def pantalla_configuracion_inicial(app) -> ft.Control:
    nombre = ft.TextField(label="Tu nombre", prefix_icon=ft.Icons.BADGE, autofocus=True,
                          input_filter=filtros.NOMBRE_PERSONA, max_length=120, counter="")
    usuario = ft.TextField(label="Usuario para entrar", prefix_icon=ft.Icons.PERSON, helper="Sin espacios, ej.: coordinador",
                           input_filter=filtros.USUARIO, max_length=50, counter="")
    password = campo_password("Contraseña", prefix_icon=ft.Icons.LOCK, helper="Mínimo 6 caracteres")
    confirmar = campo_password("Repite la contraseña", prefix_icon=ft.Icons.LOCK)
    error = _mensaje_error()
    campos = {"nombre": nombre, "usuario": usuario, "password": password, "confirmar": confirmar}

    def crear(_):
        _mostrar_error(error, None)
        if (password.value or "") != (confirmar.value or ""):
            mostrar_errores(campos, {"confirmar": "Las contraseñas no coinciden"})
            app.page.update()
            return
        try:
            clave = app.auth.crear_admin_inicial(usuario.value or "", nombre.value or "", password.value or "")
        except ErrorValidacion as e:
            mostrar_errores(campos, e.campos)
            _mostrar_error(error, None if e.campos else e.mensaje)
            app.page.update()
            return
        u = app.auth.autenticar(usuario.value or "", password.value or "")
        mostrar_clave_recuperacion(app, clave, lambda: app.entrar(u))

    confirmar.on_submit = crear
    return _marco(
        "¡Bienvenido!",
        "Crea tu usuario administrador para empezar. Con él podrás registrar árbitros, ligas y pagos.",
        [
            nombre,
            usuario,
            password,
            confirmar,
            error,
            ft.FilledButton("Crear usuario y entrar", icon=ft.Icons.CHECK, on_click=crear, width=ANCHO_TARJETA),
        ],
        app,
    )


def pantalla_recuperar(app) -> ft.Control:
    clave = ft.TextField(
        label="Clave de recuperación",
        prefix_icon=ft.Icons.KEY,
        hint_text="XXXX-XXXX-XXXX-XXXX",
        capitalization=ft.TextCapitalization.CHARACTERS,
        autofocus=True,
        input_filter=filtros.solo("a-zA-Z0-9-"),
        max_length=19, counter="",
    )
    usuario = ft.TextField(label="Usuario administrador", prefix_icon=ft.Icons.PERSON, input_filter=filtros.USUARIO)
    password = campo_password("Contraseña nueva", prefix_icon=ft.Icons.LOCK, helper="Mínimo 6 caracteres")
    confirmar = campo_password("Repite la contraseña nueva", prefix_icon=ft.Icons.LOCK)
    error = _mensaje_error()
    campos = {"password": password, "confirmar": confirmar}

    def recuperar(_):
        _mostrar_error(error, None)
        if (password.value or "") != (confirmar.value or ""):
            mostrar_errores(campos, {"confirmar": "Las contraseñas no coinciden"})
            app.page.update()
            return
        try:
            nueva_clave = app.auth.recuperar_con_clave(clave.value or "", usuario.value or "", password.value or "")
        except ErrorValidacion as e:
            mostrar_errores(campos, e.campos)
            _mostrar_error(error, None if e.campos else e.mensaje)
            app.page.update()
            return
        except ErrorAutenticacion as e:
            mostrar_errores(campos, {})
            _mostrar_error(error, str(e))
            app.page.update()
            return
        mostrar_clave_recuperacion(
            app,
            nueva_clave,
            lambda: app.ir_a_login("Contraseña cambiada. Ya puedes entrar."),
            aviso="Tu clave anterior ya no sirve. Esta es tu clave NUEVA.",
        )

    confirmar.on_submit = recuperar
    return _marco(
        "Recuperar acceso",
        "Usa la clave de recuperación que guardaste al instalar la app.",
        [
            clave,
            usuario,
            password,
            confirmar,
            error,
            ft.FilledButton("Cambiar contraseña", icon=ft.Icons.LOCK_RESET, on_click=recuperar, width=ANCHO_TARJETA),
            ft.TextButton("Volver al inicio de sesión", on_click=lambda _: app.ir_a_login()),
        ],
    )


def mostrar_clave_recuperacion(app, clave: str, al_continuar, aviso: str | None = None) -> None:
    """Diálogo que muestra la clave una sola vez; no deja continuar sin confirmar que se guardó."""
    page = app.page
    continuar = ft.FilledButton("Continuar", disabled=True)
    guardada = ft.Checkbox(label="Ya la anoté o guardé en un lugar seguro")

    def marcar(_):
        continuar.disabled = not guardada.value
        page.update()

    async def copiar(_):
        await app.portapapeles.set(clave)
        avisar(page, "Clave copiada al portapapeles.")

    def cerrar(_):
        page.pop_dialog()
        al_continuar()

    guardada.on_change = marcar
    continuar.on_click = cerrar
    textos = [
        ft.Text(
            "Si olvidas tu contraseña, esta clave es la ÚNICA forma de recuperar el acceso. "
            "Anótala en papel o guárdala en tu teléfono.",
        ),
        ft.Container(
            ft.Text(clave, size=26, weight=ft.FontWeight.BOLD, font_family="Consolas", selectable=True),
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            border_radius=8,
            padding=16,
            alignment=ft.Alignment.CENTER,
        ),
        ft.OutlinedButton("Copiar clave", icon=ft.Icons.CONTENT_COPY, on_click=copiar),
        guardada,
    ]
    if aviso:
        textos.insert(0, ft.Text(aviso, weight=ft.FontWeight.BOLD, color=ft.Colors.ERROR))
    page.show_dialog(
        ft.AlertDialog(
            modal=True,
            icon=ft.Icon(ft.Icons.KEY, color=ft.Colors.PRIMARY),
            title=ft.Text("Tu clave de recuperación"),
            content=ft.Column(textos, tight=True, spacing=14, width=ANCHO_DIALOGO),
            actions=[continuar],
        )
    )
