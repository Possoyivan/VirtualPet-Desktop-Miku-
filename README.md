# MikuPet 🥬 — mascota de escritorio

Miku chibi en pixel art que vive en la parte baja de tu escritorio. Usa los sprites del
proyecto MikuPet (BYP Studio y Chaim Videogames) y un código nuevo en Python + PySide6.

## Ejecutar

```bash
pip install -r requirements.txt
python main.py
```

Windows: no necesita nada más. Linux: sesión **X11** y el paquete `xprop`
(`x11-utils` / `xorg-xprop`); opcional `xprintidle` para detectar inactividad real.
En Wayland, `main.py` fuerza XWayland (`xcb`) para poder mover la ventana, pero el cursor y
las ventanas nativas de Wayland no se ven: ahí funcionan arrastrar/lanzar y el paseo,
pero casi no las reacciones a programas.

## Qué hace

- **Arrastrar y lanzar** (clic izquierdo y soltar en movimiento): cae, rebota y se marea.
- **Clic**: se sorprende o estornuda; si la pinchas 5 veces seguidas se enfada y se va.
- **Juguetear**: agita el cursor cerca de ella y lo persigue hasta "atraparlo".
- **Si la ignoras**: pasea por el borde inferior de la pantalla. Cuanto más tiempo sin
  atención, más pasea.
- **Reacciona a programas y pestañas**: abrir/cambiar de ventana o de pestaña
  (YouTube, GitHub, VS Code, Krita, Discord, juegos...). Se sienta, canta, estornuda, etc.
- **Se duerme** tras 2 min sin usar teclado/ratón y se despierta del susto cuando vuelves.
- **Se oculta sola** cuando algo está a pantalla completa (juegos, vídeo).
- **Clic derecho / icono de bandeja**: puerro 🥬, cantar, dormir, tamaño, globos, ocultar, salir.

## Personalizar

- `config/reactions.json`: reglas por programa (`process`) o texto del título (`title`),
  acción (`surprise`, `sneeze`, `rest`, `sleep`, `sing`, `none`), frases y cooldown.
  Una copia en `%APPDATA%/MikuPet/reactions.json` (o `~/.config/mikupet/`) tiene prioridad.
- `config/dialogue.json`: frases (idle, tocar, lanzar, dormir...).
- `settings.json` (carpeta de usuario): tamaño, `sleep_after`, `hide_on_fullscreen`...
- Nuevos sprites: exporta hoja + JSON desde LibreSprite/Aseprite y enlázalos en
  `assets/characters/miku/character.json`. Las poses *rest* y *sleep* se derivan de los
  frames de ojos cerrados de `idle` (ver `sprites.py`); si dibujas sprites propios, es el
  mejor sitio para sustituirlas.

## Estructura

| Archivo | Qué hace |
|---|---|
| `mikupet/brain.py` | Máquina de estados y personalidad (sin Qt) |
| `mikupet/physics.py` | Gravedad, rebotes, velocidad de lanzamiento (sin Qt) |
| `mikupet/reactions.py` | Reglas de `reactions.json` (sin Qt) |
| `mikupet/backends.py` | Lectura de ventanas: Windows (ctypes) y X11 (xprop) |
| `mikupet/watcher.py` | Hilo vigilante → señales Qt |
| `mikupet/sprites.py`, `ui.py`, `app.py` | Sprites, ventanas y controlador |

## Tests

```bash
python -m unittest discover -s tests -t . -v          # lógica (sin Qt)
QT_QPA_PLATFORM=offscreen python tests/smoke_offscreen.py   # prueba de humo
```

## Crear un .exe (Windows)

```bash
pip install pyinstaller
pyinstaller --noconsole --name MikuPet --icon assets/icons/miku.ico ^
  --add-data "assets;assets" --add-data "config;config" main.py
```

## Créditos

Sprites originales: BYP Studio y Chaim Videogames (proyecto MikuPet). Hatsune Miku es
un personaje de Crypton Future Media: uso personal y sin ánimo de lucro.
