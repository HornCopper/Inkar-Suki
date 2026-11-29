"""阿史那承庆聚邪承伤：CQC API client and bot image output."""
from httpx import AsyncClient
from jinja2 import Template
from pathlib import Path

from src.config import Config
from src.const.path import ASSETS, TEMPLATES
from src.utils.file import read
from src.utils.generate import generate

from .asc_report import build_asc_analysis_data


def render_asc_analysis_html(raw_data, file_name: str = "", anonymous: bool = False) -> str | None:
    report = build_asc_analysis_data(raw_data, file_name, anonymous, ASSETS)
    if not report["rounds"]:
        return None
    return Template(read(TEMPLATES + "/jx3/asc_analysis.html"), autoescape=True).render(
        font=(Path(ASSETS) / "font/PingFangSC-Semibold.otf").resolve().as_uri(),
        report=report,
        layout="positions",
    )


async def render_asc_analysis(raw_data, file_name: str = "", anonymous: bool = False):
    html = render_asc_analysis_html(raw_data, file_name, anonymous)
    if html is None:
        return "未识别到聚邪凝渊承伤记录，请检查 JCL 是否为 25人英雄洛阳之战·阿史那承庆的战斗记录。"
    return await generate(
        html,
        ".asc-report",
        segment=True,
        viewport={"width": 1100, "height": 1200},
    )


async def ASCAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify=False) as client:
        response = await client.post(
            f"{Config.jx3.api.cqc_url}/asc_analyze",
            json={"jcl_url": url, "jcl_name": file_name},
            timeout=600,
        )
        response.raise_for_status()
        data = response.json()
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        return data.get("msg") or "聚邪承伤分析失败，请检查 JCL 是否完整。"
    return await render_asc_analysis(data, file_name, anonymous)
