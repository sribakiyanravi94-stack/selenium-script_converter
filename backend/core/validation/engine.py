from core.models.cmm import CanonicalMonitor

def validate(cmm: CanonicalMonitor) -> dict:
    issues = []
    steps = cmm.transaction.get("steps", [])

    for i, step in enumerate(steps):
        op = step.get("op", "")
        target = step.get("target") or {}
        primary = target.get("primary", {})

        # Check for empty targets
        if op not in ("open", "screenshot", "pause") and not primary.get("value"):
            issues.append({"step": i, "severity": "error", "msg": f"Step {i}: empty locator for op '{op}'"})

        # Warn on unsupported
        if step.get("meta", {}).get("lowering") == "unsupported":
            issues.append({"step": i, "severity": "error", "msg": f"Step {i}: '{op}' has no Site24x7 equivalent — manual fix required"})

        # Warn on hard sleeps
        if op == "pause":
            issues.append({"step": i, "severity": "warning", "msg": f"Step {i}: hard sleep — recommend replacing with waitForVisible"})

    conv = cmm.conversion
    confidence = conv.get("confidence", 0.0)
    grade = "green" if confidence >= 0.9 else "amber" if confidence >= 0.6 else "red"

    return {
        "valid": not any(i["severity"] == "error" for i in issues),
        "confidence": confidence,
        "grade": grade,
        "issues": issues
    }
