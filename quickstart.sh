#!/bin/bash

set -e

echo "========================================"
echo "Cross Repo Graph - Quick Start"
echo "========================================"
echo ""

if ! command -v python3 &> /dev/null; then
    echo "Error: Python 3 is required but not installed."
    exit 1
fi

PYTHON_VERSION=$(python3 --version | cut -d ' ' -f 2 | cut -d '.' -f 1,2)
REQUIRED_VERSION="3.11"

if [ "$(printf '%s\n' "$REQUIRED_VERSION" "$PYTHON_VERSION" | sort -V | head -n1)" != "$REQUIRED_VERSION" ]; then
    echo "Warning: Python $REQUIRED_VERSION or higher is recommended. You have $PYTHON_VERSION"
fi

echo "Installing dependencies..."
pip install -q -r requirements.txt

echo ""
echo "Dependencies installed successfully!"
echo ""
echo "========================================"
echo "Usage Examples"
echo "========================================"
echo ""
echo "1. Initialize the system:"
echo "   python -m src.cli.main init --uri bolt://localhost:7687"
echo ""
echo "2. Analyze repositories:"
echo "   python -m src.cli.main analyze /path/to/repo1 /path/to/repo2 /path/to/repo3"
echo ""
echo "3. Trace an API:"
echo "   python -m src.cli.main trace /api/v1/users --method GET"
echo ""
echo "4. Search APIs:"
echo "   python -m src.cli.main search users"
echo ""
echo "5. View cross-repo calls:"
echo "   python -m src.cli.main crossrepo"
echo ""
echo "6. View service APIs:"
echo "   python -m src.cli.main service user-service"
echo ""
echo "7. View repository stats:"
echo "   python -m src.cli.main stats my-repo"
echo ""
echo "For more information, see README.md"
echo "========================================"
