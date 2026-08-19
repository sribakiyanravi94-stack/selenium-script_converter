# Site24x7 Migration Platform - Compatibility Testing Guide

## Overview

This guide helps you systematically test the Site24x7 migration platform with different source tools and file formats. As you migrate monitors from different products, you'll validate which formats are fully supported and record any compatibility issues.

---

## Quick Testing Workflow

### For Each Tool/Format Combination:

1. **Export** a test script from your source tool
2. **Upload** via Step 2 (Upload Files) in the migration platform
3. **Review** conversion results in Step 4
4. **Import** to Site24x7 in Step 5
5. **Verify** the monitor runs successfully in Site24x7
6. **Record** the results with status and any issues

---

## Detailed Testing Plan by Product

### 1. Selenium IDE (.side files)
**Status:** ✅ **VERIFIED - KNOWN WORKING**

**Test Steps:**
- [ ] Export a `.side` file from Selenium IDE (File → Export)
- [ ] Upload to migration platform
- [ ] Verify "Conversion Results" shows ✓ green status
- [ ] Import to Site24x7
- [ ] **Verify in Site24x7:** Run the monitor → Check that all steps execute correctly

**Expected:** 100% success rate

**Notes:**
- Most reliable format
- Direct Selenium IDE format
- No conversion required


### 2. Selenium WebDriver - Python (.py files)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Test Steps:**
- [ ] Export or create a Selenium Python test file with common patterns:
  ```python
  from selenium import webdriver
  driver = webdriver.Chrome()
  driver.get("https://example.com")
  driver.find_element("id", "element_id").click()
  driver.find_element("id", "input_field").send_keys("test_input")
  assert "expected_text" in driver.page_source
  driver.quit()
  ```
- [ ] Upload the `.py` file
- [ ] Check conversion results for issues
- [ ] Import and verify in Site24x7

**Expected:** Partial success (basic operations supported, complex patterns may fail)

**What Works:**
- `get()` / driver.get() - Navigate to URL
- `click()` / `find_element().click()` - Click elements
- `send_keys()` / `find_element().send_keys()` - Text input
- `assert` statements - Basic assertions

**What May Not Work:**
- Custom Python logic
- Grid/parallel execution
- Complex waits
- Custom assertions


### 3. Selenium WebDriver - JavaScript (.js files)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Test Steps:**
- [ ] Create a Selenium JavaScript test file:
  ```javascript
  const { Builder } = require('selenium-webdriver');
  let driver = new Builder().forBrowser('chrome').build();
  driver.get('https://example.com');
  driver.findElement({ id: 'element' }).click();
  driver.findElement({ id: 'input' }).sendKeys('text');
  driver.wait(until.elementIsVisible(element), 5000);
  driver.quit();
  ```
- [ ] Upload the `.js` file
- [ ] Review conversion results
- [ ] Import to Site24x7

**What Works:**
- `get()` - URL navigation
- `click()` - Element clicks
- `sendKeys()` - Text input
- Element finding by id, class, xpath

**What May Not Work:**
- Async/await complex flows
- Promise chains
- Custom middleware


### 4. Puppeteer / Playwright (.js / .ts files)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Test Steps:**
- [ ] Create a Puppeteer/Playwright script:
  ```javascript
  // Puppeteer
  const browser = await puppeteer.launch();
  const page = await browser.newPage();
  await page.goto('https://example.com');
  await page.click('selector');
  await page.type('input_selector', 'input_text');
  
  // Playwright
  const page = await context.newPage();
  await page.goto('https://example.com');
  await page.click('selector');
  await page.fill('input', 'text');
  ```
- [ ] Upload the file
- [ ] Review conversion
- [ ] Import to Site24x7

**Note:** Conversion from Puppeteer/Playwright → Selenium IDE format required


### 5. Cypress (.js files)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Test Steps:**
- [ ] Export a Cypress test file:
  ```javascript
  describe('Test Suite', () => {
    it('Test case', () => {
      cy.visit('https://example.com');
      cy.get('[data-testid="button"]').click();
      cy.get('input').type('test text');
      cy.contains('Expected Text').should('be.visible');
    });
  });
  ```
- [ ] Upload the `.js` file
- [ ] Check conversion results
- [ ] Import to Site24x7

**Note:** Conversion from Cypress → Selenium JSON required


### 6. TestCafe (.js / .ts files)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Test Steps:**
- [ ] Create a TestCafe test:
  ```javascript
  import { Selector } from 'testcafe';
  fixture `Test Suite`.page `https://example.com`;
  test('Test case', async t => {
    await t.click(Selector('button'))
           .typeText(Selector('input'), 'test');
  });
  ```
- [ ] Upload the file
- [ ] Review results
- [ ] Import to Site24x7


### 7. UFT/QTP Scripts (.txt / .xml exports)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Test Steps:**
- [ ] Export UFT script as text/XML
- [ ] Upload to migration platform
- [ ] Review conversion (expect lower confidence)
- [ ] Manually review and fix issues
- [ ] Import to Site24x7

**Note:** Limited support - VBScript patterns differ significantly from Selenium


### 8. LoadRunner Scripts (.c / .txt exports)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Test Steps:**
- [ ] Export LoadRunner script in C format
- [ ] Upload to migration platform
- [ ] Review with low confidence expectation
- [ ] Manually adjust if needed
- [ ] Import to Site24x7

**Note:** May require post-import manual adjustments


### 9. Generic CSV Format
**Status:** ⓘ **UNTESTED - Ready for validation**

**CSV Schema:**
```
URL,Action,Target,Value
https://example.com,open,,
,click,button_id,
,type,input_id,test_value
,assert,text,expected_text
```

**Test Steps:**
- [ ] Create a test CSV file following the schema
- [ ] Upload to migration platform
- [ ] Verify conversion to Selenium JSON
- [ ] Import to Site24x7


### 10. YAML Format
**Status:** ⓘ **UNTESTED - Ready for validation**

**YAML Schema:**
```yaml
name: Test Suite
baseUrl: https://example.com
steps:
  - action: open
    url: https://example.com
  - action: click
    selector: "#button_id"
  - action: type
    selector: "input[name=username]"
    value: "test_user"
  - action: assert
    text: "Success"
```

**Test Steps:**
- [ ] Create a test YAML file
- [ ] Upload to migration platform
- [ ] Review conversion
- [ ] Import to Site24x7


### 11. Gherkin/Cucumber (.feature files)
**Status:** ⓘ **UNTESTED - Ready for validation**

**Sample File:**
```gherkin
Feature: User Login
  Scenario: Valid login
    Given I navigate to the login page
    When I enter username "user@example.com"
    And I enter password "password123"
    And I click the login button
    Then I should see the dashboard
```

**Test Steps:**
- [ ] Create or export a `.feature` file
- [ ] Upload to migration platform
- [ ] Review BDD → Selenium conversion
- [ ] Import to Site24x7


---

## Testing Checklist

For each product/format tested, complete:

- **Product:** [Name]
- **File Type:** [Extension]
- **Test Date:** [Date]
- **Status:** [ ] Passed / [ ] Failed / [ ] Partially Working
- **Confidence:** 
  - [ ] 100% - All features work
  - [ ] 75-99% - Most features work
  - [ ] 50-74% - Some features work
  - [ ] <50% - Minimal compatibility
- **Issues Found:**
  - [ ] None
  - [ ] Minor (formatting, styling)
  - [ ] Major (functionality broken)
- **Specific Issues:** (list any problems)
  ```
  1. 
  2. 
  3. 
  ```
- **Workaround:** (if applicable)
- **Tester Name:** [Your name]
- **Notes:**


---

## Updating the Compatibility Matrix

After testing each format:

1. Open the migration platform
2. Navigate to Step 0: "File Format Compatibility Reference"
3. Note the current status (Untested, Tested Passing, Tested Failing)
4. In the code, update [CompatibilityMatrix.tsx](../frontend/src/CompatibilityMatrix.tsx):
   - Change `status` from `'untested'` to `'tested-passing'` or `'tested-failing'`
   - Add `testDate` in YYYY-MM-DD format
   - Update `notes` with specific findings

**Example Update:**
```typescript
{
  product: 'Selenium WebDriver (Python)',
  fileType: '.py',
  format: 'Python unittest/pytest format',
  status: 'tested-passing',  // Changed from 'untested'
  testDate: '2024-07-28',     // Added
  notes: 'Works well with common patterns. click(), send_keys(), get(). Does not support complex waits.',
}
```

5. Restart the frontend to see updates


---

## Expected Results Summary

| Product | Format | Expected Status | Challenges |
|---------|--------|-----------------|------------|
| Selenium IDE | .side, .json | ✅ Verified | None - fully supported |
| Selenium WebDriver (Python) | .py | ⓘ Untested | Advanced async patterns |
| Selenium WebDriver (JavaScript) | .js, .ts | ⓘ Untested | Promise chains |
| Puppeteer | .js, .ts | ⓘ Untested | Conversion required |
| Playwright | .js, .ts, .py | ⓘ Untested | Conversion required |
| Cypress | .js, .ts | ⓘ Untested | cy.* API conversion |
| TestCafe | .js, .ts | ⓘ Untested | Custom assertion pattern |
| UFT/QTP | .txt, .xml | ⓘ Untested | VBScript very different |
| LoadRunner | .c, .txt | ⓘ Untested | C script complexity |
| Generic CSV | .csv | ⓘ Untested | Requires schema compliance |
| YAML | .yaml, .yml | ⓘ Untested | New format |
| Cucumber/Gherkin | .feature | ⓘ Untested | BDD translation |


---

## Tips for Successful Testing

1. **Start Simple:** Begin with basic scripts (navigate, click, type, assert)
2. **Use Real URLs:** Test with actual live URLs, not stubs
3. **Maximum 10 Steps:** Keep test scripts under 10 steps for easier conversion
4. **Copy Paste:** When uncertain, test with exact scripts from other users
5. **Version Matching:** Note the exact tool version you're testing
6. **Screenshots:** Take screenshots of Site24x7 success for documentation
7. **Incremental:** Test one product per session to isolate compatibility issues
8. **Feedback:** Report discovery findings to improve the conversion engine


---

## Known Limitations

- **No JavaScript execution:** Site24x7 REALBROWSER doesn't execute arbitrary JavaScript
- **No network interception:** Puppeteer/Playwright network features not supported
- **No custom plugins:** UFT, LoadRunner custom plugins not supported
- **Basic waits only:** Complex wait conditions may not convert
- **No database steps:** Database operations require manual conversion
- **No API steps:** Native API testing frameworks need manual handling


---

## Support & Reporting

When finding incompatibilities:

1. **Document** exactly what failed
2. **Provide** the original script file
3. **Screenshot** the conversion results page
4. **Note** the Site24x7 error message (if import fails)
5. **List** the specific steps that didn't work

This helps improve the conversion engine over time!

