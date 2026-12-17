# MLS Toolbox Code Assessment

Microservicio para análisis automatizado de calidad de código Python, enfocada en proyectos de Machine Learning. Evalúa múltiples métricas: complejidad ciclomática, mantenibilidad, cohesión a nivel de módulos y paquetes, y detección de etapas del pipeline.

## Endpoints

### `POST /api/upload`
Sube código Python (ZIP o repositorio Git) y obtiene:
- `auto_detected_pipeline`: Etapas ML detectadas automáticamente
- `session_id`: Identificador de sesión
- `tree_structure`: Estructura de archivos

**Formato esperado (`multipart/form-data`):**
- `file`: archivo `.zip` con el código fuente
- `git_url`: URL `http(s)` de repositorio Git terminada en `.git`
- Enviar **solo uno** de los dos campos anteriores

**Límites y validaciones de seguridad:**
- Tamaño máximo de subida: `MAX_UPLOAD_SIZE_BYTES` (default 50 MB), rechazado por Flask antes de llegar a la lógica de la app.
- ZIPs: entradas con rutas `..`/absolutas se rechazan (zip slip), y el tamaño total descomprimido no puede superar `MAX_ZIP_UNCOMPRESSED_SIZE_BYTES` (default 500 MB, protección contra zip bombs).
- `git_url`: el host se resuelve y se rechaza si apunta a una dirección privada/loopback/link-local (protección SSRF, p. ej. contra `localhost`, rangos `10.0.0.0/8`, o el endpoint de metadata `169.254.169.254`).

### `POST /api/analyze/<session_id>`
Ejecuta analizadores sobre sesión existente:
```json
{
  "analyzers": ["pylint", "radon_cc", "pipeline", "scpm"],
  "pipeline_overrides": {
    "file_stages": {"path/file.py": ["data_collection"]},
    "excluded_files": ["tests/"]
  }
}
```

Nota: el análisis requiere al menos un archivo con etapas asignadas (auto-detectadas o manuales).

Excepción: si `analyzers` contiene solo `pipeline`, la ejecución puede continuar aunque el scope esté vacío (útil para inspeccionar un pipeline incompleto).

### Fuente única de verdad (stages/phases)

- La definición oficial de stages, phases y required stages vive en:
  - `src/analyzers/pipeline/pipeline_stages.json`
- Los overrides (`pipeline_overrides.file_stages`) se validan contra ese JSON.
- `required_stages` también se toma de ese JSON para calcular `is_valid_pipeline` y `missing_stages`.

**Analizadores disponibles:**
- `pylint` - Calidad de código (PEP 8)
- `radon_cc` - Complejidad ciclomática
- `radon_mi` - Índice de mantenibilidad
- `pipeline` - Detección de etapas ML
- `ccpm` - Cohesión Conceptual de Módulos Pipeline
- `scpm` - Cohesión Estructural de Módulos Pipeline
- `ccpp` - Cohesión Conceptual de Paquetes Pipeline
- `scpp` - Cohesión Estructural de Paquetes Pipeline
- `file_structure` - Estructura de directorios
- `ml_content` - Detección de contenido ML/no-ML

## Arquitectura

```
src/
├── api/             # Capa HTTP (REST API)
├── analyzers/       # Analizadores de código
├── core/            # Modelos y lógica central
├── config/          # Configuración global
├── metrics/         # Metadatos de métricas
├── session/         # Gestión de sesiones temporales
└── server.py        # Entry point
```

### Descripción de carpetas

**`api/`** - Capa de presentación REST
- `routes.py` - Definición de endpoints (limpio, sin lógica)
- `services.py` - Lógica de negocio (upload, análisis)
- `validation.py` - Validación de requests HTTP
- `serializers.py` - Formato de respuestas JSON
- `error_handlers.py` - Manejo centralizado de errores
- `middleware.py` - CORS y logging

**`analyzers/`** - Motores de análisis de código
- `base_analyzer.py` - Clase abstracta base para analizadores
- `base_evaluator.py` - Clase base para evaluadores de reglas
- `factory.py` - Factory pattern para crear analizadores
- `pipeline/` - Analizador de pipeline ML (stages, overrides, schema central)
- `ccpm/` - Conceptual Cohesion of Pipeline Modules (migrado)
- `ml_content/` - Detección de contenido ML vs non-ML
- Analizadores individuales: `pylint_analyzer.py`, `radon_cc_analyzer.py`, `radon_mi_analyzer.py`, `file_structure_analyzer.py`

**`core/`** - Componentes centrales reutilizables
- `analysis_result.py` - Modelo de resultado de análisis
- `analysis_context.py` - Contexto compartido entre analizadores
- `exceptions.py` - Jerarquía de excepciones custom
- `tree_generator.py` - Generador de árbol de archivos

**`config/`** - Configuración de la aplicación
- `settings.py` - Todas las settings (env vars, constantes, tipos válidos)

**`metrics/`** - Sistema de metadatos
- `registry.py` - Registro de métricas con documentación
- `metadata.py` - Modelo de metadatos (fórmula, rangos, referencias)

**`session/`** - Gestión de sesiones de análisis
- `session_manager.py` - CRUD de sesiones
- `session_storage.py` - Persistencia en filesystem
- `file_handler.py` - Manejo de ZIP files
- `cleanup_scheduler.py` - Limpieza automática de sesiones expiradas

## Principios de diseño aplicados

### **SOLID**
- **Single Responsibility**: Cada clase tiene una responsabilidad única
- **Dependency Inversion**: Inyección de dependencias, uso de interfaces

### **Clean Code**
- **DRY**: Sin duplicación de código
- **KISS**: Soluciones simples y directas
- **Separation of Concerns**: Capas bien definidas (API → Services → Analyzers)

### **Patrones aplicados**
- **Factory Pattern**: `AnalyzerFactory` para crear analizadores
- **Strategy Pattern**: Analizadores intercambiables
- **Repository Pattern**: `SessionStorage` para persistencia
- **Error Handler Pattern**: Manejo centralizado de excepciones

### **Arquitectura**
- **Layered Architecture**: API → Business Logic → Data Access
- **Service Layer**: Lógica de negocio separada de controllers
- **Config as Code**: JSON para configs complejas, env vars para runtime

### **Buenas prácticas**
- **Type Hints**: Tipado estático con Python typing
- **Pydantic**: Validación automática de schemas
- **Exception Hierarchy**: Excepciones específicas con status codes
- **Centralized Error Handling**: Error handlers globales en Flask
- **Logging**: Registro automático de errores y requests

## Stack técnico

- **Flask** - Framework web
- **Pydantic** - Validación de datos
- **Pylint/Radon** - Análisis estático
- **Waitress** - WSGI server (producción)

## Configuración

Variables de entorno en `.env`:
```bash
HOST=0.0.0.0
PORT=5060
DEBUG=False
SESSION_BASE_PATH=/tmp/mls_sessions
SESSION_TTL_MINUTES=60
CLEANUP_INTERVAL_MINUTES=30
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Cubre la lógica con más riesgo de bugs silenciosos: la fórmula CCP_i (`analyzers/common/ccp_calculator.py`), los grafos de cohesión de SCPM (`analyzers/common/lcom_analysis.py`), el matching de reglas compartido entre CCPM/CCPP (`analyzers/common/ccp_evaluator.py`), la normalización/scope de pipeline (`analyzers/pipeline/pipeline_scope.py`), la persistencia de sesiones (`session/session_storage.py`), y el endurecimiento de entradas no confiables (`session/file_handler.py`, `api/validation.py`).

Además, `tests/test_integration_api.py` corre un flujo end-to-end real: sube un proyecto ML sintético por `/api/upload` y ejecuta los 9 analizadores registrados (incluyendo pylint/radon vía subprocess) por `/api/analyze`, contra la app Flask real. Requiere `pylint`/`radon` instalados y accesibles en el PATH.
