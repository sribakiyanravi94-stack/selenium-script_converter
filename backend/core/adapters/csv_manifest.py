import csv
import io
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "csv_manifest"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "csv",
    "exports_secrets": False,
}


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")
    reader = csv.DictReader(io.StringIO(content))

    steps = []
    base_url = ""

    for i, row in enumerate(reader, start=2):
        action = (row.get("Action") or row.get("action") or "").strip().lower()
        target = (row.get("Target") or row.get("target") or "").strip()
        value = (row.get("Value") or row.get("value") or "").strip()
        url = (row.get("URL") or row.get("url") or "").strip()

        if action in {"open", "goto", "navigate"}:
            step_target = url or target
            if not step_target:
                continue
            if not base_url and step_target.startswith(("http://", "https://")):
                parts = step_target.split("/")
                if len(parts) >= 3:
                    base_url = f"{parts[0]}//{parts[2]}"
            steps.append(
                CanonicalStep(
                    op="open",
                    target=StepTarget(primary=TargetLocator(strategy="css", value=step_target), fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
        elif action in {"click", "tap"} and target:
            steps.append(
                CanonicalStep(
                    op="click",
                    target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
        elif action in {"type", "fill", "input"} and target:
            steps.append(
                CanonicalStep(
                    op="type",
                    target=StepTarget(primary=_selector_to_locator(target), fallbacks=[]),
                    value=value,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
        elif action in {"assert", "asserttext"} and value:
            steps.append(
                CanonicalStep(
                    op="assertText",
                    target=StepTarget(primary=TargetLocator(strategy="css", value=target or "body"), fallbacks=[]),
                    value=value,
                    meta=StepMeta(source_line=i, lowering="lossy"),
                )
            )

    if not steps:
        raise ValueError("Unsupported CSV manifest: expected columns URL, Action, Target, Value with at least one supported row")

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": "csv-manifest", "base_url": base_url},
        identity={"display_name": "Imported CSV Manifest"},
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
