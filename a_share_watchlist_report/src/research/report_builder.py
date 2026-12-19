from pathlib import Path
import re
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined


ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = ROOT / "templates"


def render_research_markdown(context: dict[str, Any]) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        undefined=StrictUndefined,
        autoescape=False,
        trim_blocks=False,
        lstrip_blocks=True,
    )
    template = env.get_template("research_report.md.j2")
    return _normalize_markdown(template.render(**context))


def _normalize_markdown(markdown: str) -> str:
    text = "\n".join(line.rstrip() for line in markdown.replace("\r\n", "\n").split("\n")).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"(?m)^(- .+)\n\n(?=- )", r"\1\n", text)
    return text + "\n"
