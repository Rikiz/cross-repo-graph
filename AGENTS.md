# AGENTS.md

This file contains instructions for AI assistants working on this codebase.

## Build/Lint/Test Commands

### Installation
```bash
pip install -r requirements.txt
```

### Run Tests
```bash
pytest tests/ -v --cov=src --cov-report=term-missing
```

### Run Type Checking
```bash
mypy src/ --ignore-missing-imports --no-error-summary
```

### Run Linting
```bash
ruff check src/ tests/
ruff format src/ tests/ --check
```

### Run CLI
```bash
python -m src.cli.main --help
python -m src.cli.main init --uri bolt://localhost:7687
python -m src.cli.main analyze /path/to/repo1 /path/to/repo2 /path/to/repo3
python -m src.cli.main trace --api /v1/users
```

## Project Structure

```
cross-repo-graph/
├── src/
│   ├── models/         # Data models (Node, Edge, IR, Confidence)
│   ├── parsers/        # Multi-language parsers (Python, Java, TypeScript, Config)
│   ├── semantic/       # Semantic engine (Call detection, Define detection, Config classification)
│   ├── matcher/        # Cross-repo matching (Path normalization, Fuzzy matching, Service mapping)
│   ├── graph/          # Graph builder and repository (Neo4j integration)
│   ├── api/            # Trace and query services
│   └── cli/            # Command-line interface
├── tests/              # Unit and integration tests
├── config/             # Configuration files
└── docs/               # Documentation
```

## Key Modules

### models/
- `nodes.py` - Node types (Repo, File, API, Function, Class, Config, Service, ExternalURL)
- `edges.py` - Edge types (CONTAINS, DECLARES, CALLS_API, CONFIGURES_API, MAPS_TO_SERVICE)
- `ir.py` - Intermediate representation models
- `confidence.py` - Confidence scoring system

### parsers/
- `base.py` - Base parser class
- `python_parser.py` - Python AST parser (requests, httpx, aiohttp, flask, fastapi)
- `java_parser.py` - Java tree-sitter parser (RestTemplate, WebClient, FeignClient, Spring annotations)
- `typescript_parser.py` - TypeScript tree-sitter parser (axios, fetch, decorators)
- `config_parser.py` - Config file parser (JSON, YAML, XML, properties)

### semantic/
- `engine.py` - Semantic analysis engine
  - CallDetector - Detects HTTP API calls
  - DefineDetector - Detects API definitions
  - ConfigClassifier - Classifies config values as API-related

### matcher/
- `cross_repo_matcher.py` - Cross-repo API matching
  - PathNormalizer - Normalizes API paths
  - FuzzyMatcher - Fuzzy string matching
  - ServiceMapper - Maps service names to canonical forms
  - CrossRepoMatcher - Main matching algorithm (score > 0.75)

### graph/
- `builder.py` - Neo4j client and graph builder
- `repository.py` - Graph query repository

## Configuration

The system uses `config/settings.yaml` for configuration:

- `neo4j` - Neo4j connection settings
- `parsers` - Parser settings per language
- `semantic` - Semantic detection settings (HTTP clients, API keys, forbidden keys)
- `matcher` - Matching settings (weights, thresholds, service mappings)
- `graph` - Graph settings (batch size, indexes)
- `confidence` - Confidence weights and thresholds

## Critical Rules

### CALL Detection (Core Requirement)
Only establish CALLS_API edge when:
1. HTTP client is from approved list (requests, axios, RestTemplate, etc.)
2. URL/API path is extracted
3. Confidence score >= minimum threshold

### Config Semantics
Config value must satisfy:
1. Key belongs to API key set (url, endpoint, baseUrl, gateway, etc.)
2. Value matches API pattern (starts with /, contains http, or has {param})
3. Key NOT in forbidden set (redirect, static, template, mock, etc.)

### Cross-Repo Matching
Score = 0.35 * path_similarity + 0.25 * method_match + 0.20 * service_match + 0.20 * context_score
Only create edge if score > 0.75

### API Normalization
All API paths must be normalized:
- /v1/user/123 -> /v1/user/{id}
- UUIDs -> {uuid}
- Emails -> {email}
- Path parameters -> {param}

## Testing

Unit tests are in `tests/test_system.py`. Run specific tests:

```bash
pytest tests/test_system.py::TestNodes -v
pytest tests/test_system.py::TestSemanticEngine -v
pytest tests/test_system.py::TestCrossRepoMatcher -v
```

## Docker

Build and run with Docker:

```bash
docker-compose up -d
docker-compose exec cross-repo-graph python -m src.cli.main --help
```

## Dependencies

Key dependencies:
- neo4j - Neo4j Python driver
- pydantic - Data validation
- tree-sitter - AST parsing
- click - CLI framework
- rich - Terminal output
- PyYAML - YAML parsing
- lxml - XML parsing
- fuzzywuzzy - Fuzzy matching

## Notes

- Python 3.11+ required
- Neo4j 5.x required
- This is a production-grade system with proper error handling, confidence scoring, and evidence tracking
