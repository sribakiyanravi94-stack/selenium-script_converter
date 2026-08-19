import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "newrelic_js"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "javascript",
    "exports_secrets": False,
}

# Must contain $browser AND (dcv( or waitForElement) to be considered New Relic Synthetics
_NR_SIGNAL = re.compile(r"\$browser\.(?:get|waitForElement|manage|sleep|close)")


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")

    if not _NR_SIGNAL.search(content):
        raise ValueError("Not a New Relic Synthetics JS script")

    lines = content.splitlines()
    vars_map = _extract_string_variables(content)
    steps = []
    base_url = ""

    for i, line in enumerate(lines, start=1):
        s = line.strip()
        if not s or s.startswith("//"):
            continue

        # Navigation: $browser.get("url") or $browser.get(pageVar)
        get_match = re.search(r"\$browser\.get\(([^)]+)\)", s)
        if get_match:
            url = _resolve_arg(get_match.group(1).strip(), vars_map)
            if url.startswith(("http://", "https://")):
                if not base_url:
                    parts = url.split("/")
                    if len(parts) >= 3:
                        base_url = f"{parts[0]}//{parts[2]}"
                steps.append(CanonicalStep(
                    op="open",
                    target=StepTarget(primary=TargetLocator(strategy="css", value=url), fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                ))
            continue

        # Click via dcv(By.xxx("..."), description, testCase)
        dcv_match = re.search(r"\bdcv\(\s*(By\.\w+\([^)]+\))", s)
        if dcv_match:
            locator = _parse_by_locator(dcv_match.group(1))
            if locator:
                steps.append(CanonicalStep(
                    op="click",
                    target=StepTarget(primary=locator, fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                ))
            continue

        # $browser.waitForElement(By.xxx("..."), timeout).then(... assertText ...)
        # Must check assertText before click/type to avoid partial match
        wfe_assert = re.search(
            r"\$browser\.waitForElement\(([^,]+),\s*\w+\)\.then.*?assert\.strictEqual\((['\"])(.+?)\2",
            s,
        )
        if wfe_assert:
            locator = _parse_by_locator(wfe_assert.group(1).strip())
            expected = wfe_assert.group(3)
            if locator:
                steps.append(CanonicalStep(
                    op="assertText",
                    target=StepTarget(primary=locator, fallbacks=[]),
                    value=expected,
                    meta=StepMeta(source_line=i, lowering="exact"),
                ))
            continue

        # $browser.waitForElement(By.xxx("..."), timeout).then(e => e.sendKeys("..."))
        wfe_type = re.search(
            r"\$browser\.waitForElement\(([^,]+),\s*\w+\)\.then\(.*?\.sendKeys\(([^)]+)\)",
            s,
        )
        if wfe_type:
            locator = _parse_by_locator(wfe_type.group(1).strip())
            val = _extract_quoted(wfe_type.group(2)) or wfe_type.group(2).strip()[:120]
            if locator:
                steps.append(CanonicalStep(
                    op="type",
                    target=StepTarget(primary=locator, fallbacks=[]),
                    value=val,
                    meta=StepMeta(source_line=i, lowering="exact"),
                ))
            continue

        # $browser.waitForElement(By.xxx("..."), timeout).then(e => e.click())
        wfe_click = re.search(
            r"\$browser\.waitForElement\(([^,]+),\s*\w+\)\.then\(.*?\.click\(\)",
            s,
        )
        if wfe_click:
            locator = _parse_by_locator(wfe_click.group(1).strip())
            if locator:
                steps.append(CanonicalStep(
                    op="click",
                    target=StepTarget(primary=locator, fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                ))
            continue

        # Hard sleep: $browser.sleep(ms)
        sleep_match = re.search(r"\$browser\.sleep\((\d+)\)", s)
        if sleep_match:
            steps.append(CanonicalStep(
                op="pause",
                target=StepTarget(primary=TargetLocator(strategy="css", value="body"), fallbacks=[]),
                value=sleep_match.group(1),
                meta=StepMeta(source_line=i, lowering="lossy"),
            ))
            continue

    if not steps:
        raise ValueError(
            "Not a New Relic Synthetics JS script: no recognizable $browser action patterns found"
        )

    display_name = _extract_display_name(content)

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": base_url},
        identity={"display_name": display_name},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _parse_by_locator(expr: str) -> TargetLocator | None:
    by_match = re.search(
        r"By\.(css|id|name|xpath|linkText|partialLinkText|className|tagName)\((['\"])(.*?)\2\)",
        expr,
    )
    if not by_match:
        return None
    strategy = by_match.group(1)
    value = by_match.group(3)
    if strategy in {"linkText", "partialLinkText"}:
        strategy = "link_text"
    elif strategy == "className":
        strategy = "css"
        value = f".{value}"
    elif strategy == "tagName":
        strategy = "css"
    if not value:
        return None
    return TargetLocator(strategy=strategy, value=value)


def _extract_display_name(content: str) -> str:
    m = re.search(r"//\s*Test name:\s*(.+)", content)
    if m:
        return m.group(1).strip()
    m = re.search(r"//\s*Test Case:\s*(.+)", content)
    if m:
        return m.group(1).strip()
    return "Imported New Relic Synthetics Script"


def _extract_string_variables(content: str) -> dict[str, str]:
    vars_map: dict[str, str] = {}
    for m in re.finditer(r"\b(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(['\"])(.*?)\2", content):
        vars_map[m.group(1)] = m.group(3)
    return vars_map


def _resolve_arg(expr: str, vars_map: dict[str, str]) -> str:
    expr = re.sub(r"[;,]\s*$", "", expr.strip())
    # Direct quoted string
    if expr and expr[0] in ('"', "'"):
        return _extract_quoted(expr) or ""
    # Plain variable reference
    if expr in vars_map:
        return vars_map[expr]
    # Concat: VAR + "/path"
    concat = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*\+\s*(['\"])(.*?)\2", expr)
    if concat:
        base = vars_map.get(concat.group(1), "")
        return f"{base}{concat.group(3)}"
    return _extract_quoted(expr) or ""


def _extract_quoted(expr: str) -> str:
    m = re.search(r"(['\"])(.*?)\1", expr)
    return m.group(2) if m else ""
