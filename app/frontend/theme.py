"""Estilo "cozy bookish": colores en variables CSS, modo claro/oscuro, textura de papel y layout a pantalla completa.

Los colores viven solo en el CSS: las variables de body son el modo claro ("Té y rosas") y
body.body--dark, el oscuro ("Biblioteca nocturna"). ui.dark_mode pone esa clase en el body.
apply_theme() se llama al abrir cada página: los estilos y el modo se añaden solo a esa página.

Los botones y el spinner se crean con color=None: así no llevan las clases de color de Quasar
(text-primary, bg-primary...), que NiceGUI ata a variables en línea del body con el azul por defecto.
"""

from urllib.parse import quote

from nicegui import app, ui

DARK_MODE_KEY = "dark_mode"  # en app.storage.user: True (oscuro), False (claro) o None (sistema)

FONTS_HEAD = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
    'family=Lora:ital,wght@0,400;0,600;1,400&family=Source+Sans+3:wght@400;600&display=swap">'
)

# Avatar del bot: la imagen queda transparente y el libro es una máscara CSS pintada con --accent,
# así cambia de color con el modo (un SVG con colores fijos no podría cambiar).
BOT_AVATAR = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
BOOK_GLYPH_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 40'>"
    "<path d='M6 11c6-3 12-2.5 14 1 2-3.5 8-4 14-1v20c-6-3-12-2.5-14 1-2-3.5-8-4-14-1z' "
    "fill='none' stroke='black' stroke-width='2.6' stroke-linejoin='round'/>"
    "<path d='M20 12v21' stroke='black' stroke-width='2.2'/>"
    "</svg>"
)
BOOK_GLYPH_URL = "data:image/svg+xml;utf8," + quote(BOOK_GLYPH_SVG)

# color-mix() deriva el texto secundario de --text y --surface, así que cambia con el modo.
_STYLES = """
body {
  --bg: #F7EFEA;
  --surface: #FFFAF6;
  --text: #3B2A2F;
  --accent: #B5546A;
  --secondary: #D9A5A0;
  --muted: color-mix(in srgb, var(--text) 72%, var(--surface));
  --on-accent: var(--surface);
  --on-secondary: var(--text);
}
body.body--dark {
  --bg: #1F1B2E;
  --surface: #2A2540;
  --text: #F3E9D7;
  --accent: #E8A85C;
  --secondary: #9C8FBF;
  --on-accent: var(--bg);
  --on-secondary: var(--bg);
}
body, body.body--dark {
  background-color: var(--bg);
  color: var(--text);
  /* Textura de papel: ruido SVG suave. */
  background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='220' height='220'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/><feColorMatrix type='saturate' values='0'/></filter><rect width='100%' height='100%' filter='url(%23n)' opacity='0.07'/></svg>");
  font-family: 'Source Sans 3', system-ui, sans-serif;
  scrollbar-color: var(--secondary) var(--bg);
}

/* Layout a pantalla completa: la página no tiene scroll; solo se desplaza el área de mensajes.
   Quasar pone alturas mínimas en línea en estos nodos, por eso el !important. */
html, body {
  height: 100%;
  margin: 0;
  overflow: hidden;
}
.nicegui-layout, .q-page-container, .q-page, .nicegui-content {
  height: 100dvh !important;
  min-height: 0 !important;
  padding: 0 !important;
  margin: 0 !important;
  overflow: hidden;
}
div.readora-shell {
  height: 100%;
  width: 100%;
  padding: 0;
  gap: 0;
  flex-wrap: nowrap;
}
/* Franja de ancho completo; su contenido va en la columna centrada (.readora-column). */
div.readora-header {
  flex: 0 0 auto;
  width: 100%;
  gap: 0;
  padding: 12px 0 8px;
  box-sizing: border-box;
  border-bottom: 1px solid color-mix(in srgb, var(--text) 12%, transparent);
}
/* Columna de lectura: ~880 px en escritorio y todo el ancho en móvil, con padding lateral. */
div.readora-column {
  width: 100%;
  max-width: 880px;
  margin: 0 auto;
  padding: 0 12px;
  box-sizing: border-box;
}
@media (min-width: 640px) {
  div.readora-column {
    padding: 0 24px;
  }
}
/* La única zona con scroll: ocupa el espacio que sobra entre cabecera y campo. */
.readora-messages {
  flex: 1 1 0;
  min-height: 0;
  width: 100%;
}
div.readora-thread {
  padding-top: 16px;
  padding-bottom: 16px;
}
/* Campo de texto fijo abajo. El padding inferior respeta la barra del móvil. */
div.readora-composer {
  flex: 0 0 auto;
  width: 100%;
  gap: 4px;
  padding: 8px 0 max(12px, env(safe-area-inset-bottom));
  box-sizing: border-box;
}
/* En móvil la cabecera se parte en dos líneas en vez de salirse de la pantalla; los botones van a la derecha. */
div.readora-column.readora-topbar {
  flex-wrap: wrap;
  row-gap: 8px;
}
div.readora-column.readora-topbar > div:last-child {
  margin-left: auto;
}
.readora-footnote {
  text-align: center;
}
/* min-width: 0 deja que el campo se encoja en móvil; si no, su ancho natural lo saca de la pantalla. */
.readora-input {
  flex: 1 1 0;
  min-width: 0;
}

/* Cambio de modo suave (~200 ms) en los elementos que cambian de color. */
body, .readora-title, .readora-subtitle, .readora-icon, .q-btn.readora-outline, .q-btn.readora-send,
.q-btn.readora-theme-button, .readora-input .q-field__control, .q-message.readora-bot .q-message-text,
.q-message.readora-user .q-message-text, .q-card.readora-error, .q-scrollarea__thumb {
  transition: background-color 200ms ease, color 200ms ease, border-color 200ms ease;
}
.readora-title {
  margin: 0;
  font-family: Lora, Georgia, serif;
  font-size: 1.75rem;
  font-weight: 600;
  line-height: 1.1;
  color: var(--accent);
}
.readora-subtitle {
  font-family: Lora, Georgia, serif;
  font-style: italic;
  font-size: 0.9rem;
  color: var(--muted);
}
.readora-heading {
  margin: 0;
  font-family: Lora, Georgia, serif;
  font-size: 1.4rem;
  font-weight: 600;
  line-height: 1.25;
  color: var(--text);
}
.readora-icon {
  color: var(--accent);
}
.readora-muted {
  color: var(--muted);
}
.readora-spinner {
  color: var(--accent);
}
.readora-ornament {
  width: 100%;
  text-align: center;
  color: var(--accent);
  letter-spacing: 0.5em;
}
/* Botones de contorno (Nueva conversación, sugerencias, Reintentar): texto de color normal, borde de acento. */
.q-btn.readora-outline {
  color: var(--text) !important;
  background: var(--surface) !important;
  border: 1px solid var(--accent) !important;
}
.q-btn.readora-suggestion {
  border-radius: 999px !important;
  font-family: Lora, Georgia, serif;
}
/* Botón de enviar: relleno de acento con el texto de --on-accent (contraste 4.5:1 o más en los dos modos). */
.q-btn.readora-send {
  background: var(--accent) !important;
  color: var(--on-accent) !important;
}
.q-btn.readora-theme-button {
  color: var(--accent) !important;
}
.readora-icon-sun {
  display: none !important;
}
body.body--dark .readora-icon-moon {
  display: none !important;
}
body.body--dark .readora-icon-sun {
  display: inline-block !important;
}
.readora-input .q-field__control {
  background: var(--surface) !important;
  border-radius: 14px;
}
.readora-input .q-field__native {
  color: var(--text) !important;
}
.readora-input .q-field__label {
  color: var(--muted) !important;
}
.readora-input .q-field__control:before {
  border-color: var(--muted) !important;
}
/* Foco: el borde va en acento (Quasar lo pinta con su variable interna, que NiceGUI deja en azul). */
.readora-input .q-field__control:hover:before {
  border-color: var(--accent) !important;
}
.readora-input.q-field--focused .q-field__control,
.readora-input.q-field--highlighted .q-field__control {
  color: var(--accent) !important;
}
.readora-input.q-field--focused .q-field__control:after,
.readora-input.q-field--highlighted .q-field__control:after,
.readora-input .q-field--focused .q-field__control:after {
  border-color: var(--accent) !important;
}
.readora-input .q-field__native {
  caret-color: var(--accent);
}
/* Burbujas: como máximo el 75 % de la columna. Sin la "cola" de Quasar: el redondeo ya marca quién escribe. */
.q-message-text::before,
.q-message-text::after {
  display: none !important;
}
/* Mensajes: se ajustan al contenido (un mensaje corto = burbuja corta) y como máximo ocupan el 75 % de la columna.
   Los del usuario van pegados a la derecha y los de Readora a la izquierda. */
div.q-message.readora-user,
div.q-message.readora-bot {
  width: fit-content;
  max-width: 75%;
}
div.q-message.readora-user {
  margin-left: auto;
  margin-right: 0;
}
div.q-message.readora-bot {
  margin-left: 0;
  margin-right: auto;
}
/* Burbujas compactas: padding uniforme, sin el alto mínimo ni el hueco inferior de Quasar (stamp/hora, que no se usa). */
.q-message.readora-bot .q-message-text,
.q-message.readora-user .q-message-text {
  width: fit-content;
  min-width: 0;
  min-height: 0 !important;
  padding: 10px 14px !important;
  line-height: 1.5;
}
.q-message.readora-bot .q-message-text-content,
.q-message.readora-user .q-message-text-content {
  min-height: 0;
  padding: 0;
  line-height: 1.5;
}
.q-message.readora-bot .q-message-text-content > div,
.q-message.readora-user .q-message-text-content > div {
  margin: 0;
  padding: 0;
}
.q-message .q-message-stamp {
  display: none;
}
.q-message.readora-bot .q-message-text {
  background: var(--surface) !important;
  color: var(--text) !important;
  border: 1px solid var(--secondary);
  border-radius: 14px 14px 14px 4px;
  box-shadow: 0 1px 2px color-mix(in srgb, var(--text) 12%, transparent);
  font-family: Lora, Georgia, serif;
}
.q-message.readora-bot .q-message-text-content {
  color: var(--text) !important;
}
.q-message.readora-bot .q-message-avatar {
  background-color: var(--accent);
  -webkit-mask: url("__BOOK_GLYPH__") center / 70% no-repeat;
  mask: url("__BOOK_GLYPH__") center / 70% no-repeat;
}
.q-message.readora-user .q-message-text {
  background: var(--secondary) !important;
  color: var(--on-secondary) !important;
  border-radius: 14px 14px 4px 14px;
}
.q-message.readora-user .q-message-text-content {
  color: var(--on-secondary) !important;
}
.q-message.readora-bot .q-message-name,
.q-message.readora-user .q-message-name {
  color: var(--muted) !important;
}
.q-message.readora-user .q-message-name {
  text-align: right;
}
.readora-markdown p {
  margin: 0 0 0.6em;
}
.readora-markdown p:first-child {
  margin-top: 0;
}
.readora-markdown p:last-child {
  margin-bottom: 0;
}
.readora-markdown > :first-child {
  margin-top: 0;
}
.readora-markdown > :last-child {
  margin-bottom: 0;
}
.readora-markdown ul,
.readora-markdown ol {
  margin: 0.4em 0;
  padding-left: 1.25rem;
}
.readora-markdown h1,
.readora-markdown h2,
.readora-markdown h3 {
  margin: 0.6em 0 0.3em;
  font-family: Lora, Georgia, serif;
  font-size: 1.1rem;
  color: var(--text);
}
/* Enlaces: texto de color normal y subrayado de acento (el acento solo como texto no llega a 4.5:1 en modo claro). */
.readora-markdown a {
  color: var(--text);
  text-decoration: underline;
  text-decoration-color: var(--accent);
  text-decoration-thickness: 2px;
  text-underline-offset: 3px;
}
.q-card.readora-error {
  background: var(--surface) !important;
  color: var(--text) !important;
  border: 1px solid var(--accent) !important;
  border-radius: 12px;
}
.readora-error .q-icon {
  color: var(--accent);
}
.q-scrollarea__thumb {
  background: var(--secondary) !important;
}
"""

CSS = _STYLES.replace("__BOOK_GLYPH__", BOOK_GLYPH_URL)


def apply_theme() -> ui.dark_mode:
    """Aplica estilos y el modo de color a la página que se acaba de abrir.

    Devuelve el control de modo. Sin preferencia guardada es automático (lo decide el sistema)
    y la elección del usuario se guarda en app.storage.user, así que se mantiene al recargar.
    """
    ui.add_head_html(FONTS_HEAD)
    ui.add_css(CSS)
    dark = ui.dark_mode(value=app.storage.user.get(DARK_MODE_KEY))
    dark.bind_value(app.storage.user, DARK_MODE_KEY)
    return dark


def theme_button(dark: ui.dark_mode) -> None:
    """Botón de luna (pasar a oscuro) o de sol (pasar a claro), según el modo que se ve ahora."""

    async def toggle() -> None:
        # En automático dark.value es None y toggle() no sirve: se pregunta al navegador qué modo muestra.
        showing_dark = await ui.run_javascript("return document.body.classList.contains('body--dark')")
        if showing_dark:
            dark.disable()
        else:
            dark.enable()

    with ui.button(on_click=toggle, color=None).props('flat round aria-label="Cambiar entre modo claro y oscuro"') \
            .classes("readora-theme-button"):
        ui.icon("dark_mode").classes("readora-icon-moon")
        ui.icon("light_mode").classes("readora-icon-sun")
