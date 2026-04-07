"""Jinja2 Prompt 模板加载"""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader

_TEMPLATE_DIR = Path(__file__).parent
_env = Environment(loader=FileSystemLoader(str(_TEMPLATE_DIR)), autoescape=False)


def render_template(template_name: str, variables: dict) -> str:
    """渲染 Jinja2 Prompt 模板"""
    tmpl = _env.get_template(template_name)
    return tmpl.render(**variables)
