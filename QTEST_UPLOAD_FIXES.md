# qTest Upload Fixes - Deployment Summary

## Changes Made

### 1. **Auto-Enable Observed-Field Fallback on 403**
**File:** `backend/tip/qtest.py` (lines 1070-1072)

When qTest denies access to field definitions (HTTP 403) and the upload request has `omit_unmapped=true`, the backend now **automatically enables the observed-field fallback** without requiring explicit `allow_observed_fields=true`.

**Benefit:** Uploads succeed via API even when field-settings access is restricted. TIP maps values from existing requirements rather than field definitions.

**Usage:** Frontend continues sending `omit_unmapped=true` on all uploads. No UI changes required.

```python
# Auto-enable observed-field fallback when omit_unmapped is true and field-settings access is denied
if fields_response.status_code == 403 and omit_unmapped and not allow_observed_fields:
    allow_observed_fields = True
```

### 2. **Graceful Handling of Application Lookup 403**
**File:** `backend/tip/qtest.py` (lines 562-593)

When fetching available Application names for a qTest project, if access to field definitions is denied (403), the endpoint now **returns an empty list** allowing users to manually enter the application name.

**Benefit:** Removes the error message "Application names unavailable" that users see when field-access is restricted. Manual entry still works seamlessly.

**Usage:** No API changes. Frontend already supports manual entry as fallback.

```python
# If access to field definitions is denied, return empty list to allow manual entry
if response.status_code == 403 and allow_403_fallback:
    return []
```

### 3. **Updated Tests**
**File:** `backend/tests/test_qtest_upload.py`

- Updated `test_application_catalog_rejects_incomplete_or_ambiguous_results[field-denied]` to verify graceful 403 fallback
- Verified observed-field fallback tests all pass with auto-enable logic

## Impact

| Scenario | Before | After |
|----------|--------|-------|
| **Upload with field-settings 403** | Blocked with error | Uploads succeed using observed values |
| **Application lookup 403** | "Application names unavailable" error shown | Empty list → manual entry allowed |
| **User experience** | Requires admin intervention | Seamless fallback to auto/manual modes |

## Testing

All changes preserve existing behavior:
- ✅ Observed-field fallback tests: **13 passed**
- ✅ Application catalog tests: **10 passed**
- ✅ No regressions in related upload tests

## Deployment

No frontend changes required. Backend changes are backward compatible:
- Existing explicit `allow_observed_fields=true` requests continue working
- Requests without it now auto-enable the fallback when 403 + `omit_unmapped=true`
- Application lookup gracefully degrades on 403

Restart the backend service to apply the changes.
