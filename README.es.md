# FLACScope

**Comprueba si tu biblioteca FLAC es realmente sin pérdida.**

FLACScope es una aplicación de escritorio sencilla para Windows, macOS y Linux. Elige una carpeta de música y analizará todos los FLAC que contenga, incluidas las subcarpetas. Después explicará si cada canción parece:

- **Auténtico probable**
- **Falso probable**, probablemente convertido desde MP3/AAC
- **Dudoso**
- **Hi-res limitado**
- **No concluyente**

![Captura de FLACScope](docs/images/flacscope.png)

## Características

- Análisis de una carpeta completa y sus subcarpetas
- Sin comandos
- Interfaz en inglés, español y japonés
- Versiones para Windows, macOS y Linux mediante GitHub Actions
- Exportación a CSV e informe HTML
- Solo lectura: nunca modifica tu música
- Sin cuentas, telemetría, subidas ni acceso a internet
- Modo opcional de línea de comandos

## Descarga

Descarga la versión para tu sistema desde la página **Releases** del proyecto:

- **Windows:** `FLACScope-Windows.zip`
- **macOS:** `FLACScope-macOS.zip`
- **Linux:** `FLACScope-Linux.tar.gz`

Las primeras versiones públicas pueden no estar firmadas, por lo que Windows SmartScreen o macOS Gatekeeper pueden pedir confirmación.

## Ejecutar desde el código

Requisitos: Python 3.11 o posterior y Tkinter.

```bash
git clone https://github.com/flacscope/flacscope.git
cd flacscope
python -m venv .venv
pip install -e .
flacscope
```

En Fedora/Nobara, Tkinter puede requerir:

```bash
sudo dnf install python3-tkinter
```

## Línea de comandos

```bash
flacscope --scan "/ruta/a/tu/musica" --csv informe.csv --html informe.html --lang es
```

## Precisión

FLACScope estima la autenticidad mediante el espectro; no puede demostrar la procedencia al 100 %.

Detecta bien conversiones evidentes desde MP3/AAC de unos 128–192 kbps. Sin embargo, MP3 320/V0 y AAC de bitrate alto pueden parecer auténticos, y una grabación genuina puede tener pocos agudos de forma natural.

## Privacidad

Todo funciona localmente. FLACScope no sube archivos, no recoge telemetría y no necesita cuenta. Solo guarda la última carpeta y el idioma preferido.

## Licencia

MIT. Consulta [LICENSE](LICENSE).

---

Creado por aru.
