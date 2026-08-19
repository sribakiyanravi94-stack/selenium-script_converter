import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "playwright_js"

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
    vars_map = _extract_string_variables(content)

    steps = []
    base_url = ""

    in_locator_race = False
    race_locators: list[str] = []

    for i, line in enumerate(lines, start=1):
        s = line.strip()

        # Recorder-style locator.race(...) blocks
        if "Locator.race([" in s:
            in_locator_race = True
            race_locators = []
            continue

        if in_locator_race:
            loc_match = re.search(r"\.locator\((['\"])(.+?)\1\)", s)
            if loc_match:
                normalized = _normalize_recorder_locator(loc_match.group(2))
                if normalized:
                    race_locators.append(normalized)

            fill_match = re.search(r"\.fill\((['\"])(.*?)\1\)", s)
            if fill_match:
                sel = _choose_best_locator(race_locators)
                loc = _selector_to_locator(sel) if sel else None
                if loc:
                    steps.append(
                        CanonicalStep(
                            op="type",
                            target=StepTarget(primary=loc, fallbacks=[]),
                            value=fill_match.group(2),
                            meta=StepMeta(source_line=i, lowering="exact"),
                        )
                    )
                in_locator_race = False
                race_locators = []
                continue

            if ".click(" in s:
                sel = _choose_best_locator(race_locators)
                loc = _selector_to_locator(sel) if sel else None
                if loc:
                    steps.append(
                        CanonicalStep(
                            op="click",
                            target=StepTarget(primary=loc, fallbacks=[]),
                            value=None,
                            meta=StepMeta(source_line=i, lowering="exact"),
                        )
                    )
                in_locator_race = False
                race_locators = []
                continue

        # Playwright/Splunk-like navigation variants:
        # page/browser.goto/goTo/navigate/open/visit("https://...")
        goto_match = re.search(r"(?:await\s+)?(?:page|browser)\.(?:goto|goTo|navigate|open|visit)\((.+?)\)", s)
        if goto_match:
            raw_arg = goto_match.group(1).strip()
            url = _resolve_url_arg(raw_arg, vars_map)
            if not base_url and url.startswith(("http://", "https://")):
                parts = url.split("/")
                if len(parts) >= 3:
                    base_url = f"{parts[0]}//{parts[2]}"
            if url.startswith(("http://", "https://")):
                steps.append(
                    CanonicalStep(
                        op="open",
                        target=StepTarget(primary=TargetLocator(strategy="css", value=url), fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Playwright/Splunk-like direct click/tap
        click_match = re.search(r"(?:await\s+)?(?:page|browser)\.(?:click|tap)\((.+?)\)", s)
        if click_match:
            sel = _extract_first_quoted(click_match.group(1))
            loc = _selector_to_locator(sel)
            if loc:
                steps.append(
                    CanonicalStep(
                        op="click",
                        target=StepTarget(primary=loc, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Splunk-like chained find/select click: browser.find('selector').click()
        chain_click_match = re.search(
            r"(?:page|browser)\.(?:find|query|\$|select)\((['\"])(.+?)\1\)\.click\(\)",
            s,
        )
        if chain_click_match:
            sel = chain_click_match.group(2)
            loc = _selector_to_locator(sel)
            if loc:
                steps.append(
                    CanonicalStep(
                        op="click",
                        target=StepTarget(primary=loc, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Playwright/Splunk-like input calls (selector, value)
        fill_match = re.search(r"(?:await\s+)?(?:page|browser)\.(?:fill|type|sendKeys|setValue|typeText|input)\((.+?)\)", s)
        if fill_match:
            quoted = _extract_quoted_values(fill_match.group(1))
            if len(quoted) < 2:
                continue
            sel = quoted[0]
            val = quoted[1]
            loc = _selector_to_locator(sel)
            if loc:
                steps.append(
                    CanonicalStep(
                        op="type",
                        target=StepTarget(primary=loc, fallbacks=[]),
                        value=val,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        key_match = re.search(r"(?:await\s+)?(?:page|browser|targetPage)\.keyboard\.(?:down|up|press)\((['\"])(.+?)\1\)", s)
        if key_match:
            key = key_match.group(2)
            if key.lower() in {"enter", "return"}:
                steps.append(
                    CanonicalStep(
                        op="type",
                        target=StepTarget(primary=TargetLocator(strategy="css", value="body"), fallbacks=[]),
                        value="Key.ENTER",
                        meta=StepMeta(source_line=i, lowering="lossy"),
                    )
                )
            continue

    if not steps:
        raise ValueError(
            "Not a supported Playwright/Splunk JS script: no supported page/browser navigation/action patterns found"
        )

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": base_url},
        identity={"display_name": "Imported Playwright Script"},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _selector_to_locator(selector: str) -> TargetLocator:
    s = selector.strip()
    if s.startswith("//") or s.startswith("xpath="):
        val = s[6:] if s.startswith("xpath=") else s
        return TargetLocator(strategy="xpath", value=val)
    if s.startswith("id="):
        return TargetLocator(strategy="id", value=s[3:])
    if s.startswith("name="):
        return TargetLocator(strategy="name", value=s[5:])
    return TargetLocator(strategy="css", value=s)


def _extract_quoted_values(expr: str) -> list[str]:
    return [m[1] for m in re.findall(r"(['\"])(.*?)\1", expr)]


def _extract_first_quoted(expr: str) -> str:
    vals = _extract_quoted_values(expr)
    return vals[0] if vals else ""


def _extract_string_variables(content: str) -> dict[str, str]:
    vars_map: dict[str, str] = {}
    for m in re.finditer(r"\b(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(['\"])(.*?)\2", content):
        vars_map[m.group(1)] = m.group(3)
    return vars_map


def _resolve_url_arg(raw_arg: str, vars_map: dict[str, str]) -> str:
    # raw_arg may be "https://...", 'https://...', or a variable like BASE_URL.
    raw_arg = raw_arg.strip()
    quoted = _extract_first_quoted(raw_arg)
    if quoted:
        return quoted
    if raw_arg in vars_map:
        return vars_map[raw_arg]
    return raw_arg


def _choose_best_locator(locators: list[str]) -> str:
    if not locators:
        return ""
    for loc in locators:
        if loc.startswith("xpath="):
            return loc
    for loc in locators:
        if loc.startswith("id="):
            return loc
    for loc in locators:
        if loc.startswith("css="):
            return loc
    return locators[0]


def _normalize_recorder_locator(raw: str) -> str:
    s = raw.strip()
    if not s:
        return ""
    if s.startswith("::-p-xpath(") and s.endswith(")"):
        return "xpath=" + s[len("::-p-xpath(") : -1]
    if s.startswith("::-p-aria(") or s.startswith("::-p-text("):
        return ""
    s = s.replace(":scope >>>", "").replace(">>>>", " ").strip()
    if s.startswith("#"):
        return "id=" + s[1:] if " " not in s else "css=" + s
    if s.startswith("//"):
        return "xpath=" + s
    return "css=" + s
