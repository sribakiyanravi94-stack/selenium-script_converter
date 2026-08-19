from core.models.cmm import CanonicalMonitor

UNSUPPORTED_OPS = {"if", "else", "end", "forEach", "while", "times", "repeatIf"}

def run(cmm: CanonicalMonitor) -> CanonicalMonitor:
    steps = cmm.transaction.get("steps", [])
    total = len(steps)
    unsupported = []
    manual_review = []

    for i, step in enumerate(steps):
        op = step.get("op", "")
        if op in UNSUPPORTED_OPS:
            step["meta"]["lowering"] = "unsupported"
            unsupported.append({"step_index": i, "op": op, "reason": "Control flow not supported in IDE model"})
        elif op in ("pause",):
            step["meta"]["lowering"] = "lossy"
            manual_review.append({"step_index": i, "op": op, "reason": "Hard sleep — replace with waitFor condition"})

    exact = sum(1 for s in steps if s.get("meta", {}).get("lowering") == "exact")
    lossy = sum(1 for s in steps if s.get("meta", {}).get("lowering") == "lossy")
    confidence = (exact - 0.3 * lossy - unsupported.__len__()) / max(total, 1)
    confidence = round(max(0.0, min(1.0, confidence)), 4)

    cmm.conversion = {
        "confidence": confidence,
        "unsupported": unsupported,
        "manual_review": manual_review
    }
    return cmm
