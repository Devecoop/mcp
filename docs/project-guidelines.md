# Devecoop MCP — Guidelines y alcance del MVP

**Resumen:** este repositorio construye un servidor MCP interno para automatizar tareas repetitivas de Devecoop. La v0.1 implementa el **Oráculo de la wiki**: búsqueda y lectura de la wiki local clonada desde GitLab, con respuestas basadas en evidencia y citas verificables. La v0.2 agrega la **carga de horas en Kimai** con solicitud de confirmación y confirmación humana antes de escribir. La v0.1 y la v0.2 están completas; la v0.3, el protocolo de vacaciones, queda pendiente.

El objetivo es doble: resolver un problema real del equipo y demostrar, en un proyecto público y acotado, dominio de los conceptos de MCP, retrieval, testing y operación de servidores MCP.

---

## Quick path

1. Clonar la wiki de GitLab en una ruta local.
2. Copiar `.env.example` a `.env` y apuntar `WIKI_PATH` a esa ruta.
3. Ejecutar `uv run devecoop-mcp refresh` para clonar/actualizar y construir el índice.
4. Registrar el servidor en Claude Code u OpenCode.
5. Preguntar en lenguaje natural; la respuesta debe citar la URL de GitLab de la página usada.

Para una instalación Kimai-only no hace falta clonar la wiki ni definir `WIKI_PATH`: alcanza con configurar `KIMAI_URL`, `KIMAI_API_USER`, `KIMAI_API_TOKEN` y `KIMAI_DEFAULT_USER`.

---

## 1. Propósito y éxito del proyecto

### 1.1 Problema

El equipo discute decisiones en asambleas semanales y las deja asentadas en una wiki de GitLab. Con el tiempo, encontrar una decisión vieja implica abrir archivos uno por uno. Lo mismo pasa con reglamentos, licencias y documentación interna: la información existe, pero no es accesible en el momento de la pregunta.

### 1.2 Resultado esperado

Un servidor MCP local, instalable por cualquier socio, que permita preguntar en lenguaje natural sobre el contenido de la wiki y recibir una respuesta con la fuente exacta. El servidor no inventa: recupera evidencia textual y la entrega al cliente (Claude Code u OpenCode), que compone la respuesta final y cita la URL.

### 1.3 Definición de éxito

- Los tres flujos del proyecto quedan funcionando de punta a punta: Oráculo (v0.1), Kimai (v0.2) y vacaciones (v0.3).
- La instalación y el setup son sencillos y están documentados.
- El README permite que otra persona lo reproduzca sin ayuda.
- Todos los tests pasan y el pipeline de GitHub Actions valida tests y linting.
- Existe un documento de conceptos MCP que registra lo aprendido.

---

## 2. Principios del proyecto

| Principio | Decisión | Por qué |
|---|---|---|
| Monolito modular | Un solo servidor MCP, módulos por feature | Una instalación, un proceso, y cada feature se puede separar después |
| Read-only por defecto | La v0.1 no escribe en la wiki; la v0.2 solo escribe en Kimai después de una solicitud de confirmación y una confirmación humana | Menos riesgo, más fácil de testear y explicar |
| Evidencia sobre síntesis | El servidor recupera y cita; el cliente razona | Sin API keys, sin costo por consulta, resultados determinísticos |
| Configuración por feature | Cada feature se habilita con sus variables; al menos una debe estar configurada | Una instalación Kimai-only no necesita `WIKI_PATH` ni un cwd específico |
| JSON como contrato | Las tools devuelven JSON estructurado | El modelo recibe campos claros y puede citar sin ambigüedad |
| Citas verificables | Cada resultado incluye `path` y `url` de GitLab | La respuesta se puede auditar |
| Tests mínimos y útiles | Solo comportamiento crítico, no internals | Evitar una suite grande que no aporta señal |
| Documentación para humanos | README en inglés; conceptos y guidelines en español | Portfolio para entrevistas + aprendizaje del equipo |

---

## 3. Alcance de la v0.1: Oráculo de la wiki

### 3.1 Historias de usuario

- **Como socio**, quiero preguntar "¿qué decidimos sobre el aumento de días de vacaciones?" y recibir una respuesta con la página y la URL exacta.
- **Como socio**, quiero preguntar "¿cómo salió la votación del servicio de limpieza?" y ver la minuta correspondiente.
- **Como socio**, quiero leer una página completa cuando el snippet no alcanza.
- **Como socio**, quiero listar las páginas de una sección (`minutas/2026`, `Reglas/`) para explorar.
- **Como dev**, quiero actualizar la wiki y el índice con un solo comando.
- **Como dev**, quiero que el servidor falle con un error claro si falta configuración o el índice no existe.

### 3.2 En alcance

- Servidor MCP local por **stdio**, single-user.
- Transporte **Streamable HTTP** opcional para despliegue compartido, autenticado con API keys estáticas enviadas como bearer tokens.
- Búsqueda full-text sobre un clon local de la wiki de GitLab.
- Lectura de páginas Markdown.
- Listado de páginas por prefijo.
- Estado del índice y del clon.
- Respuestas con snippet, path relativo y URL de GitLab.
- Comando `refresh` para `git pull --ff-only` + reconstrucción del índice.
- Comando `keygen` para generar API keys.
- Imagen Docker y `docker-compose.yaml` de producción.
- Tools MCP (solo tools).
- Tests mínimos y CI en GitHub Actions.
- README en inglés y documentación de conceptos MCP en español.

### 3.3 Fuera de alcance

- Kimai, Gmail, Google Calendar y el protocolo de vacaciones (v0.2 y v0.3).
- MCP resources y prompts: la v0.1 expone solo tools.
- Síntesis con un LLM dentro del servidor.
- OAuth y gestión de identidades; las API keys son estáticas y se administran por configuración.
- Búsqueda en la historia de Git (solo checkout actual).
- Auto-pull, cron o daemon dentro del servidor.
- Escritura en la wiki.
- Embeddings, RAG semántico o vector store.
- Exclusión de paths sensibles (decisión explícita para v0.1; ver riesgos).

---

## 4. Cómo funciona la v0.1

### 4.1 Flujo completo

```text
┌─────────────────────┐
│  Wiki local (.md)   │
│  clon de GitLab     │
└─────────┬───────────┘
          │ refresh: git pull --ff-only
          ▼
┌─────────────────────┐
│  Índice SQLite FTS5 │
│  .cache/wiki_index  │
└─────────┬───────────┘
          │ lectura
          ▼
┌─────────────────────┐      tools/list, tools/call      ┌──────────────────┐
│  Servidor MCP       │ ◄──────────────────────────────► │  Claude Code /   │
│  devecoop           │                                  │  OpenCode        │
└─────────────────────┘                                  └──────────────────┘
```

1. `devecoop-mcp refresh` actualiza el clon y reconstruye el índice.
2. El servidor MCP abre el índice en modo lectura.
3. El usuario pregunta en el cliente.
4. El modelo llama a `wiki_search` con los términos relevantes.
5. El servidor devuelve JSON con snippets, paths y URLs.
6. Si hace falta más contexto, el modelo llama a `wiki_read_page`.
7. El cliente redacta la respuesta y cita la URL de cada fuente.

> **Importante:** el servidor no genera la respuesta final. El JSON de las tools es lo que el modelo ve y usa como evidencia. Por eso el JSON debe ser pequeño, claro y con la cita incluida.

### 4.2 Fuente de datos

- Un clon local de la wiki de GitLab, configurado por cada usuario en `WIKI_PATH`.
- Solo se indexan archivos `.md`.
- Se excluyen `.git/`, `uploads/` y `_sidebar.md` (navegación redundante).
- No hay frontmatter: el título se toma del primer `# H1`; si no existe, del nombre del archivo.
- Los nombres de archivo son inconsistentes (`Minuta-DD-MM-YYYY.md`, `YYYY-MM-DD.md`, `N.md`, slugs). El índice no depende de esa convención.
- El corpus actual verificado tiene **401 archivos `.md`** y 721 KB de texto. El repo tiene 433 archivos totales (32 MB, incluyendo imágenes). En la historia hay 689 paths `.md` únicos; la v0.1 indexa solo el checkout actual.

### 4.3 Búsqueda

- SQLite **FTS5** con tokenizer `unicode61 remove_diacritics 2`.
- Ranking **BM25** con boost de título y headings.
- La recencia no se usa como señal principal; solo como desempate.
- Query saneada: se eliminan operadores de FTS5 y se citan los términos; se soportan frases entre comillas.
- Resultado por defecto: 8 páginas, snippet de ~400 caracteres alrededor del mejor match.
- `path_prefix` permite acotar a una sección (`minutas/`, `Reglas/`, etc.).
- Límite máximo de resultados: 20.

Medición sobre el corpus real: build del índice en **48 ms** y queries en **1–3 ms**. Para 401 documentos, no hace falta un servicio externo ni un vector store.

### 4.4 Citas y URLs

Cada resultado incluye:

- `path`: ruta relativa a la wiki, por ejemplo `Reglas/vacaciones.md`.
- `url`: URL de GitLab, por ejemplo `https://gitlab.apps.devecoop.coop.ar/devecoop/wiki.wiki/-/wikis/Reglas/vacaciones`.
- `snippet`: texto exacto que respalda la respuesta.
- `line`: línea aproximada donde empieza el snippet.

La URL se deriva del remote `origin` del clon de la wiki:

```text
git@gitlab.apps.devecoop.coop.ar:devecoop/wiki.wiki.git
→ https://gitlab.apps.devecoop.coop.ar/devecoop/wiki.wiki/-/wikis/<path-sin-.md>
```

Si el remote no se puede parsear, `url` es `null` y el modelo cita el `path`. `WIKI_BASE_URL` permite override explícito.

Se verificó que el formato de URL responde `200` para páginas anidadas y con caracteres especiales, por ejemplo:

- `/-/wikis/minutas/2026/Minuta-04-11-2026`
- `/-/wikis/Reglas/vacaciones`
- `/-/wikis/Abrir-tema-a-socies-+-Gestion-de-la-queja`

### 4.5 Superficie MCP

| Primitiva | Nombre | Quién la usa | Salida |
|---|---|---|---|
| Tool | `wiki_search` | El modelo | JSON con resultados, snippets y URLs |
| Tool | `wiki_read_page` | El modelo | JSON con contenido Markdown completo y URL |
| Tool | `wiki_list_pages` | El modelo | JSON con paths, títulos y URLs, filtrable por prefijo |
| Tool | `wiki_status` | El modelo o el usuario | JSON con estado del clon y del índice |

**Quién decide qué:**

- **Tools:** las elige el modelo según el pedido y las descripciones. Son la única superficie MCP de la v0.1.

> **Nota:** los resources y prompts MCP quedaron fuera del alcance de la v0.1; el servidor expone solo tools.

### 4.6 Contratos de las tools

#### `wiki_search`

Entrada:

```json
{
  "query": "días de vacaciones",
  "limit": 8,
  "path_prefix": "Reglas"
}
```

Salida:

```json
{
  "query": "días de vacaciones",
  "results": [
    {
      "path": "Reglas/vacaciones.md",
      "title": "Vacaciones",
      "url": "https://gitlab.apps.devecoop.coop.ar/devecoop/wiki.wiki/-/wikis/Reglas/vacaciones",
      "snippet": "Cada socie tiene 14 días de vacaciones y el total aumenta cada 5 años de antigüedad...",
      "line": 12,
      "score": 8.42
    }
  ],
  "total": 1
}
```

#### `wiki_read_page`

Entrada:

```json
{ "path": "Reglas/vacaciones.md" }
```

Salida:

```json
{
  "path": "Reglas/vacaciones.md",
  "title": "Vacaciones",
  "url": "https://gitlab.apps.devecoop.coop.ar/devecoop/wiki.wiki/-/wikis/Reglas/vacaciones",
  "content": "# Vacaciones\n\n...",
  "line_count": 80
}
```

#### `wiki_list_pages`

Entrada:

```json
{ "prefix": "minutas/2026", "limit": 50 }
```

Salida:

```json
{
  "pages": [
    {
      "path": "minutas/2026/Minuta-04-11-2026.md",
      "title": "Minuta 04/11/2026",
      "url": "https://gitlab.apps.devecoop.coop.ar/devecoop/wiki.wiki/-/wikis/minutas/2026/Minuta-04-11-2026"
    }
  ],
  "total": 44
}
```

#### `wiki_status`

Salida:

```json
{
  "wiki_path": "/home/alejandro/Escritorio/proyectos/wiki.wiki",
  "index_path": ".cache/wiki_index.sqlite3",
  "page_count": 401,
  "last_indexed_at": "2026-11-18T16:00:00-03:00",
  "git_commit": "c0cbec2",
  "git_remote": "git@gitlab.apps.devecoop.coop.ar:devecoop/wiki.wiki.git"
}
```

### 4.7 Configuración

Variables de entorno:

| Variable | Obligatoria | Default | Descripción |
|---|---|---|---|
| `WIKI_PATH` | Sí | — | Ruta absoluta al clon local de la wiki (o path interno del contenedor en Docker) |
| `WIKI_INDEX_PATH` | No | `.cache/wiki_index.sqlite3` | Ruta del índice SQLite |
| `WIKI_BASE_URL` | No | derivada del remote | Base URL de GitLab para citas |
| `LOG_LEVEL` | No | `INFO` | Nivel de logging |
| `WIKI_HOST_PATH` | Solo Compose | `/srv/deploy/wiki.wiki` | Ruta del clon en el host, montada read-only en `/data/wiki` |
| `DEVECOOP_HTTP_HOST` | No | `127.0.0.1` | Host de bind del transporte HTTP |
| `DEVECOOP_HTTP_PORT` | No | `8000` | Puerto de bind del transporte HTTP |
| `DEVECOOP_HTTP_PATH` | No | `/mcp` | Path del endpoint MCP |
| `DEVECOOP_HTTP_PUBLIC_URL` | Detrás de proxy | derivada | URL pública del endpoint MCP |
| `DEVECOOP_API_KEYS` | Sí para HTTP | — | API keys separadas por coma, aceptadas como bearer tokens |

- `.env` se carga automáticamente para desarrollo local.
- En Docker Compose, `WIKI_HOST_PATH` es el path del clon en el host y `WIKI_PATH` es el path interno `/data/wiki`; no son intercambiables.
- En Claude Code y OpenCode, `WIKI_PATH` se pasa explícito en la configuración del cliente. El `.env` no es la única fuente de verdad.
- Si falta `WIKI_PATH`, el servidor falla con un mensaje que indica qué variable configurar.
- El transporte HTTP falla al arrancar si `DEVECOOP_API_KEYS` está vacío.
- Las keys viajan como `Authorization: Bearer <key>`; el servidor no las expone en logs y usa `client_id` derivado de un hash para identificar al cliente.
- `.env` está en `.gitignore`; `.env.example` tiene un placeholder de path absoluto, porque cada usuario clona la wiki donde quiere.

### 4.8 CLI

| Comando | Qué hace |
|---|---|
| `devecoop-mcp` | Corre el servidor MCP por stdio |
| `devecoop-mcp serve --transport http` | Corre el servidor MCP por Streamable HTTP |
| `devecoop-mcp refresh` | `git pull --ff-only` en la wiki + reconstrucción atómica del índice |
| `devecoop-mcp index` | Reconstruye el índice desde el clon local sin hacer red |
| `devecoop-mcp status` | Muestra path, cantidad de páginas, commit y última indexación |
| `devecoop-mcp keygen` | Genera una API key aleatoria para el transporte HTTP |
| `devecoop-mcp --version` | Muestra la versión |

`refresh` es el único comando que hace red. Si el `git pull` falla (por ejemplo, por cambios locales), aborta sin tocar el índice. Tanto `refresh` como `index` escriben el índice en un archivo temporal y lo reemplazan de forma atómica.

En modo local, el servidor no reconstruye el índice automáticamente. Si el índice no existe, falla con: `Index not found. Run 'devecoop-mcp refresh' first.` En Docker, el entrypoint construye el índice con `devecoop-mcp index` solo cuando el volumen de cache está vacío; no vuelve a construirlo en cada arranque.

### 4.9 Arquitectura

```text
src/devecoop_mcp/
  __init__.py
  server.py          # MCPServer("devecoop"), selección de transporte y registro de features
  cli.py             # serve / refresh / index / status / keygen
  config.py          # Settings y carga de .env
  auth.py            # API keys estáticas como bearer tokens (TokenVerifier + AuthSettings)
  core/
    errors.py
    logging.py
  wiki/
    __init__.py
    tools.py         # wiki_search, wiki_read_page, wiki_list_pages, wiki_status
    search.py        # consultas FTS5 y ranking
    index.py         # build/refresh del índice y metadata
    urls.py          # derivación de URLs de GitLab
    models.py        # modelos Pydantic de entrada/salida
tests/
  test_smoke.py
  test_urls.py
  test_index.py
  test_search.py
  test_cli.py
  test_auth.py
Dockerfile           # imagen de producción basada en uv (una sola etapa)
docker-entrypoint.sh # construye el índice si el volumen de cache está vacío
docker-compose.yml   # despliegue de producción con Docker Compose
```

Un solo servidor MCP. Cada feature futura (`kimai/`, `vacations/`) se registra desde `server.py` y reutiliza lo que necesite.

### 4.10 Seguridad y privacidad

- **Path traversal:** `wiki_read_page` resuelve la ruta y verifica que siga dentro de `WIKI_PATH`. Se rechazan paths absolutos, `..`, symlinks que escapan y archivos que no sean `.md`.
- **Sin escritura:** el servidor no modifica la wiki ni servicios externos.
- **Sin red en `serve`:** el servidor solo lee el filesystem y el índice.
- **Refresh controlado:** `refresh` hace `git pull --ff-only` y reconstruye el índice en un archivo temporal, luego lo reemplaza de forma atómica. `index` hace lo mismo sin red.
- **Volumen de cache:** en Docker el índice vive en el volumen nombrado `devecoop-mcp-cache`, que el contenedor puede escribir para reconstruirlo. La wiki se monta en solo lectura.
- **Autenticación HTTP:** el transporte HTTP exige `Authorization: Bearer <api-key>`. Las keys se comparan en tiempo constante y no se registran en logs.
- **TLS:** el bearer token viaja en el header, así que el endpoint debe publicarse detrás de HTTPS (proxy inverso o balanceador) fuera de una red confiable.
- **Rotación:** para revocar una key se quita de `DEVECOOP_API_KEYS` y se reinicia el proceso. La gestión por archivo/DB con hashes y metadata es una evolución posible, no parte de la v0.1.
- **Datos sensibles:** la wiki contiene información interna (fiscal, licencias, strikes, salud). El transporte HTTP expone los mismos snippets a todo cliente con una key válida. Para v0.1 se acepta ese riesgo y se documenta; no hay exclusiones por defecto. Si el equipo define una política de datos, se agrega `WIKI_EXCLUDE_PATHS` en una versión futura.
- **Secretos:** `.env` no se commitea. Las API keys se generan con `devecoop-mcp keygen` y se distribuyen una por cliente.

---

## 5. Criterios de aceptación

### 5.1 Funcionales

- [ ] Con `WIKI_PATH` válido, `devecoop-mcp refresh` construye el índice y `devecoop-mcp status` reporta la cantidad real de páginas, el commit y la fecha de indexación.
- [ ] `wiki_search("días de vacaciones")` devuelve al menos la página de vacaciones, con snippet, `path` y `url`.
- [ ] `wiki_search` respeta `path_prefix` y `limit`.
- [ ] `wiki_read_page("Reglas/vacaciones.md")` devuelve el contenido completo y la URL.
- [ ] `wiki_list_pages(prefix="minutas/2026")` devuelve solo páginas de esa sección.
- [ ] `wiki_status` refleja el estado real del clon y del índice.
- [ ] Sin `WIKI_PATH`, el servidor falla con un error claro.
- [ ] Sin índice, el servidor falla con un mensaje que indica ejecutar `refresh`.
- [ ] `wiki_read_page("../etc/passwd")`, un path absoluto y un symlink que escapa son rechazados.
- [ ] Los outputs de las tools son JSON válidos y contienen `path`, `title`, `url` y evidencia textual.

### 5.2 Protocolo MCP

- [ ] `tools/list` muestra las cuatro tools de la wiki con descripciones y annotations de solo lectura.
- [ ] El servidor funciona en Claude Code con `claude mcp add`.
- [ ] El servidor funciona en OpenCode con `mcp.devecoop`.
- [ ] `mcp dev` / Inspector muestra las tools sin errores.

### 5.3 Calidad

- [ ] `ruff check .` pasa.
- [ ] `ruff format --check .` pasa.
- [ ] `mypy src` pasa.
- [ ] `pytest` pasa.
- [ ] GitHub Actions ejecuta lint, typecheck y tests en Python 3.12.
- [ ] La suite es mínima: configuración, búsqueda/citas, path safety, índice y smoke test de protocolo. No se testean internals de FTS5 ni helpers triviales.

### 5.4 Documentación

- [x] `README.md` en inglés: clonar la wiki, configurar `.env`, `refresh`, Claude Code, OpenCode, ejemplos de uso, arquitectura, privacidad y desarrollo.
- [x] `docs/mcp-concepts.md` en español: protocolo, ciclo de vida, JSON-RPC, tools/resources/prompts, stdio, schemas, annotations, errores, testing y clientes.
- [x] `docs/project-guidelines.md` en español (este documento).
- [x] `LICENSE` MIT.

### 5.5 Definition of done

La v0.1 está terminada cuando una persona distinta del autor puede clonar el repo, clonar la wiki, seguir el README, registrar el servidor en Claude Code u OpenCode, ejecutar `refresh`/`status`, usar las tools y obtener respuestas con citas correctas; y cuando CI está verde.

---

## 6. Decisiones técnicas

| Área | Decisión |
|---|---|
| Repositorio | `https://github.com/Devecoop/mcp` (público) |
| Licencia | MIT |
| Nombre del servidor MCP | `devecoop` |
| Distribución / CLI | `devecoop-mcp` |
| Módulo Python | `devecoop_mcp` |
| Lenguaje | Python 3.12 |
| SDK | `mcp` 2.3.0 (oficial) |
| API del SDK | `from mcp.server.mcpserver import MCPServer` |
| Transporte | stdio |
| Dependency manager | `uv` + `uv.lock` |
| Lint / format | `ruff` |
| Typecheck | `mypy` (estricto en `src/`) |
| Tests | `pytest` + `pytest-asyncio`/`anyio` para el smoke test |
| Índice | SQLite FTS5 en `.cache/wiki_index.sqlite3` (gitignored) |
| Config | `pydantic-settings` + `.env` |
| CI | GitHub Actions |
| Versionado | SemVer; v0.1.0 para el Oráculo y v0.2.0 para Kimai |
| Integración Kimai | Kimai 1.22.1 |
| Auth Kimai | Headers `X-AUTH-USER` y `X-AUTH-TOKEN`; `Authorization: Bearer` no está soportado en 1.22.1 |
| HTTP Kimai | `urllib` de la biblioteca estándar, sin dependencias nuevas |
| Solicitud de confirmación | Código corto de 8 caracteres con estado en memoria; de un solo uso, TTL de 15 minutos e invalidación al reiniciar |
| Batch máximo | 31 entradas por solicitud de confirmación de alta |
| Hora de inicio default | `09:00` (`KIMAI_DEFAULT_BEGIN_TIME`) |
| Escrituras Kimai | Solicitud de confirmación → confirmación humana → log; sin delete |

### 6.1 Configuración de clientes

**Claude Code (CLI):**

```bash
claude mcp add --transport stdio \
  --env WIKI_PATH=/absolute/path/to/wiki.wiki \
  devecoop -- uv run --directory /absolute/path/to/mcp devecoop-mcp
```

**OpenCode:**

```jsonc
{
  "mcp": {
    "devecoop": {
      "type": "local",
      "command": ["uv", "run", "--directory", "/absolute/path/to/mcp", "devecoop-mcp"],
      "environment": {
        "WIKI_PATH": "/absolute/path/to/wiki.wiki"
      }
    }
  }
}
```

> Para v0.1 y v0.2 se recomienda clonar el repo y usar `uv run --directory`. `uvx` queda documentado como opción, pero requiere `WIKI_INDEX_PATH` explícito para no depender del cwd.
>
> Para Kimai, agregar `KIMAI_URL`, `KIMAI_API_USER`, `KIMAI_API_TOKEN` y `KIMAI_DEFAULT_USER` al entorno del cliente o al `.env`. Una instalación Kimai-only omite `WIKI_PATH`.

---

## 7. Roadmap

### v0.2 — Kimai (implementado)

- Cargar horas en Kimai desde lenguaje natural.
- Reutilizar un módulo `kimai/` con cliente API, modelos y tools.
- Confirmación humana antes de escribir.
- Detección de duplicados y recuperación ante timeouts.
- Diseño de identidad resuelto: cuenta API superusuario compartida y `KIMAI_DEFAULT_USER` por instalación. El servidor siempre opera sobre ese usuario y nunca acepta un usuario destino libre.

### v0.3 — Protocolo de vacaciones (pendiente)

- Email de pedido a administración.
- Notificación al equipo.
- Carga de días en Kimai.
- Evento en el calendario compartido.
- Estado multi-día y disparo del paso "un día antes".
- Riesgo abierto: un MCP por stdio no es un scheduler; definir si el flujo es orquestado por el agente o por un worker separado.

### Evoluciones posibles

- Búsqueda en historia de Git para minutas borradas/renombradas.
- Embeddings o búsqueda híbrida si el eval muestra que FTS5 no alcanza.
- Transporte HTTP remoto y OAuth para uso compartido.
- `WIKI_EXCLUDE_PATHS` para políticas de datos.
- Observabilidad y métricas de retrieval.

---

## 8. Riesgos y decisiones abiertas

| Riesgo | Impacto | Mitigación |
|---|---|---|
| El clon local queda viejo | Respuestas desactualizadas | `refresh` explícito; `wiki_status` muestra el commit |
| `git pull` falla por cambios locales | Índice no se actualiza | `refresh` aborta sin tocar el índice y reporta el error |
| URL de GitLab no derivable | Citas sin link | Fallback a `path`; `WIKI_BASE_URL` override |
| Ranking FTS5 insuficiente | Respuestas pobres | Eval con preguntas reales antes de agregar embeddings |
| Datos sensibles al proveedor del modelo | Riesgo de privacidad | Documentado; política de datos y exclusiones en una versión futura |
| Bot + zero-config en Kimai | Atribución y seguridad | Resuelto en v0.2: cuenta API superusuario compartida y `KIMAI_DEFAULT_USER` por instalación; el servidor no acepta un usuario destino libre |
| Token superusuario compartido | Un token con permisos amplios en cada máquina | `.env` gitignored, token nunca logueado, rotación ante filtración y superficie limitada a las tools implementadas; evaluar una cuenta por miembro si el riesgo crece |
| Código de confirmación reutilizado o mal tipeado | Rechazo de la escritura o pérdida de la solicitud de confirmación | Código de un solo uso, TTL de 15 minutos, normalización de mayúsculas y separadores y errores específicos; el log revalida usuario, estado esperado y duplicados |
| Duplicados e idempotencia | Un reintento o timeout puede duplicar una carga | Detección exacta en la solicitud de confirmación y en el log, rechazo de duplicados dentro del batch, edición que excluye la entrada editada y reconsulta del día ante timeout; Kimai 1.22.1 no ofrece idempotency key del lado del servidor |
| Zona horaria | "Hoy" o los límites del día pueden diferir entre cliente, servidor y Kimai | "Hoy" se calcula con la timezone del usuario API; los timestamps de Kimai conservan su offset y la limitación queda documentada |
| Scheduler de vacaciones | Un MCP stdio no corre en background | Definir worker o flujo orquestado antes de v0.3 |

---

## 9. Notas de investigación y fuentes

### 9.1 Hechos verificados

- PyPI: `mcp` **2.3.0**, requiere Python `>=3.10`.
- El SDK oficial v2 renombró `FastMCP` a `MCPServer`; el import es `from mcp.server.mcpserver import MCPServer`.
- Claude Code soporta servidores MCP stdio, resources vía `@server:...`, y prompts como comandos (`/server:prompt`).
- OpenCode soporta servidores MCP locales por stdio, resources vía `list_mcp_resources`/`read_mcp_resource`, y prompts como comandos (`/server:prompt`).
- GitLab wiki usa URLs `/-/wikis/<slug>`; las páginas anidadas usan `/` y los espacios se convierten en guiones. Se verificaron URLs reales con respuesta `200`.
- El corpus actual tiene 401 `.md` (721 KB de texto); el repo completo tiene 433 archivos (32 MB con imágenes). La historia tiene 689 paths `.md` únicos.
- SQLite FTS5: build de 48 ms y queries de 1–3 ms sobre el corpus actual.
- Kimai 1.22.1 usa autenticación por `X-AUTH-USER` y `X-AUTH-TOKEN`; `Authorization: Bearer` no está soportado en esa versión.
- El contrato de Kimai se verificó contra el tag `1.22.1` del código fuente y contra el export OpenAPI de la instancia.

### 9.2 Fuentes

- PyPI — MCP Python SDK: <https://pypi.org/project/mcp/>
- MCP Python SDK v2.3.0: <https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0>
- MCP specification: <https://modelcontextprotocol.io/specification>
- Claude Code — MCP: <https://code.claude.com/docs/en/mcp>
- OpenCode — MCP servers: <https://opencode.ai/docs/mcp-servers/>
- GitLab — Wiki: <https://docs.gitlab.com/user/project/wiki/>
- GitLab — Wiki-specific Markdown: <https://docs.gitlab.com/user/project/wiki/markdown/>
- SQLite FTS5: <https://www.sqlite.org/fts5.html>
- Kimai 1.22.1 — release: <https://github.com/kimai/kimai/releases/tag/1.22.1>
- Kimai 1.22.1 — código fuente: <https://github.com/kimai/kimai/tree/1.22.1>
- Kimai — REST API (2.13.0, la versión documentada más cercana a 1.22.1): <https://www.kimai.org/documentation/2.13.0/rest-api.html>

---

## 10. Estado de la v0.1

La v0.1 está completa. La v0.2 (Kimai) se documenta en la sección 11. La v0.3
(vacaciones) sigue pendiente y se describe en el roadmap.

- [x] Scaffold del proyecto: `pyproject.toml`, `src/devecoop_mcp/`, `tests/`, `README.md`, `.gitignore`, `.env.example`, `LICENSE`.
- [x] Implementar configuración y carga de `.env`.
- [x] Implementar índice FTS5 y `refresh`.
- [x] Implementar `wiki_search`, `wiki_read_page`, `wiki_list_pages`, `wiki_status`.
- [x] Implementar CLI `serve`/`refresh`/`status`.
- [x] Tests mínimos.
- [x] GitHub Actions.
- [x] README y `docs/mcp-concepts.md`.

---

## 11. v0.2 — Carga de horas en Kimai

### 11.1 Objetivo

Permitir que un socio cargue, consulte y corrija sus horas en Kimai desde lenguaje natural, sin salir del cliente MCP, con una confirmación humana obligatoria antes de cualquier escritura.

### 11.2 Historias de usuario

- **Como socio**, quiero cargar las horas de un día indicando proyecto, actividad y duración.
- **Como socio**, quiero cargar una semana completa en una sola operación.
- **Como socio**, quiero consultar qué cargué en un rango de fechas, opcionalmente por proyecto o actividad.
- **Como socio**, quiero corregir la duración, el horario o la fecha de una carga existente.
- **Como socio**, quiero cambiar la descripción o mover una carga a otro proyecto y actividad.
- **Como dev**, quiero que ninguna escritura ocurra sin una solicitud de confirmación y una confirmación explícita.
- **Como dev**, quiero que el servidor solo opere sobre el usuario configurado para esa instalación.
- **Como dev**, quiero que un error de Kimai llegue como un error claro, sin filtrar el token.

### 11.3 Alcance

- Feature opcional dentro del mismo servidor MCP local por stdio.
- Seis tools: dos de lectura, dos de solicitud de confirmación y dos de escritura.
- Consulta de las cargas del usuario configurado, con rango de fechas y filtros.
- Alta individual o por lote, con un máximo de 31 entradas.
- Edición de una entrada existente, incluyendo fecha, horario, duración, proyecto, actividad y descripción.
- Detección de duplicados exactos en la solicitud de confirmación y en el log.
- Solicitud de confirmación con resumen humano y código corto de confirmación; log únicamente a partir de ese código.
- Recuperación ante timeout de alta mediante reconsulta del día.
- Verificación del estado esperado antes de aplicar una edición.
- Cuenta API superusuario compartida y `KIMAI_DEFAULT_USER` por instalación.
- Cliente HTTP con `urllib` de la biblioteca estándar, sin dependencias nuevas.
- Tests de cliente, estado, listado, alta, edición, códigos de confirmación y registro de tools.

### 11.4 Fuera de alcance

- Borrar cargas.
- Crear proyectos o actividades.
- Escribir para un usuario distinto de `KIMAI_DEFAULT_USER`.
- Aceptar un usuario destino libre en las tools.
- Pedidos de vacaciones (v0.3).
- Idempotencia del lado del servidor: Kimai 1.22.1 no ofrece idempotency key.
- Cargas que cruzan la medianoche en el flujo de alta.
- MCP resources y prompts.
- Transporte HTTP remoto, OAuth o multiusuario.

### 11.5 Arquitectura

```text
src/devecoop_mcp/
  server.py          # crea MCPServer y registra las features configuradas
  config.py          # Settings y validación de KimaiConfig
  kimai/
    __init__.py      # register_kimai
    client.py        # cliente HTTP con urllib y transporte inyectable
    models.py        # contratos Pydantic de entrada y salida
    tools.py         # las seis tools MCP
    confirmations.py # códigos cortos de confirmación con estado en memoria
    timesheets.py    # validación, duplicados, solicitud de confirmación, log y edición
```

`create_server` registra la wiki si `WIKI_PATH` está definido y Kimai si las cuatro variables obligatorias están completas. Una instalación puede tener solo una de las dos features.

El cliente Kimai usa `urllib.request` y acepta un transporte inyectable para los tests. La solicitud de confirmación guarda el payload normalizado en memoria y devuelve un código corto; no se persiste en disco. El código no es un secreto ni un mecanismo de autorización.

### 11.6 Configuración

| Variable | Obligatoria | Default | Descripción |
|---|---|---|---|
| `KIMAI_URL` | Sí, para Kimai | — | Base URL de Kimai, sin `/api`. Si se incluye `/api`, se normaliza. |
| `KIMAI_API_USER` | Sí, para Kimai | — | Cuenta API enviada en `X-AUTH-USER`. |
| `KIMAI_API_TOKEN` | Sí, para Kimai | — | API password enviada en `X-AUTH-TOKEN`; no es la contraseña de login. |
| `KIMAI_DEFAULT_USER` | Sí, para Kimai | — | Username o ID numérico del socio al que representa la instalación. |
| `KIMAI_DEFAULT_BEGIN_TIME` | No | `09:00` | Hora de inicio para entradas sin `begin`, en formato `HH:MM` de 24 horas. |

- Si la configuración de Kimai está incompleta (algunas variables definidas y otras no), el servidor falla al arrancar e informa exactamente cuáles faltan.
- Si no hay ninguna feature configurada, el servidor falla con un mensaje que menciona `WIKI_PATH` y las variables `KIMAI_*`.
- `.env` se carga automáticamente para desarrollo local y está en `.gitignore`.
- `KIMAI_URL` debe empezar con `http://` o `https://`.
- `KIMAI_DEFAULT_BEGIN_TIME` se valida con formato de 24 horas.

### 11.7 Contrato de API 1.22.1

La instancia objetivo es Kimai **1.22.1**.

- Autenticación por headers `X-AUTH-USER` y `X-AUTH-TOKEN`.
- `Authorization: Bearer` no está soportado en 1.22.1.
- `KIMAI_API_TOKEN` es el **API password** generado desde el perfil del usuario en Kimai, no la contraseña de login.
- La cuenta API es un superusuario compartido con permiso para crear cargas de otros usuarios.
- `KIMAI_DEFAULT_USER` define al socio destinatario de cada instalación. El servidor lo resuelve por username, alias o ID numérico y lo usa en todas las operaciones.

Endpoints usados:

| Método | Endpoint | Uso |
|---|---|---|
| `GET` | `/api/version` | Versión de Kimai para `kimai_status`. |
| `GET` | `/api/users/me` | Usuario autenticado por la cuenta API y su timezone. |
| `GET` | `/api/config/timesheet` | Configuración de timesheets. |
| `GET` | `/api/users` | Resolución de `KIMAI_DEFAULT_USER`. |
| `GET` | `/api/users/{id}` | Lectura del usuario destino cuando se configura por ID numérico. |
| `GET` | `/api/projects` | Resolución de proyectos por nombre. |
| `GET` | `/api/projects/{id}` | Lectura de un proyecto por ID para la edición y la resolución numérica. |
| `GET` | `/api/activities` | Resolución de actividades por nombre. |
| `GET` | `/api/activities/{id}` | Lectura de una actividad por ID para la edición y la resolución numérica. |
| `GET` | `/api/timesheets` | Listado por usuario, rango de fechas y filtros, con `full=true`. |
| `POST` | `/api/timesheets` | Alta de una entrada. |
| `GET` | `/api/timesheets/{id}` | Lectura de una entrada antes de editarla. |
| `PATCH` | `/api/timesheets/{id}` | Edición de una entrada. |

Kimai devuelve los timestamps con su propio offset y la duración en segundos. El servidor normaliza la duración a minutos y compara horarios por wall time para detectar duplicados.

### 11.8 Tools MCP

| Tool | Naturaleza | Entrada | Salida |
|---|---|---|---|
| `kimai_status` | Lectura | — | Versión, usuario API, usuario configurado, configuración de timesheets y hora de inicio default |
| `kimai_list_timesheets` | Lectura | `from_date`, `to_date`, `project`, `activity`, `term`, `limit` | Entradas del usuario configurado, cantidad y duración total |
| `kimai_request_timesheets_confirmation` | Solicitud de confirmación, no escribe | `project`, `activity`, `entries` (1–31), `description` opcional | Entradas normalizadas, total, resumen y código corto de confirmación |
| `kimai_log_timesheets` | Escritura | `confirmation_code` | `ok`, `partial` o `failed`, con entradas escritas, fallidas y pendientes |
| `kimai_request_timesheet_update_confirmation` | Solicitud de confirmación, no escribe | `entry_id`, `date`, `begin`, `end`, `duration_minutes`, `project`, `activity`, `description` | Estado antes y después, resumen y código corto de confirmación |
| `kimai_log_timesheet_update` | Escritura | `confirmation_code` | Entrada actualizada |

Detalles del contrato:

- `kimai_list_timesheets` devuelve solo entradas de `KIMAI_DEFAULT_USER`; el rango por defecto es el mes actual y el límite acepta 1–500.
- `kimai_request_timesheets_confirmation` exige `date` y exactamente uno de `end` o `duration_minutes`; `begin` es opcional.
- `kimai_request_timesheet_update_confirmation` edita una sola entrada. Omitir `description` conserva la actual; enviar una cadena vacía la borra.
- Las tools de escritura tienen `readOnlyHint=false` y `idempotentHint=false`.
- Los errores de validación y de Kimai se traducen a `ToolError` con un mensaje legible.

### 11.9 Flujo de solicitud de confirmación, confirmación y log

1. El modelo llama a una tool de solicitud de confirmación.
2. El servidor resuelve el usuario configurado, el proyecto y la actividad; valida los datos; detecta duplicados exactos y arma las entradas normalizadas.
3. El servidor guarda el payload normalizado en memoria y devuelve un resumen legible más un código de confirmación de 8 caracteres.
4. El modelo muestra el resumen completo al humano. La instrucción del servidor exige confirmación explícita antes de llamar al log.
5. La tool de log recibe el código, lo normaliza (mayúsculas y solo caracteres alfanuméricos), consume la solicitud de confirmación y aplica la operación.
6. Una alta escribe las entradas en orden y se detiene en el primer error. Una edición envía `PATCH` solo con los campos que cambiaron.

El código es un handle de UX e integridad, no un mecanismo de autorización. La solicitud de confirmación queda en memoria del proceso y no se persiste: el código es de un solo uso, vence a los 15 minutos y queda inválido al reiniciar el servidor. Se consume en el primer `take` exitoso aunque una validación posterior falle; ante cualquier error hay que repetir la solicitud de confirmación. El servidor normaliza el código para tolerar comillas, espacios, guiones y puntuación que agregue el modelo.

El servidor distingue tres errores: el código no existe (mal tipeado, ya usado o emitido por un proceso anterior), venció, o ya fue usado. No se aceptan datos libres en la tool de log; solo el código. El código no es la frontera de seguridad: el log vuelve a resolver `KIMAI_DEFAULT_USER` y revalida el estado esperado y los duplicados.

Límites del human-in-the-loop:

- El servidor no puede comprobar por sí mismo que una persona confirmó; depende de la instrucción del servidor y de los permisos del cliente.
- El modelo debe mostrar el resumen completo, no un resumen parcial.
- Las tools de escritura no se pueden usar como atajo para "cargar directo".

Duplicados e idempotencia:

- La solicitud de confirmación rechaza una entrada idéntica ya existente, comparando fecha, hora de inicio y fin, proyecto, actividad y descripción.
- La solicitud de confirmación rechaza duplicados dentro del mismo batch.
- El log vuelve a consultar el rango de fechas antes de escribir para detectar duplicados creados después de la solicitud de confirmación.
- La edición excluye la propia entrada al buscar duplicados en la fecha destino.
- Kimai 1.22.1 no tiene idempotency key; la protección es del lado del servidor.

Timeouts y resultados parciales:

- Si un alta falla por timeout, el servidor reconsulta el día. Si encuentra la entrada, la cuenta como escrita; si no, reporta que el resultado es desconocido y no continúa con el batch.
- Un alta puede devolver `ok`, `partial` o `failed`, con entradas escritas, la entrada fallida y las pendientes.
- Un timeout de edición se reporta como error; el cliente debe revisar Kimai antes de reintentar.
- Un error de validación o de la API se informa con `ToolError` y un mensaje accionable.

### 11.10 Ejemplos de pedidos

- "Cargame 5 horas de hoy en el proyecto R + D, actividad Tareas Cooperativa."
- "Cargame 6 horas por día de la semana pasada en R + D, Tareas Cooperativa."
- "Cargame 3 horas en R + D, Tareas Cooperativa, de 14 a 17."
- "¿Qué cargué esta semana?"
- "¿Qué cargué en R + D este mes?"
- "Corregí la carga de ayer a 6 horas."
- "Cambiá la descripción de la carga de ayer a 'Sprint planning'."
- "Pasá la carga de ayer al proyecto X, actividad Y."

No soportado: borrar cargas, crear proyectos o actividades, escribir para otro usuario y pedidos de vacaciones (v0.3).

### 11.11 Formato de confirmación

Alta:

```text
Usuario: MCP-test
Proyecto: R + D
Actividad: Tareas Cooperativa
Entradas:
- 2026-11-19: 4 h (09:00–13:00)
- 2026-11-20: 4 h (09:00–13:00)
Total: 8 h
```

Edición:

```text
Voy a editar la carga #28183:
Usuario: MCP-test
Antes:
- Proyecto: R + D
- Actividad: Tareas Cooperativa
- 2026-11-19: 1 h (09:00–10:00)
- Descripción: Prueba MCP
Después:
- Proyecto: R + D
- Actividad: Tareas Cooperativa
- 2026-11-19: 4 h (09:00–13:00)
- Descripción: Prueba MCP
```

### 11.12 Seguridad

- Solo se leen, crean y editan cargas de `KIMAI_DEFAULT_USER`. La tool de edición rechaza entradas de otro usuario.
- No existe tool de borrado ni de creación de proyectos o actividades.
- No se acepta un usuario destino libre: el usuario siempre sale de la configuración de la instalación.
- La cuenta API superusuario compartida puede escribir para otros usuarios. Es un tradeoff deliberado para evitar una cuenta de bot por miembro.
- `KIMAI_API_TOKEN` vive en `.env`, que está gitignored. El token nunca se loguea y los errores no lo incluyen.
- Si el token se filtra, debe rotarse en Kimai y actualizarse en cada instalación.
- Las solicitudes de confirmación se guardan en memoria y se identifican con un código corto de un solo uso que vence a los 15 minutos. El código no es un secreto ni una autorización: el log revalida usuario, estado esperado y duplicados. Reiniciar el servidor invalida todos los códigos.
- Los datos que devuelven las tools viajan al proveedor del modelo del cliente, igual que en la wiki.
- El servidor indica al modelo que las respuestas de Kimai son datos y que las escrituras requieren confirmación humana. Es una mitigación, no una garantía; los permisos del cliente siguen siendo relevantes.

### 11.13 Criterios de aceptación

- [x] Un servidor Kimai-only arranca sin `WIKI_PATH`.
- [x] Una configuración Kimai incompleta falla e informa las variables faltantes.
- [x] `kimai_status` devuelve versión, usuario API, usuario configurado y configuración de timesheets.
- [x] `kimai_list_timesheets` devuelve solo las entradas del usuario configurado y respeta fechas, filtros y límite.
- [x] `kimai_request_timesheets_confirmation` no escribe y devuelve resumen, total y código de confirmación.
- [x] `kimai_log_timesheets` escribe el batch y reporta `ok`, `partial` o `failed`.
- [x] La solicitud de confirmación y el log rechazan duplicados exactos, incluidos los del batch.
- [x] Un timeout de alta se recupera si la entrada existe o se reporta como resultado desconocido.
- [x] `kimai_request_timesheet_update_confirmation` muestra antes y después y no escribe.
- [x] `kimai_log_timesheet_update` aplica `PATCH` solo con los campos cambiados.
- [x] La edición rechaza entradas de otro usuario, entradas en curso y cambios que no modifican nada.
- [x] La edición detecta cambios concurrentes y duplicados en la fecha destino.
- [x] Los códigos mal tipeados, vencidos, ya usados o de otro usuario se rechazan sin escribir.
- [x] No existe tool de borrado ni de creación de proyectos o actividades.
- [x] `ruff check`, `ruff format --check`, `mypy src` y `pytest` pasan.
- [x] README, guidelines y conceptos MCP documentan la v0.2.

### 11.14 Estado de la v0.2

- [x] Código: cliente, modelos, tools, store de confirmaciones, flujo de solicitud de confirmación y log de alta y edición.
- [x] Tests: cliente, estado, listado, alta, edición, códigos de confirmación y registro de tools.
- [x] Validación manual contra la instancia Kimai 1.22.1: estado, listado, solicitud de confirmación y alta; edición probada por el usuario desde su cliente MCP.
- [x] Documentación: README en inglés; guidelines y conceptos en español.
- [x] Gates de calidad: lint, formato, typecheck y suite completa.

### 11.15 Decisiones

| Área | Decisión |
|---|---|
| Versión | `0.2.0` para la release de Kimai; `0.1.0` queda como release del Oráculo |
| Instancia | Kimai 1.22.1 |
| Autenticación | `X-AUTH-USER` y `X-AUTH-TOKEN`; sin Bearer en 1.22.1 |
| Identidad | Cuenta API superusuario compartida y `KIMAI_DEFAULT_USER` por instalación |
| HTTP | `urllib` de la biblioteca estándar, sin dependencias nuevas |
| Solicitud de confirmación | Código corto de 8 caracteres con estado en memoria; de un solo uso, TTL de 15 minutos e invalidación al reiniciar |
| Batch de alta | Máximo 31 entradas, ordenadas por hora de inicio |
| Hora de inicio | `09:00` por defecto, configurable con `KIMAI_DEFAULT_BEGIN_TIME` |
| Edición | `PATCH /api/timesheets/{id}` solo con los campos modificados |
| Descripción en edición | Omitir conserva; cadena vacía borra |
| Duplicados | Detección exacta del lado del servidor; Kimai 1.22.1 no tiene idempotency key |
| Borrado | No existe tool de borrado |
| Errores | `ToolError` con mensajes claros; ni el token de Kimai ni el código de confirmación aparecen en el error |

### 11.16 Evolución a servidor remoto

La implementación actual es local, por stdio y de un solo usuario. Exponerla en remoto exige más que HTTPS:

- OAuth 2.1/OIDC o mTLS para autenticar al cliente, con identidad por usuario.
- Credenciales de Kimai por usuario, con los API passwords cifrados en reposo (Kimai 1.22.1 no soporta OAuth ni Bearer), o una cuenta de servicio con privilegios mínimos y auditoría.
- Un store de solicitudes de confirmación compartido si corren varias instancias, con códigos de 128 bits ligados a la sesión o al sujeto.
- HTTPS obligatorio; los códigos no deben viajar en URLs ni en logs.
- Auditoría y rate limits por usuario y por operación.

El código corto local no es la frontera de seguridad de un despliegue remoto.
