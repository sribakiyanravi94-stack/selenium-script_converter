import re
from core.models.cmm import CanonicalMonitor, CanonicalStep, StepTarget, TargetLocator, StepMeta

VENDOR = "site24x7"

CAPABILITIES = {
    "exports_schedule": False,
    "exports_locations": False,
    "exports_alerts": False,
    "exports_script": "site24x7_native",
    "exports_secrets": False,
}

def parse(raw: bytes) -> CanonicalMonitor:
    """Parse Site24x7 native script format into CMM"""
    content = raw.decode("utf-8")

    # Guard: avoid falsely parsing arbitrary files (.py/.js/.txt) as Site24x7 native.
    if "begin_step(" not in content:
        raise ValueError("Not a Site24x7 native script: missing begin_step() markers")
    
    # Extract all steps
    steps = []
    step_pattern = r'begin_step\("([^"]+)",\s*"([^"]*)"\).*?(?=begin_step|close_window|$)'
    
    matches = re.finditer(step_pattern, content, re.DOTALL)
    
    for i, match in enumerate(matches):
        step_desc = match.group(1)
        url = match.group(2)
        step_block = match.group(0)
        
        # Parse title and operation from description
        # e.g., "Step - 1 : Loading - https://www.titan.co.in"
        title = step_desc.split(":")[-1].strip() if ":" in step_desc else step_desc
        
        # Detect operation type
        op = detect_operation(step_block)
        
        # Extract locators (CSS, XPath, Name, ID)
        targets = extract_targets(step_block)
        
        step = CanonicalStep(
            op=op,
            target=targets if targets else None,
            value=extract_value(step_block),
            meta=StepMeta(
                source_line=i + 1,
                lowering="exact" if op != "unknown" else "unsupported"
            )
        )
        steps.append(step)

    if not steps:
        raise ValueError("Site24x7 native parse produced zero steps")
    
    # Extract title from first load_page step
    display_name = extract_title(content)
    
    return CanonicalMonitor(
        source={
            "vendor": VENDOR,
            "native_id": hash(content) % 1000000,
            "base_url": extract_base_url(content),
        },
        identity={"display_name": display_name or "Site24x7 Imported Script"},
        schedule={"frequency_seconds": 300, "timeout_seconds": 60},
        transaction={"steps": [s.model_dump() for s in steps]},
    )


def extract_base_url(content: str) -> str:
    """Extract origin from first load_page URL."""
    url_match = re.search(r'load_page\("([^\"]+)"', content)
    if not url_match:
        return ""
    url = url_match.group(1)
    domain_match = re.search(r'https?://([^/]+)', url)
    if not domain_match:
        return ""
    scheme = "https" if url.startswith("https://") else "http"
    return f"{scheme}://{domain_match.group(1)}"

def detect_operation(block: str) -> str:
    """Detect the operation type from a step block"""
    if "load_page" in block:
        return "open"
    if "select_frame_by_index" in block or "select_frame(" in block:
        return "selectFrame"
    if "click_element" in block:
        return "click"
    if "type_keys" in block:
        return "type"
    if "select_window" in block:
        return "selectWindow"
    if "close_window" in block:
        return "close"
    if "mouse_over" in block:
        return "hover"
    if "assert_text_present" in block:
        return "assertText"
    if "wait_for_page_to_load" in block or "verify_page_load_status" in block:
        return "waitForPageLoad"
    return "unknown"

def extract_targets(block: str) -> StepTarget | None:
    """Extract CSS/XPath/Name/ID locators from step block"""
    # Look for patterns like: "#SEP#css=...#SEP#xpath=...#SEP#"
    
    css_match = re.search(r'css=([^#]+)', block)
    xpath_matches = re.findall(r'xpath=([^#]+)', block)
    name_match = re.search(r'name=([^#]+)', block)
    id_match = re.search(r'id=([^#]+)', block)
    
    primary = None
    fallbacks = []
    
    # Primary selector: prefer CSS, then ID, then Name
    if css_match:
        primary_val = css_match.group(1)
        primary = TargetLocator(strategy="css", value=primary_val)
    elif id_match:
        primary_val = id_match.group(1)
        primary = TargetLocator(strategy="id", value=primary_val)
    elif name_match:
        primary_val = name_match.group(1)
        primary = TargetLocator(strategy="name", value=primary_val)
    
    # Fallbacks: collect XPath options
    if xpath_matches:
        for xp in xpath_matches[:3]:  # Limit to 3 fallbacks
            fallbacks.append(TargetLocator(strategy="xpath", value=xp.strip()))
    
    if primary or fallbacks:
        return StepTarget(
            primary=primary or fallbacks[0],
            fallbacks=fallbacks[1:] if primary else fallbacks[0:1]
        )
    
    return None

def extract_value(block: str) -> str | None:
    """Extract the value being typed or checked"""
    # load_page("https://...") -> open target
    load_match = re.search(r'load_page\("([^"]+)"\)', block)
    if load_match:
        return load_match.group(1)

    # select_frame_by_index("0") / select_frame("relative=up")
    frame_index_match = re.search(r'select_frame_by_index\("([^"]+)"\)', block)
    if frame_index_match:
        return f"index={frame_index_match.group(1)}"

    frame_rel_match = re.search(r'select_frame\("([^"]+)"\)', block)
    if frame_rel_match:
        raw = frame_rel_match.group(1)
        if raw == "relative=up":
            return "relative=parent"
        return raw

    # Look for type_keys_by_* with value
    type_match = re.search(r'type_keys_by_(?:name|id|css)\("([^"]+)","([^"]+)"', block)
    if type_match and type_match.group(2) != "":
        val = type_match.group(2)
        # Check if it's masked (all asterisks)
        if not val.replace("*", ""):
            return "[MASKED]"
        return val[:50]  # Truncate long values
    
    # Look for assert_text_present
    assert_match = re.search(r'assert_text_present\("([^"]+)"', block)
    if assert_match:
        return assert_match.group(1)
    
    return None

def extract_title(content: str) -> str:
    """Extract monitor title from the script"""
    # Try to find the first URL mentioned
    url_match = re.search(r'load_page\("([^"]+)"', content)
    if url_match:
        url = url_match.group(1)
        # Extract domain name
        domain_match = re.search(r'https?://([^/]+)', url)
        if domain_match:
            return f"Site24x7 - {domain_match.group(1)}"
    
    # Fall back to first begin_step
    step_match = re.search(r'begin_step\("([^"]+)"', content)
    if step_match:
        return step_match.group(1)
    
    return "Imported Site24x7 Script"
