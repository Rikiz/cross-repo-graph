# Cross Repo Graph

**Production-grade cross-repository API call chain analysis system**

A powerful system for analyzing multiple Git repositories, building cross-repository API call chain graphs, and providing comprehensive tracing capabilities.

## Features

- **Multi-language Support**: Java, Python, TypeScript
- **Config File Parsing**: JSON, YAML, XML, properties
- **REST API Call Detection**: Automatic detection of HTTP clients
  - Python: requests, httpx, aiohttp
  - Java: RestTemplate, WebClient, FeignClient
  - TypeScript: axios, fetch
- **API Definition Detection**: Spring annotations, Flask/FastAPI decorators, Express routes
- **Cross-Repository Matching**: Fuzzy matching with confidence scoring
- **Graph Database**: Neo4j integration for scalable graph storage
- **CLI Interface**: Rich terminal output with trace visualization

## Quick Start

### Prerequisites

- Python 3.11+
- Neo4j 5.x
- Docker (optional)

### Installation

```bash
# Clone the repository
git clone https://github.com/your-org/cross-repo-graph.git
cd cross-repo-graph

# Install dependencies
pip install -r requirements.txt
```

### Docker Setup

```bash
# Start Neo4j
docker-compose up -d

# Verify Neo4j is running
curl http://localhost:7474
```

### Initialize

```bash
# Initialize the system
python -m src.cli.main init --uri bolt://localhost:7687
```

### Analyze Repositories

```bash
# Analyze multiple repositories
python -m src.cli.main analyze \
    /path/to/user-service \
    /path/to/order-service \
    /path/to/payment-service
```

### Trace API Calls

```bash
# Trace API call chain
python -m src.cli.main trace /api/v1/users --method GET

# Trace with direction
python -m src.cli.main trace /api/v1/orders --direction incoming
python -m src.cli.main trace /api/v1/orders --direction outgoing
python -m src.cli.main trace /api/v1/orders --direction both
```

### Search APIs

```bash
# Search APIs by keyword
python -m src.cli.main search "users"
```

### View Cross-Repo Calls

```bash
# View all cross-repository API calls
python -m src.cli.main crossrepo
```

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         CLI Layer                                │
│                    (click + rich display)                        │
└────────────────────────┬────────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────────┐
│                      API Layer                                   │
│              TraceService / QueryService                         │
└────────────────────────┬────────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────────┐
│                   Graph Layer                                    │
│           Neo4j Client / GraphRepository                         │
└────────────────────────┬────────────────────────────────────────┘
                         │
         ┌───────────────┼───────────────┐
         ▼               ▼               ▼
┌─────────────┐  ┌──────────────┐  ┌──────────────┐
│   Semantic  │  │   Matcher    │  │    Parser    │
│   Engine    │  │   Service    │  │   Service    │
└──────┬──────┘  └──────┬───────┘  └──────┬───────┘
       │                │                 │
       └────────────────┼─────────────────┘
                        ▼
              ┌──────────────────┐
              │   Data Models    │
              │  (IR / Graph)    │
              └──────────────────┘
```

## Project Structure

```
cross-repo-graph/
├── src/
│   ├── models/         # Data models
│   │   ├── nodes.py    # Node types (Repo, File, API, Function, etc.)
│   │   ├── edges.py    # Edge types (CONTAINS, CALLS_API, etc.)
│   │   ├── ir.py       # Intermediate representation
│   │   └── confidence.py # Confidence scoring
│   ├── parsers/        # Multi-language parsers
│   │   ├── python_parser.py
│   │   ├── java_parser.py
│   │   ├── typescript_parser.py
│   │   └── config_parser.py
│   ├── semantic/       # Semantic analysis engine
│   │   └── engine.py   # CALL/DEFINE detection, config classification
│   ├── matcher/        # Cross-repo matching
│   │   └── cross_repo_matcher.py
│   ├── graph/          # Neo4j integration
│   │   ├── builder.py  # Graph builder
│   │   └── repository.py # Query repository
│   ├── api/            # Services
│   │   └── services.py # TraceService, QueryService
│   └── cli/            # CLI interface
│       └── main.py
├── tests/              # Unit tests
├── config/             # Configuration
└── docs/               # Documentation
```

## Data Model

### Node Types

- **Repo** - Git repository
- **File** - Source or config file
- **API** - API endpoint (method + path)
- **Function** - Function or method
- **Class** - Class definition
- **Config** - Configuration value
- **Service** - Microservice
- **ExternalURL** - External URL reference

### Edge Types

- **CONTAINS** - Repo → File, File → Function
- **DECLARES** - File → API
- **CALLS_API** - Function → API
- **CONFIGURES_API** - Config → API
- **MAPS_TO_SERVICE** - API → Service
- **DEPENDS_ON_REPO** - Repo → Repo

## Key Features

### CALL Detection Rules

Only establish CALLS_API edge when:
1. HTTP client from approved list
2. URL/API path extracted successfully
3. Confidence score >= threshold

**Approved HTTP Clients:**
- Python: requests, httpx, aiohttp, urllib
- Java: RestTemplate, WebClient, FeignClient, HttpClient, OkHttp
- TypeScript: axios, fetch, http

### Config Semantics

Config values must satisfy:
1. Key in API key set: `url`, `endpoint`, `baseUrl`, `gateway`, etc.
2. Value matches API pattern: `/...`, `http...`, `{param}`
3. Key NOT in forbidden set: `redirect`, `static`, `template`, `mock`

### Cross-Repo Matching

Score calculation:
```
score = 0.35 * path_similarity +
        0.25 * method_match +
        0.20 * service_match +
        0.20 * context_score
```

Edge creation only if `score > 0.75`

### API Path Normalization

- `/v1/user/123` → `/v1/user/{id}`
- UUIDs → `{uuid}`
- Emails → `{email}`
- Path parameters → `{param}`

## Example Usage

### Python API

```python
from graph import Neo4jClient, Neo4jConfig
from api import TraceService, QueryService
from parsers import ParserManager
from semantic import SemanticEngine
from matcher import CrossRepoMatcher

# Initialize
config = Neo4jConfig(uri="bolt://localhost:7687")
client = Neo4jClient(config)
client.connect()

# Analyze repos
query_service = QueryService(
    client,
    ParserManager(),
    SemanticEngine(),
    CrossRepoMatcher()
)
result = query_service.analyze_multiple_repos([
    "/path/to/repo1",
    "/path/to/repo2",
    "/path/to/repo3"
])

# Trace APIs
graph_repo = GraphRepository(client)
trace_service = TraceService(graph_repo)
traces = trace_service.trace_api("/api/v1/users", method="GET")

client.close()
```

### CLI Examples

```bash
# Initialize
python -m src.cli.main init

# Analyze repositories
python -m src.cli.main analyze ~/projects/user-service ~/projects/order-service

# Trace API
python -m src.cli.main trace /api/v1/users --method GET --direction both

# Search APIs
python -m src.cli.main search "orders" --limit 20

# View service APIs
python -m src.cli.main service user-service

# View cross-repo calls
python -m src.cli.main crossrepo --repo user-service

# View repository statistics
python -m src.cli.main stats user-service
```

## Testing

```bash
# Run all tests
pytest tests/ -v --cov=src --cov-report=term-missing

# Run specific test
pytest tests/test_system.py::TestCrossRepoMatcher -v
```

## Configuration

Edit `config/settings.yaml`:

```yaml
neo4j:
  uri: "bolt://localhost:7687"
  username: "neo4j"
  password: "password"

semantic:
  call_detection:
    python_clients: ["requests", "httpx", "aiohttp"]
    java_clients: ["RestTemplate", "WebClient", "FeignClient"]

matcher:
  cross_repo:
    min_score_threshold: 0.75
```

## Documentation

- [Usage Guide](docs/USAGE.md) - Detailed usage examples
- [AGENTS.md](AGENTS.md) - Build/test commands for AI assistants

## License

MIT License - See LICENSE file for details.

## Contributing

Contributions welcome! Please read CONTRIBUTING.md for guidelines.
