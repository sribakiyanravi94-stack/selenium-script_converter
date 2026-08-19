import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "splunk_synthetic"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "javascript",
    "exports_secrets": False,
}

# Splunk Synthetic browser.* API → Canonical op mapping
#
#   browser.goto(url)             → open      (≡ driver.get)
#   browser.click(selector)       → click     (≡ driver.findElement.click)
#   browser.type(selector, value) → type      (≡ driver.findElement.sendKeys)
#   browser.hover(selector)       → hover
#   browser.select(selector, val) → select
#   browser.wait(ms)              → pause
#   browser.screenshot()          → screenshot
#   browser.assert.text(sel, txt) → assertText
#   browser.assert.title(title)   → assertTitle
#   browser.assert.exists(sel)    → assertElementPresent


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")

    if not _is_splunk_script(content):
        raise ValueError(
            "Not a Splunk Synthetic script: no browser.goto/click/type actions found"
        )

    lines = content.splitlines()
    steps = []
    base_url = ""

    for i, line in enumerate(lines, start=1):
        s = line.strip()
        if not s or s.startswith("//"):
            continue

        step = (
            _parse_goto(s, i)
            or _parse_type(s, i)
            or _parse_click(s, i)
            or _parse_hover(s, i)
            or _parse_select(s, i)
            or _parse_wait(s, i)
            or _parse_screenshot(s, i)
            or _parse_assert_text(s, i)
            or _parse_assert_title(s, i)
            or _parse_assert_exists(s, i)
        )

        if step:
            if step.op == "open" and not base_url:
                url = (step.target.get("primary") or {}).get("value", "")
                if isinstance(url, str) and url.startswith(("http://", "https://")):
                    parts = url.split("/")
                    if len(parts) >= 3:
                        base_url = f"{parts[0]}//{parts[2]}"
            steps.append(step)

    if not steps:
        raise ValueError(
            "Splunk Synthetic script parsed but produced no steps — check browser.* syntax"
        )

    display_name = _extract_display_name(content)

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": base_url},
        identity={"display_name": display_name},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


# ── detectors ─────────────────────────────────────────────────────────────────

def _is_splunk_script(content: str) -> bool:
    return bool(re.search(r"\bbrowser\.(goto|click|type|hover|select|wait|screenshot|assert)\b", content))


# ── per-command parsers ────────────────────────────────────────────────────────

def _parse_goto(s: str, line: int) -> CanonicalStep | None:
    # browser.goto("https://...")
    m = re.search(r"browser\.goto\((['\"])(.+?)\1\)", s)
    if not m:
        return None
    url = m.group(2)
    return CanonicalStep(
        op="open",
        target=StepTarget(primary=TargetLocator(strategy="css", value=url), fallbacks=[]),
        value=None,
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_click(s: str, line: int) -> CanonicalStep | None:
    # browser.click("#selector")
    m = re.search(r"browser\.click\((['\"])(.+?)\1\)", s)
    if not m:
        return None
    loc = _selector_to_locator(m.group(2))
    return CanonicalStep(
        op="click",
        target=StepTarget(primary=loc, fallbacks=[]),
        value=None,
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_type(s: str, line: int) -> CanonicalStep | None:
    # browser.type("#selector", "value")
    m = re.search(r"browser\.type\((['\"])(.+?)\1\s*,\s*(['\"])(.*?)\3\)", s)
    if not m:
        return None
    loc = _selector_to_locator(m.group(2))
    return CanonicalStep(
        op="type",
        target=StepTarget(primary=loc, fallbacks=[]),
        value=m.group(4),
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_hover(s: str, line: int) -> CanonicalStep | None:
    # browser.hover("#selector")
    m = re.search(r"browser\.hover\((['\"])(.+?)\1\)", s)
    if not m:
        return None
    loc = _selector_to_locator(m.group(2))
    return CanonicalStep(
        op="hover",
        target=StepTarget(primary=loc, fallbacks=[]),
        value=None,
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_select(s: str, line: int) -> CanonicalStep | None:
    # browser.select("#selector", "option value")
    m = re.search(r"browser\.select\((['\"])(.+?)\1\s*,\s*(['\"])(.*?)\3\)", s)
    if not m:
        return None
    loc = _selector_to_locator(m.group(2))
    return CanonicalStep(
        op="select",
        target=StepTarget(primary=loc, fallbacks=[]),
        value=m.group(4),
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_wait(s: str, line: int) -> CanonicalStep | None:
    # browser.wait(2000)  — milliseconds
    m = re.search(r"browser\.wait\((\d+)\)", s)
    if not m:
        return None
    return CanonicalStep(
        op="pause",
        target=StepTarget(primary=TargetLocator(strategy="css", value=""), fallbacks=[]),
        value=m.group(1),
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_screenshot(s: str, line: int) -> CanonicalStep | None:
    # browser.screenshot()
    if not re.search(r"browser\.screenshot\(\)", s):
        return None
    return CanonicalStep(
        op="screenshot",
        target=StepTarget(primary=TargetLocator(strategy="css", value=""), fallbacks=[]),
        value=None,
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_assert_text(s: str, line: int) -> CanonicalStep | None:
    # browser.assert.text("#selector", "expected text")
    m = re.search(r"browser\.assert\.text\((['\"])(.+?)\1\s*,\s*(['\"])(.*?)\3\)", s)
    if not m:
        return None
    loc = _selector_to_locator(m.group(2))
    return CanonicalStep(
        op="assertText",
        target=StepTarget(primary=loc, fallbacks=[]),
        value=m.group(4),
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_assert_title(s: str, line: int) -> CanonicalStep | None:
    # browser.assert.title("Page Title")
    m = re.search(r"browser\.assert\.title\((['\"])(.+?)\1\)", s)
    if not m:
        return None
    return CanonicalStep(
        op="assertTitle",
        target=StepTarget(primary=TargetLocator(strategy="css", value=""), fallbacks=[]),
        value=m.group(2),
        meta=StepMeta(source_line=line, lowering="exact"),
    )


def _parse_assert_exists(s: str, line: int) -> CanonicalStep | None:
    # browser.assert.exists("#selector")
    m = re.search(r"browser\.assert\.exists\((['\"])(.+?)\1\)", s)
    if not m:
        return None
    loc = _selector_to_locator(m.group(2))
    return CanonicalStep(
        op="assertElementPresent",
        target=StepTarget(primary=loc, fallbacks=[]),
        value=None,
        meta=StepMeta(source_line=line, lowering="exact"),
    )


# ── helpers ───────────────────────────────────────────────────────────────────

def _selector_to_locator(selector: str) -> TargetLocator:
    s = selector.strip()
    if s.startswith("//") or s.startswith("xpath="):
        return TargetLocator(strategy="xpath", value=s[6:] if s.startswith("xpath=") else s)
    if s.startswith("id="):
        return TargetLocator(strategy="id", value=s[3:])
    if s.startswith("name="):
        return TargetLocator(strategy="name", value=s[5:])
    return TargetLocator(strategy="css", value=s)


def _extract_display_name(content: str) -> str:
    m = re.search(r"(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)", content)
    if m:
        return m.group(1)
    return "Imported Splunk Synthetic Script"
