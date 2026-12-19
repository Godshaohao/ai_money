import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_core_stock_analysis_does_not_import_backend_layer() -> None:
    tree = ast.parse((ROOT / "src" / "stock_analysis.py").read_text(encoding="utf-8"))

    backend_imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("backend"):
            backend_imports.append(node.module)
        if isinstance(node, ast.Import):
            backend_imports.extend(alias.name for alias in node.names if alias.name.startswith("backend"))

    assert backend_imports == []


def test_cli_modules_do_not_import_backend_repositories() -> None:
    offenders: dict[str, list[str]] = {}
    for path in sorted((ROOT / "src" / "cli").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports: list[str] = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("backend.repositories")
            ):
                imports.append(node.module)
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names if alias.name.startswith("backend.repositories"))
        if imports:
            offenders[path.name] = imports

    assert offenders == {}
