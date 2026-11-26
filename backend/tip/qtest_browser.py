"""Desktop-only qTest native import using an isolated, user-authenticated browser."""

import logging
import os
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from .qtest import QTestError, _server_key, prepare_native_workbook, workbook_requirements

logger = logging.getLogger(__name__)


def configure_browser_runtime():
    node = shutil.which("node")
    if os.name == "nt" and node:
        os.environ.setdefault("PLAYWRIGHT_NODEJS_PATH", node)


class QTestBrowser:
    def __init__(self, base_url, store):
        self.server = _server_key(base_url)
        self.store = store
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="qtest-browser")
        self.lock = threading.Lock()
        self.runtime = None
        self.browser = None
        self.page = None

    def call(self, operation, *args):
        if not self.lock.acquire(blocking=False):
            raise QTestError("A qTest browser operation is already in progress.")
        try:
            return self.executor.submit(getattr(self, operation), *args).result()
        except QTestError:
            raise
        except Exception:
            raise QTestError(
                "The qTest browser operation could not be confirmed. Check the browser and qTest before retrying."
            ) from None
        finally:
            self.lock.release()

    def open(self, project_id):
        if urlsplit(self.server).scheme != "https":
            raise QTestError("Native import requires an HTTPS qTest server.")
        if self.browser is None or not self.browser.is_connected():
            try:
                from playwright.sync_api import Error as PlaywrightError, sync_playwright
            except ImportError:
                raise QTestError("Install the backend browser extra: pip install -e './backend[browser]'.") from None
            if self.runtime is not None:
                self.runtime.stop()
            configure_browser_runtime()
            self.runtime = sync_playwright().start()
            try:
                self.browser = self.runtime.chromium.launch(
                    headless=False, timeout=20000, **({"channel": "msedge"} if os.name == "nt" else {}),
                )
            except PlaywrightError as error:
                blocked = "devtools remote debugging is disallowed by the system admin" in str(error).lower()
                message = (
                    "Automated import is blocked by your organization's Microsoft Edge policy: "
                    "DevTools remote debugging is disallowed by the system administrator. "
                    "Ask IT for an approved browser-automation environment, or use manual Excel import in qTest. "
                    "No import was attempted."
                ) if blocked else (
                    "The desktop browser could not start under automation. Windows requires Microsoft Edge "
                    "with automation permitted; other systems require playwright install chromium. "
                    "No import was attempted."
                )
                logger.warning("qTest browser launch failed: %s",
                               "remote_debugging_blocked_by_policy" if blocked else type(error).__name__)
                try:
                    self.runtime.stop()
                except PlaywrightError:
                    logger.warning("qTest browser driver cleanup failed after launch failure")
                finally:
                    self.browser = self.runtime = self.page = None
                raise QTestError(message) from None
            self.page = None
        if self.page is None or self.page.is_closed():
            self.page = self.browser.new_page(accept_downloads=False)
            self.page.set_default_timeout(15000)
        self.page.goto(f"{self.server}/p/{project_id}/portal/project#tab=requirements", timeout=60000)
        return {"message": "qTest browser opened. Sign in there, then return to TIP to import."}

    def _get(self, path):
        if self.page is None or self.page.is_closed():
            raise QTestError("Open the qTest import browser and sign in first.")
        if urlsplit(self.page.url).netloc != urlsplit(self.server).netloc:
            raise QTestError("Complete qTest sign-in in the import browser first.")
        result = self.page.evaluate("""async url => {
            const response = await fetch(url, {credentials: 'same-origin', redirect: 'error',
                headers: {Accept: 'application/json'}, signal: AbortSignal.timeout(15000)});
            if (response.status !== 200) return {status: response.status};
            try { return {status: 200, data: await response.json()}; }
            catch { return {status: 200}; }
        }""", self.server + path)
        if result["status"] != 200 or "data" not in result:
            raise QTestError(f"qTest browser read returned HTTP {result['status']}. Verify sign-in and the API module ID from the qTest URL, not its MD display number.")
        return result["data"]

    def _records(self, project_id, module_id):
        records = []
        for page_number in range(1, 501):
            items = self._get(f"/api/v3/projects/{project_id}/requirements?parentId={module_id}&page={page_number}&size=20")
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise QTestError("qTest returned an invalid requirement list.")
            records.extend(items)
            if len(items) < 20:
                return records
        raise QTestError("Destination exceeds the native import duplicate-check limit.")

    def _stage(self, project_id, content):
        self.page.goto(f"{self.server}/p/{project_id}/portal/project#tab=requirements", timeout=60000)
        root = self.page.locator(".tree-item.root-node span.text")
        root.click()
        self.page.get_by_role("button", name="Import Excel", exact=True).click()
        dialog = self.page.locator('[role="dialog"]:visible')
        dialog.locator('input[type="checkbox"]').first.check()
        dialog.locator('input[type="file"]').set_input_files({
            "name": "TIP-native-import.xlsx",
            "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": content,
        })
        dialog.get_by_role("link", name="TIP-native-import.xlsx", exact=True).wait_for(timeout=60000)
        dialog.get_by_role("button", name="Next", exact=True).click()
        self.page.locator("#NotMappedFieldsRequirement").wait_for()
        return self.page.locator('[role="dialog"]:visible').filter(has=self.page.get_by_role("grid"))

    def _targets(self, dialog):
        rows = dialog.get_by_role("grid").get_by_role("row")
        fields = []
        for row in rows.all():
            cells = row.get_by_role("gridcell")
            if cells.count() < 2:
                continue
            text = cells.first.inner_text().strip()
            fields.append({"label": text.rstrip(" *\u00a0"), "required": text.endswith("*")})
        if not fields or len(fields) > 500:
            raise QTestError("The native qTest field mapping screen is not supported.")
        return fields

    def _map(self, dialog, mappings):
        for row in dialog.get_by_role("grid").get_by_role("row").all():
            cells = row.get_by_role("gridcell")
            if cells.count() < 2:
                continue
            label = cells.first.inner_text().strip().rstrip(" *\u00a0")
            target = cells.nth(1).get_by_role("list")
            expected = mappings.get(label)
            selected = target.get_by_role("listitem")
            if selected.count() == 1 and selected.first.inner_text().strip() == expected:
                continue
            for item in selected.all():
                item.get_by_role("link").click()
            if expected:
                source = self.page.locator("#NotMappedFieldsRequirement").get_by_text(expected, exact=True)
                source.drag_to(target)
                if target.get_by_role("listitem").count() != 1 or target.get_by_role("listitem").inner_text().strip() != expected:
                    raise QTestError(f"Could not confirm the native field mapping for {label}.")
        dialog.get_by_role("checkbox", name="Send out notification emails").uncheck()

    def upload(self, task_id, project_id, module_id, content, requirements, preserve_unmapped, authorize=None):
        if module_id is None:
            raise QTestError("Select an existing qTest module on the dashboard for native import.")
        if len(content) > 10 * 1024 * 1024:
            raise QTestError("The workbook exceeds qTest's 10 MB import limit.")
        records = workbook_requirements(content, requirements)
        if not records or len({record["name"] for record in records}) != len(records):
            raise QTestError("Native import requires nonempty, unique requirement names.")
        project = self._get(f"/api/v3/projects/{project_id}")
        module = self._get(f"/api/v3/projects/{project_id}/modules/{module_id}")
        if not isinstance(project, dict) or project.get("id") != project_id:
            raise QTestError("The browser did not confirm the selected project.")
        if (not isinstance(module, dict) or module.get("id") != module_id
                or not re.fullmatch(r"MD-\d+", str(module.get("pid", "")))
                or not isinstance(module.get("name"), str)):
            raise QTestError("The browser did not confirm the selected module and its MD identifier.")
        sheet_name = f"{module['pid']} {module['name']}"
        with self.store.connect() as db:
            previous = db.execute("SELECT requirement_id, state, remote_id FROM qtest_uploads WHERE task_id=? AND server=? AND project_id=?",
                                  (task_id, self.server, project_id)).fetchall()
        if previous:
            if (len(previous) == len(records) and all(row["state"] == "created" for row in previous)
                    and {row["requirement_id"] for row in previous} == {record["requirementId"] for record in records}):
                return {"success": True, "message": "This report was already imported. No duplicate records were created.",
                        "created": [], "already_uploaded": [{"requirement_id": row["requirement_id"], "qtest_id": row["remote_id"]} for row in previous]}
            raise QTestError("This report has a previous or uncertain import. Check qTest before retrying; native import will not duplicate it.")
        existing = self._records(project_id, module_id)
        names = {record["name"] for record in records}
        if any(record.get("name") in names for record in existing):
            raise QTestError("Matching requirement names already exist in the destination. Check them before importing.")
        dialog = self._stage(project_id, content)
        targets = self._targets(dialog)
        prepared, mappings = prepare_native_workbook(content, requirements, targets,
                                                      preserve_unmapped=preserve_unmapped, sheet_name=sheet_name)
        if len(prepared) > 10 * 1024 * 1024:
            raise QTestError("The prepared workbook exceeds qTest's 10 MB import limit.")
        dialog.get_by_role("button", name="Cancel", exact=True).last.click()
        dialog.wait_for(state="hidden")
        dialog = self._stage(project_id, prepared)
        if self._targets(dialog) != targets:
            raise QTestError("qTest fields changed during preparation. No import was submitted.")
        self._map(dialog, mappings)
        if authorize is not None:
            authorize()
        with self.store.connect() as db:
            for record in records:
                db.execute("INSERT INTO qtest_uploads VALUES (?, ?, ?, ?, 'pending', NULL)",
                           (task_id, self.server, project_id, record["requirementId"]))
        dialog.get_by_role("button", name="Import", exact=True).click()
        self.page.get_by_role("button", name="OK & Refresh", exact=True).wait_for(timeout=120000)
        after = self._records(project_id, module_id)
        previous_ids = {record.get("id") for record in existing}
        created = []
        for record in records:
            matches = [item for item in after if item.get("name") == record["name"] and item.get("id") not in previous_ids]
            if len(matches) != 1 or type(matches[0].get("id")) is not int:
                raise QTestError("Native import completion is uncertain. Check qTest; retries are blocked to avoid duplicates.")
            created.append({"requirement_id": record["requirementId"], "qtest_id": str(matches[0]["id"])})
        with self.store.connect() as db:
            for item in created:
                db.execute("UPDATE qtest_uploads SET state='created', remote_id=? WHERE task_id=? AND server=? AND project_id=? AND requirement_id=?",
                           (item["qtest_id"], task_id, self.server, project_id, item["requirement_id"]))
        self.page.get_by_role("button", name="OK & Refresh", exact=True).click()
        return {"success": True, "message": f"Verified {len(created)} requirements in {sheet_name}.",
                "created": created, "already_uploaded": [], "total_requirements": len(records), "remaining_requirements": 0}

    def _close(self):
        if self.browser is not None:
            self.browser.close()
        if self.runtime is not None:
            self.runtime.stop()
        self.browser = self.runtime = self.page = None

    def disconnect(self):
        self.executor.submit(self._close)

    def close(self):
        self.executor.submit(self._close).result()
        self.executor.shutdown(wait=True)