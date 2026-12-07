from __future__ import annotations

from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def _get_jinja_env() -> Any:
    try:
        from jinja2 import Environment, PackageLoader
    except ImportError as exc:
        raise ImportError(
            "MCP prompts require jinja2: pip install pyrtfs[mcp]"
        ) from exc

    return Environment(
        loader=PackageLoader("rtfs.mcp", "templates"),
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
    )


def render_prompt(template_name: str, **context: Any) -> str:
    """Render a packaged Jinja2 prompt template from `rtfs.mcp/templates`."""
    template = _get_jinja_env().get_template(template_name)
    return str(template.render(**context))


def build_script_coverage_prompt(title_or_path: str) -> str:
    """Build a studio screenplay coverage and pacing audit prompt."""
    return render_prompt("script_coverage.j2", title_or_path=title_or_path)


def build_table_read_prompt(
    title_or_path: str,
    character: str,
    start_scene: int = 1,
    end_scene: int = 5,
) -> str:
    """Build an interactive line-by-line table read prompt."""
    return render_prompt(
        "table_read.j2",
        title_or_path=title_or_path,
        character=character,
        start_scene=start_scene,
        end_scene=end_scene,
    )


def build_shot_list_prompt(
    title_or_path: str,
    start_scene: int = 1,
    end_scene: int = 5,
) -> str:
    """Build a pre-production stripboard and shot list prompt."""
    return render_prompt(
        "shot_list.j2",
        title_or_path=title_or_path,
        start_scene=start_scene,
        end_scene=end_scene,
    )


def build_draft_comparison_prompt(draft_a: str, draft_b: str) -> str:
    """Build a forensic screenplay draft comparison prompt."""
    return render_prompt("draft_comparison.j2", draft_a=draft_a, draft_b=draft_b)


def build_character_study_prompt(title_or_path: str, character: str) -> str:
    """Build a deep character arc and voice study prompt."""
    return render_prompt(
        "character_study.j2",
        title_or_path=title_or_path,
        character=character,
    )
