import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.tree import Tree
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich import print as rprint
import yaml
from pathlib import Path
from typing import Optional, List
import structlog

from graph import Neo4jClient, Neo4jConfig, GraphBuilder, GraphRepository
from parsers import ParserManager
from semantic import SemanticEngine
from matcher import CrossRepoMatcher
from api import TraceService, QueryService

console = Console()
logger = structlog.get_logger()


def load_config(config_path: Optional[str] = None) -> dict:
    if config_path:
        config_file = Path(config_path)
    else:
        config_file = Path(__file__).parent.parent.parent.parent / "config" / "settings.yaml"
    
    if config_file.exists():
        with open(config_file) as f:
            return yaml.safe_load(f)
    
    return {}


def get_neo4j_client(config: dict) -> Neo4jClient:
    neo4j_config = Neo4jConfig(
        uri=config.get("neo4j", {}).get("uri", "bolt://localhost:7687"),
        username=config.get("neo4j", {}).get("username", "neo4j"),
        password=config.get("neo4j", {}).get("password", "password"),
        database=config.get("neo4j", {}).get("database", "neo4j"),
    )
    
    client = Neo4jClient(neo4j_config)
    if not client.connect():
        raise click.ClickException("Failed to connect to Neo4j. Please ensure Neo4j is running.")
    
    return client


@click.group()
@click.pass_context
def cli(ctx):
    ctx.ensure_object(dict)
    
    config = load_config()
    ctx.obj["config"] = config


@cli.command()
@click.option("--uri", default="bolt://localhost:7687", help="Neo4j URI")
@click.option("--username", default="neo4j", help="Neo4j username")
@click.option("--password", default="password", help="Neo4j password")
@click.option("--clear", is_flag=True, help="Clear existing data")
@click.pass_context
def init(ctx, uri, username, password, clear):
    console.print(Panel.fit(
        "[bold blue]Cross Repo Graph - Initialization[/bold blue]",
        subtitle="Production Grade API Call Chain Analyzer"
    ))
    
    neo4j_config = Neo4jConfig(
        uri=uri,
        username=username,
        password=password,
    )
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Connecting to Neo4j...", total=None)
        
        client = Neo4jClient(neo4j_config)
        if not client.connect():
            console.print("[red]Failed to connect to Neo4j[/red]")
            console.print("[yellow]Please ensure Neo4j is running at {}[/yellow]".format(uri))
            raise SystemExit(1)
        
        progress.update(task, description="Creating indexes...")
        client.create_indexes()
        
        if clear:
            progress.update(task, description="Clearing database...")
            client.clear_database()
            console.print("[yellow]Database cleared[/yellow]")
        
        client.close()
    
    console.print("[green]Initialization complete![/green]")


@cli.command()
@click.argument("repos", nargs=-1, required=True, type=click.Path(exists=True))
@click.option("--config", type=click.Path(exists=True), help="Path to config file")
@click.option("--verbose", "-v", is_flag=True, help="Verbose output")
@click.pass_context
def analyze(ctx, repos, config, verbose):
    console.print(Panel.fit(
        "[bold blue]Analyzing Repositories[/bold blue]",
        subtitle=", ".join([Path(r).name for r in repos])
    ))
    
    app_config = load_config(config)
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Initializing...", total=None)
        
        progress.update(task, description="Connecting to Neo4j...")
        client = get_neo4j_client(app_config)
        
        progress.update(task, description="Initializing parsers...")
        parser_manager = ParserManager(app_config)
        
        progress.update(task, description="Initializing semantic engine...")
        semantic_engine = SemanticEngine(app_config.get("semantic", {}))
        
        progress.update(task, description="Initializing cross-repo matcher...")
        cross_repo_matcher = CrossRepoMatcher(app_config.get("matcher", {}).get("cross_repo", {}))
        
        progress.update(task, description="Initializing graph builder...")
        graph_builder = GraphBuilder(client, app_config.get("graph", {}))
        
        query_service = QueryService(
            client, parser_manager, semantic_engine, cross_repo_matcher
        )
        
        results = {}
        all_semantic_results = {}
        
        for i, repo_path in enumerate(repos):
            repo_name = Path(repo_path).name
            progress.update(task, description=f"Analyzing {repo_name} ({i+1}/{len(repos)})...")
            
            result = query_service.analyze_repo(repo_path)
            results[repo_name] = result
        
        client.close()
    
    console.print("\n[green]Analysis complete![/green]\n")
    
    table = Table(title="Analysis Summary")
    table.add_column("Repository", style="cyan")
    table.add_column("Files", justify="right")
    table.add_column("APIs", justify="right")
    table.add_column("Calls", justify="right")
    table.add_column("Configs", justify="right")
    
    for repo_name, result in results.items():
        stats = result.get("stats", {})
        semantic_counts = result.get("semantic_results_count", {})
        
        table.add_row(
            repo_name,
            str(result.get("file_count", 0)),
            str(stats.get("total_defines", 0)),
            str(semantic_counts.get("calls", 0)),
            str(semantic_counts.get("configs", 0)),
        )
    
    console.print(table)


@cli.command()
@click.argument("api_path")
@click.option("--method", "-m", help="HTTP method (GET, POST, etc.)")
@click.option("--direction", "-d", type=click.Choice(["incoming", "outgoing", "both"]), default="both", help="Trace direction")
@click.option("--depth", default=5, help="Maximum trace depth")
@click.option("--config", type=click.Path(exists=True), help="Path to config file")
@click.pass_context
def trace(ctx, api_path, method, direction, depth, config):
    console.print(Panel.fit(
        f"[bold blue]Tracing API: {api_path}[/bold blue]",
        subtitle=f"Method: {method or 'ANY'}, Direction: {direction}"
    ))
    
    app_config = load_config(config)
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Connecting to Neo4j...", total=None)
        
        client = get_neo4j_client(app_config)
        graph_repo = GraphRepository(client)
        trace_service = TraceService(graph_repo)
        
        progress.update(task, description="Tracing API call chain...")
        
        result = trace_service.trace_api(api_path, method, direction, depth)
        
        client.close()
    
    if direction in ["incoming", "outgoing"]:
        traces = result.get("traces", [])
        
        if not traces:
            console.print(f"[yellow]No {direction} traces found for {api_path}[/yellow]")
            return
        
        console.print(f"\n[green]Found {result['total']} {direction} traces:[/green]\n")
        
        for i, trace in enumerate(traces, 1):
            tree = Tree(f"[bold]Trace {i}[/bold] (confidence: {trace['confidence']:.2%})")
            
            for node in trace["nodes"]:
                node_tree = tree.add(f"[cyan]{node['type']}[/cyan]: {node['name']}")
                if node.get("repo"):
                    node_tree.add(f"[dim]Repo: {node['repo']}[/dim]")
            
            console.print(tree)
            console.print()
    
    else:
        full_result = result.get("result", {})
        
        if "error" in full_result:
            console.print(f"[red]{full_result['error']}[/red]")
            return
        
        console.print(f"\n[green]Full call chain analysis:[/green]\n")
        
        if full_result.get("incoming_traces"):
            console.print("[bold]Incoming calls:[/bold]")
            for trace in full_result["incoming_traces"]:
                console.print(f"  -> {trace['path']} (confidence: {trace['confidence']:.2%})")
        
        if full_result.get("outgoing_traces"):
            console.print("\n[bold]Outgoing calls:[/bold]")
            for trace in full_result["outgoing_traces"]:
                console.print(f"  <- {trace['path']} (confidence: {trace['confidence']:.2%})")
        
        console.print(f"\n[dim]Total incoming: {full_result.get('total_incoming', 0)}, Total outgoing: {full_result.get('total_outgoing', 0)}[/dim]")


@cli.command()
@click.argument("keyword")
@click.option("--limit", "-l", default=20, help="Maximum results")
@click.option("--config", type=click.Path(exists=True), help="Path to config file")
@click.pass_context
def search(ctx, keyword, limit, config):
    console.print(Panel.fit(
        f"[bold blue]Searching APIs: {keyword}[/bold blue]",
        subtitle=f"Limit: {limit}"
    ))
    
    app_config = load_config(config)
    
    client = get_neo4j_client(app_config)
    graph_repo = GraphRepository(client)
    trace_service = TraceService(graph_repo)
    
    results = trace_service.search_apis(keyword, limit)
    
    client.close()
    
    if not results:
        console.print(f"[yellow]No APIs found matching: {keyword}[/yellow]")
        return
    
    table = Table(title="Search Results")
    table.add_column("Method", style="green", width=8)
    table.add_column("Path", style="cyan")
    table.add_column("Service", style="magenta")
    table.add_column("Confidence", justify="right")
    
    for result in results:
        api = result.get("a", result)
        table.add_row(
            api.get("method", "GET"),
            api.get("normalized_path", api.get("path", "")),
            api.get("service", "-"),
            f"{api.get('confidence', 1.0):.2%}",
        )
    
    console.print(table)


@cli.command()
@click.argument("service_name")
@click.option("--config", type=click.Path(exists=True), help="Path to config file")
@click.pass_context
def service(ctx, service_name, config):
    console.print(Panel.fit(
        f"[bold blue]Service APIs: {service_name}[/bold blue]"
    ))
    
    app_config = load_config(config)
    
    client = get_neo4j_client(app_config)
    graph_repo = GraphRepository(client)
    trace_service = TraceService(graph_repo)
    
    apis = trace_service.get_service_apis(service_name)
    
    client.close()
    
    if not apis:
        console.print(f"[yellow]No APIs found for service: {service_name}[/yellow]")
        return
    
    table = Table(title=f"APIs for {service_name}")
    table.add_column("Method", style="green", width=8)
    table.add_column("Path", style="cyan")
    table.add_column("File", style="dim")
    
    for api in apis:
        table.add_row(
            api.get("method", "GET"),
            api.get("normalized_path", api.get("path", "")),
            api.get("file", "-"),
        )
    
    console.print(table)


@cli.command()
@click.option("--repo", "-r", help="Filter by repository name")
@click.option("--config", type=click.Path(exists=True), help="Path to config file")
@click.pass_context
def crossrepo(ctx, repo, config):
    console.print(Panel.fit(
        "[bold blue]Cross-Repository API Calls[/bold blue]"
    ))
    
    app_config = load_config(config)
    
    client = get_neo4j_client(app_config)
    graph_repo = GraphRepository(client)
    trace_service = TraceService(graph_repo)
    
    calls = trace_service.get_cross_repo_calls(repo)
    
    client.close()
    
    if not calls:
        console.print("[yellow]No cross-repository calls found[/yellow]")
        return
    
    table = Table(title="Cross-Repository Calls")
    table.add_column("Source Repo", style="green")
    table.add_column("Target Repo", style="red")
    table.add_column("API", style="cyan")
    table.add_column("Confidence", justify="right")
    
    for call in calls:
        a1 = call.get("a1", {})
        table.add_row(
            call.get("source_repo", "-"),
            call.get("target_repo", "-"),
            f"{a1.get('method', 'GET')} {a1.get('path', '')}",
            f"{call.get('c', {}).get('confidence', 0):.2%}",
        )
    
    console.print(table)


@cli.command()
@click.argument("repo_name")
@click.option("--config", type=click.Path(exists=True), help="Path to config file")
@click.pass_context
def stats(ctx, repo_name, config):
    console.print(Panel.fit(
        f"[bold blue]Repository Statistics: {repo_name}[/bold blue]"
    ))
    
    app_config = load_config(config)
    
    client = get_neo4j_client(app_config)
    graph_repo = GraphRepository(client)
    trace_service = TraceService(graph_repo)
    
    stats = trace_service.get_repo_statistics(repo_name)
    
    client.close()
    
    if not stats or not stats.get("r"):
        console.print(f"[yellow]Repository not found: {repo_name}[/yellow]")
        return
    
    repo_data = stats.get("r", {})
    
    table = Table(title=f"Statistics for {repo_data.get('name', repo_name)}")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right", style="green")
    
    table.add_row("Files", str(stats.get("file_count", 0)))
    table.add_row("APIs", str(stats.get("api_count", 0)))
    table.add_row("Functions", str(stats.get("function_count", 0)))
    table.add_row("Services", str(stats.get("service_count", 0)))
    
    console.print(table)


if __name__ == "__main__":
    cli()
