import json
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "selenium_ide"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "side",
    "exports_secrets": False,
}

def parse(raw: bytes) -> CanonicalMonitor:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception as exc:
        raise ValueError(f"Invalid Selenium IDE JSON: {exc}") from exc

    # Support both the full Selenium IDE project format (tests[]) and the
    # flat commands-only format ({ "commands": [...] }) used by some exporters.
    tests = data.get("tests")
    if isinstance(tests, list) and tests:
        test = next((item for item in tests if isinstance(item, dict) and item.get("commands")), None)
        if not test:
            raise ValueError("Invalid Selenium IDE project: no test with commands found")
        commands = test.get("commands")
        if not isinstance(commands, list) or not commands:
            raise ValueError("Invalid Selenium IDE project: selected test has no commands")
        display_name = test.get("name", "Unnamed")
        native_id = test.get("id", "")
    elif isinstance(data.get("commands"), list) and data["commands"]:
        commands = data["commands"]
        display_name = str(data.get("name") or data.get("title") or "Imported Script")
        native_id = str(data.get("id") or "")
    else:
        raise ValueError("Invalid Selenium IDE project: missing tests[] or commands[]")

    urls = data.get("urls")
    base_url = data.get("url") or (urls[0] if isinstance(urls, list) and urls else "")
    steps = []
    for index, cmd in enumerate(commands):
        if not isinstance(cmd, dict):
            continue

        command_name = str(cmd.get("command") or "").strip()
        if not command_name:
            continue

        targets = cmd.get("targets", [])
        fallbacks = [
            TargetLocator(strategy=_strategy(_target_token(t)), value=_value(_target_token(t)))
            for t in targets[1:] if _target_token(t)
        ]
        primary_raw = str(cmd.get("target") or "")
        target = None
        if primary_raw:
            target = StepTarget(
                primary=TargetLocator(strategy=_strategy(primary_raw), value=_value(primary_raw)),
                fallbacks=fallbacks
            )

        step = CanonicalStep(
            op=command_name,
            target=target,
            value=_normalize_value(cmd.get("value")),
            meta=StepMeta(source_line=index + 1, lowering="exact")
        )
        steps.append(step)

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": native_id, "base_url": base_url},
        identity={"display_name": display_name},
        schedule={"frequency_seconds": 300, "timeout_seconds": 30},
        transaction={"steps": [s.model_dump() for s in steps]},
    )

def _strategy(raw: str) -> str:
    if raw.startswith("css="): return "css"
    if raw.startswith("xpath="): return "xpath"
    if raw.startswith("id="): return "id"
    if raw.startswith("name="): return "name"
    if raw.startswith("link="): return "link_text"
    if raw.startswith("linkText="): return "link_text"
    return "css"

def _value(raw: str) -> str:
    for prefix in ("css=", "xpath=", "id=", "name=", "link=", "linkText="):
        if raw.startswith(prefix):
            return raw[len(prefix):]
    return raw


def _target_token(target: object) -> str:
    if isinstance(target, list) and target:
        return str(target[0] or "")
    if isinstance(target, str):
        return target
    return ""


def _normalize_value(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None
