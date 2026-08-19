"""
Site24x7 Real Browser Monitor (RBM) - driverFunctions.py Reference
===================================================================
This is the Jython-based driver API available inside every Site24x7 RBM script.
The emitter (core/emitter/site24x7.py) generates calls to these methods.

Source: 125RBMStandalone/RealBrowser/scripts/driverFunctions.py
Runtime: Jython (Java-hosted Python 2.x) — NOT standard CPython.

IMPORTANT: This file is for reference only. It cannot be imported by the
backend conversion engine (CPython). The emitter generates script text that
calls these functions; the text runs later inside the RBM Jython environment.
"""

# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------
# load_page(url)                          — initial page load (use for step 1)
# navigate_to(navigateUrl)               — subsequent page navigations
# verify_page_load_status()              — assert page loaded OK
# wait_for_page_to_load(timeout="")      — wait for DOM ready
# wait_for_frame_to_load(frameAddress, timeout)

# ---------------------------------------------------------------------------
# Step management
# ---------------------------------------------------------------------------
# begin_step(stepId, stepName="", capturedURL="", isSkipStep="false")

# ---------------------------------------------------------------------------
# Click / Interaction
# ---------------------------------------------------------------------------
# click_element(by, value, displayName="", intelligentPlayCandidates="")
# click_element_by_id(id, displayName="", intelligentPlayCandidates="")
# click_element_by_name(name, displayName="", intelligentPlayCandidates="")
# click_element_by_css(css, displayName="", intelligentPlayCandidates="")
# click_element_by_xpath(xpath, displayName="", intelligentPlayCandidates="")
# click_element_by_linktext(linktext, displayName="", intelligentPlayCandidates="")
# click_element_by_partiallinktext(linktext, displayName="", intelligentPlayCandidates="")
# double_click(by, value, displayName="", intelligentPlayCandidates="")
# double_click_by_id/name/css/xpath/linktext/partiallinktext(...)
# context_menu(by, value, displayName="", intelligentPlayCandidates="")
# context_menu_by_id/name/css/xpath/linktext/partiallinktext(...)

# ---------------------------------------------------------------------------
# Text input
# ---------------------------------------------------------------------------
# set_text(by, value, text, displayName="", intelligentPlayCandidates="")
# set_text_by_id/name/css/xpath(id/name/css/xpath, text, ...)
# set_password(by, value, text, displayName="", intelligentPlayCandidates="")
# set_password_by_id/name/css/xpath(...)
# type_keys(locatorType, locator, value, displayName="", intelligentPlayCandidates="", isUseType="false")
# type_keys_by_id/name/css/xpath(locator, value, ...)

# ---------------------------------------------------------------------------
# Dropdowns / Select
# ---------------------------------------------------------------------------
# select_item(by, id, type, value, displayName="", intelligentPlayCandidates="")
# select_index_by_id/name/css/xpath(locator, index, ...)
# select_value_by_id/name/css/xpath(locator, value, ...)
# select_text_by_id/name/css/xpath(locator, text, ...)
# clear_selection(by, id, displayName="")
# clear_selection_by_id/name/css/xpath(...)

# ---------------------------------------------------------------------------
# Checkboxes / Radio
# ---------------------------------------------------------------------------
# check(locatorType, locator, displayName="", intelligentPlayCandidates="")
# check_by_id/name/css/xpath(locator, ...)
# uncheck(locatorType, locator, displayName="", intelligentPlayCandidates="")
# uncheck_by_id/name/css/xpath(locator, ...)

# ---------------------------------------------------------------------------
# Mouse actions
# ---------------------------------------------------------------------------
# mouse_over(by, value, displayName="", intelligentPlayCandidates="")
# mouse_over_by_id/name/css/xpath/linktext/partiallinktext(...)
# drag_and_drop(identifier1, identifier2, value1, value2)
# fire_event(locatorType, locator, event, displayName="")
# fire_event_by_id/name/css/xpath/linktext/partiallinktext(locator, event, ...)

# ---------------------------------------------------------------------------
# Keyboard
# ---------------------------------------------------------------------------
# type_keys_by_*(locator, value, ...)   — value may be ${KEY_ENTER}, ${KEY_TAB}, etc.
# focus_by(locatorType, locator, displayName="", intelligentPlayCandidates="")
# focus_by_id/name/css/xpath(...)

# ---------------------------------------------------------------------------
# Waits
# ---------------------------------------------------------------------------
# wait(timeOut)                                                    — hard sleep (ms)
# wait_for_element_presence(identifier, value, timeout)
# wait_for_element_visibility(identifier, value, timeout)
# wait_for_element_to_disappear(by, value)
# wait_for_element_to_disappear_by_id/name/css/xpath(...)
# wait_for_page_to_load(timeout="")

# ---------------------------------------------------------------------------
# Frames / Windows
# ---------------------------------------------------------------------------
# select_frame(name)
# select_frame_by_id(id)
# select_frame_by_name(name)
# select_frame_by_index(index)
# select_frame_by_src(src)
# selectMainWindow()
# select_window_by_name(name)
# select_window_by_title(title)
# select_window_by_index(index)
# select_window_by_url(url)
# close_window()
# close_window_by_name/title/index/url(...)
# close()

# ---------------------------------------------------------------------------
# Assertions
# ---------------------------------------------------------------------------
# assert_title(title)
# assert_text_present(text, continueOnFailure)
# assert_text_not_present(text, continueOnFailure)
# assert_element_check(by, value)                  — assert element exists
# assert_element_keyword_check(by, value, keyword, continueOnFailure="true")
# assert_keyword_not_present_check(by, value, keyword, continueOnFailure="true")
# assert_confirmation(text)
# assert_alert(query)
# assert_location(url, continueOnFailure, partialCheck="false")
# assert_prompt(message)
# regex_check(expression, continueOnFailure)
# verify_page_load_status()

# ---------------------------------------------------------------------------
# JavaScript
# ---------------------------------------------------------------------------
# execute_javascript(command)

# ---------------------------------------------------------------------------
# Scrolling
# ---------------------------------------------------------------------------
# scroll_into_view(pixel="700")
# scroll_up(pixel="700")
# scroll_down(pixel="700")

# ---------------------------------------------------------------------------
# Screenshots
# ---------------------------------------------------------------------------
# take_screenshot()

# ---------------------------------------------------------------------------
# Shadow DOM
# ---------------------------------------------------------------------------
# set_shadowroot(identifiers, values, skipVisibility="false", skipPresence="false")
# set_child_shadowroot(identifier, value, ...)
# remove_child_shadowroot()
# clear_shadowroot()
# click_shadowRootElements(shadowElements, ...)
# set_text_in_shadow_element(shadowElements, text, ...)
# set_password_in_shadow_element(shadowElements, password, ...)
# select_index/text/value_in_shadow_element(shadowElements, value, ...)

# ---------------------------------------------------------------------------
# Cookies
# ---------------------------------------------------------------------------
# set_cookies(cookiesName, cookiesValue)
# reset_cookies()
# validate_cookies_availability(cookiesName, cookiesValue=[])

# ---------------------------------------------------------------------------
# Configuration (called in monitor setup, not in scripts)
# ---------------------------------------------------------------------------
# set_page_load_timeout(pageLoadTimeout)
# set_element_timeout(elementVisibilityTimeout)
# set_think_time(thinkTime)
# set_resolution(x, y)
# set_browser(browser)
# set_browser_version(version, folderName="")
# set_user_agent(userAgent)
# shutdown()
# script_syntax_error_shutdown()
