import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "puppeteer_js"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "javascript",
    "exports_secrets": False,
}


def parse(raw: bytes) -> CanonicalMonitor:
    content = raw.decode("utf-8", errors="ignore")
    if "puppeteer" not in content:
        raise ValueError("Not a Puppeteer script: missing puppeteer usage")

    lines = content.splitlines()

    steps = []
    base_url = ""
    in_locator_race = False
    race_locators: list[str] = []
    frame_depth = 0

    for i, line in enumerate(lines, start=1):
        s = line.strip()
        if not s:
            continue

        # Chrome Recorder frame tracking:
        #   frame = targetPage.mainFrame();
        #   frame = frame.childFrames()[0];
        if "targetPage.mainFrame()" in s:
            frame_depth = 0
            continue
        child_match = re.search(r"frame\s*=\s*frame\.childFrames\(\)\[(\d+)\]", s)
        if child_match:
            frame_depth += 1
            continue

        # Start/collect locator race block.
        if "puppeteer.Locator.race([" in s:
            in_locator_race = True
            race_locators = []
            continue
        if in_locator_race:
            loc_match = re.search(r"\.locator\((['\"])(.+?)\1\)", s)
            if loc_match:
                normalized = _normalize_recorder_locator(loc_match.group(2))
                if normalized:
                    race_locators.append(normalized)

            fill_match = re.search(r"\.fill\((['\"])(.*?)\1\)", s)
            if fill_match:
                sel = _choose_best_locator(race_locators)
                if sel:
                    steps.extend(_frame_steps(frame_depth, i))
                    loc = _selector_to_locator(sel)
                    steps.append(
                        CanonicalStep(
                            op="type",
                            target=StepTarget(primary=loc, fallbacks=[]),
                            value=fill_match.group(2),
                            meta=StepMeta(source_line=i, lowering="exact"),
                        )
                    )
                in_locator_race = False
                race_locators = []
                continue

            if ".click(" in s:
                sel = _choose_best_locator(race_locators)
                if sel:
                    steps.extend(_frame_steps(frame_depth, i))
                    loc = _selector_to_locator(sel)
                    steps.append(
                        CanonicalStep(
                            op="click",
                            target=StepTarget(primary=loc, fallbacks=[]),
                            value=None,
                            meta=StepMeta(source_line=i, lowering="exact"),
                        )
                    )
                in_locator_race = False
                race_locators = []
                continue

        # Puppeteer: await page.goto('https://...')
        goto_match = re.search(r"(?:await\s+)?(?:page|targetPage)\.goto\((['\"])(.+?)\1", s)
        if goto_match:
            url = goto_match.group(2)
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

        # Puppeteer: await page.click('selector')
        click_match = re.search(r"(?:await\s+)?(?:page|targetPage|frame)\.click\((['\"])(.+?)\1\)", s)
        if click_match:
            sel = click_match.group(2)
            loc = _selector_to_locator(sel)
            steps.extend(_frame_steps(frame_depth, i))
            steps.append(
                CanonicalStep(
                    op="click",
                    target=StepTarget(primary=loc, fallbacks=[]),
                    value=None,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

        # Puppeteer: await page.type/fill('selector', 'value')
        type_match = re.search(r"(?:await\s+)?(?:page|targetPage|frame)\.(?:type|fill)\((['\"])(.+?)\1\s*,\s*(['\"])(.*?)\3\)", s)
        if type_match:
            sel = type_match.group(2)
            val = type_match.group(4)
            loc = _selector_to_locator(sel)
            steps.extend(_frame_steps(frame_depth, i))
            steps.append(
                CanonicalStep(
                    op="type",
                    target=StepTarget(primary=loc, fallbacks=[]),
                    value=val,
                    meta=StepMeta(source_line=i, lowering="exact"),
                )
            )
            continue

        # Puppeteer keyboard key presses
        key_match = re.search(r"(?:await\s+)?(?:page|targetPage|frame)\.keyboard\.(?:down|up|press)\((['\"])(.+?)\1\)", s)
        if key_match:
            key = key_match.group(2)
            if key.lower() in {"enter", "return"}:
                steps.extend(_frame_steps(frame_depth, i))
                steps.append(
                    CanonicalStep(
                        op="type",
                        target=StepTarget(primary=TargetLocator(strategy="css", value="body"), fallbacks=[]),
                        value="Key.ENTER",
                        meta=StepMeta(source_line=i, lowering="lossy"),
                    )
                )
            continue

    if not steps:
        raise ValueError("Not a supported Puppeteer script: no page.goto/click/type actions found")

    return CanonicalMonitor(
        source={"vendor": VENDOR, "native_id": str(abs(hash(content))), "base_url": base_url},
        identity={"display_name": "Imported Puppeteer Script"},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def _selector_to_locator(selector: str) -> TargetLocator:
    s = selector.strip()
    # Strip JS-escaped double-quotes that come through from raw recorder XPath strings
    s = s.replace('\\\\"', '"').replace('\\"', '"')
    if s.startswith("xpath="):
        return TargetLocator(strategy="xpath", value=s[6:])
    if s.startswith("//"):
        return TargetLocator(strategy="xpath", value=s)
    if s.startswith("id="):
        return TargetLocator(strategy="id", value=s[3:])
    if s.startswith("name="):
        return TargetLocator(strategy="name", value=s[5:])
    return TargetLocator(strategy="css", value=s)


def _frame_steps(depth: int, line: int) -> list[CanonicalStep]:
    if depth <= 0:
        return []
    out: list[CanonicalStep] = []
    for _ in range(depth):
        out.append(
            CanonicalStep(
                op="selectFrame",
                target=StepTarget(primary=TargetLocator(strategy="css", value="frame"), fallbacks=[]),
                value="index=0",
                meta=StepMeta(source_line=line, lowering="lossy"),
            )
        )
    return out


def _choose_best_locator(locators: list[str]) -> str:
    if not locators:
        return ""
    # Prefer xpath/id/css over text/aria pseudo-selectors for better replay stability.
    for loc in locators:
        if loc.startswith("xpath="):
            return loc
    for loc in locators:
        if loc.startswith("id="):
            return loc
    for loc in locators:
        if loc.startswith("css="):
            return loc
    return locators[0]


def _normalize_recorder_locator(raw: str) -> str:
    s = raw.strip()
    if not s:
        return ""
    # Convert Puppeteer recorder pseudo-xpath to plain xpath.
    if s.startswith("::-p-xpath(") and s.endswith(")"):
        return "xpath=" + s[len("::-p-xpath(") : -1]
    # Drop aria/text pseudo locators (not directly supported by current CMM target model).
    if s.startswith("::-p-aria(") or s.startswith("::-p-text("):
        return ""
    # ':scope >>> foo' and '>>>> foo' are recorder piercing selectors; keep final CSS segment.
    s = s.replace(":scope >>>", "").replace(">>>>", " ").strip()
    if s.startswith("#"):
        return "id=" + s[1:] if " " not in s else "css=" + s
    if s.startswith("//"):
        return "xpath=" + s
    return "css=" + s
