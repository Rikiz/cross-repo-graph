# Usage Examples

## Quick Start

### 1. Initialize Neo4j Connection

```bash
python -m src.cli.main init --uri bolt://localhost:7687 --username neo4j --password your_password
```

### 2. Analyze Multiple Repositories

```bash
python -m src.cli.main analyze \
    /path/to/user-service \
    /path/to/order-service \
    /path/to/product-service
```

### 3. Trace API Calls

#### Trace incoming calls (who calls this API)
```bash
python -m src.cli.main trace /api/v1/users --method GET --direction incoming
```

#### Trace outgoing calls (what APIs does this API call)
```bash
python -m src.cli.main trace /api/v1/users --method GET --direction outgoing
```

#### Trace full call chain
```bash
python -m src.cli.main trace /api/v1/users --direction both --depth 10
```

### 4. Search APIs

```bash
python -m src.cli.main search "users" --limit 20
```

### 5. View Cross-Repository Calls

```bash
# View all cross-repo calls
python -m src.cli.main crossrepo

# Filter by source repository
python -m src.cli.main crossrepo --repo user-service
```

### 6. Service API Listing

```bash
python -m src.cli.main service user-service
```

### 7. Repository Statistics

```bash
python -m src.cli.main stats user-service
```

---

## Programmatic Usage

### Import and Initialize

```python
from graph import Neo4jClient, Neo4jConfig, GraphRepository
from parsers import ParserManager
from semantic import SemanticEngine
from matcher import CrossRepoMatcher
from api import TraceService, QueryService

# Initialize Neo4j connection
config = Neo4jConfig(
    uri="bolt://localhost:7687",
    username="neo4j",
    password="password",
)
client = Neo4jClient(config)
client.connect()
client.create_indexes()

# Initialize components
parser_manager = ParserManager()
semantic_engine = SemanticEngine()
cross_repo_matcher = CrossRepoMatcher()

# Initialize services
graph_repo = GraphRepository(client)
trace_service = TraceService(graph_repo)
query_service = QueryService(client, parser_manager, semantic_engine, cross_repo_matcher)
```

### Analyze a Repository

```python
result = query_service.analyze_repo("/path/to/repo")
print(f"Files analyzed: {result['file_count']}")
print(f"APIs found: {result['stats']['total_defines']}")
print(f"API calls found: {result['stats']['total_calls']}")
```

### Analyze Multiple Repositories

```python
repos = [
    "/path/to/user-service",
    "/path/to/order-service",
    "/path/to/product-service",
]

results = query_service.analyze_multiple_repos(repos)

for repo_name, result in results.items():
    print(f"{repo_name}: {result['stats']}")
```

### Trace API Calls

```python
# Trace incoming calls
trace = trace_service.trace_api(
    api_path="/api/v1/users",
    method="GET",
    direction="incoming",
    max_depth=5
)

for t in trace['traces']:
    print(f"Path: {t['path']}")
    print(f"Confidence: {t['confidence']}")
    for node in t['nodes']:
        print(f"  {node['type']}: {node['name']}")

# Trace full call chain
full_trace = trace_service.trace_api(
    api_path="/api/v1/orders",
    direction="both"
)

print(f"Total incoming: {full_trace['result']['total_incoming']}")
print(f"Total outgoing: {full_trace['result']['total_outgoing']}")
```

### Search APIs

```python
results = trace_service.search_apis("users", limit=10)

for result in results:
    api = result.get('a', result)
    print(f"{api['method']} {api['path']} - Service: {api.get('service', 'N/A')}")
```

### Get Cross-Repository Calls

```python
cross_repo_calls = trace_service.get_cross_repo_calls()

for call in cross_repo_calls:
    print(f"{call['source_repo']} -> {call['target_repo']}")
    print(f"  API: {call['a1']['method']} {call['a1']['path']}")
    print(f"  Confidence: {call['c']['confidence']:.2%}")
```

### Get Service APIs

```python
apis = trace_service.get_service_apis("user-service")

for api in apis:
    print(f"{api['method']} {api['path']}")
```

---

## Example: Complete Analysis Flow

```python
#!/usr/bin/env python3
"""
Complete analysis example for cross-repo-graph
"""

from pathlib import Path
from graph import Neo4jClient, Neo4jConfig, GraphRepository, GraphBuilder
from parsers import ParserManager
from semantic import SemanticEngine
from matcher import CrossRepoMatcher
from models.nodes import RepoNode, FileNode
import structlog

logger = structlog.get_logger()

def main():
    # 1. Connect to Neo4j
    print("Connecting to Neo4j...")
    neo4j_config = Neo4jConfig(
        uri="bolt://localhost:7687",
        username="neo4j",
        password="password",
    )
    client = Neo4jClient(neo4j_config)
    
    if not client.connect():
        print("Failed to connect to Neo4j")
        return
    
    client.create_indexes()
    
    # 2. Initialize components
    print("Initializing components...")
    parser_manager = ParserManager()
    semantic_engine = SemanticEngine()
    cross_repo_matcher = CrossRepoMatcher()
    graph_builder = GraphBuilder(client)
    graph_repo = GraphRepository(client)
    
    # 3. Analyze repositories
    repos = [
        "/path/to/user-service",
        "/path/to/order-service",
        "/path/to/payment-service",
    ]
    
    all_results = {}
    
    for repo_path in repos:
        print(f"\nAnalyzing {repo_path}...")
        repo_path = Path(repo_path)
        repo_id = repo_path.name
        
        # Create repo node
        repo_node = RepoNode.create(path=str(repo_path))
        graph_builder.create_repo_node(repo_node)
        
        # Parse all files
        repo_ir = type('IR', (), {
            'repo_id': repo_id,
            'repo_name': repo_path.name,
            'repo_path': str(repo_path),
            'files': [], 'imports': [], 'classes': [],
            'functions': [], 'calls': [], 'defines': [], 'configs': [],
        })()
        
        for file_path in repo_path.rglob("*"):
            if not file_path.is_file():
                continue
            
            relative_path = str(file_path.relative_to(repo_path))
            
            if not parser_manager.should_parse(file_path):
                continue
            
            # Create file node
            file_node = FileNode.create(
                repo_id=repo_node.id,
                path=str(file_path),
                relative_path=relative_path,
            )
            graph_builder.create_file_node(file_node)
            
            # Parse file
            ir = parser_manager.parse_file(file_path, repo_id, relative_path)
            if ir:
                for field in ['files', 'imports', 'classes', 'functions', 'calls', 'defines', 'configs']:
                    getattr(repo_ir, field).extend(getattr(ir, field, []))
        
        # Semantic analysis
        semantic_results = semantic_engine.process(repo_ir)
        
        # Build graph from semantic results
        stats = graph_builder.build_from_semantic_results(
            repo_id=repo_node.id,
            file_id=file_node.id,
            repo_path=str(repo_path),
            semantic_results=semantic_results,
        )
        
        all_results[repo_id] = semantic_results
        
        print(f"  APIs: {len(semantic_results.get('defines', []))}")
        print(f"  Calls: {len(semantic_results.get('calls', []))}")
        print(f"  Configs: {len(semantic_results.get('configs', []))}")
    
    # 4. Cross-repo matching
    print("\n\nPerforming cross-repo matching...")
    matches = cross_repo_matcher.multi_repo_match(all_results)
    
    print(f"Found {len(matches)} cross-repo matches")
    
    for match in matches[:10]:  # Show top 10
        print(f"  {match.source_repo} -> {match.target_repo}")
        print(f"    Score: {match.score:.2%}")
        print(f"    API: {match.source_api.get('url', match.source_api.get('path'))}")
    
    # 5. Query results
    print("\n\nQuerying cross-repo calls...")
    graph_repo = GraphRepository(client)
    cross_calls = graph_repo.find_cross_repo_calls()
    
    for call in cross_calls[:5]:
        print(f"  {call.get('source_repo')} -> {call.get('target_repo')}")
    
    # 6. Cleanup
    client.close()
    print("\nAnalysis complete!")

if __name__ == "__main__":
    main()
```

---

## Configuration

The system can be configured via `config/settings.yaml`:

```yaml
neo4j:
  uri: "bolt://localhost:7687"
  username: "neo4j"
  password: "password"
  database: "neo4j"

semantic:
  call_detection:
    python_clients:
      - "requests"
      - "httpx"
      - "aiohttp"

matcher:
  cross_repo:
    min_score_threshold: 0.75
    path_similarity_weight: 0.35
    method_match_weight: 0.25
```

---

## API Reference

### TraceService

- `trace_api(api_path, method, direction, max_depth)` - Trace API calls
- `find_api_usages(api_path, method)` - Find all usages of an API
- `get_cross_repo_calls(repo_name)` - Get cross-repo calls
- `get_service_apis(service_name)` - Get APIs for a service
- `search_apis(keyword, limit)` - Search APIs by keyword
- `get_repo_statistics(repo_name)` - Get repository statistics

### QueryService

- `analyze_repo(repo_path, repo_id)` - Analyze a single repository
- `analyze_multiple_repos(repo_paths)` - Analyze multiple repositories
- `find_matching_calls(api_path, method)` - Find matching API calls

### GraphRepository

- `find_api_by_path(api_path, method)` - Find API by path
- `trace_calls(api_path, method, max_depth)` - Trace outgoing calls
- `trace_incoming(api_path, method, max_depth)` - Trace incoming calls
- `find_cross_repo_calls(repo_name)` - Find cross-repo calls
- `get_repo_stats(repo_name)` - Get repository statistics
