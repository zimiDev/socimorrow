import ast
import sys
from pathlib import Path

import app.engine

FORBIDDEN = ("flask", "camel", "oasis", "zep_cloud", "openai", "anthropic", "app")


def test_engine_imports_only_stdlib_numpy_and_itself():
    files = sorted(Path(app.engine.__file__).parent.glob("*.py"))
    assert len(files) > 10
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                assert node.level <= 1, f"{path.name}: import escapes the engine package"
                names = [] if node.level else [node.module]
            else:
                continue
            for name in names:
                root = name.split(".")[0]
                assert root not in FORBIDDEN, f"{path.name} imports {name}"
                assert root == "numpy" or root in sys.stdlib_module_names, f"{path.name} imports {name}"
