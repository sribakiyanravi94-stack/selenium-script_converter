import json
import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "pingdom_manifest_js"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "javascript",
    "exports_secrets": False,
}


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")

    if "unsupportedInPingdom" not in content and "command" not in content:
        raise ValueError("Not a Pingdom manifest JS: missing Pingdom metadata/steps markers")

    steps_data = _extract_steps_array(content)
    if not steps_data:
        raise ValueError("Pingdom manifest JS: steps array not found or empty")

    base_url = _extract_base_url(steps_data)
    steps: list[CanonicalStep] = []

    for idx, item in enumerate(steps_data, start=1):
        step = _to_step(item, idx)
        if step:
            steps.append(step)

    if not steps:
        raise ValueError("Pingdom manifest JS: no supported commands found")

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": _origin(base_url)},
        identity={"display_name": _extract_name(content) or "Imported Pingdom Script"},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _extract_name(content: str) -> str:
    m = re.search(r'name\s*:\s*["\']([^"\']+)["\']', content)
    return m.group(1).strip() if m else ""


def _extract_steps_array(content: str) -> list[dict]:
    # Parse only the `const steps = [ ... ];` block.
    marker = "const steps"
    pos = content.find(marker)
    if pos < 0:
        return []

    start = content.find("[", pos)
    if start < 0:
        return []

    i = start
    depth = 0
    in_str = False
    quote = ""
    esc = False
    end = -1

    while i < len(content):
        ch = content[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
        else:
            if ch in ("\"", "'"):
                in_str = True
                quote = ch
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        i += 1

    if end < 0:
        return []

    arr_text = content[start : end + 1]
    arr_text = _strip_line_comments_outside_strings(arr_text)

    objects = _extract_top_level_objects(arr_text)
    out: list[dict] = []
    for obj in objects:
        command = _extract_js_string_property(obj, "command")
        target = _extract_js_string_property(obj, "target")
        value = _extract_js_value_property(obj, "value")
        if command:
            out.append({"command": command, "target": target, "value": value})
    return out


def _extract_base_url(steps_data: list[dict]) -> str:
    for item in steps_data:
        if not isinstance(item, dict):
            continue
        cmd = str(item.get("command") or "").strip().lower()
        target = str(item.get("target") or "").strip()
        if cmd in {"go to url", "navigate", "open", "url"} and target.startswith(("http://", "https://")):
            return target
    return ""


def _to_step(item: dict, line: int) -> CanonicalStep | None:
    if not isinstance(item, dict):
        return None

    cmd = str(item.get("command") or "").strip().lower()
    target = str(item.get("target") or "").strip()
    value = item.get("value")

    if cmd in {"go to url", "navigate", "open", "url"} and target:
        return CanonicalStep(
            op="open",
            target=StepTarget(primary=TargetLocator(strategy="css", value=target), fallbacks=[]),
            value=None,
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd in {"click", "submit form"} and target:
        return CanonicalStep(
            op="click",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=None,
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd == "check checkbox" and target:
        return CanonicalStep(
            op="check",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=None,
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd == "uncheck checkbox" and target:
        return CanonicalStep(
            op="uncheck",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=None,
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd in {"fill in field", "type", "input"} and target:
        return CanonicalStep(
            op="type",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=str(value) if value is not None else "",
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd in {"sleep", "wait"}:
        # Keep waits as pause to retain flow pacing when possible.
        return CanonicalStep(
            op="pause",
            target=StepTarget(primary=TargetLocator(strategy="css", value=target or "body"), fallbacks=[]),
            value=str(value) if value is not None else "",
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd == "wait for element" and target:
        return CanonicalStep(
            op="waitForElementVisible",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=str(value) if value is not None else "",
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd in {"url should be", "url should contain"}:
        return CanonicalStep(
            op="assertLocation",
            target=StepTarget(primary=TargetLocator(strategy="css", value=target or "current-url"), fallbacks=[]),
            value=str(value) if value is not None else target,
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd == "title should be":
        return CanonicalStep(
            op="assertTitle",
            target=StepTarget(primary=TargetLocator(strategy="css", value=target or "current-title"), fallbacks=[]),
            value=str(value) if value is not None else target,
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    if cmd == "element should exist" and target:
        return CanonicalStep(
            op="assertElementPresent",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=None,
            meta=StepMeta(source_line=line, lowering="lossy"),
        )

    return None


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
    return TargetLocator(strategy="css", value=s)


def _origin(url: str) -> str:
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return ""
    parts = url.split("/")
    if len(parts) < 3:
        return ""
    return f"{parts[0]}//{parts[2]}"


def _extract_top_level_objects(array_text: str) -> list[str]:
    """Extract top-level {...} object snippets from a JS array literal."""
    out: list[str] = []
    depth_obj = 0
    in_str = False
    quote = ""
    esc = False
    start_obj = -1

    for i, ch in enumerate(array_text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            continue

        if ch in ("\"", "'"):
            in_str = True
            quote = ch
            continue

        if ch == "{":
            if depth_obj == 0:
                start_obj = i
            depth_obj += 1
            continue

        if ch == "}":
            depth_obj -= 1
            if depth_obj == 0 and start_obj >= 0:
                out.append(array_text[start_obj : i + 1])
                start_obj = -1

    return out


def _extract_js_string_property(obj_text: str, prop: str) -> str:
    m = re.search(rf"{prop}\s*:\s*(['\"])(.*?)\1", obj_text, flags=re.S)
    return m.group(2).strip() if m else ""


def _extract_js_value_property(obj_text: str, prop: str):
    # String value: value: "foo" / 'foo'
    m_str = re.search(rf"{prop}\s*:\s*(['\"])(.*?)\1", obj_text, flags=re.S)
    if m_str:
        return m_str.group(2)

    # Null literal: value: null
    m_null = re.search(rf"{prop}\s*:\s*null\b", obj_text)
    if m_null:
        return None

    # Fallback token until comma/brace.
    m_any = re.search(rf"{prop}\s*:\s*([^,}}]+)", obj_text)
    if not m_any:
        return None
    token = m_any.group(1).strip()
    return token if token else None


def _strip_line_comments_outside_strings(text: str) -> str:
    out = []
    in_str = False
    quote = ""
    esc = False
    i = 0
    while i < len(text):
        ch = text[i]

        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            i += 1
            continue

        if ch in ("\"", "'"):
            in_str = True
            quote = ch
            out.append(ch)
            i += 1
            continue

        # Strip // comments only when not inside a string.
        if ch == "/" and i + 1 < len(text) and text[i + 1] == "/":
            while i < len(text) and text[i] != "\n":
                i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)
