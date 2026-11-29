# Audiolibro

App local que convierte libros **EPUB** y **PDF** en audiolibros con las voces neuronales de Microsoft Edge.

- Extrae solo el contenido. Quita encabezados y pies repetidos, números de página, notas al pie, llamadas a nota, índices, créditos y logos.
- Divide el libro en capítulos usando el índice del libro o, si no tiene, detectando los títulos.
- Lector integrado: resalta la frase y la palabra que se escuchan. Puedes hacer clic en cualquier frase para empezar desde ahí, y saltar de párrafo o de capítulo.
- Muestra las ilustraciones dentro del texto. En los PDF hay además un botón «Ver en la página original».
- Descarga: un MP3 por capítulo (con portada y etiquetas), subtítulos VTT/LRC, un audiolibro **M4B** con capítulos y un ZIP.
- Todo ocurre en tu equipo. Lo único que sale a internet es el texto de cada párrafo, que se envía al servicio de voz.

## Requisitos

- [uv](https://docs.astral.sh/uv/) (gestor de Python). Descarga Python 3.13 automáticamente.
- Node.js 20 o superior. Solo hace falta para compilar la interfaz.
- Windows 10/11 con WebView2 (ya viene instalado) para la ventana propia. Si no está, se abre el navegador.
- ffmpeg **no** hace falta instalarlo: viene incluido en el paquete `imageio-ffmpeg`.

## Instalación

```powershell
uv sync                 # entorno de Python y dependencias
cd frontend
npm install
npm run build           # compila la interfaz en backend/audiolibro/static
cd ..
```

## Uso

```powershell
uv run audiolibro               # abre la app en su propia ventana
uv run audiolibro --browser     # o en el navegador (http://127.0.0.1:8765)
uv run audiolibro inspect libro.pdf   # revisa cómo se extrae y limpia un libro, sin abrir la app
```

En Windows también puedes hacer doble clic en `Audiolibro.bat`.

### Atajos de teclado en el lector

| Tecla | Acción |
|---|---|
| Espacio | Reproducir / pausa |
| ← / → | Párrafo anterior / siguiente |
| Shift + ← / → | Capítulo anterior / siguiente |
| + / − | Velocidad de reproducción |

### Corregir la limpieza automática

- Cada párrafo tiene un menú **⋯** con la opción «No leer este párrafo» (y la contraria, «Incluir»).
- En la barra de capítulos puedes renombrar un capítulo (doble clic o menú ⋯), omitirlo o incluirlo.
- Las secciones que la app omite sola (índice, créditos, notas, bibliografía) aparecen tachadas. Se pueden incluir con un clic.

Los cambios se guardan aparte (`overrides.json`) y no modifican el libro original.

## Dónde se guardan los datos

`%LOCALAPPDATA%\Audiolibro\`. Se puede cambiar con la variable de entorno `AUDIOLIBRO_DATA`.

- `books/<id>/`: copia del libro, `book.json` con el texto procesado, imágenes y páginas renderizadas.
- `audio/`: caché de audio por párrafo, voz, velocidad y tono. Lo que ya escuchaste no se vuelve a pedir, y sirve para escuchar sin conexión.
- `audiolibro.sqlite3`: biblioteca, progreso y ajustes.

Por defecto, las exportaciones se guardan en `~/Music/Audiolibros/<título>/`. La carpeta se cambia en Ajustes.

## Desarrollo

```powershell
uv run pytest                      # pruebas (incluye pruebas con red contra el servicio de voz)
uv run pytest -m "not network"     # solo las pruebas sin conexión
uv run audiolibro --browser --dev  # backend
cd frontend; npm run dev           # interfaz con recarga en caliente en :5173 (redirige /api al backend)
cd frontend; npm run check         # comprobación de tipos
```

### Estructura

```
backend/audiolibro/
  ingest/     extracción y limpieza (pdf.py, pdf_clean.py, epub.py, structure.py, sentences.py)
  tts/        edge-tts con caché y marcas por palabra (engine.py, voices.py)
  export/     MP3/VTT/LRC/M4B/ZIP (audio.py) y cola de trabajos (jobs.py)
  api/        endpoints FastAPI
  library.py  biblioteca, overrides y render de páginas PDF
frontend/src/
  lib/player.svelte.ts   reproductor: cola, precarga, sincronización y progreso
  components/            Library, Reader, BlockView, PlayerBar, VoicePicker, ExportPanel, PageViewer…
tests/        pytest con libros PDF/EPUB sintéticos generados en las propias pruebas
```

## Limitaciones conocidas

- PDFs escaneados (sin texto seleccionable): se detectan y se avisa, pero no hay OCR.
- La limpieza de PDF es heurística. Con maquetaciones muy creativas pueden colarse restos o perderse algún párrafo. Usa `audiolibro inspect` y los menús ⋯ para corregirlo.
- El servicio de voz de Edge es gratuito pero no oficial: puede limitar peticiones o cambiar sin aviso. La app reintenta automáticamente y muestra un aviso si falla.
