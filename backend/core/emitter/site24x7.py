import json, httpx, sys
from core.models.cmm import CanonicalMonitor  # noqa: F401 (used for type hints in callers)

API_BASE = "https://www.site24x7.com/api"

# Mapping of common key constants to Site24x7 ${KEY_*} tokens
_KEY_MAP: dict[str, str] = {
    "Key.ENTER": "${KEY_ENTER}",
    "Keys.ENTER": "${KEY_ENTER}",
    "Keys.RETURN": "${KEY_ENTER}",
    "\n": "${KEY_ENTER}",
    "${KEY_ENTER}": "${KEY_ENTER}",
    "Key.TAB": "${KEY_TAB}",
    "Keys.TAB": "${KEY_TAB}",
    "\t": "${KEY_TAB}",
    "${KEY_TAB}": "${KEY_TAB}",
    "Key.ESCAPE": "${KEY_ESC}",
    "Keys.ESCAPE": "${KEY_ESC}",
    "${KEY_ESC}": "${KEY_ESC}",
    "Key.BACK_SPACE": "${KEY_BACKSPACE}",
    "Keys.BACK_SPACE": "${KEY_BACKSPACE}",
    "${KEY_BACKSPACE}": "${KEY_BACKSPACE}",
    "Key.DELETE": "${KEY_DELETE}",
    "Keys.DELETE": "${KEY_DELETE}",
    "${KEY_DELETE}": "${KEY_DELETE}",
    "Key.SPACE": "${KEY_SPACE}",
    "Keys.SPACE": "${KEY_SPACE}",
    "${KEY_SPACE}": "${KEY_SPACE}",
    "Key.UP": "${KEY_UP}",
    "Keys.UP": "${KEY_UP}",
    "Key.DOWN": "${KEY_DOWN}",
    "Keys.DOWN": "${KEY_DOWN}",
    "Key.LEFT": "${KEY_LEFT}",
    "Keys.LEFT": "${KEY_LEFT}",
    "Key.RIGHT": "${KEY_RIGHT}",
    "Keys.RIGHT": "${KEY_RIGHT}",
}

# Strategy order for intelligentPlayCandidates
_STRATEGY_ORDER = {"id": 0, "css": 1, "name": 2, "link_text": 3, "linkText": 3, "xpath": 4}


def generate_scripts(cmm: dict) -> dict:
    """Return both the .side JSON string and the RBM .py script for a given CMM dict.

    Used by the /convert response so the frontend can offer instant downloads
    before the user pushes the monitor to Site24x7.
    """
    transaction = cmm.get("transaction", {}) or {}
    identity = cmm.get("identity", {}) or {}
    source = cmm.get("source", {}) or {}

    steps = transaction.get("steps", [])
    base_url = source.get("base_url") or _extract_base_url(steps)
    display_name = str(identity.get("display_name") or "Imported Transaction")

    side_content = _build_side_project(steps, base_url, display_name)
    rbm_content = _build_rbm_script(steps, base_url)

    return {
        "side_content": side_content,
        "rbm_content": rbm_content,
        "display_name": display_name,
    }


def build_payload(cmm: CanonicalMonitor) -> dict:
    # Import path can send either a CanonicalMonitor model or a plain dict.
    if isinstance(cmm, dict):
        transaction = cmm.get("transaction", {}) or {}
        identity = cmm.get("identity", {}) or {}
        schedule = cmm.get("schedule", {}) or {}
        source = cmm.get("source", {}) or {}
    else:
        transaction = getattr(cmm, "transaction", {}) or {}
        identity = getattr(cmm, "identity", {}) or {}
        schedule = getattr(cmm, "schedule", {}) or {}
        source = getattr(cmm, "source", {}) or {}

    steps = transaction.get("steps", [])
    base_url = source.get("base_url") or _extract_base_url(steps)

    side_script = _build_side_project(
        steps,
        base_url,
        str(identity.get("display_name") or "Imported Transaction"),
    )

    payload = {
        "display_name": identity.get("display_name"),
        "type": "REALBROWSER",
        "base_url": base_url,
        "selenium_script": side_script,
        "script_type": "side",
        "check_frequency": schedule.get("frequency_seconds", 300) // 60,
    }
    return payload


def _build_side_project(steps: list[dict], base_url: str, display_name: str) -> str:
    """Generate a minimal Selenium IDE .side project JSON string.

    Site24x7 Web Transaction (Browser) imports Selenium IDE command JSON,
    not advanced RBM Python script text.
    """
    commands: list[dict] = []
    preferred_open_url = _first_open_url_with_path(steps) or (base_url.rstrip("/") + "/" if base_url else "")
    for index, step in enumerate(steps, start=1):
        command = _to_side_command(step, index, base_url)
        if command:
            if command.get("command") == "open":
                command["target"] = _normalize_open_target(command.get("target", ""), base_url, preferred_open_url)
            commands.append(command)

    project = {
        "id": "site24x7-migrate",
        "version": "2.0",
        "name": display_name,
        "url": base_url,
        "tests": [
            {
                "id": "site24x7-migrate-test",
                "name": display_name,
                "commands": commands,
            }
        ],
        "urls": [base_url] if base_url else [],
        "plugins": [],
    }
    return json.dumps(project, ensure_ascii=False)


def _to_side_command(step: dict, index: int, base_url: str) -> dict | None:
    op = str(step.get("op") or "").strip()
    target_obj = step.get("target") or {}
    target = _side_target(target_obj)
    targets = _side_targets(target_obj)
    value = str(step.get("value") or "")

    alias_map = {
        "mouseOver": "mouseOver",
        "hover": "mouseOver",
        "doubleClick": "doubleClick",
        "type": "type",
        "sendKeys": "sendKeys",
        "click": "click",
        "check": "check",
        "uncheck": "uncheck",
        "select": "select",
        "pause": "pause",
        "open": "open",
        "selectFrame": "selectFrame",
        "selectWindow": "selectWindow",
        "assertTitle": "assertTitle",
        "assertLocation": "assertLocation",
        "assertElementPresent": "assertElementPresent",
    }

    def base(command: str, tgt: str = "", val: str = "", tgt_list: list | None = None) -> dict:
        return {
            "id": f"cmd-{index}",
            "comment": "",
            "command": command,
            "target": tgt,
            "targets": tgt_list or [],
            "value": val,
        }

    if op == "open":
        # Always emit an absolute URL for Selenium IDE 'open' commands so the
        # Site24x7 importer generates navigate_to("https://...") instead of a
        # path-only navigate_to("/...").
        url = _resolve_open_url(step, base_url, base_url)
        if not url:
            return None
        return base("open", url, "")

    if op in {"click", "doubleClick", "mouseOver", "check", "uncheck"}:
        command = alias_map.get(op, op)
        if not target:
            return None
        return base(command, target, "", targets)

    if op in {"type", "sendKeys", "setPassword", "password", "typePassword"}:
        if not target:
            return None
        normalized_value = _normalize_side_value(value)
        command = "sendKeys" if normalized_value.startswith("${KEY_") else "type"
        return base(command, target, normalized_value, targets)

    if op == "select":
        if not target:
            return None
        return base("select", target, value, targets)

    if op == "pause":
        ms = value or str(((target_obj.get("primary") or {}).get("value") or "1000"))
        return base("pause", ms if ms.isdigit() else "1000", "")

    if op == "assertTitle":
        text = value or str(((target_obj.get("primary") or {}).get("value") or ""))
        return base("assertTitle", text, "") if text else None

    if op == "assertLocation":
        text = value or target
        return base("assertLocation", text, "") if text else None

    if op == "assertElementPresent":
        return base("assertElementPresent", target, "", targets) if target else None

    if op == "assertText":
        # Heuristics based on current source adapters.
        primary_val = str(((target_obj.get("primary") or {}).get("value") or ""))
        if value and primary_val and _looks_like_selector(primary_val):
            return base("assertText", _side_target(target_obj), _normalize_side_value(value), targets)
        if value and (value.startswith("http://") or value.startswith("https://") or value.startswith("/")):
            return base("assertLocation", _normalize_side_value(value), "")
        if primary_val and _looks_like_selector(primary_val) and not value:
            return base("assertElementPresent", _side_target(target_obj), "", targets)
        text = _normalize_side_value(value or primary_val)
        return base("assertTextPresent", text, "") if text else None

    if op in {"waitForElementPresence", "waitForElementVisible"}:
        command = "waitForElementPresent" if op == "waitForElementPresence" else "waitForElementVisible"
        return base(command, target, "", targets) if target else None

    if op == "waitForElementToDisappear":
        return base("waitForElementNotPresent", target, "", targets) if target else None

    if op == "selectFrame":
        ref = str(value or target or "").strip()
        if not ref:
            return None
        if ref in {"relative=top", "relative=parent", "relative=up"}:
            return base("selectFrame", "relative=top" if ref == "relative=top" else "relative=parent", "")
        if ref.startswith(("index=", "name=", "id=", "css=", "xpath=")):
            return base("selectFrame", ref, "")
        if ref.isdigit():
            return base("selectFrame", f"index={ref}", "")
        return base("selectFrame", f"name={ref}", "")

    if op == "selectWindow":
        ref = value or target
        if ref:
            return base("selectWindow", ref, "")
        return None

    return None


def _normalize_open_target(target: str, base_url: str, preferred_open_url: str) -> str:
    """Return an absolute URL for Selenium IDE open target.

    Site24x7 sometimes rewrites origin-only or path-only opens to navigate_to("/").
    This guard ensures the payload always carries a full absolute URL with path.
    """
    t = str(target or "").strip()
    if not t:
        return preferred_open_url or base_url

    if t.startswith(("http://", "https://")):
        return t

    # Convert path-only target to absolute URL.
    if t.startswith("/"):
        if base_url.startswith(("http://", "https://")):
            parts = base_url.split("/")
            if len(parts) >= 3:
                return f"{parts[0]}//{parts[2]}{t}"
        return preferred_open_url or t

    # Fallback for origin-only/relative edge cases.
    return preferred_open_url or base_url or t


def _first_open_url_with_path(steps: list[dict]) -> str:
    """Pick the first absolute open URL that has a non-root path."""
    for step in steps:
        if step.get("op") != "open":
            continue
        url = _resolve_open_url(step, "", "")
        if not url.startswith(("http://", "https://")):
            continue
        parts = url.split("/")
        if len(parts) > 3 and any(parts[3:]):
            return url
    return ""


def _side_target(target_obj: dict) -> str:
    primary = (target_obj or {}).get("primary") or {}
    strategy = str(primary.get("strategy") or "")
    value = str(primary.get("value") or "")
    if not value:
        return ""
    if strategy == "css":
        return f"css={value}"
    if strategy == "xpath":
        return f"xpath={value}"
    if strategy == "id":
        return f"id={value}"
    if strategy == "name":
        return f"name={value}"
    if strategy in {"link_text", "linkText"}:
        return f"link={value}"
    return value


def _side_targets(target_obj: dict) -> list[list[str]]:
    primary = (target_obj or {}).get("primary") or {}
    fallbacks = (target_obj or {}).get("fallbacks") or []
    out: list[list[str]] = []
    for locator in [primary, *fallbacks]:
        if not isinstance(locator, dict):
            continue
        token = _side_target({"primary": locator})
        if token:
            out.append([token, token])
    return out


def _normalize_side_value(value: str) -> str:
    text = str(value or "")
    if not text:
        return ""
    # Convert source variable markers to Site24x7-style placeholder syntax.
    if text.startswith("variables."):
        return "${" + text.split(".", 1)[1] + "}"
    token = _KEY_MAP.get(text)
    return token or text


def _looks_like_selector(value: str) -> bool:
    return value.startswith(("css=", "xpath=", "id=", "name=", "link=")) or value.startswith(("#", ".", "//", "["))

def _extract_base_url(steps: list[dict]) -> str:
    for s in steps:
        if s.get("op") == "open":
            target = (s.get("target") or {}).get("primary", {}).get("value", "")
            value = s.get("value") or ""
            for candidate in (target, value):
                if isinstance(candidate, str) and candidate.startswith(("http://", "https://")):
                    parts = candidate.split("/")
                    if len(parts) >= 3:
                        return f"{parts[0]}//{parts[2]}"
    return "https://www.example.com"

def import_monitor(payload: dict, token: str) -> dict:
    headers = {
        "Authorization": f"Zoho-oauthtoken {token}",
        "Content-Type": "application/json;charset=UTF-8"
    }

    # Many Site24x7 accounts require these profiles during monitor creation.
    payload = _ensure_profile_ids(payload, headers)

    print("\n=== SITE24X7 IMPORT PAYLOAD ===", file=sys.stderr)
    print(json.dumps(payload, indent=2), file=sys.stderr)
    print("================================\n", file=sys.stderr)

    response = httpx.post(f"{API_BASE}/monitors", json=payload, headers=headers)

    print(f"\n=== SITE24X7 RESPONSE (HTTP {response.status_code}) ===", file=sys.stderr)
    print(response.text[:2000], file=sys.stderr)
    print("================================\n", file=sys.stderr)

    response.raise_for_status()
    return response.json()

def _annotate_frame_prefixes(steps: list[dict]) -> None:
    """Walk through *steps* and absorb consecutive selectFrame steps into the
    next non-selectFrame step as a '_frame_prefix' list of RBM lines.

    This lets the emitter place frame selection commands inside the correct
    begin_step block (before the actual click/type action) rather than after it.
    """
    pending: list[str] = []
    for step in steps:
        op = (step.get("op") or "").strip()
        if op == "selectFrame":
            fl = _select_frame_line(step)
            if fl:
                pending.append('is_dynamic_frame_is_on("true")')
                pending.append(fl)
                pending.append("wait_for_page_to_load()")
            step["_absorbed"] = True
        else:
            if pending:
                step["_frame_prefix"] = pending[:]
                pending.clear()


def _build_rbm_script(steps: list[dict], base_url: str) -> str:
    """Generate a Site24x7 Python RBM script from CMM steps."""
    lines: list[str] = []
    step_num = 0
    current_url = base_url
    first_nav_done = False

    def _begin_step_line(desc: str, url: str) -> str:
        return f'begin_step("{desc}", "{url}")'

    # Auto-inject initial load_page if the first step is not a navigation
    has_open = any(s.get("op") in ("open", "navigate", "navigateTo") for s in steps)
    if base_url and not has_open:
        step_num += 1
        lines.append(_begin_step_line(f"Step - {step_num} : Loading - {_esc(base_url)}", base_url))
        lines.append(f'load_page("{base_url}")')
        lines.append("verify_page_load_status()")
        lines.append("wait_for_page_to_load()")
        first_nav_done = True

    # Pre-process: collapse consecutive selectFrame steps that precede an action
    # into that action's CMM step so the emitter can place them inside the
    # begin_step block.  We annotate each step dict with a '_frame_prefix' list.
    _annotate_frame_prefixes(steps)

    for step in steps:
        op = (step.get("op") or "").strip()

        # Normalize op aliases across all supported source formats
        _ALIASES = {
            "hover": "mouseOver",
            "clickAt": "click", "click_at": "click", "doubleClickAt": "doubleClick",
            "verifyText": "assertText", "verifyTextPresent": "assertText",
            "verifyTitle": "assertTitle",
            "verifyTextNotPresent": "assertTextNotPresent",
            "verifyElementPresent": "assertElementPresent",
            "assertElementVisible": "assertElementPresent",
            "navigate": "open", "navigateTo": "open",
            "waitForElementPresent": "waitForElementPresence",
            "waitForVisible": "waitForElementVisible",
            "waitForElementVisibility": "waitForElementVisible",
            "waitForElementNotPresent": "waitForElementToDisappear",
            "waitForElementInvisible": "waitForElementToDisappear",
            "runScript": "executeScript", "execute_script": "executeScript",
            "takeScreenshot": "screenshot",
            "rightClick": "contextMenu",
        }
        op = _ALIASES.get(op, op)

        if op == "open":
            url = _resolve_open_url(step, current_url, base_url)
            current_url = url
            step_num += 1
            desc = _esc(f"Step - {step_num} : Loading - {url}")
            lines.append(_begin_step_line(desc, url))
            if not first_nav_done:
                lines.append(f'load_page("{url}")')
                first_nav_done = True
            else:
                lines.append(f'navigate_to("{url}")')
            lines.append("verify_page_load_status()")
            lines.append("wait_for_page_to_load()")

        elif op == "click":
            step_num += 1
            target_obj = step.get("target") or {}
            pv = ((target_obj.get("primary") or {}).get("value") or "")
            desc = _esc(f"Step - {step_num} : click - {pv}")
            click_lines = _click_lines(target_obj)
            frame_prefix = step.get("_frame_prefix") or []
            if click_lines:
                lines.append(_begin_step_line(desc, current_url))
                lines.extend(frame_prefix)
                lines.extend(click_lines)
                lines.append("wait_for_page_to_load()")
                lines.append("verify_page_load_status()")

        elif op == "doubleClick":
            step_num += 1
            target_obj = step.get("target") or {}
            pv = ((target_obj.get("primary") or {}).get("value") or "")
            desc = _esc(f"Step - {step_num} : doubleClick - {pv}")
            dbl_lines = _double_click_lines(target_obj)
            if dbl_lines:
                lines.append(_begin_step_line(desc, current_url))
                lines.extend(dbl_lines)

        elif op in {"type", "sendKeys"}:
            target_obj = step.get("target") or {}
            value = str(step.get("value") or "")
            frame_prefix = step.get("_frame_prefix") or []
            lines.extend(frame_prefix)
            lines.extend(_type_lines(target_obj, value))

        elif op == "mouseOver":
            target_obj = step.get("target") or {}
            lines.extend(_hover_lines(target_obj))

        elif op in {"setPassword", "password", "typePassword"}:
            target_obj = step.get("target") or {}
            value = str(step.get("value") or "")
            lines.extend(_password_lines(target_obj, value))

        elif op == "select":
            target_obj = step.get("target") or {}
            value = str(step.get("value") or "")
            sel_lines = _select_lines(target_obj, value)
            if sel_lines:
                step_num += 1
                pv = ((target_obj.get("primary") or {}).get("value") or "")
                desc = _esc(f"Step - {step_num} : select - {pv}")
                lines.append(_begin_step_line(desc, current_url))
                lines.extend(sel_lines)

        elif op in {"check", "checkElement"}:
            lines.extend(_check_lines(step.get("target") or {}, "check"))

        elif op in {"uncheck", "uncheckElement"}:
            lines.extend(_check_lines(step.get("target") or {}, "uncheck"))

        elif op == "waitForElementPresence":
            lines.extend(_wait_for_element_lines(step, "presence"))

        elif op == "waitForElementVisible":
            lines.extend(_wait_for_element_lines(step, "visibility"))

        elif op == "waitForElementToDisappear":
            target_obj = step.get("target") or {}
            suffix, val, _ = _locator_by_strategy(target_obj)
            if val:
                lines.append(f'wait_for_element_to_disappear_by_{suffix}("{_esc(val)}")')

        elif op == "executeScript":
            value = str(step.get("value") or "")
            if value:
                lines.append(f'execute_javascript("{_esc(value)}")')

        elif op in {"scroll", "scrollDown"}:
            value = str(step.get("value") or "700")
            if not value.isdigit():
                value = "700"
            lines.append(f'scroll_down("{value}")')

        elif op == "scrollUp":
            value = str(step.get("value") or "700")
            if not value.isdigit():
                value = "700"
            lines.append(f'scroll_up("{value}")')

        elif op == "screenshot":
            lines.append("take_screenshot()")

        elif op == "assertTextNotPresent":
            value = str(step.get("value") or "")
            if value:
                lines.append(f'assert_text_not_present("{_esc(value)}", "true")')

        elif op == "assertElementPresent":
            target_obj = step.get("target") or {}
            primary = (target_obj.get("primary") or {})
            by = _strategy_to_rbm_by(primary.get("strategy", "css"))
            val = str(primary.get("value") or "")
            if val:
                lines.append(f'assert_element_check("{by}", "{_esc(val)}")')

        elif op in {"assertLocation", "assertUrl", "verifyLocation"}:
            value = str(step.get("value") or "")
            if value:
                lines.append(f'assert_location("{_esc(value)}", "true")')

        elif op in {"dragAndDrop", "dragAndDropToObject"}:
            lines.extend(_drag_and_drop_lines(step))

        elif op == "focus":
            target_obj = step.get("target") or {}
            suffix, val, ipc = _locator_by_strategy(target_obj)
            if val:
                lines.append(f'focus_by_{suffix}("{_esc(val)}", "", "{_esc_ipc(ipc)}")')

        elif op == "regexCheck":
            value = str(step.get("value") or "")
            if value:
                lines.append(f'regex_check("{_esc(value)}", "true")')

        elif op == "fireEvent":
            target_obj = step.get("target") or {}
            suffix, val, _ = _locator_by_strategy(target_obj)
            event = str(step.get("value") or "")
            if val and event:
                lines.append(f'fire_event_by_{suffix}("{_esc(val)}", "{_esc(event)}")')

        elif op == "contextMenu":
            target_obj = step.get("target") or {}
            suffix, val, ipc = _locator_by_strategy(target_obj)
            if val:
                lines.append(f'context_menu_by_{suffix}("{_esc(val)}", "", "{_esc_ipc(ipc)}")')

        elif op == "selectFrame":
            # selectFrame steps are now emitted inline inside the preceding
            # click/open block via pending_frame_lines. Any stray selectFrame
            # that wasn't consumed still gets emitted here as a fallback.
            frame_line = _select_frame_line(step)
            if frame_line:
                lines.append(f'is_dynamic_frame_is_on("true")')
                lines.append(frame_line)
                lines.append("wait_for_page_to_load()")

        elif op == "selectWindow":
            win_line = _select_window_line(step)
            if win_line:
                lines.append(win_line)

        elif op == "close":
            lines.append("close_window()")

        elif op == "pause":
            value = str(step.get("value") or "")
            primary_val = str(((step.get("target") or {}).get("primary") or {}).get("value") or "")
            ms = value or primary_val or "1000"
            if not ms.isdigit():
                ms = "1000"
            lines.append(f'wait("{ms}")')

        elif op in {"assertText", "assertTitle"}:
            lines.extend(_assert_lines(step))

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Op-specific script helpers — mapped to driverFunctions.py API
# ---------------------------------------------------------------------------

def _select_lines(target_obj: dict, raw_value: str) -> list[str]:
    """Emit select_text/value/index_by_* for a dropdown selection step.
    Supports Selenium IDE value format: 'label=Opt', 'value=val', 'index=2'.
    """
    suffix, locator, ipc = _locator_by_strategy(target_obj)
    if not locator:
        return []
    if raw_value.startswith("label="):
        select_type, val = "text", raw_value[6:]
    elif raw_value.startswith("value="):
        select_type, val = "value", raw_value[6:]
    elif raw_value.startswith("index="):
        select_type, val = "index", raw_value[6:]
    else:
        select_type, val = "text", raw_value
    if not val:
        return []
    return [f'select_{select_type}_by_{suffix}("{_esc(locator)}", "{_esc(val)}", "", "{_esc_ipc(ipc)}")']


def _password_lines(target_obj: dict, value: str) -> list[str]:
    """Emit set_password_by_* for a password input step."""
    suffix, locator, ipc = _locator_by_strategy(target_obj)
    if not locator:
        return []
    return [f'set_password_by_{suffix}("{_esc(locator)}", "{_esc(value)}", "", "{_esc_ipc(ipc)}")']


def _check_lines(target_obj: dict, action: str) -> list[str]:
    """Emit check_by_* or uncheck_by_* for a checkbox step."""
    suffix, value, ipc = _locator_by_strategy(target_obj)
    if not value:
        return []
    return [f'{action}_by_{suffix}("{_esc(value)}", "", "{_esc_ipc(ipc)}")']


def _wait_for_element_lines(step: dict, wait_type: str) -> list[str]:
    """Emit wait_for_element_presence or wait_for_element_visibility."""
    target_obj = step.get("target") or {}
    primary = (target_obj.get("primary") or {})
    strategy = primary.get("strategy", "css")
    value = str(primary.get("value") or "")
    timeout = str(step.get("value") or "10000")
    if not value:
        return []
    if not timeout.isdigit():
        timeout = "10000"
    by = _strategy_to_rbm_by(strategy)
    fn = "wait_for_element_presence" if wait_type == "presence" else "wait_for_element_visibility"
    return [f'{fn}("{by}", "{_esc(value)}", "{timeout}")']


def _drag_and_drop_lines(step: dict) -> list[str]:
    """Emit drag_and_drop(identifier1, identifier2, value1, value2).
    Source locator comes from the step target; destination from step value
    in 'css=...', 'id=...', 'xpath=...' or 'name=...' format.
    """
    target_obj = step.get("target") or {}
    primary = (target_obj.get("primary") or {})
    src_value = str(primary.get("value") or "")
    src_strategy = primary.get("strategy", "css")
    if not src_value:
        return []
    raw_dest = str(step.get("value") or "")
    if not raw_dest:
        return []
    for prefix, strat in (("css=", "css"), ("id=", "id"), ("xpath=", "xpath"), ("name=", "name")):
        if raw_dest.startswith(prefix):
            dest_strategy, dest_value = strat, raw_dest[len(prefix):]
            break
    else:
        dest_strategy, dest_value = "css", raw_dest
    id1 = _strategy_to_rbm_by(src_strategy)
    id2 = _strategy_to_rbm_by(dest_strategy)
    return [f'drag_and_drop("{id1}", "{id2}", "{_esc(src_value)}", "{_esc(dest_value)}")']


def _strategy_to_rbm_by(strategy: str) -> str:
    """Map CMM locator strategy to Site24x7 RBM by-identifier string."""
    _by_map = {
        "id": "id", "css": "css", "name": "name", "xpath": "xpath",
        "link_text": "linktext", "linkText": "linktext",
        "partial_link_text": "partiallinktext", "partialLinkText": "partiallinktext",
        "class_name": "css", "tag_name": "xpath",
    }
    return _by_map.get(strategy, "css")


# ---------------------------------------------------------------------------
# Locator helpers
# ---------------------------------------------------------------------------

def _locator_by_strategy(target_obj: dict) -> tuple[str, str, str]:
    """Return (function_suffix, locator_value, ipc_string) for the primary locator."""
    primary = (target_obj or {}).get("primary") or {}
    strategy = primary.get("strategy", "css")
    value = str(primary.get("value") or "")
    if not _is_safe_locator_value(value):
        return "", "", ""
    ipc = _build_ipc(target_obj)

    # Map CMM strategy → Site24x7 function suffix
    _suffix_map = {
        "id": "id",
        "css": "css",
        "name": "name",
        "xpath": "xpath",
        "link_text": "linktext",
        "linkText": "linktext",
        "partial_link_text": "partiallinktext",
        "partialLinkText": "partiallinktext",
        "class_name": "css",
        "tag_name": "xpath",
    }
    suffix = _suffix_map.get(strategy, "css")

    # Adapt value for coerced strategies
    if strategy == "class_name" and value and not value.startswith("."):
        value = f".{value}"
    elif strategy == "tag_name" and value:
        value = f"//{value}"

    if not _is_safe_locator_value(value):
        return "", "", ""
    return suffix, value, ipc


def _build_ipc(target_obj: dict) -> str:
    """Build intelligentPlayCandidates string.
    Format: #SEP#id=VAL#SEP#css=VAL#SEP#name=VAL#SEP#xpath=EXPR#XPATH#ABS_XPATH#XPATH##SEP#
    """
    if not target_obj:
        return ""

    primary = target_obj.get("primary") or {}
    fallbacks = target_obj.get("fallbacks") or []

    all_locs: list[dict] = []
    if primary.get("strategy") and primary.get("value"):
        all_locs.append(dict(primary))
    for fb in (fallbacks or []):
        if isinstance(fb, dict) and fb.get("strategy") and fb.get("value"):
            all_locs.append(dict(fb))

    if not all_locs:
        return ""

    # Sort by preferred strategy order, deduplicate
    all_locs.sort(key=lambda x: _STRATEGY_ORDER.get(x.get("strategy", ""), 5))
    seen: set[tuple] = set()
    unique: list[dict] = []
    for loc in all_locs:
        key = (loc.get("strategy"), loc.get("value"))
        if key not in seen:
            seen.add(key)
            unique.append(loc)

    parts = ["#SEP#"]
    xpaths: list[str] = []
    for loc in unique:
        s = loc.get("strategy", "")
        v = loc.get("value", "")
        if not s or not v:
            continue
        if not _is_safe_locator_value(str(v)):
            continue
        if s == "xpath":
            xpaths.append(v)
        elif s in ("link_text", "linkText"):
            # Native scripts typically use lowercase linktext key in IPC metadata.
            parts.append(f"linktext={v}#SEP#")
        elif s == "id":
            parts.append(f"id={v}#SEP#")
        elif s == "css":
            parts.append(f"css={v}#SEP#")
        elif s == "name":
            parts.append(f"name={v}#SEP#")
        else:
            parts.append(f"{s}={v}#SEP#")

    if xpaths:
        # First is the "smart" xpath; remaining are absolute fallbacks
        xpath_entry = f"xpath={xpaths[0]}"
        for ax in xpaths[1:]:
            xpath_entry += f"#XPATH#{ax}"
        xpath_entry += "#XPATH#"
        parts.append(f"{xpath_entry}#SEP#")

    return "".join(parts)


def _click_lines(target_obj: dict) -> list[str]:
    suffix, value, ipc = _locator_by_strategy(target_obj)
    if not value:
        return []
    return [f'click_element_by_{suffix}("{_esc(value)}", "", "{_esc_ipc(ipc)}")']


def _double_click_lines(target_obj: dict) -> list[str]:
    suffix, value, ipc = _locator_by_strategy(target_obj)
    if not value:
        return []
    return [f'double_click_by_{suffix}("{_esc(value)}", "", "{_esc_ipc(ipc)}")']


def _hover_lines(target_obj: dict) -> list[str]:
    suffix, value, ipc = _locator_by_strategy(target_obj)
    if not value:
        return []
    return [f'mouse_over_by_{suffix}("{_esc(value)}", "", "{_esc_ipc(ipc)}")']


def _type_lines(target_obj: dict, value: str) -> list[str]:
    """Emit type_keys_by_* lines.
    If value contains a newline or a key constant (e.g. Key.ENTER), split into
    a text-input call and a separate ${KEY_ENTER} call on the same element.
    """
    suffix, locator, ipc = _locator_by_strategy(target_obj)
    if not locator:
        return []

    loc_esc = _esc(locator)
    ipc_esc = _esc_ipc(ipc)
    lines: list[str] = []

    for part in _split_on_keys(value):
        if not part:
            continue
        # Map to Site24x7 key token if applicable
        token = _KEY_MAP.get(part)
        if token:
            val_esc = _esc(token)
        else:
            # Strip embedded newlines/tabs that are not their own key token
            clean = part.replace("\n", "").replace("\t", "").strip()
            if not clean:
                continue
            if not _is_safe_typed_value(clean):
                continue
            val_esc = _esc(clean)
        lines.append(f'type_keys_by_{suffix}("{loc_esc}","{val_esc}", "", "{ipc_esc}")')

    return lines


def _split_on_keys(value: str) -> list[str]:
    """Split value string on embedded key constants.
    'hello\\nworld' → ['hello', '\\n', 'world']
    'Key.ENTER'     → ['Key.ENTER']
    'plain text'    → ['plain text']
    """
    if not value:
        return []
    # Entire value is a known key constant
    if value in _KEY_MAP:
        return [value]
    # Split on literal newline (maps to KEY_ENTER)
    if "\n" in value:
        result: list[str] = []
        parts = value.split("\n")
        for i, part in enumerate(parts):
            if part:
                result.append(part)
            if i < len(parts) - 1:
                result.append("\n")
        return result
    return [value]


def _select_frame_line(step: dict) -> str | None:
    """Generate select_frame_by_index/name/id line from a selectFrame CMM step."""
    # The step 'value' field is the most reliable indicator
    ref = str(step.get("value") or "")
    target_obj = step.get("target") or {}
    primary = (target_obj.get("primary") or {})
    primary_strategy = primary.get("strategy", "")
    primary_value = str(primary.get("value") or "")

    # Fall back to primary value if step value is generic
    if not ref or ref in ("frame", "defaultContent"):
        ref = primary_value
    if not ref or ref in ("frame", "defaultContent"):
        return None

    # Relative references
    if ref == "relative=top":
        return None
    if ref in ("relative=parent", "relative=up"):
        return 'select_frame("relative=up")'

    # Explicit type-prefixed references
    if ref.startswith("index="):
        return f"select_frame_by_index({ref[len('index='):]})"
    if ref.startswith("name="):
        return f'select_frame_by_name("{ref[len("name="):]}")'
    if ref.startswith("id="):
        return f'select_frame_by_id("{ref[len("id="):]}")'
    if ref.startswith("css="):
        return f'select_frame("{_esc(ref[len("css="):])}") '
    if ref.startswith("xpath="):
        return f'select_frame("{_esc(ref[len("xpath="):])}") '

    # Determine from primary strategy
    if primary_strategy == "name":
        return f'select_frame_by_name("{_esc(ref)}")'
    if primary_strategy == "id":
        return f'select_frame_by_id("{_esc(ref)}")'

    # Fallback: numeric → index, else name
    if ref.isdigit():
        return f"select_frame_by_index({ref})"
    return f'select_frame_by_name("{_esc(ref)}")'


def _select_window_line(step: dict) -> str | None:
    """Generate select_window_by_index line from a selectWindow CMM step.
    Known-good runtime scripts in local RBM builds use select_window_by_index.
    """
    target_obj = step.get("target") or {}
    primary = (target_obj.get("primary") or {})
    ref = str(primary.get("value") or step.get("value") or "")

    if not ref:
        return None

    # Drop dynamic / unresolvable handle references
    if any(m in ref for m in ("handles[", "mainHandle", '" +', "%s")):
        return None

    # index=2 or plain 2 => select_window_by_index("2")
    if ref.startswith("index="):
        idx = ref[len("index="):].strip()
        if idx.isdigit():
            return f'select_window_by_index("{idx}")'
        return None

    if ref.isdigit():
        return f'select_window_by_index("{ref}")'

    # For name/title selectors we cannot guarantee API acceptance; skip safely.
    return None


def _assert_lines(step: dict) -> list[str]:
    op = step.get("op", "")
    value = str(step.get("value") or "")
    primary = ((step.get("target") or {}).get("primary") or {})
    pval = str(primary.get("value") or "")

    if op == "assertTitle":
        text = value or pval
        return [f'assert_title("{_esc(text)}")'] if text else []
    if op == "assertText" and value:
        return [f'assert_text_present("{_esc(value)}", "true")']
    return []


# ---------------------------------------------------------------------------
# String helpers
# ---------------------------------------------------------------------------

def _esc(s: str) -> str:
    """Escape a value for embedding inside a double-quoted Python string literal."""
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", "")


def _esc_ipc(ipc: str) -> str:
    """Escape IPC string for embedding in a double-quoted literal.
    Preserves #SEP# / #XPATH# markers; only escapes literal double-quotes inside
    locator values (e.g. xpath=//*[@id=\"foo\"]).
    """
    # The IPC string may already contain backslash-escaped quotes (from the parser).
    # Normalise first, then re-escape.
    normalised = ipc.replace('\\"', '"')
    return normalised.replace('"', '\\"')


def _get_step_url(step: dict) -> str:
    """Extract the absolute URL from an 'open' step.

    Only returns a value when it is a full http/https URL; returns an empty
    string for relative or partial values so callers can safely fall back to
    the project base URL instead of propagating an invalid path like '/'.
    """
    target_obj = step.get("target") or {}
    primary = (target_obj.get("primary") or {})
    value = str(primary.get("value") or "")
    step_val = str(step.get("value") or "")
    for candidate in (value, step_val):
        if candidate.startswith(("http://", "https://")):
            return candidate
    return ""


def _resolve_open_url(step: dict, current_url: str, base_url: str) -> str:
    """Resolve an open-step URL to an absolute URL when possible.

    Priority:
    1) absolute URL from step target/value
    2) relative URL from step target/value resolved against current/base origin
    3) base_url fallback
    """
    target_obj = step.get("target") or {}
    primary = (target_obj.get("primary") or {})
    value = str(primary.get("value") or "").strip()
    step_val = str(step.get("value") or "").strip()

    # Absolute URL first.
    abs_url = _get_step_url(step)
    if abs_url:
        return abs_url

    # Relative URL handling (e.g. /rbm_test_website/index.html)
    rel = ""
    for candidate in (value, step_val):
        if candidate.startswith("/"):
            rel = candidate
            break

    if rel:
        origin_source = current_url or base_url
        if origin_source.startswith(("http://", "https://")):
            parts = origin_source.split("/")
            if len(parts) >= 3:
                origin = f"{parts[0]}//{parts[2]}"
                return f"{origin}{rel}"

    return base_url



def _to_relative_url(url: str, base_url: str) -> str:
    """Return a site-root-relative path when *url* shares the same scheme and
    host as *base_url*, otherwise return *url* unchanged.

    Example:
        base_url = "https://example.com"
        url      = "https://example.com/rbm_test_website/index.html"
        result   = "/rbm_test_website/index.html"

    This is needed because the Selenium IDE / Site24x7 importer resolves
    ``open`` command targets relative to the project base URL, and sending
    an absolute URL for a same-origin page can cause Site24x7 to emit
    ``navigate_to("/")`` instead of the correct full URL.
    """
    if not url or not base_url:
        return url
    url_parts = url.split("/")
    base_parts = base_url.split("/")
    # Need at least scheme + "" + host (3 segments after split on "/")
    if len(url_parts) < 3 or len(base_parts) < 3:
        return url
    same_origin = url_parts[0] == base_parts[0] and url_parts[2] == base_parts[2]
    if not same_origin:
        return url
    path = "/" + "/".join(url_parts[3:]) if len(url_parts) > 3 else "/"
    return path


def _is_safe_locator_value(value: str) -> bool:
    """Reject unresolved or dynamic locator expressions that Site24x7 API rejects."""
    if not value:
        return False
    unresolved = (
        "%s",
        "{0}",
        "{}",
        "${",
        "variables.",
        " + ",
        "concat(",
    )
    return not any(tok in value for tok in unresolved)


def _is_safe_typed_value(value: str) -> bool:
    """Allow common placeholders but reject unresolved dynamic templates."""
    if not value:
        return False
    # Permit Site24x7 runtime key tokens and basic plaintext inputs.
    if value.startswith("${KEY_"):
        return True
    # Reject obvious unresolved templates/chained expressions.
    unresolved = ("%s", "{0}", "{}", " + ", "concat(")
    return not any(tok in value for tok in unresolved)


def _ensure_profile_ids(payload: dict, headers: dict) -> dict:
    """Auto-fetch required profile IDs that the account must supply but users never enter manually."""
    out = dict(payload)

    # threshold_profile_id: required by Site24x7 API (error_code 1004 if absent).
    # Must match monitor type — wrong type causes error_code 2015.
    if not out.get("threshold_profile_id"):
        pid = _fetch_first_profile_id("threshold_profiles", headers, monitor_type="REALBROWSER")
        if pid:
            out["threshold_profile_id"] = str(pid)

    # user_group_ids: required; auto-fetch first user group from the account if absent.
    if not out.get("user_group_ids"):
        first_user_group_id = _fetch_first_user_group_id(headers)
        if first_user_group_id:
            out["user_group_ids"] = [str(first_user_group_id)]

    print(f"=== PROFILE IDs RESOLVED: loc={out.get('location_profile_id')} "
          f"notif={out.get('notification_profile_id')} "
          f"thresh={out.get('threshold_profile_id')} "
          f"user_groups={out.get('user_group_ids')}", file=sys.stderr)
    return out


def _fetch_first_profile_id(resource: str, headers: dict, monitor_type: str | None = None) -> str | None:
    try:
        resp = httpx.get(f"{API_BASE}/{resource}", headers=headers)
        print(f"  profile fetch {resource}: HTTP {resp.status_code} body={resp.text[:300]}", file=sys.stderr)
        resp.raise_for_status()
        body = resp.json() if resp.text else {}
        data = body.get("data", [])
        if not isinstance(data, list) or not data:
            return None
        if monitor_type:
            # Prefer a profile whose 'type' matches the monitor type exactly.
            matched = [p for p in data if isinstance(p, dict) and p.get("type") == monitor_type]
            if matched:
                return matched[0].get("profile_id")
            # Fall back to first profile if none match (shouldn't happen in normal accounts).
            print(f"  no {resource} profile matched type={monitor_type}, using first", file=sys.stderr)
        first = data[0]
        if isinstance(first, dict):
            return first.get("profile_id")
    except Exception as ex:
        print(f"  profile fetch {resource} FAILED: {ex}", file=sys.stderr)
        return None
    return None


def _fetch_first_user_group_id(headers: dict) -> str | None:
    try:
        resp = httpx.get(f"{API_BASE}/user_groups", headers=headers)
        print(f"  user_groups fetch: HTTP {resp.status_code} body={resp.text[:300]}", file=sys.stderr)
        resp.raise_for_status()
        body = resp.json() if resp.text else {}
        data = body.get("data", [])
        if isinstance(data, list) and data:
            first = data[0]
            if isinstance(first, dict):
                return first.get("user_group_id") or first.get("id")
    except Exception as ex:
        print(f"  user_groups fetch FAILED: {ex}", file=sys.stderr)
        return None
    return None
