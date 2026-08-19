import json
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "json_manifest"
DEFAULT_FALLBACK_URL = "https://www.example.com"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "json",
    "exports_secrets": False,
}


def parse(raw: bytes) -> CanonicalMonitor:
    try:
        data = json.loads(raw)
    except Exception as ex:
        raise ValueError(f"Invalid JSON: {ex}")

    if not isinstance(data, dict):
        raise ValueError("JSON manifest must be an object")

    steps_data = _extract_steps(data)
    base_url = _extract_base_url(data)
    steps = []
    current_url = base_url

    last_frame_depth = 0
    for idx, item in enumerate(steps_data, start=1):
        step = _to_step(item, idx, base_url, current_url)
        if step:
            # Chrome Recorder stores frame context as a list of child indices,
            # e.g. [0] = one level deep, [0, 0] = two levels deep.
            # Inject selectFrame steps whenever the frame depth changes.
            frame_field = item.get("frame") if isinstance(item, dict) else None
            frame_depth = len(frame_field) if isinstance(frame_field, list) else 0
            if frame_depth != last_frame_depth:
                if frame_depth > 0:
                    for lvl in range(frame_depth):
                        steps.append(
                            CanonicalStep(
                                op="selectFrame",
                                target=StepTarget(
                                    primary=TargetLocator(strategy="css", value="frame"),
                                    fallbacks=[],
                                ),
                                value=f"index={frame_field[lvl] if lvl < len(frame_field) else 0}",
                                meta=StepMeta(source_line=idx, lowering="lossy"),
                            )
                        )
                else:
                    # Returning to top frame
                    steps.append(
                        CanonicalStep(
                            op="selectFrame",
                            target=StepTarget(
                                primary=TargetLocator(strategy="css", value="relative=up"),
                                fallbacks=[],
                            ),
                            value="relative=up",
                            meta=StepMeta(source_line=idx, lowering="lossy"),
                        )
                    )
                last_frame_depth = frame_depth
            steps.append(step)
            if step.op == "open":
                current_url = _step_open_url(step) or current_url
                last_frame_depth = 0  # navigation resets frame context

    # If file has URL but no explicit step list, create a single open step.
    if not steps and base_url:
        steps.append(
            CanonicalStep(
                op="open",
                target=StepTarget(primary=TargetLocator(strategy="css", value=base_url), fallbacks=[]),
                value=None,
                meta=StepMeta(source_line=1, lowering="lossy"),
            )
        )

    if not steps:
        raise ValueError(
            "Unsupported JSON schema: expected Selenium IDE tests[] or manifest/steps with action+target/url fields"
        )

    display_name = str(
        data.get("name")
        or data.get("title")
        or data.get("display_name")
        or data.get("testName")
        or data.get("checkName")
        or (data.get("transaction") if isinstance(data.get("transaction"), str) else "")
        or "Imported JSON Manifest"
    )

    resolved_base_url = _origin(base_url) or DEFAULT_FALLBACK_URL

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": "json-manifest", "base_url": resolved_base_url},
        identity={"display_name": display_name},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _extract_steps(data: dict) -> list:
    # Common schemas supported:
    # - { steps: [...] }
    # - { transaction: { steps: [...] } }
    # - { script: { steps: [...] } }
    # - { journeys: [{ steps: [...] }] }
    # - { tests: [{ commands: [...] }] } is Selenium IDE and should be handled earlier.
    for key in ("steps", "recordedSteps", "commands", "actions", "events", "items"):
        if isinstance(data.get(key), list):
            return data[key]

    tx = data.get("transaction")
    if isinstance(tx, dict) and isinstance(tx.get("steps"), list):
        return tx["steps"]

    script = data.get("script")
    if isinstance(script, dict) and isinstance(script.get("steps"), list):
        return script["steps"]

    journeys = data.get("journeys")
    if isinstance(journeys, list) and journeys and isinstance(journeys[0], dict):
        j_steps = journeys[0].get("steps")
        if isinstance(j_steps, list):
            return j_steps

    transactions = data.get("transactions")
    if isinstance(transactions, list) and transactions and isinstance(transactions[0], dict):
        t0 = transactions[0]
        for key in ("steps", "recordedSteps", "commands", "actions"):
            if isinstance(t0.get(key), list):
                return t0[key]

    tests = data.get("tests")
    if isinstance(tests, list) and tests and isinstance(tests[0], dict):
        t0 = tests[0]
        for key in ("steps", "recordedSteps", "actions"):
            if isinstance(t0.get(key), list):
                return t0[key]

    # Last resort: pick the first list-like field containing dict items that resemble steps.
    for value in data.values():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            if _looks_like_step_list(value):
                return value

    return []


def _extract_base_url(data: dict) -> str:
    candidates = [
        data.get("url"),
        data.get("start_url"),
        data.get("base_url"),
        data.get("startUrl"),
        data.get("baseUrl"),
    ]
    for c in candidates:
        if isinstance(c, str) and c.startswith(("http://", "https://")):
            return c

    # Look inside nested objects
    tx = data.get("transaction")
    if isinstance(tx, dict):
        for k in ("url", "start_url", "base_url", "startUrl", "baseUrl"):
            v = tx.get(k)
            if isinstance(v, str) and v.startswith(("http://", "https://")):
                return v

    # Fallback: scan extracted steps for first absolute URL.
    steps = _extract_steps(data)
    for item in steps:
        if not isinstance(item, dict):
            continue
        for key in ("url", "target", "value", "navigateTo", "href"):
            val = item.get(key)
            if isinstance(val, str) and val.startswith(("http://", "https://")):
                return val
        for event in item.get("assertedEvents", []) if isinstance(item.get("assertedEvents"), list) else []:
            if not isinstance(event, dict):
                continue
            evt_url = event.get("url")
            if isinstance(evt_url, str) and evt_url.startswith(("http://", "https://")):
                return evt_url

    return ""


def _to_step(item: object, line: int, base_url: str, current_url: str) -> CanonicalStep | None:
    if not isinstance(item, dict):
        return None

    action = str(
        item.get("action")
        or item.get("op")
        or item.get("command")
        or item.get("type")
        or item.get("operation")
        or item.get("event")
        or ""
    ).strip().lower()
    target = _extract_target(item).strip()
    url = _extract_step_url(item, current_url or base_url).strip()
    value = item.get("value") if item.get("value") is not None else item.get("input")
    text = item.get("text") if item.get("text") is not None else item.get("expected")

    # Normalize aliases
    if action in {"goto", "navigate", "visit", "openurl", "url", "open"}:
        action = "open"
    if action in {"fill", "input", "setvalue", "settext", "entertext", "sendkeys", "type", "change"}:
        action = "type"
    if action in {"tap", "clickelement", "press"}:
        action = "click"
    if action in {"assert", "asserttext", "verifytext", "assertequals", "assertcontains"}:
        action = "asserttext"

    # Chrome DevTools Recorder can represent navigations as click events with
    # assertedEvents.navigation.url. Treat these as open steps when a URL is
    # present so downstream emitters generate navigate_to(...) correctly.
    # Only promote to open when the click has no usable CSS/XPath selector
    # (i.e. the event was a page-level navigation, not a real element click).
    if action == "click" and url and not target:
        action = "open"

    if action == "open" or (not action and url):
        open_target = url or target or base_url or DEFAULT_FALLBACK_URL
        if not open_target:
            return None
        if _is_browser_internal_url(open_target):
            return None
        # Mark as exact when we have an explicit URL (from url field or target field used as URL)
        explicit_url = url or (target if target.startswith(("http://", "https://")) else "")
        lowering = "exact" if explicit_url else "lossy"
        return CanonicalStep(
            op="open",
            target=StepTarget(primary=TargetLocator(strategy="css", value=open_target), fallbacks=[]),
            value=None,
            meta=StepMeta(source_line=line, lowering=lowering),
        )

    if action == "click" and target:
        return CanonicalStep(
            op="click",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=None,
            meta=StepMeta(source_line=line, lowering="exact"),
        )

    if action == "type" and target:
        return CanonicalStep(
            op="type",
            target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
            value=str(value) if value is not None else "",
            meta=StepMeta(source_line=line, lowering="exact"),
        )

    if action == "asserttext":
        assert_val = ""
        if isinstance(text, str):
            assert_val = text
        elif isinstance(value, str):
            assert_val = value
        if assert_val:
            return CanonicalStep(
                op="assertText",
                target=StepTarget(primary=TargetLocator(strategy="css", value=target or "body"), fallbacks=[]),
                value=assert_val,
                meta=StepMeta(source_line=line, lowering="lossy"),
            )

    return None


def _step_open_url(step: CanonicalStep) -> str:
    target = step.target.primary.value if step.target and step.target.primary else ""
    if isinstance(target, str) and target.startswith(("http://", "https://")):
        return target
    if isinstance(step.value, str) and step.value.startswith(("http://", "https://")):
        return step.value
    return ""


def _first_string(obj: dict, keys: list[str]) -> str:
    for key in keys:
        val = obj.get(key)
        if isinstance(val, str) and val:
            return val
        if isinstance(val, dict):
            nested = _first_string(val, ["value", "selector", "target", "url"])
            if nested:
                return nested
    return ""


def _extract_target(item: dict) -> str:
    selector = _extract_recorder_selector(item)
    if selector:
        return selector

    raw_target = _first_string(item, ["target", "selector", "locator", "query", "element", "css", "xpath"]).strip()
    if raw_target in {"main", "document", "window"}:
        return ""
    if _is_browser_internal_url(raw_target):
        return ""
    return raw_target


def _extract_step_url(item: dict, current_url: str) -> str:
    url = _first_string(item, ["url", "navigateTo", "href", "startUrl", "start_url"]).strip()
    if not url:
        asserted = item.get("assertedEvents")
        if isinstance(asserted, list):
            for event in asserted:
                if not isinstance(event, dict):
                    continue
                evt_type = str(event.get("type") or "").strip().lower()
                evt_url = str(event.get("url") or "").strip()
                if evt_type == "navigation" and evt_url:
                    url = evt_url
                    break
    if not url:
        return ""
    if _is_browser_internal_url(url):
        return ""
    if url.startswith("/"):
        origin = _origin(current_url) or _origin(url) or ""
        if origin:
            return f"{origin}{url}"
    return url
    if not url:
        return ""
    if _is_browser_internal_url(url):
        return ""
    if url.startswith("/"):
        origin = _origin(current_url) or _origin(url) or ""
        if origin:
            return f"{origin}{url}"
        # Cannot resolve a relative URL without a valid base — return empty so
        # the caller falls back to base_url rather than propagating "/" as the
        # step URL, which would produce an invalid navigate_to("/") in the output.
        return ""
    return url


def _extract_recorder_selector(item: dict) -> str:
    selectors = item.get("selectors")
    if not isinstance(selectors, list):
        return ""

    preferred: list[str] = []
    fallbacks: list[str] = []
    for chain in selectors:
        if isinstance(chain, list):
            for token in reversed(chain):
                normalized = _normalize_recorder_selector_token(token)
                if normalized:
                    preferred.append(normalized)
                    break
        elif isinstance(chain, str):
            normalized = _normalize_recorder_selector_token(chain)
            if normalized:
                preferred.append(normalized)

    for token in preferred:
        if token.startswith(("id=", "name=", "xpath=")) or token.startswith(("#", ".", "[", "//")) or any(ch in token for ch in (">", " ", ":", "=")):
            return token
        fallbacks.append(token)

    return fallbacks[0] if fallbacks else ""


def _normalize_recorder_selector_token(token: object) -> str:
    if not isinstance(token, str):
        return ""
    s = token.strip()
    if not s:
        return ""
    if s.startswith(("aria/", "text/", "pierce/")):
        return ""
    if s.startswith("xpath//"):
        return s[len("xpath") :]
    return s


def _is_browser_internal_url(value: str) -> bool:
    return value.startswith(("chrome://", "chrome-extension://", "about:", "edge://", "devtools://"))


def _looks_like_step_list(items: list[dict]) -> bool:
    step_keys = {
        "action", "op", "command", "type", "operation", "event",
        "target", "selector", "locator", "query", "element",
        "url", "navigateTo", "href", "value", "input", "expected", "text",
    }
    probe = items[:15]
    hits = 0
    for row in probe:
        if not isinstance(row, dict):
            continue
        if any(k in row for k in step_keys):
            hits += 1
    return hits > 0 and hits >= max(1, len(probe) // 3)


def _selector_to_locator(selector: str) -> TargetLocator:
    s = selector.strip()
    if s.startswith("xpath="):
        return TargetLocator(strategy="xpath", value=s[6:])
    if s.startswith("id="):
        return TargetLocator(strategy="id", value=s[3:])
    if s.startswith("name="):
        return TargetLocator(strategy="name", value=s[5:])
    if s.startswith("link="):
        return TargetLocator(strategy="link_text", value=s[5:])
    if s.startswith("//"):
        return TargetLocator(strategy="xpath", value=s)
    return TargetLocator(strategy="css", value=s)


def _origin(url: str) -> str:
    if not url.startswith(("http://", "https://")):
        return ""
    parts = url.split("/")
    if len(parts) < 3:
        return ""
    return f"{parts[0]}//{parts[2]}"
