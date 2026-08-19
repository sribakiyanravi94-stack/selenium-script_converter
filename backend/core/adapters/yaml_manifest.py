import yaml
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "yaml_manifest"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "yaml",
    "exports_secrets": False,
}


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")
    data = yaml.safe_load(content)

    if not isinstance(data, dict):
        raise ValueError("YAML manifest must be an object with a 'steps' array")

    steps_data = data.get("steps")
    if not isinstance(steps_data, list) or not steps_data:
        raise ValueError("YAML manifest missing 'steps' array")

    steps = []
    base_url = ""

    for i, row in enumerate(steps_data, start=1):
        if not isinstance(row, dict):
            continue

        action = str(row.get("action", "")).strip().lower()
        selector = str(row.get("selector", "")).strip()
        value = row.get("value")
        url = str(row.get("url", "")).strip()
        text = str(row.get("text", "")).strip()

        if action in {"open", "goto", "navigate"}:
            target_url = url or selector
            if not target_url:
                continue
            if not base_url and target_url.startswith(("http://", "https://")):
                parts = target_url.split("/")
                if len(parts) >= 3:
                    base_url = f"{parts[0]}//{parts[2]}"
            steps.append(
                CanonicalStep(
                    op="open",
                    target=StepTarget(primary=TargetLocator(strategy="css", value=target_url), fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
        elif action in {"click", "tap"} and selector:
            steps.append(
                CanonicalStep(
                    op="click",
                    target=StepTarget(primary=_selector_to_locator(selector), fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
        elif action in {"type", "fill", "input"} and selector:
            steps.append(
                CanonicalStep(
                    op="type",
                    target=StepTarget(primary=_selector_to_locator(selector), fallbacks=[]),
                    value=str(value) if value is not None else "",
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
        elif action in {"assert", "asserttext"} and text:
            steps.append(
                CanonicalStep(
                    op="assertText",
                    target=StepTarget(primary=TargetLocator(strategy="css", value=selector or "body"), fallbacks=[]),
                    value=text,
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )

    if not steps:
        raise ValueError("YAML manifest contains no supported steps")

    name = str(data.get("name") or "Imported YAML Manifest")

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": "yaml-manifest", "base_url": base_url},
        identity={"display_name": name},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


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
    return TargetLocator(strategy="css", value=s)
