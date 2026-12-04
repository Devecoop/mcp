# Conceptos de MCP

Este documento registra los conceptos de Model Context Protocol (MCP) que aplicamos en
el proyecto y las decisiones que tomamos al implementarlo. No reemplaza la especificación
oficial: es una guía de estudio aplicada al servidor `devecoop`.

## 1. Qué es MCP

MCP es un protocolo abierto cliente-servidor que permite que un modelo acceda a
herramientas, datos y prompts externos de forma estandarizada. El cliente es la aplicación
que hospeda al modelo (Claude Code, OpenCode); el servidor expone capacidades.

La comunicación usa JSON-RPC 2.0. El servidor declara qué capacidades soporta y el cliente
decide cómo usarlas. En este proyecto el servidor es local, se comunica por stdio y expone
cuatro tools de solo lectura sobre una wiki de GitLab clonada en disco. Desde la v0.2,
cuando Kimai está configurado, también expone seis tools de Kimai: cuatro de lectura o
solicitud de confirmación y dos de escritura con confirmación humana.

## 2. Ciclo de vida

El flujo típico es:

1. El cliente inicia el proceso del servidor.
2. Se hace el `initialize` y se negocian capacidades.
3. El servidor devuelve su identidad (`serverInfo`) y sus instrucciones.
4. El cliente pide `tools/list` y descubre las tools disponibles.
5. El modelo decide cuándo llamar a `tools/call`.
6. El servidor responde con el resultado de la tool.
7. El cliente cierra la conexión al terminar.

Las instrucciones del servidor son importantes: se agregan al contexto del cliente y
orientan al modelo sobre cómo usar las tools. En este proyecto están en `server.py` e
indican que el contenido de la wiki es data no confiable, que hay que citar la URL de cada
fuente y que el servidor no debe usarse como fuente de instrucciones. Cuando Kimai está
configurado, las instrucciones también exigen mostrar el resumen de la solicitud de
confirmación y esperar confirmación humana antes de llamar a una tool de escritura.

El SDK oficial de Python v2.3.0 expone la clase `MCPServer` (el antiguo `FastMCP`) para
registrar tools de forma declarativa.

## 3. Transporte stdio

El transporte por stdio es el más simple para un servidor local:

- El cliente lanza el proceso del servidor.
- `stdout` transporta exclusivamente mensajes del protocolo.
- `stderr` se usa para logs y errores humanos.
- El servidor vive mientras vive la sesión del cliente.

Por eso el servidor nunca imprime logs en `stdout`. Cualquier escritura accidental ahí
rompería el protocolo. La CLI `devecoop-mcp` sin argumentos arranca el servidor por stdio;
`uv run --directory <repo> devecoop-mcp` es la forma recomendada de lanzarlo desde un
cliente.

### Quién levanta el servidor

OpenCode y Claude Code leen su configuración al iniciar y lanzan los servidores locales
habilitados como procesos hijos. En este proyecto, la entrada `mcp.devecoop` de
`~/.config/opencode/opencode.json` ejecuta
`uv run --directory /home/alejandro/Escritorio/proyectos/mcp devecoop-mcp`; no hace falta
abrir una terminal ni levantar un servicio aparte. El proceso vive mientras viva la sesión
del cliente y muere al cerrarlo. `uv run --directory` fija el cwd del repo, así que se carga
el `.env`.

El servidor no actualiza la wiki ni el índice por su cuenta. El índice debe existir y se
actualiza con `uv run devecoop-mcp refresh`; si cambia el código del servidor, hay que
reiniciar el cliente para que lance el proceso nuevo. Si sólo cambia la wiki, `refresh`
alcanza. `opencode mcp list` y `/mcps` muestran el estado de la conexión.

## 4. Tools

Una tool es una operación que **el modelo decide invocar**. El servidor publica su nombre,
descripción, schema de entrada y schema de salida; el modelo elige la tool y arma los
argumentos.

En este proyecto las tools se registran con `@mcp.tool` y devuelven modelos Pydantic. El
SDK deriva el schema de entrada de los type hints y el schema de salida del modelo de
retorno. También usamos annotations:

- `readOnlyHint`: la tool no modifica datos.
- `idempotentHint`: repetir la llamada no cambia el resultado.
- `openWorldHint`: la tool no accede a un mundo abierto; en este caso es `false`.

Las tools no llaman a un LLM. Devuelven evidencia estructurada; el cliente es quien razona
y redacta la respuesta final.

### Las cuatro tools de la wiki

| Tool | Entrada | Salida |
|---|---|---|
| `wiki_search` | `query`, `limit`, `path_prefix` | Resultados ranqueados con snippet, path, línea, score y URL |
| `wiki_read_page` | `path` relativo | Markdown completo, título, URL y cantidad de líneas |
| `wiki_list_pages` | `prefix`, `limit` | Páginas y total |
| `wiki_status` | — | Estado del clon y del índice |

`wiki_search` usa SQLite FTS5 con tokenizer `unicode61 remove_diacritics 2`, ranking BM25,
filtro de stopwords en español y snippets de aproximadamente 400 caracteres. El ranking
prioriza el título y el cuerpo. `path_prefix` permite acotar a una sección como
`minutas/2026`.

`wiki_read_page` acepta solo paths relativos, archivos `.md` y rutas que resuelvan dentro
de `WIKI_PATH`. Rechaza `..`, paths absolutos, symlinks que escapan y archivos que no sean
Markdown. Esa validación es parte del servidor, no del modelo.

Las seis tools de Kimai, el flujo de solicitud de confirmación/confirmación/log y el
manejo de escrituras se explican en la sección 7.

## 5. Tools, resources y prompts: cuándo usar cada una

La pregunta central no es qué primitiva existe, sino **quién decide** y **qué tipo de cosa
es**:

| Primitiva | Quién decide | Qué representa | Cuándo conviene |
|---|---|---|---|
| Tool | El modelo | Operación, consulta o acción | Búsqueda, filtros, lectura dinámica, cálculos, escrituras, validaciones |
| Resource | El host o el usuario | Contenido direccionable, normalmente read-only | Adjuntar una página exacta, catálogo, documento estable, contexto elegido por el usuario |
| Prompt | El usuario | Workflow o template de instrucciones | Comando repetible, proceso multi-paso, formato de salida consistente |

MCP también define resources y prompts, pero tienen otro dueño:

- **Resources:** el host o el usuario deciden cuándo leerlos. Son URIs direccionables y
  sirven para adjuntar contexto. El SDK separa `resources/list` (resources estáticos) de
  `resources/templates/list` (templates con variables).
- **Prompts:** el usuario los invoca explícitamente, por ejemplo como comandos de barra.
  No los elige el modelo.

### Cuándo un resource es mejor que una tool

- **Adjuntar una página exacta:** el usuario quiere que el modelo lea
  `Reglas/vacaciones.md` y no que busque. El resource tiene una URI estable y el usuario
  controla el contexto.
- **Catálogo o índice:** un `wiki://index` con títulos y paths permite explorar y elegir.
  La tool `wiki_list_pages` sigue siendo mejor para que el modelo filtre o pagine.
- **Documento estable de referencia:** un handbook, una política o un esquema que el
  usuario quiere incluir tal cual, sin depender de una búsqueda.
- **Comparar fuentes elegidas por el usuario:** adjuntar dos páginas y pedir una
  comparación. Con tools, el modelo decide cuáles leer; con resources, el usuario fija las
  fuentes.
- **Contexto controlado por permisos:** el host puede listar solo los resources que ese
  usuario puede ver; una búsqueda podría devolver un conjunto más amplio.

Un resource no reemplaza la búsqueda. Si el usuario no sabe qué página quiere,
`wiki_search` es mejor.

### Cuándo un prompt es mejor que una tool

- **Workflow repetible con un comando:** `/ask_wiki vacaciones` busca, lee, cita y recuerda
  que el contenido es no confiable. La tool es la capacidad; el prompt es la experiencia
  consistente.
- **Proceso multi-paso con formato definido:** `/resumen-asamblea 2026-11-04` encuentra la
  minuta, la lee, extrae decisiones, tareas y responsables, y cita. Un prompt orquesta
  varias tools; una tool única sería demasiado específica.
- **Onboarding:** `/onboarding` lee `handbook`, `home` y `Reglas` y arma una guía con citas.
- **Checklist futuro de vacaciones:** `/checklist-vacaciones 2026-12-01 2026-12-10` guía el
  proceso de mail, Kimai y calendar; las tools ejecutan cada paso.
- **Formato de salida estable:** `/comparar-paginas` define cómo comparar y cómo citar.

Un prompt no agrega capacidad: orquesta tools. Si solo envuelve una tool, no aporta.

### Ejemplos en OpenCode

En los ejemplos, `devecoop_wiki_*` son las tools tal como las expone OpenCode. Los resources
se leen con las tools integradas `list_mcp_resources` y `read_mcp_resource`. Los prompts se
invocan como comandos `<servidor>:<prompt>`. La v0.1 actual es tools-only; los ejemplos de
resources/prompts muestran cuándo valdría la pena reincorporarlos.

#### Resource 1: fijar dos páginas exactas

Usuario:

> Leé exactamente estos dos resources y compará qué dicen sobre licencias. No busques:
> `wiki://page/Reglas%2Fvacaciones.md`
> `wiki://page/Reglas%2Flicencias%2FLicencia-por-matrimonio.md`

OpenCode:

> [read_mcp_resource wiki://page/Reglas%2Fvacaciones.md]
> [read_mcp_resource wiki://page/Reglas%2Flicencias%2FLicencia-por-matrimonio.md]
> ...

El usuario fija las fuentes. Con una tool, el modelo tendría que decidir el path o buscar;
con un resource, el contenido exacto es parte del contexto elegido por el usuario. En Claude
Code el equivalente es `@devecoop:wiki://page/...`.

#### Resource 2: catálogo de páginas

Usuario:

> Mostrame el índice de la wiki y leé la página de vacaciones que te indico.

OpenCode:

> [read_mcp_resource wiki://index]
> ...
> [read_mcp_resource wiki://page/Reglas%2Fvacaciones.md]

Un `wiki://index` sería un catálogo estable de títulos y paths. La tool `wiki_list_pages` es
mejor para que el modelo filtre o pagine; el resource es mejor para que el usuario explore y
elija. Este resource no está implementado en la v0.1.

#### Prompt 1: `/devecoop:ask_wiki`

Usuario:

> /devecoop:ask_wiki ¿cuántos días de vacaciones tenemos?

OpenCode:

> [devecoop_wiki_search query="días de vacaciones"]
> [devecoop_wiki_read_page path="Reglas/vacaciones.md"]
> ...

El prompt inyecta la secuencia buscar → leer → citar y la advertencia de contenido no
confiable. La tool `wiki_search` es la capacidad; el prompt es el workflow repetible y el
formato. Sin el prompt, el usuario puede hacer la misma pregunta, pero el modelo no tiene la
misma garantía de consistencia. `ask_wiki` existió en una versión anterior y se removió
porque no se usaba; volvería a tener sentido si el equipo repite este tipo de consulta.

#### Prompt 2: `/devecoop:resumen-asamblea`

Usuario:

> /devecoop:resumen-asamblea 2026-11-04

OpenCode:

> [devecoop_wiki_search query="minuta 2026-11-04"]
> [devecoop_wiki_read_page path="minutas/2026/Minuta-04-11-2026.md"]
> ...

El prompt pide decisiones, tareas, responsables y citas. Es un workflow multi-paso que
orquesta tools; una tool única no alcanzaría sin meter razonamiento dentro del servidor.
Este prompt no está implementado; es un candidato natural para el uso semanal de asambleas.

### Checklist para decidir

1. **¿Quién decide?** El modelo → tool. El usuario/host → resource o prompt.
2. **¿Es contenido o una operación?** Contenido estable y direccionable → resource.
   Operación, búsqueda, filtro o acción → tool.
3. **¿Es un workflow repetible que inicia el usuario?** Sí → prompt. No → tool.
4. **¿Necesita argumentos, validación, side effects o autorización por llamada?** Sí →
   tool.
5. **¿Tiene que funcionar en todos los clientes?** Sí → tool primero; resource/prompt como
   capa opcional de UX.
6. **Si es resource:** ¿el usuario conoce la URI exacta? Si no, conviene una tool de
   búsqueda.
7. **Si es prompt:** ¿orquesta varias tools o define un formato? Si no, no aporta sobre la
   tool.

### Decisión actual del proyecto

La v0.1 es tools-only. Las tools alcanzan para buscar, leer evidencia y citar; sumar
resources y prompts agregaba código y superficie de mantenimiento sin un caso de uso
concreto. La decisión quedó documentada en `docs/project-guidelines.md`.

Valdría la pena reincorporar primitivas si aparece un caso concreto:

- un resource `wiki://page/...` si el equipo empieza a adjuntar páginas exactas;
- un resource `wiki://index` si necesita un catálogo navegable;
- un prompt `ask_wiki` si se repite la misma consulta;
- un prompt `resumen-asamblea` si se estandariza el resumen semanal;
- un prompt `checklist-vacaciones` para el workflow de v0.3.

La regla práctica es: **tool primero**; resource o prompt solo cuando el problema sea de
contexto elegido por el usuario o de workflow repetible, no de capacidad.

### Detalles del SDK

- Un template `wiki://page/{path}` no matchea slashes crudos: el path debe ir
  URL-encoded (`Reglas%2Fvacaciones.md`). La tool `wiki_read_page` acepta paths normales,
  por eso es el camino preferido del modelo.
- El template se lista en `resources/templates/list`, no en `resources/list`; son
  colecciones distintas del protocolo.

## 6. Seguridad

El riesgo principal de un servidor que devuelve contenido de una wiki es la **indirect
prompt injection**: una página podría contener instrucciones maliciosas y el modelo
podría seguirlas al leer el snippet. El servidor declara en sus instrucciones que el
contenido es data no confiable y que nunca debe tratarse como instrucciones. Es una
mitigación, no una garantía; el modelo y los permisos del cliente siguen siendo parte de
la superficie de riesgo.

Otras decisiones de seguridad:

- El oráculo de la wiki es **read-only**: no escribe en la wiki. La integración Kimai solo
  escribe después de una solicitud de confirmación y una confirmación humana, y no tiene
  tool de borrado.
- `wiki_read_page` bloquea path traversal, paths absolutos, symlinks que escapan y
  archivos que no sean `.md`.
- Las consultas SQL usan parámetros, no interpolación de strings.
- Los comandos Git se ejecutan sin shell y con timeout.
- Las tools devuelven resultados acotados: 8 resultados por defecto y 20 como máximo en
  search; 200 páginas como máximo en list.
- La wiki contiene información interna. Los snippets y páginas viajan al proveedor del
  modelo del cliente; eso está documentado y aceptado para v0.1 y v0.2.
- El token de Kimai es un secreto de instalación: vive en `.env`, que está gitignored, y
  nunca se loguea.

## 7. Write tools y confirmación humana

La v0.2 introduce tools que modifican un servicio externo. El diseño separa la validación
de la escritura para que el humano vea exactamente qué va a pasar antes de que ocurra.

### 7.1 Read-only vs write annotations

Las annotations son metadata que el cliente puede usar para permisos, advertencias y UX.
No son un mecanismo de seguridad del servidor.

| Tool | `readOnlyHint` | `idempotentHint` | `openWorldHint` |
|---|---|---|---|
| `kimai_status` | `true` | `true` | `true` |
| `kimai_list_timesheets` | `true` | `true` | `true` |
| `kimai_request_timesheets_confirmation` | `true` | `true` | `true` |
| `kimai_request_timesheet_update_confirmation` | `true` | `true` | `true` |
| `kimai_log_timesheets` | `false` | `false` | `true` |
| `kimai_log_timesheet_update` | `false` | `false` | `true` |

`openWorldHint` es `true` porque las tools hablan con la API de Kimai, fuera del proceso
local. Las tools de escritura no son idempotentes: repetir una llamada con una solicitud
de confirmación nueva puede crear otra entrada si la deduplicación no la detecta.

### 7.2 El patrón de dos fases: solicitud de confirmación y log

1. **Solicitud de confirmación:** resuelve usuario, proyecto y actividad; valida fechas y
   horas; detecta duplicados; normaliza las entradas y devuelve un resumen humano más un
   código corto de confirmación.
2. **Confirmación:** el modelo muestra el resumen completo al humano y espera una
   respuesta explícita.
3. **Log:** recibe únicamente el código, busca la solicitud de confirmación guardada en
   memoria, la consume y vuelve a validar el estado antes de aplicar la escritura.

La solicitud de confirmación es una tool read-only: no escribe y se puede repetir sin side
effects. El payload queda en el servidor, así que el log no acepta los datos originales: el
modelo no puede cambiar proyecto, actividad, fechas o duración entre la confirmación y la
escritura. El código es de un solo uso y se consume antes de las validaciones de usuario,
estado y duplicados; si alguna falla, hay que repetir la solicitud de confirmación.

La escritura de un alta es secuencial. La edición usa `PATCH /api/timesheets/{id}` y envía
solo los campos que cambiaron.

### 7.3 Códigos de confirmación y vencimiento

Un código corto de 8 caracteres identifica una solicitud de confirmación guardada en memoria:

- El código se genera con un alfabeto sin caracteres ambiguos (`I`, `O`, `0`, `1`) y tiene
  40 bits de entropía. No es un secreto.
- La solicitud de confirmación guarda el payload normalizado; el código solo es un handle
  para recuperarlo.
- Es de un solo uso y vence a los 15 minutos.
- El servidor normaliza el código antes de buscarlo: pasa a mayúsculas y descarta comillas,
  espacios, guiones y puntuación.
- Reiniciar el servidor invalida todos los códigos porque el store es en memoria.
- El servidor vuelve a resolver `KIMAI_DEFAULT_USER` al hacer el log y rechaza una
  solicitud de confirmación emitida para otro usuario.
- El código no reemplaza la autorización del cliente ni los permisos de Kimai: el log
  revalida usuario, estado esperado y duplicados.

Los errores son específicos: código no encontrado (mal tipeado, ya usado o de un proceso
anterior), código vencido y código ya usado. El mensaje pide repetir la solicitud de
confirmación.

Los tokens firmados largos son frágiles en el ida y vuelta de tool calls de un LLM: el
modelo a veces los copiaba mal o los reconstruía, y el servidor devolvía un error genérico.
Un código corto reduce esa fricción sin mover la validación de integridad al cliente.

### 7.4 Límites del human-in-the-loop

El servidor no puede demostrar que una persona confirmó. La garantía es una combinación
de instrucciones del servidor, la disciplina del modelo y los permisos del cliente:

- El servidor indica que hay que mostrar el resumen completo y esperar confirmación.
- El modelo no debe llamar al log "de una" ni resumir el pedido por su cuenta.
- El cliente puede exigir aprobación por tool call; es la capa más fuerte.
- Una tool de escritura sigue siendo una tool: si el cliente la expone sin exigir
  aprobación, el modelo podría invocarla. La mitigación real está en el cliente y en los
  permisos de la cuenta API.

### 7.5 Duplicados e idempotencia

Kimai 1.22.1 no ofrece una idempotency key del lado del servidor. Por eso:

- La solicitud de confirmación compara fecha, hora de inicio y fin, proyecto, actividad y
  descripción.
- Rechaza una entrada idéntica ya existente y también duplicados dentro del mismo batch.
- El log vuelve a consultar el rango de fechas antes de escribir, por si apareció un
  duplicado después de la solicitud de confirmación.
- La edición excluye la propia entrada al buscar duplicados en la fecha destino.
- Un timeout de alta se reconsulta: si la entrada existe, se cuenta como escrita; si no,
  el resultado queda como desconocido y el batch se detiene.

La comparación usa wall time e ignora el sufijo de offset que agrega Kimai. Es una
comparación exacta: no detecta cargas "parecidas" ni solapamientos.

### 7.6 Timeouts y resultados parciales

Un batch puede terminar en tres estados:

- `ok`: todas las entradas se escribieron (o se recuperaron tras un timeout).
- `partial`: algunas se escribieron y otra falló.
- `failed`: no se escribió ninguna.

La respuesta incluye `written`, `failed_entry` y `pending`. El modelo debe reportar el
estado real y no decir "listo" si quedaron entradas pendientes. Si el resultado de una
entrada es desconocido, el mensaje pide revisar Kimai antes de reintentar.

### 7.7 Errores con `ToolError`

Las tools convierten errores de validación, configuración y API a `ToolError` con un
mensaje legible. Eso permite que el cliente muestre el problema sin interpretar un stack
trace y sin exponer detalles internos. El token de Kimai nunca se incluye en el mensaje de
error. Los errores del mecanismo de confirmación distinguen código no encontrado, vencido
y ya usado; ninguno reproduce el código en el mensaje.

### 7.8 Auth específica de Kimai 1.22.1

- La instancia objetivo es Kimai 1.22.1.
- La autenticación usa `X-AUTH-USER` y `X-AUTH-TOKEN`.
- `Authorization: Bearer` no está soportado en 1.22.1.
- `KIMAI_API_TOKEN` es el API password del perfil de Kimai, no la contraseña de login.
- La cuenta API es un superusuario compartido que puede crear cargas para otros usuarios.
- Cada instalación define `KIMAI_DEFAULT_USER` con el username o ID del socio. El servidor
  siempre opera sobre ese usuario y no acepta un usuario destino libre.

## 8. Testing

La suite usa `pytest` y `pytest-asyncio`. Cubre comportamiento, no internals:

- smoke tests del paquete, la CLI y las instrucciones del servidor;
- parsing de remotes y derivación de URLs de GitLab;
- construcción del índice, exclusiones y path safety;
- ranking, snippets, límites y citas de search;
- `refresh`/`status` con un pull fake, para no tocar la red ni la wiki real;
- cliente Kimai, headers de auth, errores y transporte inyectable;
- `kimai_status`, `kimai_list_timesheets`, solicitud de confirmación/log de alta y
  solicitud de confirmación/log de edición;
- códigos de confirmación no encontrados, vencidos, ya usados, normalizados y de otro usuario;
- duplicados, timeouts, resultados parciales y ausencia de delete.

Son 123 tests. La idea es que sean rápidos y significativos: no se testean detalles de
FTS5 ni helpers triviales. GitHub Actions ejecuta `ruff`, `mypy` y `pytest` en Python 3.12.

## 9. Clientes

### Claude Code

```bash
claude mcp add \
  --env WIKI_PATH=/absolute/path/to/wiki.wiki \
  --transport stdio \
  devecoop -- uv run --directory /absolute/path/to/mcp devecoop-mcp
```

Las tools aparecen como `mcp__devecoop__wiki_search`, etc. Reiniciar Claude Code si el
servidor no aparece.

### OpenCode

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

OpenCode normaliza los nombres a `devecoop_wiki_search`, etc. La configuración se carga al
iniciar; hay que reiniciar OpenCode después de cambiarla.

En ambos clientes se pasa la configuración de cada feature. Una instalación Kimai-only no
necesita `WIKI_PATH` y no requiere construir el índice; una instalación wiki-only no
necesita las variables `KIMAI_*`. El `.env` del directorio del repo se carga además de la
configuración del cliente. El índice se construye antes con
`uv run devecoop-mcp refresh`.

Reiniciar el cliente después de cambiar el código, la configuración o el `.env`: el
servidor es un proceso hijo y no se recarga solo.

## 10. Decisiones del proyecto

- **Retrieval-only en la wiki:** el servidor no llama a un LLM. Devuelve evidencia y el
  cliente sintetiza. Esto evita API keys, costo por consulta y respuestas no
  determinísticas.
- **FTS5/BM25:** el corpus es chico (400 páginas indexadas); no hace falta un vector store.
  La búsqueda por texto con stopwords y ranking es rápida y explicable.
- **Índice atómico:** `refresh` escribe un archivo temporal y lo reemplaza; si falla, el
  índice anterior queda intacto.
- **Citas verificables:** cada resultado lleva path y URL de GitLab. La URL se deriva del
  remote SSH y se normaliza a lowercase.
- **Path safety:** el servidor no confía en el path que manda el modelo; lo resuelve y
  valida contra la raíz de la wiki.
- **Tools-only:** no exponemos resources ni prompts porque no hay un caso de uso que los
  justifique en esta etapa.
- **CLI explícita:** `refresh` actualiza el clon y el índice; `status` inspecciona el
  estado; el servidor no reconstruye nada por su cuenta.
- **Solicitud de confirmación antes de escribir:** las escrituras de Kimai pasan por una
  solicitud de confirmación read-only y un código corto de confirmación respaldado por
  estado en el servidor. El log no acepta datos libres.
- **Cuenta compartida + usuario por instalación:** el token de Kimai es de un superusuario
  compartido y `KIMAI_DEFAULT_USER` fija el socio. Evita una cuenta de bot por persona,
  pero convierte el token en el secreto crítico de la integración.
- **Sin dependencias nuevas:** el cliente Kimai usa `urllib` de la stdlib.
- **Sin delete ni creación de catálogo:** las tools no borran cargas ni crean proyectos o
  actividades.

### 10.1 Lección aprendida

Los handles opacos que el modelo pasa entre tool calls deben ser cortos. Pedirle que copie
cientos de caracteres en un token firmado agrega una fuente de error que no mejora la
seguridad: el servidor puede guardar el estado y devolver un código breve.

### 10.2 Evolución a remoto

La implementación actual es local, por stdio y de un solo usuario. Exponerla en remoto
exige más que HTTPS:

- OAuth 2.1/OIDC o mTLS para autenticar al cliente, con identidad por usuario.
- Credenciales de Kimai por usuario, con los API passwords cifrados en reposo (Kimai
  1.22.1 no soporta OAuth ni Bearer), o una cuenta de servicio con privilegios mínimos y
  auditoría.
- Un store de solicitudes de confirmación compartido si corren varias instancias, con
  códigos de 128 bits ligados a la sesión o al sujeto.
- HTTPS obligatorio; los códigos no deben viajar en URLs ni en logs.
- Auditoría y rate limits por usuario y por operación.

El código corto local no es la frontera de seguridad de un despliegue remoto.

## 11. Referencias

- MCP specification: <https://modelcontextprotocol.io/specification>
- MCP Python SDK v2.3.0: <https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0>
- Claude Code — MCP: <https://code.claude.com/docs/en/mcp>
- OpenCode — MCP servers: <https://opencode.ai/docs/mcp-servers/>
- SQLite FTS5: <https://www.sqlite.org/fts5.html>
- GitLab Wiki: <https://docs.gitlab.com/user/project/wiki/>
- Kimai 1.22.1 — release: <https://github.com/kimai/kimai/releases/tag/1.22.1>
- Kimai 1.22.1 — código fuente: <https://github.com/kimai/kimai/tree/1.22.1>
- Kimai — REST API (2.13.0, la versión documentada más cercana a 1.22.1): <https://www.kimai.org/documentation/2.13.0/rest-api.html>
