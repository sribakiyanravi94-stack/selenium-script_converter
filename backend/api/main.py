from fastapi import FastAPI, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any, Tuple
import httpx, json, zipfile, io, os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
from core.adapters import (
    selenium_ide,
    site24x7_native,
    selenium_python,
    selenium_js,
    playwright_js,
    puppeteer_js,
    splunk_js,
    pingdom_manifest_js,
    newrelic_js,
    generic_js,
    csv_manifest,
    json_manifest,
    yaml_manifest,
)
from core.conversion import engine as conv_engine
from core.validation import engine as val_engine
from core.emitter import site24x7

app = FastAPI(title="Site24x7 Migrate API")

# Enable CORS for all ports (development)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174", "http://localhost:5175",
                   "http://10.69.136.138:5173", "http://10.69.136.138:5174", "http://10.69.136.138:5175"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class MonitorConfig(BaseModel):
    pageLoadTimeout: int
    resolution: str
    browser: str
    parallelPolling: bool
    checkFrequency: str
    locations: List[str]

class ImportData(BaseModel):
    data: dict
    domain: str
    token: str
    notificationProfileId: Optional[str] = None
    locationProfileId: Optional[str] = None
    thresholdProfileId: Optional[str] = None
    config: MonitorConfig


class ProfileDiscoveryRequest(BaseModel):
    token: str
    domain: Optional[str] = None


class BulkImportRequest(BaseModel):
    items: List[ImportData]
    continueOnError: bool = True

SITE24X7_DOMAINS = {
    'com': 'https://www.site24x7.com/api',
    'in': 'https://www.site24x7.in/api',
    'eu': 'https://www.site24x7.eu/api',
    'com.au': 'https://www.site24x7.com.au/api',
    'jp': 'https://www.site24x7.jp/api',
    'com.cn': 'https://www.site24x7.com.cn/api',
}

SUPPORTED_SCRIPT_EXTENSIONS = {"side", "json", "py", "js", "ts", "csv", "yaml", "yml", "txt"}


def _parse_raw_file(raw: bytes, file_name: str) -> dict:
    """Run extension-aware parser chain on raw bytes. Returns the /convert response dict."""
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""

    parser_by_ext = {
        "side": [
            (selenium_ide.parse, "Selenium IDE"),
            (json_manifest.parse, "Generic JSON Manifest"),
        ],
        "json": [
            (selenium_ide.parse, "Selenium IDE"),
            (json_manifest.parse, "Generic JSON Manifest"),
        ],
        "py": [
            (selenium_python.parse, "Selenium Python"),
            (site24x7_native.parse, "Site24x7 Native"),
        ],
        "js": [
            (pingdom_manifest_js.parse, "Pingdom Manifest JS"),
            (splunk_js.parse, "Splunk Synthetic JS"),
            (newrelic_js.parse, "New Relic Synthetics JS"),
            (puppeteer_js.parse, "Puppeteer JS"),
            (playwright_js.parse, "Playwright JS"),
            (selenium_js.parse, "Selenium WebDriver JS"),
            (generic_js.parse, "Generic JS Script"),
        ],
        "ts": [
            (pingdom_manifest_js.parse, "Pingdom Manifest TS"),
            (newrelic_js.parse, "New Relic Synthetics TS"),
            (playwright_js.parse, "Playwright TS"),
            (puppeteer_js.parse, "Puppeteer TS"),
            (selenium_js.parse, "Selenium WebDriver TS"),
            (generic_js.parse, "Generic TS Script"),
        ],
        "csv": [(csv_manifest.parse, "CSV Manifest")],
        "yaml": [(yaml_manifest.parse, "YAML Manifest")],
        "yml": [(yaml_manifest.parse, "YAML Manifest")],
        "txt": [
            (newrelic_js.parse, "New Relic Synthetics JS"),
            (selenium_js.parse, "Selenium WebDriver JS"),
            (site24x7_native.parse, "Site24x7 Native"),
        ],
    }

    default_order = [
        (selenium_ide.parse, "Selenium IDE"),
        (json_manifest.parse, "Generic JSON Manifest"),
        (selenium_python.parse, "Selenium Python"),
        (pingdom_manifest_js.parse, "Pingdom Manifest JS"),
        (splunk_js.parse, "Splunk Synthetic JS"),
        (newrelic_js.parse, "New Relic Synthetics JS"),
        (playwright_js.parse, "Playwright JS"),
        (puppeteer_js.parse, "Puppeteer JS"),
        (selenium_js.parse, "Selenium WebDriver JS"),
        (generic_js.parse, "Generic JS Script"),
        (csv_manifest.parse, "CSV Manifest"),
        (yaml_manifest.parse, "YAML Manifest"),
        (site24x7_native.parse, "Site24x7 Native"),
    ]

    parser_errors = []
    parser_candidates = parser_by_ext.get(ext, default_order)
    cmm = None
    source_format = ""

    for parser_func, parser_label in parser_candidates:
        try:
            cmm = parser_func(raw)
            source_format = parser_label
            break
        except Exception as parse_error:
            parser_errors.append(f"{parser_label}: {parse_error}")

    if cmm is None:
        supported_hint = {
            "required": [
                "At least one navigation step equivalent to open/load_page with absolute URL",
                "Action steps with selectors (css/xpath/id/name/link_text)",
                "Optional input/assert values mapped to type/assert ops",
            ],
            "supported_formats": [
                "Selenium IDE JSON (.side/.json)",
                "Selenium Python script (.py)",
                "Playwright/Puppeteer/Selenium JS (.js/.ts)",
                "CSV manifest (URL, Action, Target, Value)",
                "YAML manifest ({name, steps[]})",
                "Site24x7 native script (begin_step/load_page format)",
            ],
            "recommendation": "Use one of the supported format schemas or export as .side from source tools when possible.",
        }
        raise HTTPException(
            status_code=400,
            detail={
                "message": f"Unsupported or unrecognized format for '{file_name or 'uploaded file'}'.",
                "extension": ext,
                "parser_errors": parser_errors,
                "format_requirements": supported_hint,
            },
        )

    cmm = conv_engine.run(cmm)
    validation = val_engine.validate(cmm)
    cmm_dict = cmm.model_dump()
    result = {"cmm": cmm_dict, "validation": validation, "source_format": source_format}
    if source_format in ("Site24x7 Native", "Selenium IDE"):
        result["raw_script"] = raw.decode("utf-8", errors="ignore")
    # Always include generated .side and .py content so the frontend can
    # offer download links before the user pushes the monitor to Site24x7.
    try:
        scripts = site24x7.generate_scripts(cmm_dict)
        result["side_script"] = scripts["side_content"]
        result["rbm_script"] = scripts["rbm_content"]
        result["display_name"] = scripts["display_name"]
    except Exception:
        pass
    return result


class FetchAndConvertRequest(BaseModel):
    url: str
    token: str = ""
    params: Dict[str, str] = {}


@app.post("/fetch-and-convert")
async def fetch_and_convert(req: FetchAndConvertRequest):
    """Fetch a monitoring script from an external API URL and convert it."""
    try:
        headers: Dict[str, str] = {}
        if req.token:
            headers["Authorization"] = f"Bearer {req.token}"
        # Extra params are sent as additional request headers
        for k, v in req.params.items():
            headers[k] = v

        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            resp = await client.get(req.url, headers=headers)
            resp.raise_for_status()

        raw = resp.content
        content_type = resp.headers.get("content-type", "")

        # Derive a file name / extension from the URL or content-type
        path_part = req.url.split("?")[0].rstrip("/").split("/")[-1] or "api-response"
        if "." not in path_part:
            if "json" in content_type:
                path_part += ".json"
            elif "javascript" in content_type:
                path_part += ".js"
            elif "yaml" in content_type:
                path_part += ".yaml"
            elif "python" in content_type or "text/plain" in content_type:
                path_part += ".py"
            else:
                path_part += ".json"

        result = _parse_raw_file(raw, path_part)
        return result
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"Remote API returned {e.response.status_code}: {e.response.text[:500]}",
        )
    except httpx.RequestError as e:
        raise HTTPException(status_code=502, detail=f"Could not reach API URL: {e}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Fetch and convert failed: {str(e)}")


@app.post("/fetch-site24x7-token")
async def fetch_site24x7_token():
    """Exchange the configured Zoho refresh token for a fresh access token."""
    token_url = os.getenv("ZOHO_TOKEN_URL", "").strip()
    client_id = os.getenv("ZOHO_CLIENT_ID", "").strip()
    client_secret = os.getenv("ZOHO_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("ZOHO_REFRESH_TOKEN", "").strip()

    if not all([token_url, client_id, client_secret, refresh_token]):
        raise HTTPException(
            status_code=503,
            detail="OAuth credentials not configured. Set ZOHO_TOKEN_URL, ZOHO_CLIENT_ID, ZOHO_CLIENT_SECRET, ZOHO_REFRESH_TOKEN in backend/.env",
        )

    params = {
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(token_url, params=params)

        body = resp.json()
        if "access_token" not in body:
            raise HTTPException(
                status_code=502,
                detail=f"Zoho OAuth error: {body.get('error', body)}",
            )
        return {"access_token": body["access_token"], "expires_in": body.get("expires_in", 3600)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch token: {str(e)}")


class GenerateTokenRequest(BaseModel):
    url: str
    params: Dict[str, str]


@app.post("/generate-oauth-token")
async def generate_oauth_token(req: GenerateTokenRequest):
    """Fetch an OAuth access token from a customer-supplied endpoint with custom params."""
    url = req.url.strip()
    if not url.startswith(("https://", "http://")):
        raise HTTPException(status_code=400, detail="Invalid token URL — must start with https:// or http://")

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, params=req.params)

        body = resp.json()
        if "access_token" not in body:
            raise HTTPException(
                status_code=502,
                detail=f"OAuth error: {body.get('error', body)}",
            )
        return {"access_token": body["access_token"], "expires_in": body.get("expires_in", 3600)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch token: {str(e)}")


@app.post("/convert")
async def convert(file: UploadFile):
    try:
        raw = await file.read()
        file_name = (file.filename or "").strip()
        return _parse_raw_file(raw, file_name)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Conversion failed: {str(e)}")


@app.post("/convert-zip")
async def convert_zip(file: UploadFile):
    """Accept a ZIP archive, extract every supported script file, convert each one and return batch results."""
    try:
        raw = await file.read()
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid ZIP archive.")

        results = []
        skipped = []

        with zf:
            for info in zf.infolist():
                # Skip directory entries and macOS metadata
                if info.is_dir():
                    continue
                name = info.filename.split("/")[-1]  # basename only
                if not name or name.startswith(".") or name.startswith("__MACOSX"):
                    continue

                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in SUPPORTED_SCRIPT_EXTENSIONS:
                    skipped.append({"fileName": name, "reason": f"Unsupported extension .{ext}"})
                    continue

                file_raw = zf.read(info.filename)
                try:
                    entry = _parse_raw_file(file_raw, name)
                    entry["fileName"] = name
                    entry["status"] = "converted"
                    results.append(entry)
                except HTTPException as he:
                    results.append({
                        "fileName": name,
                        "status": "failed",
                        "error": he.detail,
                        "validation": {"confidence": 0, "grade": "red", "issues": []},
                        "source_format": "Unknown",
                        "cmm": {},
                    })
                except Exception as ex:
                    results.append({
                        "fileName": name,
                        "status": "failed",
                        "error": str(ex),
                        "validation": {"confidence": 0, "grade": "red", "issues": []},
                        "source_format": "Unknown",
                        "cmm": {},
                    })

        return {"results": results, "skipped": skipped, "total": len(results)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"ZIP conversion failed: {str(e)}")


@app.post("/import")
async def import_monitor(data: ImportData):
    try:
        domain = data.domain
        token = data.token
        config = data.config
        endpoint = SITE24X7_DOMAINS.get(domain)
        
        if not endpoint:
            raise ValueError(f"Invalid domain: {domain}")
        
        # Extract monitor data
        result = data.data
        cmm_dict = result.get("cmm", {})
        
        # Extract monitor name from fileName or base URL
        fileName = result.get("fileName", "")
        if fileName:
            # Remove file extension to get monitor name
            monitor_name = fileName.rsplit(".", 1)[0]
        else:
            # Fallback to base URL or generic name
            monitor_name = cmm_dict.get("identity", {}).get("display_name", "Unknown Monitor")
        
        # Build Site24x7 payload
        payload = site24x7.build_payload(cmm_dict)
        
        # Set display_name in payload (will be updated later with unique name)
        payload["display_name"] = monitor_name

        # Apply configuration to payload.
        # Only REALBROWSER-valid fields — think_time, async_dc_enabled, user_agent,
        # tag_ids, browser_version are website-monitor fields rejected on REALBROWSER.
        # resolution must stay in WIDTHxHEIGHT format (e.g. "1600x900"), NOT "1600,900".
        payload.update({
            "check_frequency": parse_frequency(config.checkFrequency) // 60,
            "page_load_time": config.pageLoadTimeout,
            "resolution": config.resolution,
            "browser_type": parse_browser_type(config.browser),
        })
        # user_group_ids: auto-fetch from account so the array is never empty.
        # An empty user_group_ids array causes error_code 1000 from the Site24x7 API.
        user_group_id = _fetch_first_user_group_id_for_endpoint(endpoint, token)
        payload["user_group_ids"] = [user_group_id] if user_group_id else []

        # Explicitly attach notification profile ID when provided.
        if data.notificationProfileId and data.notificationProfileId.strip():
            payload["notification_profile_id"] = data.notificationProfileId.strip()
        else:
            raise ValueError("Notification Profile ID is required")

        # Explicitly attach location profile ID when provided.
        if data.locationProfileId and data.locationProfileId.strip():
            payload["location_profile_id"] = data.locationProfileId.strip()
        else:
            raise ValueError("Location Profile ID is required")

        # Explicitly attach threshold profile ID when provided.
        if data.thresholdProfileId and data.thresholdProfileId.strip():
            payload["threshold_profile_id"] = data.thresholdProfileId.strip()
        else:
            raise ValueError("Threshold Profile ID is required")

        # Validate profile exists before create to avoid generic error_code 1000.
        _validate_notification_profile_id(endpoint, token, payload["notification_profile_id"])
        _validate_location_profile_id(endpoint, token, payload["location_profile_id"])
        _validate_threshold_profile_id(endpoint, token, payload["threshold_profile_id"])
        
        # Get unique monitor name (add suffix if duplicate)
        final_monitor_name = _get_unique_monitor_name(endpoint, token, monitor_name)
        payload["display_name"] = final_monitor_name
        
        # Import into Site24x7 and return API result.
        site24x7.API_BASE = endpoint
        api_result = site24x7.import_monitor(payload, token)

        return {
            "status": "imported",
            "message": f"Monitor '{final_monitor_name}' imported to Site24x7 ({domain.upper()})",
            "endpoint": endpoint,
            "monitor_name": final_monitor_name,
            "domain": domain,
            "site24x7_response": api_result,
            "configuration_applied": {
                "page_load_timeout": config.pageLoadTimeout,
                "resolution": config.resolution,
                "browser": config.browser,
                "check_frequency": config.checkFrequency,
                "parallel_polling": config.parallelPolling,
                "locations": config.locations,
            }
        }
    except httpx.HTTPStatusError as e:
        body = e.response.text
        status = e.response.status_code
        msg = body
        parsed = None
        try:
            parsed = e.response.json()
        except Exception:
            parsed = None

        # Site24x7 rejects duplicate URL monitors with error_code 2506.
        # Treat this as an idempotent "already exists" outcome so bulk imports can continue.
        if isinstance(parsed, dict) and str(parsed.get("error_code")) == "2506":
            return {
                "status": "already_exists",
                "message": parsed.get("message") or "A monitor with the same URL already exists.",
                "endpoint": endpoint,
                "monitor_name": final_monitor_name,
                "domain": domain,
                "site24x7_response": parsed,
            }

        if status in (401, 403):
            msg = (
                "Site24x7 authentication failed. Please provide a valid OAuth access token "
                "(Zoho-oauthtoken), not a refresh token."
            )
        elif isinstance(parsed, dict) and str(parsed.get("error_code")) == "1000":
            # error_code 1000 = generic invalid data — surface every detail we have.
            field_errors = parsed.get("errors") or parsed.get("message") or msg
            # Redact selenium_script to keep the error readable.
            safe_payload = {k: (f"<{len(str(v))} chars>" if k == "selenium_script" else v)
                            for k, v in payload.items()}
            msg = (
                f"Site24x7 error_code 1000 (invalid data). "
                f"API message: {field_errors}. "
                f"Sent fields: {list(safe_payload.keys())}. "
                f"Sent values: {safe_payload}"
            )
        raise HTTPException(status_code=400, detail=f"Import failed: {msg}")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Import failed: {str(e)}")


@app.post("/import-bulk")
async def import_bulk_monitors(req: BulkImportRequest):
    """Import multiple monitors in one request and return per-item outcomes."""
    results: List[Dict[str, Any]] = []

    for index, item in enumerate(req.items):
        file_name = ""
        try:
            if isinstance(item.data, dict):
                file_name = str(item.data.get("fileName") or "")
        except Exception:
            file_name = ""

        try:
            outcome = await import_monitor(item)
            results.append(
                {
                    "index": index,
                    "fileName": file_name,
                    "status": "imported" if outcome.get("status") == "imported" else outcome.get("status", "ok"),
                    "result": outcome,
                }
            )
        except HTTPException as he:
            results.append(
                {
                    "index": index,
                    "fileName": file_name,
                    "status": "failed",
                    "error": he.detail,
                }
            )
            if not req.continueOnError:
                raise

    imported_count = sum(1 for r in results if r.get("status") == "imported")
    already_exists_count = sum(1 for r in results if r.get("status") == "already_exists")
    failed_count = sum(1 for r in results if r.get("status") == "failed")

    return {
        "summary": {
            "total": len(results),
            "imported": imported_count,
            "already_exists": already_exists_count,
            "failed": failed_count,
        },
        "results": results,
    }

def parse_frequency(freq: str) -> int:
    """Convert frequency string to seconds."""
    mapping = {
        "1 min": 60,
        "5 mins": 300,
        "10 mins": 600,
        "15 mins": 900,
        "30 mins": 1800,
        "1 hour": 3600,
    }
    return mapping.get(freq, 300)


def parse_browser_type(browser: str) -> int:
    """Map browser name to Site24x7 browser_type."""
    # Site24x7: 1 = Firefox, 2 = Chrome
    return 2 if browser.lower() == "chrome" else 1


def normalize_resolution(resolution: str) -> str:
    """Convert 1600x900 UI format to 1600,900 API format."""
    return resolution.replace("x", ",") if "x" in resolution else resolution


def _auth_headers(token: str) -> Dict[str, str]:
    raw = (token or "").strip()
    lower = raw.lower()
    if lower.startswith("zoho-oauthtoken ") or lower.startswith("bearer "):
        auth_value = raw
    else:
        # Default to Site24x7 OAuth header format when only token value is provided.
        auth_value = f"Zoho-oauthtoken {raw}"
    return {
        "Authorization": auth_value,
        "Content-Type": "application/json;charset=UTF-8",
    }


def _looks_realbrowser(item: Dict[str, Any]) -> bool:
    # Different accounts/regions return slightly different schema keys.
    type_val = str(item.get("type") or item.get("monitor_type") or item.get("resource_type") or "").upper()
    if "REALBROWSER" in type_val:
        return True
    profile_type_val = item.get("profile_type")
    if isinstance(profile_type_val, str) and "REALBROWSER" in profile_type_val.upper():
        return True
    monitor_types = item.get("monitor_types")
    if isinstance(monitor_types, list):
        joined = " ".join(str(v).upper() for v in monitor_types)
        if "REALBROWSER" in joined:
            return True
    return False


def _fetch_first_user_group_id_for_endpoint(endpoint: str, token: str) -> Optional[str]:
    """Fetch the first user group ID from the account's region endpoint.
    Returns None (not empty string) when the account has no user groups or the call fails.
    """
    try:
        resp = httpx.get(f"{endpoint}/user_groups", headers=_auth_headers(token), timeout=20.0)
        resp.raise_for_status()
        body = resp.json() if resp.text else {}
        data = body.get("data", []) if isinstance(body, dict) else []
        for item in data:
            if isinstance(item, dict):
                uid = item.get("user_group_id") or item.get("id")
                if uid:
                    return str(uid)
    except Exception:
        pass
    return None


def _fetch_profile_rows(endpoint: str, token: str, path: str) -> List[Dict[str, Any]]:
    resp = httpx.get(f"{endpoint}/{path}", headers=_auth_headers(token), timeout=20.0)
    resp.raise_for_status()
    body = resp.json() if resp.text else {}
    data = body.get("data", []) if isinstance(body, dict) else []
    return [item for item in data if isinstance(item, dict)]


def _to_profile_items(rows: List[Dict[str, Any]], kind: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows:
        profile_id = item.get("profile_id")
        if not profile_id:
            continue
        name = (
            item.get("display_name")
            or item.get("name")
            or item.get("profile_name")
            or f"{kind}-{profile_id}"
        )
        row = {
            "id": str(profile_id),
            "name": str(name),
        }
        if kind == "threshold":
            row["realbrowser_compatible"] = _looks_realbrowser(item)
        out.append(row)
    return out


def _fetch_profiles_for_endpoint(endpoint: str, token: str) -> Dict[str, Any]:
    notification_rows = _fetch_profile_rows(endpoint, token, "notification_profiles")
    location_rows = _fetch_profile_rows(endpoint, token, "location_profiles")
    threshold_rows = _fetch_profile_rows(endpoint, token, "threshold_profiles")

    notification_profiles = _to_profile_items(notification_rows, "notification")
    location_profiles = _to_profile_items(location_rows, "location")
    threshold_profiles = _to_profile_items(threshold_rows, "threshold")

    compatible_thresholds = [p for p in threshold_profiles if p.get("realbrowser_compatible")]

    return {
        "notification_profiles": notification_profiles,
        "location_profiles": location_profiles,
        "threshold_profiles": threshold_profiles,
        "recommended": {
            "notificationProfileId": notification_profiles[0]["id"] if notification_profiles else "",
            "locationProfileId": location_profiles[0]["id"] if location_profiles else "",
            "thresholdProfileId": compatible_thresholds[0]["id"] if compatible_thresholds else (threshold_profiles[0]["id"] if threshold_profiles else ""),
        },
    }


def _get_unique_monitor_name(endpoint: str, token: str, base_name: str) -> str:
    """Check for existing monitors and add suffix if duplicate found."""
    safe_base_name = (base_name or "Imported Monitor").strip() or "Imported Monitor"
    try:
        resp = httpx.get(f"{endpoint}/monitors", headers=_auth_headers(token), timeout=20.0)
        if resp.status_code != 200:
            return safe_base_name

        body = resp.json() if resp.text else {}
        data = body.get("data", []) if isinstance(body, dict) else []
        existing_names = {str(item.get("display_name", "")).strip().lower() for item in data if isinstance(item, dict)}

        if safe_base_name.lower() not in existing_names:
            return safe_base_name

        suffix = 1
        while True:
            candidate = f"{safe_base_name} {suffix}"
            if candidate.lower() not in existing_names:
                return candidate
            suffix += 1
    except Exception:
        return safe_base_name


def _validate_notification_profile_id(endpoint: str, token: str, profile_id: str) -> None:
    rows = _fetch_profile_rows(endpoint, token, "notification_profiles")
    ids = {str(item.get("profile_id")) for item in rows if item.get("profile_id")}
    if str(profile_id) not in ids:
        raise ValueError(
            f"Invalid notification_profile_id '{profile_id}' for selected domain. "
            "Use an ID from /notification_profiles in this same Site24x7 account."
        )


def _validate_location_profile_id(endpoint: str, token: str, profile_id: str) -> None:
    rows = _fetch_profile_rows(endpoint, token, "location_profiles")
    ids = {str(item.get("profile_id")) for item in rows if item.get("profile_id")}
    if str(profile_id) not in ids:
        raise ValueError(
            f"Invalid location_profile_id '{profile_id}' for selected domain. "
            "Use an ID from /location_profiles in this same Site24x7 account."
        )


def _validate_threshold_profile_id(endpoint: str, token: str, profile_id: str) -> None:
    rows = _fetch_profile_rows(endpoint, token, "threshold_profiles")
    rows = [item for item in rows if item.get("profile_id")]
    ids = {str(item.get("profile_id")) for item in rows}
    if str(profile_id) not in ids:
        raise ValueError(
            f"Invalid threshold_profile_id '{profile_id}' for selected domain. "
            "Use an ID from /threshold_profiles in this same Site24x7 account."
        )

    selected = next((item for item in rows if str(item.get("profile_id")) == str(profile_id)), None)
    if selected and not _looks_realbrowser(selected):
        compatible_ids = [str(item.get("profile_id")) for item in rows if _looks_realbrowser(item)]
        compat_msg = f" Compatible threshold_profile_ids: {compatible_ids}." if compatible_ids else ""
        raise ValueError(
            f"threshold_profile_id '{profile_id}' is not compatible with REALBROWSER monitors." + compat_msg
        )


@app.post("/discover-profiles")
async def discover_profiles(req: ProfileDiscoveryRequest):
    """Detect valid Site24x7 region from token and fetch profile IDs for Step 5 auto-fill."""
    token = (req.token or "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="Auth token is required")

    candidate_domains: List[Tuple[str, str]] = []
    if req.domain and req.domain in SITE24X7_DOMAINS:
        candidate_domains.append((req.domain, SITE24X7_DOMAINS[req.domain]))
    else:
        candidate_domains.extend([(key, value) for key, value in SITE24X7_DOMAINS.items()])

    successes: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    for domain_key, endpoint in candidate_domains:
        try:
            profiles = _fetch_profiles_for_endpoint(endpoint, token)
            successes.append({
                "domain": domain_key,
                "endpoint": endpoint,
                **profiles,
            })
        except httpx.HTTPStatusError as ex:
            body_text = ex.response.text[:600] if ex.response is not None else ""
            failures.append({
                "domain": domain_key,
                "endpoint": endpoint,
                "status_code": ex.response.status_code if ex.response is not None else None,
                "response": body_text,
            })
            continue
        except Exception as ex:
            failures.append({
                "domain": domain_key,
                "endpoint": endpoint,
                "status_code": None,
                "response": str(ex),
            })
            continue

    if not successes:
        failure_preview = failures[:3]
        raise HTTPException(
            status_code=401,
            detail={
                "message": "Token is invalid for selected region(s), or does not have permission to read profiles.",
                "hint": "Use a valid OAuth access token. You can paste either raw token, 'Zoho-oauthtoken <token>', or 'Bearer <token>'.",
                "tried_domains": [d for d, _ in candidate_domains],
                "failures": failure_preview,
            },
        )

    # Prefer explicitly requested domain, otherwise first successful domain.
    chosen = successes[0]
    if req.domain:
        for item in successes:
            if item["domain"] == req.domain:
                chosen = item
                break

    return {
        "selected": chosen,
        "available_domains": [{"domain": s["domain"], "endpoint": s["endpoint"]} for s in successes],
    }

@app.post("/debug-payload")
async def debug_payload(data: ImportData):
    """Return the EXACT payload that will be sent to Site24x7 — mirrors import_monitor logic precisely."""
    endpoint = SITE24X7_DOMAINS.get(data.domain, "https://www.site24x7.com/api")
    result = data.data
    cmm_dict = result.get("cmm", {})
    fileName = result.get("fileName", "")
    monitor_name = fileName.rsplit(".", 1)[0] if fileName else cmm_dict.get("identity", {}).get("display_name", "Unknown Monitor")

    payload = site24x7.build_payload(cmm_dict)
    payload["display_name"] = monitor_name

    # Mirror exactly what import_monitor sends (same field set, same types)
    payload.update({
        "check_frequency": parse_frequency(data.config.checkFrequency) // 60,
        "page_load_time": data.config.pageLoadTimeout,
        "resolution": data.config.resolution,
        "browser_type": parse_browser_type(data.config.browser),
    })
    user_group_id = _fetch_first_user_group_id_for_endpoint(endpoint, data.token)
    payload["user_group_ids"] = [user_group_id] if user_group_id else []
    if data.notificationProfileId and data.notificationProfileId.strip():
        payload["notification_profile_id"] = data.notificationProfileId.strip()
    if data.locationProfileId and data.locationProfileId.strip():
        payload["location_profile_id"] = data.locationProfileId.strip()
    if data.thresholdProfileId and data.thresholdProfileId.strip():
        payload["threshold_profile_id"] = data.thresholdProfileId.strip()

    display_payload = {k: (f"<{len(str(v))} chars>" if k == "selenium_script" else v) for k, v in payload.items()}

    return {
        "endpoint": f"{endpoint}/monitors",
        "payload": payload,
        "payload_json": json.dumps(payload, indent=2, ensure_ascii=False),
        "payload_summary": display_payload,
    }


class ScriptEntry(BaseModel):
    fileName: str
    side_script: Optional[str] = None
    rbm_script: Optional[str] = None


class DownloadZipRequest(BaseModel):
    scripts: List[ScriptEntry]


@app.post("/download-scripts-zip")
def download_scripts_zip(req: DownloadZipRequest):
    """Pack all converted .side and .py scripts into a single ZIP and return it."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for entry in req.scripts:
            base = entry.fileName.rsplit(".", 1)[0] if "." in entry.fileName else entry.fileName
            if entry.side_script:
                zf.writestr(f"{base}.side", entry.side_script)
            if entry.rbm_script:
                zf.writestr(f"{base}.py", entry.rbm_script)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="converted_scripts.zip"'},
    )


@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/domains")
def get_domains():
    return {
        "domains": [
            {"label": "US (.com)", "value": "com", "endpoint": SITE24X7_DOMAINS["com"]},
            {"label": "India (.in)", "value": "in", "endpoint": SITE24X7_DOMAINS["in"]},
            {"label": "Europe (.eu)", "value": "eu", "endpoint": SITE24X7_DOMAINS["eu"]},
            {"label": "Australia (.com.au)", "value": "com.au", "endpoint": SITE24X7_DOMAINS["com.au"]},
            {"label": "Japan (.jp)", "value": "jp", "endpoint": SITE24X7_DOMAINS["jp"]},
            {"label": "China (.com.cn)", "value": "com.cn", "endpoint": SITE24X7_DOMAINS["com.cn"]},
        ]
    }
