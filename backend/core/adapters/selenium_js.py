import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "selenium_js"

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
    vars_map.update(_extract_alias_variables(content, vars_map))
    element_vars: dict[str, TargetLocator] = {}

    steps = []
    base_url = ""

    for i, line in enumerate(lines, start=1):
        s = line.strip()

        # Element variable capture:
        # var userField = await $browser.findElement(By.id("username"));
        var_locator_match = re.search(
            r"(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:await\s+)?(?:\$browser|\$webDriver|driver)\.findElement\((.+?)\)",
            s,
        )
        if var_locator_match:
            var_name = var_locator_match.group(1)
            locator = _parse_webdriver_locator(var_locator_match.group(2))
            if locator:
                element_vars[var_name] = locator
            continue

        # Selenium/New Relic WebDriver JS:
        # await $browser.get(BASE_URL + "/login")
        # await driver.get('https://...')
        get_match = re.search(r"(?:await\s+)?(?:\$browser|\$webDriver|driver)\.get\((.+?)\)", s)
        if get_match:
            url = _resolve_js_arg(get_match.group(1).strip(), vars_map)
            if not base_url and url.startswith(("http://", "https://")):
                parts = url.split("/")
                if len(parts) >= 3:
                    base_url = f"{parts[0]}//{parts[2]}"
            if url:
                steps.append(
                    CanonicalStep(
                        op="open",
                        target=StepTarget(primary=TargetLocator(strategy="css", value=url), fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Navigation variant: await $browser.navigate().to(BASE_URL + "/login")
        nav_to_match = re.search(r"(?:await\s+)?(?:\$browser|\$webDriver|driver)\.navigate\(\)\.to\((.+?)\)", s)
        if nav_to_match:
            url = _resolve_js_arg(nav_to_match.group(1).strip(), vars_map)
            if not base_url and url.startswith(("http://", "https://")):
                parts = url.split("/")
                if len(parts) >= 3:
                    base_url = f"{parts[0]}//{parts[2]}"
            if url:
                steps.append(
                    CanonicalStep(
                        op="open",
                        target=StepTarget(primary=TargetLocator(strategy="css", value=url), fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="lossy"),
                    )
                )
            continue

        # Selenium WebDriver JS: await driver.findElement(By.css('#id')).click()
        click_match = re.search(r"findElement\((.+?)\)\.click\(\)", s)
        if click_match:
            locator = _parse_webdriver_locator(click_match.group(1))
            if locator:
                steps.append(
                    CanonicalStep(
                        op="click",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium WebDriver JS via element variable: await userField.click()
        click_var_match = re.search(r"(?:await\s+)?([A-Za-z_][A-Za-z0-9_]*)\.click\(\)", s)
        if click_var_match:
            locator = element_vars.get(click_var_match.group(1))
            if locator:
                steps.append(
                    CanonicalStep(
                        op="click",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium WebDriver JS: await driver.findElement(...).sendKeys('text')
        type_match = re.search(r"findElement\((.+?)\)\.sendKeys\((.+)\)", s)
        if type_match:
            locator = _parse_webdriver_locator(type_match.group(1))
            val = _resolve_sendkeys_value(type_match.group(2).strip(), vars_map)
            if locator:
                steps.append(
                    CanonicalStep(
                        op="type",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=val,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium WebDriver JS via element variable: await userField.sendKeys(USERNAME)
        type_var_match = re.search(r"(?:await\s+)?([A-Za-z_][A-Za-z0-9_]*)\.sendKeys\((.+)\)", s)
        if type_var_match:
            locator = element_vars.get(type_var_match.group(1))
            val = _resolve_sendkeys_value(type_var_match.group(2).strip(), vars_map)
            if locator:
                steps.append(
                    CanonicalStep(
                        op="type",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=val,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Hover / mouse over: await actions.move({ origin: analytics }).perform();
        move_match = re.search(r"\.move\(\{\s*origin\s*:\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\)\.perform\(\)", s)
        if move_match:
            loc = element_vars.get(move_match.group(1))
            if loc:
                steps.append(
                    CanonicalStep(
                        op="mouseOver",
                        target=StepTarget(primary=loc, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="lossy"),
                    )
                )
            continue

        # Double click: await actions.doubleClick(analytics).perform();
        dbl_match = re.search(r"\.doubleClick\(([^)]+)\)\.perform\(\)", s)
        if dbl_match:
            arg = dbl_match.group(1).strip()
            loc = element_vars.get(arg)
            if loc:
                steps.append(
                    CanonicalStep(
                        op="doubleClick",
                        target=StepTarget(primary=loc, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="lossy"),
                    )
                )
            continue

        # Hard sleep: await $browser.sleep(400)
        sleep_match = re.search(r"(?:await\s+)?(?:\$browser|\$webDriver|driver)\.sleep\((\d+)\)", s)
        if sleep_match:
            steps.append(
                CanonicalStep(
                    op="pause",
                    target=StepTarget(primary=TargetLocator(strategy="css", value="body"), fallbacks=[]),
                    value=sleep_match.group(1),
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )
            continue

        # Frame switching (representable in Selenium IDE command model)
        frame_index_match = re.search(r"switchTo\(\)\.frame\((\d+)\)", s)
        if frame_index_match:
            steps.append(
                CanonicalStep(
                    op="selectFrame",
                    target=StepTarget(primary=TargetLocator(strategy="css", value=f"index={frame_index_match.group(1)}"), fallbacks=[]),
                    value=f"index={frame_index_match.group(1)}",
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )
            continue

        frame_name_match = re.search(r"switchTo\(\)\.frame\((['\"])(.+?)\1\)", s)
        if frame_name_match:
            frame_name = frame_name_match.group(2)
            steps.append(
                CanonicalStep(
                    op="selectFrame",
                    target=StepTarget(primary=TargetLocator(strategy="name", value=frame_name), fallbacks=[]),
                    value=f"name={frame_name}",
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )
            continue

        # Frame by element variable: await $browser.switchTo().frame(innerFrameEl)
        frame_var_match = re.search(r"switchTo\(\)\.frame\(([A-Za-z_][A-Za-z0-9_]*)\)", s)
        if frame_var_match:
            loc = element_vars.get(frame_var_match.group(1))
            if loc:
                frame_value = f"{loc.strategy}={loc.value}"
                steps.append(
                    CanonicalStep(
                        op="selectFrame",
                        target=StepTarget(primary=loc, fallbacks=[]),
                        value=frame_value,
                        meta=StepMeta(source_line=i, lowering="lossy"),
                    )
                )
            continue

        if re.search(r"switchTo\(\)\.(?:defaultContent|parentFrame)\(\)", s):
            steps.append(
                CanonicalStep(
                    op="selectFrame",
                    target=StepTarget(primary=TargetLocator(strategy="css", value="relative=top"), fallbacks=[]),
                    value="relative=top",
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )
            continue

        switch_window_match = re.search(r"switchTo\(\)\.window\((.+?)\)", s)
        if switch_window_match:
            # Window-handle switching is too brittle for Site24x7 import.
            # Skip it rather than emitting a placeholder or dynamic handle.
            continue

        # Close active tab/window
        if re.search(r"(?:\$browser|\$webDriver|driver)\.close\(\)", s):
            # Site24x7 import does not reliably model active-window close events
            # from recorder JS; skip them rather than emitting an empty target.
            continue

    if not steps:
        raise ValueError("Not a supported Selenium JS script: no driver.get/findElement actions found")

    display_name = _extract_display_name(content)

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": base_url},
        identity={"display_name": display_name},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _parse_webdriver_locator(expr: str) -> TargetLocator | None:
    # By.css('...'), By.id('...'), By.name('...'), By.xpath('...'), By.linkText('...')
    by_match = re.search(r"By\.(css|id|name|xpath|linkText|partialLinkText|className|tagName)\((['\"])(.*?)\2\)", expr)
    if by_match:
        strategy = by_match.group(1)
        if strategy in {"linkText", "partialLinkText"}:
            strategy = "link_text"
        if strategy == "className":
            strategy = "css"
        if strategy == "tagName":
            strategy = "css"
        value = by_match.group(3)
        if by_match.group(1) == "className" and value:
            value = f".{value}"
        if value:
            return TargetLocator(strategy=strategy, value=value)

    return None


def _extract_display_name(content: str) -> str:
    func_match = re.search(r"(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)", content)
    if func_match:
        return func_match.group(1)
    return "Imported Selenium JS Script"


def _extract_string_variables(content: str) -> dict[str, str]:
    vars_map: dict[str, str] = {}
    for m in re.finditer(r"\b(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(['\"])(.*?)\2", content):
        vars_map[m.group(1)] = m.group(3)
    return vars_map


def _extract_alias_variables(content: str, vars_map: dict[str, str]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    # Example: var otp = STATIC_OTP;
    for m in re.finditer(r"\b(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([A-Za-z_][A-Za-z0-9_]*)\s*;", content):
        left = m.group(1)
        right = m.group(2)
        if right in vars_map and left not in vars_map:
            aliases[left] = vars_map[right]
    return aliases


def _resolve_js_arg(expr: str, vars_map: dict[str, str]) -> str:
    expr = expr.strip()
    # Trim trailing commas / semicolons from captured argument expressions.
    expr = re.sub(r"[;,]\s*$", "", expr)

    quoted = _extract_first_quoted(expr)
    if quoted and expr.startswith(("'", '"')):
        return quoted

    # Resolve simple concat patterns like BASE_URL + "/login"
    concat = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*\+\s*(['\"])(.*?)\2", expr)
    if concat:
        var_name = concat.group(1)
        suffix = concat.group(3)
        base = vars_map.get(var_name, "")
        if base:
            return f"{base}{suffix}"

    # Resolve plain variable reference
    if expr in vars_map:
        return vars_map[expr]

    # Fallback: first quoted literal anywhere in expression
    if quoted:
        return quoted

    return ""


def _resolve_sendkeys_value(expr: str, vars_map: dict[str, str]) -> str:
    value = _resolve_js_arg(expr, vars_map)
    if value:
        return value
    # Keep token representation for non-text keys (e.g., Key.ENTER / chords)
    return expr[:120]


def _extract_first_quoted(expr: str) -> str:
    m = re.search(r"(['\"])(.*?)\1", expr)
    return m.group(2) if m else ""
