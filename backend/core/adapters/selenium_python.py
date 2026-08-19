import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "selenium_python"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "python",
    "exports_secrets": False,
}


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")
    lines = content.splitlines()

    steps = []
    base_url = ""

    for i, line in enumerate(lines, start=1):
        s = line.strip()

        get_match = re.search(r"driver\.get\((['\"])(.+?)\1\)", s)
        if get_match:
            url = get_match.group(2)
            if not base_url and url.startswith(("http://", "https://")):
                parts = url.split("/")
                if len(parts) >= 3:
                    base_url = f"{parts[0]}//{parts[2]}"
            steps.append(
                CanonicalStep(
                    op="open",
                    target=StepTarget(primary=TargetLocator(strategy="css", value=url), fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

        click_match = re.search(r"find_element\((.+?)\)\.click\(\)", s)
        if click_match:
            locator = _parse_locator(click_match.group(1))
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

        type_match = re.search(r"find_element\((.+?)\)\.send_keys\((['\"])(.*?)\2\)", s)
        if type_match:
            locator = _parse_locator(type_match.group(1))
            val = type_match.group(3)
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

        # Selenium Python: assert "text" in driver.page_source
        assert_text_match = re.search(r"assert\s+(['\"])(.*?)\1\s+in\s+driver\.page_source", s)
        if assert_text_match:
            val = assert_text_match.group(2)
            steps.append(
                CanonicalStep(
                    op="assertText",
                    target=StepTarget(primary=TargetLocator(strategy="css", value="body"), fallbacks=[]),
                    value=val,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

        # Selenium Python: assert "text" in driver.title
        assert_title_match = re.search(r"assert\s+(['\"])(.*?)\1\s+in\s+driver\.title", s)
        if assert_title_match:
            val = assert_title_match.group(2)
            steps.append(
                CanonicalStep(
                    op="assertTitle",
                    target=StepTarget(primary=TargetLocator(strategy="css", value="title"), fallbacks=[]),
                    value=val,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

        # Selenium Python: Select(...).select_by_visible_text/value/index(...)
        select_match = re.search(
            r"Select\((.+?)\)\.select_by_(visible_text|value|index)\((['\"]?)(.+?)\3\)", s
        )
        if select_match:
            locator = _parse_locator(select_match.group(1))
            select_method = select_match.group(2)
            val = select_match.group(4).strip("'\"")
            if locator:
                cmm_value = (
                    f"label={val}" if select_method == "visible_text"
                    else f"value={val}" if select_method == "value"
                    else f"index={val}"
                )
                steps.append(
                    CanonicalStep(
                        op="select",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=cmm_value,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium Python: ActionChains(driver).double_click(element).perform()
        dbl_match = re.search(r"ActionChains\(.+?\)\.double_click\((.+?)\)\.perform\(\)", s)
        if dbl_match:
            locator = _parse_find_element(dbl_match.group(1))
            if locator:
                steps.append(
                    CanonicalStep(
                        op="doubleClick",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium Python: ActionChains(driver).move_to_element(element).perform()
        hover_match = re.search(r"ActionChains\(.+?\)\.move_to_element\((.+?)\)\.perform\(\)", s)
        if hover_match:
            locator = _parse_find_element(hover_match.group(1))
            if locator:
                steps.append(
                    CanonicalStep(
                        op="mouseOver",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=None,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium Python: driver.execute_script("...")
        exec_match = re.search(r"driver\.execute_script\((['\"])(.*?)\1\)", s)
        if exec_match:
            script = exec_match.group(2)
            steps.append(
                CanonicalStep(
                    op="executeScript",
                    target=None,
                    value=script,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

        # Selenium Python: WebDriverWait(...).until(EC.presence_of_element_located(...))
        wait_presence_match = re.search(
            r"WebDriverWait\(.+?\)\.until\(EC\.presence_of_element_located\((.+?)\)\)", s
        )
        if wait_presence_match:
            locator = _parse_locator(wait_presence_match.group(1))
            if locator:
                steps.append(
                    CanonicalStep(
                        op="waitForElementPresence",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value="10000",
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium Python: WebDriverWait(...).until(EC.visibility_of_element_located(...))
        wait_visible_match = re.search(
            r"WebDriverWait\(.+?\)\.until\(EC\.visibility_of_element_located\((.+?)\)\)", s
        )
        if wait_visible_match:
            locator = _parse_locator(wait_visible_match.group(1))
            if locator:
                steps.append(
                    CanonicalStep(
                        op="waitForElementVisible",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value="10000",
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium Python: find_element(...).send_keys(Keys.ENTER) — key-only send_keys
        keys_only_match = re.search(r"find_element\((.+?)\)\.send_keys\(Keys\.([A-Z_]+)\)", s)
        if keys_only_match:
            locator = _parse_locator(keys_only_match.group(1))
            key_name = f"Keys.{keys_only_match.group(2)}"
            if locator:
                steps.append(
                    CanonicalStep(
                        op="type",
                        target=StepTarget(primary=locator, fallbacks=[]),
                        value=key_name,
                        meta=StepMeta(source_line=i, lowering="exact"),
                    )
                )
            continue

        # Selenium Python: driver.switch_to.frame(...)
        frame_match = re.search(r"driver\.switch_to\.frame\((.+?)\)", s)
        if frame_match:
            raw_val = frame_match.group(1).strip()
            value = ""
            if raw_val.isdigit():
                value = f"index={raw_val}"
            else:
                str_match = re.search(r"(['\"])(.*?)\1", raw_val)
                if str_match:
                    value = str_match.group(2)
            steps.append(
                CanonicalStep(
                    op="selectFrame",
                    target=StepTarget(primary=TargetLocator(strategy="css", value="frame"), fallbacks=[]),
                    value=value or "relative=top",
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

        # Selenium Python: driver.switch_to.default_content()
        if "driver.switch_to.default_content()" in s:
            steps.append(
                CanonicalStep(
                    op="selectFrame",
                    target=StepTarget(primary=TargetLocator(strategy="css", value="frame"), fallbacks=[]),
                    value="relative=top",
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

    if not steps:
        raise ValueError("Not a supported Selenium Python script: no driver.get/find_element actions found")

    display_name = _extract_display_name(content)

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": base_url},
        identity={"display_name": display_name},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _parse_find_element(expr: str) -> TargetLocator | None:
    """Extract a locator from an expression containing driver.find_element(...)."""
    fe_match = re.search(r"find_element\((.+?)\)", expr)
    if fe_match:
        locator_expr = fe_match.group(1)
        if _is_dynamic_locator_expr(locator_expr):
            return None
        return _parse_locator(locator_expr)
    return None


def _parse_locator(arg_expr: str) -> TargetLocator | None:
    expr = arg_expr.strip()

    # Dynamic locator expressions such as "//*[@id='%s']" % dyn_id or
    # concatenated selectors are not safe to emit as Site24x7 import targets.
    if _is_dynamic_locator_expr(expr):
        return None

    by_match = re.search(r"By\.([A-Z_]+)\s*,\s*(['\"])(.*?)\2", expr)
    if by_match:
        strategy = _map_by_strategy(by_match.group(1))
        value = by_match.group(3)
        if strategy and value:
            return TargetLocator(strategy=strategy, value=value)

    raw_match = re.search(r"(['\"])(id|name|xpath|css selector|css|link text)\1\s*,\s*(['\"])(.*?)\3", expr, re.IGNORECASE)
    if raw_match:
        strategy = _map_raw_strategy(raw_match.group(2))
        value = raw_match.group(4)
        if strategy and value:
            return TargetLocator(strategy=strategy, value=value)

    return None


def _is_dynamic_locator_expr(expr: str) -> bool:
    return any(token in expr for token in ("%s", "%", ".format(", " + ", "f\"", "f'"))


def _map_by_strategy(by_name: str) -> str | None:
    mapping = {
        "ID": "id",
        "NAME": "name",
        "XPATH": "xpath",
        "CSS_SELECTOR": "css",
        "LINK_TEXT": "link_text",
    }
    return mapping.get(by_name.upper())


def _map_raw_strategy(raw_name: str) -> str | None:
    key = raw_name.strip().lower()
    mapping = {
        "id": "id",
        "name": "name",
        "xpath": "xpath",
        "css selector": "css",
        "css": "css",
        "link text": "link_text",
    }
    return mapping.get(key)


def _extract_display_name(content: str) -> str:
    class_match = re.search(r"class\s+([A-Za-z_][A-Za-z0-9_]*)", content)
    if class_match:
        return class_match.group(1)
    func_match = re.search(r"def\s+([A-Za-z_][A-Za-z0-9_]*)", content)
    if func_match:
        return func_match.group(1)
    return "Imported Selenium Python Script"
