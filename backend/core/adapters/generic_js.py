import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "generic_js"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "javascript",
    "exports_secrets": False,
}


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")
    lines = content.splitlines()

    steps = []
    base_url = ""

    for i, line in enumerate(lines, start=1):
        s = line.strip()
        if not s or s.startswith("//"):
            continue

        # Navigation patterns: browser.url(...), page.goto(...), driver.get(...), navigate/open/visit(...)
        nav = re.search(r"(?:await\s+)?(?:browser|page|driver|tab)?\.?((?:goto|goTo|get|url|navigate|open|visit))\((.+?)\)", s)
        if nav:
            url = _extract_url_arg(nav.group(2))
            if url and url.startswith(("http://", "https://")):
                if not base_url:
                    parts = url.split("/")
                    if len(parts) >= 3:
                        base_url = f"{parts[0]}//{parts[2]}"
                steps.append(
                    CanonicalStep(
                        op="open",
                        target=StepTarget(primary=TargetLocator(strategy="css", value=url), fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="lossy"),
                    )
                )
                continue

        # Click patterns: element.click(), page.click('...'), $('...').click()
        click_direct = re.search(r"(?:page|browser)\.(?:click|tap)\((['\"])(.+?)\1\)", s)
        click_chain = re.search(r"\$\((['\"])(.+?)\1\)\.click\(\)", s)
        click = click_direct or click_chain
        if click:
            sel = click.group(2)
            loc = _selector_to_locator(sel)
            steps.append(
                CanonicalStep(
                    op="click",
                    target=StepTarget(primary=loc, fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )
            continue

        # Type patterns: page.type/fill(...), element.setValue(...), sendKeys(...)
        type_direct = re.search(r"(?:page|browser)\.(?:type|fill|setValue|sendKeys)\((['\"])(.+?)\1\s*,\s*(['\"])(.*?)\3\)", s)
        type_chain = re.search(r"\$\((['\"])(.+?)\1\)\.(?:setValue|addValue|type|sendKeys)\((['\"])(.*?)\3\)", s)
        typed = type_direct or type_chain
        if typed:
            sel = typed.group(2)
            val = typed.group(4)
            loc = _selector_to_locator(sel)
            steps.append(
                CanonicalStep(
                    op="type",
                    target=StepTarget(primary=loc, fallbacks=[]),
                    value=val,
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )
            continue

    if not steps:
        raise ValueError("Unsupported JS schema: no recognizable navigation/action patterns found")

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": base_url},
        identity={"display_name": "Imported Generic JS Script"},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _extract_url_arg(expr: str) -> str:
    m = re.search(r"(['\"])(.*?)\1", expr)
    if m:
        return m.group(2)
    return ""


def _selector_to_locator(selector: str) -> TargetLocator:
    s = selector.strip()
    if s.startswith("xpath="):
        return TargetLocator(strategy="xpath", value=s[6:])
    if s.startswith("//"):
        return TargetLocator(strategy="xpath", value=s)
    if s.startswith("id="):
        return TargetLocator(strategy="id", value=s[3:])
    if s.startswith("name="):
        return TargetLocator(strategy="name", value=s[5:])
    if s.startswith("link="):
        return TargetLocator(strategy="link_text", value=s[5:])
    return TargetLocator(strategy="css", value=s)