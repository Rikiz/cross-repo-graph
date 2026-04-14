from setuptools import setup, find_packages

setup(
    name="cross-repo-graph",
    version="1.0.0",
    description="Production-grade cross-repository API call chain analysis system",
    author="Architecture Team",
    python_requires=">=3.11",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    install_requires=[
        "neo4j>=5.14.0",
        "click>=8.1.7",
        "rich>=13.7.0",
        "pydantic>=2.5.0",
        "pydantic-settings>=2.1.0",
        "tree-sitter>=0.20.4",
        "tree-sitter-java>=0.20.0",
        "tree-sitter-typescript>=0.20.0",
        "PyYAML>=6.0.1",
        "lxml>=5.1.0",
        "python-dotenv>=1.0.0",
        "structlog>=24.1.0",
        "httpx>=0.26.0",
        "tenacity>=8.2.3",
        "fuzzywuzzy>=0.18.0",
        "python-Levenshtein>=0.23.0",
        "networkx>=3.2.1",
    ],
    entry_points={
        "console_scripts": [
            "cross-repo-graph=cli.main:cli",
        ],
    },
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Intended Audience :: Developers",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
    ],
)
