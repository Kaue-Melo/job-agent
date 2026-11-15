import pytest

from agent.main import load_config
from agent.models import compile_any

CFG = load_config()["titles"]
INCLUDE, EXCLUDE = compile_any(CFG["include"]), compile_any(CFG["exclude"])


@pytest.mark.parametrize("title, ok", [
    ("Data Analyst", True),
    ("Semi Senior Data Analyst", True),     # pleno na LATAM
    ("Product Analyst", True),
    ("Growth Analyst (m/f/d)", True),
    ("Senior Data Analyst", False),
    ("Sr. BI Developer", False),
    ("Data & Analytics Manager", False),
    ("Financial Analyst I", False),
])
def test_filtro_de_titulo(title, ok):
    assert (bool(INCLUDE.search(title)) and not EXCLUDE.search(title)) is ok
