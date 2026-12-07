"""Publish validated requirements to a configured qTest server."""

import hashlib
import html
import io
import json
import re
import sqlite3
from collections.abc import Callable
from urllib.parse import parse_qs, quote, urljoin, urlsplit, urlunsplit
from zipfile import BadZipFile

import httpx
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .outputs import QTEST_COLUMNS, _plain_description, _qtest_priority
from .storage import Store
from .qtest_logging import qtest_request, qtest_validation_error
from .text_utils import strip_html

_TIP_METADATA_COLUMNS = frozenset({
    "Requirement ID", "Parent Requirement ID", "Requirement Level", "Evidence Status",
    "Source Reference", "Implementation Verified", "Review Required",
})


class QTestError(ValueError):
    pass


class _ModuleCreationRejected(QTestError):
    pass


def workbook_requirements(content: bytes, requirements: list[dict]) -> list[dict]:
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    except (ValueError, OSError, BadZipFile, InvalidFileException) as error:
        raise QTestError("The saved qTest workbook is invalid; no requirements were uploaded.") from error
    try:
        if "Requirements" not in workbook.sheetnames:
            raise QTestError("The saved workbook has no Requirements worksheet.")
        rows = workbook["Requirements"].iter_rows()
        header = next(rows, ())
        labels = [cell.value for cell in header]
        if (len(labels) != len(QTEST_COLUMNS)
                or any(not isinstance(label, str) or not label.strip() for label in labels)
                or len({label.strip().casefold() for label in labels}) != len(labels)):
            raise QTestError("The saved qTest workbook has invalid column mappings.")
        canonical = {item["requirementId"]: item for item in requirements}
        metadata_labels = [label for column, label in zip(QTEST_COLUMNS, labels) if column in _TIP_METADATA_COLUMNS]
        records = []
        seen = set()
        for row in rows:
            if all(cell.value is None for cell in row):
                continue
            if len(row) != len(QTEST_COLUMNS) or any(cell.data_type == "f" for cell in row):
                raise QTestError("The saved qTest worksheet contains invalid cells; no requirements were uploaded.")
            values = {column: "" if cell.value is None else str(cell.value)
                      for column, cell in zip(QTEST_COLUMNS, row)}
            identifier = values["Requirement ID"]
            if identifier not in canonical or identifier in seen:
                raise QTestError("Workbook requirement IDs do not match the generated report; no requirements were uploaded.")
            if values["Id"] or values["Attachments"] or any(
                values[column] for column in QTEST_COLUMNS if column.startswith("Vera ")
            ):
                raise QTestError(
                    "Workbook IDs, attachments, or Vera workflow values require their authorized qTest workflows; "
                    "this import cannot update or approve them. No requirements were uploaded."
                )
            seen.add(identifier)
            fields = {label: values[column] for column, label in zip(QTEST_COLUMNS, labels)
                      if column not in {"Id", "Name", "Attachments"} and values[column] != ""}
            records.append({**canonical[identifier], "name": values["Name"], "qtest_fields": fields,
                            "qtest_description_label": labels[QTEST_COLUMNS.index("Description")],
                            "qtest_name_label": labels[QTEST_COLUMNS.index("Name")],
                            "qtest_metadata_labels": metadata_labels})
        if len(records) != len(requirements) or seen != set(canonical):
            raise QTestError("The workbook does not contain every report requirement; no requirements were uploaded.")
        return records
    finally:
        workbook.close()


def prepare_native_workbook(content: bytes, requirements: list[dict], targets: list[dict],
                            *, preserve_unmapped: bool = False, sheet_name: str = "Requirements") -> tuple[bytes, dict[str, str]]:
    workbook_requirements(content, requirements)
    workbook = load_workbook(io.BytesIO(content))
    try:
        sheet = workbook["Requirements"]
        headers = [cell.value for cell in sheet[1]]
        aliases = {"Requirement Name": headers[QTEST_COLUMNS.index("Name")], "Requirement Id": headers[0]}
        mappings = {}
        seen = set()
        for target in targets:
            label = target.get("label")
            if not isinstance(label, str) or not label or label in seen:
                raise QTestError("qTest returned invalid or ambiguous native import fields.")
            seen.add(label)
            source = aliases.get(label, label)
            if source in headers:
                column = headers.index(source) + 1
                if any(sheet.cell(row, column).value not in (None, "") for row in range(2, sheet.max_row + 1)):
                    mappings[label] = source
            if target.get("required") and label not in mappings:
                raise QTestError(f"qTest requires a populated workbook column for {label}.")
            if target.get("required") and any(
                sheet.cell(row, headers.index(source) + 1).value in (None, "")
                for row in range(2, sheet.max_row + 1)
            ):
                raise QTestError(f"qTest requires {label} for every requirement.")
        unmatched = [header for column, header in enumerate(headers, 1)
                     if header not in mappings.values()
                     and any(sheet.cell(row, column).value not in (None, "")
                             for row in range(2, sheet.max_row + 1))]
        if unmatched:
            if not preserve_unmapped or "Description" not in mappings:
                raise QTestError("Unmapped populated columns: " + ", ".join(unmatched)
                                 + ". Approve preserving metadata in Description before importing.")
            for row in range(2, sheet.max_row + 1):
                details = []
                for header in unmatched:
                    cell = sheet.cell(row, headers.index(header) + 1)
                    if cell.value not in (None, ""):
                        details.append(f"{header}: {cell.value}")
                        cell.value = None
                description = sheet.cell(row, headers.index(mappings["Description"]) + 1)
                if details:
                    description.value = str(description.value or "") + "\n\nTIP metadata\n" + "\n".join(details)
                    if len(description.value) > 32767:
                        raise QTestError("Metadata exceeds the Excel Description cell limit; no import was attempted.")
        if not sheet_name or len(sheet_name) > 31 or any(character in sheet_name for character in "\\/*?:[]"):
            raise QTestError("The destination module cannot be represented by an Excel sheet name of 1-31 characters.")
        for other in list(workbook):
            if other is not sheet:
                workbook.remove(other)
        sheet.title = sheet_name
        output = io.BytesIO()
        workbook.save(output)
        return output.getvalue(), mappings
    finally:
        workbook.close()


def _server_key(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


def qtest_requirement_url(base_url: str, project_id: int, requirement_id: str | None = None) -> str:
    url = f"{_server_key(base_url)}/p/{project_id}/portal/project#tab=requirements"
    return url if requirement_id is None else f"{url}&object=5&id={quote(str(requirement_id), safe='')}"


def _module_parent_id(module: dict) -> int | None:
    parent = module.get("parent_id", module.get("parentId"))
    if parent is None:
        return None
    if type(parent) is not int or not 0 <= parent <= 9007199254740991:
        raise QTestError("qTest returned an invalid module parent ID.")
    return parent or None


def list_qtest_modules(base_url: str, project_id: int, token: str, *, audit=None) -> dict:
    if not base_url:
        raise QTestError("Configure TIP_QTEST_BASE_URL on the backend first.")
    with httpx.Client(timeout=30, follow_redirects=False,
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}) as client:
        try:
            response = qtest_request(
                client, "GET", f"{_server_key(base_url)}/api/v3/projects/{project_id}/modules",
                params={"expand": "descendants"}, audit=audit,
                operation="module_list", project_id=project_id,
            )
        except httpx.RequestError:
            raise QTestError("Could not retrieve qTest modules. Check connectivity and project access.") from None
    if response.status_code != 200:
        raise QTestError(f"qTest module lookup returned HTTP {response.status_code}. Check project access.")
    try:
        records = response.json()
    except ValueError:
        raise QTestError("qTest returned invalid module data.") from None
    if not isinstance(records, list):
        raise QTestError("qTest returned an invalid module list.")
    # qTest installations can return nested descendants, a flat list, or
    # top-level records whose parent_id points to a project-level container.
    # Preserve explicit parent IDs instead of assuming every top-level record
    # has no parent. Reject conflicting references, cycles and duplicates.
    nodes = {}
    nested_parents = {}
    pending = [(record, None) for record in reversed(records)]
    while pending:
        record, enclosing_id = pending.pop()
        if (not isinstance(record, dict) or type(record.get("id")) is not int
                or not 0 < record["id"] <= 9007199254740991
                or not isinstance(record.get("name"), str)
                or not record["name"].strip()):
            raise QTestError("qTest returned invalid module records.")
        identifier = record["id"]
        if identifier in nodes:
            raise QTestError("qTest returned duplicate module IDs.")
        declared = _module_parent_id(record)
        if enclosing_id is not None and declared not in (None, enclosing_id):
            raise QTestError("qTest returned conflicting module parent references.")
        parent = enclosing_id if enclosing_id is not None else declared
        if parent == identifier:
            raise QTestError("qTest returned a self-referencing module.")
        children = record.get("children") or []
        if not isinstance(children, list):
            raise QTestError("qTest returned invalid child modules.")
        nodes[identifier] = {"id": identifier, "name": record["name"].strip(),
                             "parent_id": parent}
        nested_parents[identifier] = enclosing_id
        pending.extend((child, identifier) for child in reversed(children))

    # A missing parent may be an external project root, not a corrupt module.
    # Do not treat it as a verified module parent for new module creation.
    paths = {}
    visiting = set()
    def path_for(identifier):
        if identifier in paths:
            return paths[identifier]
        if identifier in visiting:
            raise QTestError("qTest returned a cyclic module hierarchy.")
        visiting.add(identifier)
        node = nodes[identifier]
        parent = node["parent_id"]
        prefix = path_for(parent) + " / " if parent in nodes else ""
        result = prefix + node["name"]
        visiting.remove(identifier)
        paths[identifier] = result
        return result

    modules = [{**node, "path": path_for(identifier),
                "parent_verified": node["parent_id"] is None or node["parent_id"] in nodes}
               for identifier, node in nodes.items()]
    return {"project_id": project_id,
            "modules": sorted(modules, key=lambda module: (module["path"].casefold(), module["id"]))}


TIP_MANAGED_MODULE_NAME = "TIP Generated Requirements"


def ensure_tip_managed_module(base_url: str, project_id: int, token: str, *, audit=None, authorize=None) -> dict:
    """Reuse a TIP folder, or create it under a verified existing root module.

    The parent is a real module ID returned by qTest, never a fabricated root ID.
    Call under the connection-session lock to avoid duplicate concurrent creations.
    """
    catalog = list_qtest_modules(base_url, project_id, token, audit=audit)
    modules = catalog["modules"]
    matches = [m for m in modules if m["name"].casefold() == TIP_MANAGED_MODULE_NAME.casefold()]
    if len(matches) > 1:
        raise QTestError("Multiple TIP-managed modules exist. Ask the qTest administrator to resolve the ambiguity before uploading.")
    if matches:
        return {"project_id": project_id, "module_id": matches[0]["id"], "module_name": matches[0]["name"]}
    # Prefer the verified Requirements root when one exists. Some qTest
    # installations expose only project-container parents, so none of the
    # listed modules has a null parent. In that case create at project root
    # by omitting parentId, rather than inventing a parent module ID.
    roots = sorted((m for m in modules if m["parent_id"] is None),
                   key=lambda m: (m["path"].casefold(), m["id"]))
    requirements_roots = [m for m in roots if m["name"].casefold() == "requirements"]
    parent_id = requirements_roots[0]["id"] if len(requirements_roots) == 1 else None
    if authorize is not None:
        authorize()
    return create_qtest_module(
        base_url, project_id, token, TIP_MANAGED_MODULE_NAME,
        parent_id, audit=audit, authorize=authorize,
    )


def ensure_application_upload_module(store: Store, base_url: str, task_id: str, project_id: int,
                                     token: str, application_name: str | None, *, audit=None, authorize=None) -> dict:
    if not base_url:
        raise QTestError("Configure TIP_QTEST_BASE_URL before uploading.")
    if not isinstance(application_name, str) or not 1 <= len(application_name.strip()) <= 500:
        raise QTestError("The saved report needs a valid Target application name before a qTest folder can be created.")
    name = application_name.strip()
    server = _server_key(base_url)
    identity = (task_id, server, project_id)
    if authorize is not None:
        authorize()
    with store.connect() as db:
        reserved = db.execute(
            "INSERT INTO qtest_upload_destinations "
            "(task_id, server, project_id, application_name, state) VALUES (?, ?, ?, ?, 'pending') "
            "ON CONFLICT(task_id, server, project_id) DO NOTHING",
            (*identity, name),
        ).rowcount == 1
        saved = db.execute(
            "SELECT * FROM qtest_upload_destinations WHERE task_id=? AND server=? AND project_id=?", identity,
        ).fetchone()
        history = db.execute(
            "SELECT state, remote_id FROM qtest_uploads WHERE task_id=? AND server=? AND project_id=?", identity,
        ).fetchall() if reserved else []
    if saved is None:
        raise QTestError("Could not reserve this report's qTest destination. No folder was created.")

    def release_reservation():
        with store.connect() as db:
            db.execute(
                "DELETE FROM qtest_upload_destinations WHERE task_id=? AND server=? AND project_id=? "
                "AND state='pending' AND module_id IS NULL", identity,
            )

    def save_destination(module: dict, state: str):
        try:
            with store.connect() as db:
                changed = db.execute(
                    "UPDATE qtest_upload_destinations SET module_id=?, module_name=?, created_parent_id=?, state=? "
                    "WHERE task_id=? AND server=? AND project_id=? AND application_name=? "
                    "AND (module_id IS NULL OR module_id IS ?)",
                    (module["module_id"], module["module_name"], module.get("parent_id"), state,
                     *identity, name, module["module_id"]),
                ).rowcount
        except sqlite3.Error as error:
            raise QTestError("Could not save the qTest folder. Check qTest before retrying; no requirements were uploaded.") from error
        if changed != 1:
            raise QTestError("The saved qTest destination changed. Check qTest before retrying; no requirements were uploaded.")

    def mark_ready(module: dict):
        try:
            with store.connect() as db:
                changed = db.execute(
                    "UPDATE qtest_upload_destinations SET state='ready' "
                    "WHERE task_id=? AND server=? AND project_id=? AND module_id IS ? AND module_name=?",
                    (*identity, module["module_id"], module["module_name"]),
                ).rowcount
        except sqlite3.Error as error:
            raise QTestError("Could not save the verified qTest destination. Check qTest before retrying.") from error
        if changed != 1:
            raise QTestError("The saved qTest destination changed. No requirements were uploaded.")

    if not reserved:
        if saved["application_name"] != name:
            raise QTestError("This report's Target application differs from its saved qTest destination. No new folder was created.")
        if saved["module_id"] is None and saved["state"] != "ready":
            raise QTestError(
                "This report's qTest folder creation is in progress or its outcome is uncertain. "
                "Check qTest before retrying; TIP will not create another folder for this report."
            )
        module = {"project_id": project_id, "module_id": saved["module_id"], "module_name": saved["module_name"]}
        if saved["module_id"] is not None:
            with httpx.Client(timeout=30, follow_redirects=False,
                              headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}) as client:
                confirmed = _validate_import_module(
                    client, f"{server}/api/v3/projects/{project_id}", project_id, saved["module_id"], task_id, audit,
                )
            parent = _module_parent_id(confirmed)
            if (confirmed.get("name") != saved["module_name"]
                    or (saved["created_parent_id"] is not None and parent is not None
                        and parent != saved["created_parent_id"])):
                raise QTestError("The saved qTest folder could not be confirmed. Check qTest before retrying; no new folder was created.")
        mark_ready(module)
        return module

    if history:
        # Older uploads have requirement IDs but no saved folder. Recover their
        # original destination rather than creating an empty or split duplicate.
        try:
            confirmed_ids = {row["remote_id"] for row in history if row["state"] == "created" and row["remote_id"]}
            if not confirmed_ids:
                raise QTestError("An earlier qTest upload has an uncertain outcome. Check qTest before retrying; no new folder was created.")
            original = None
            for remote_id in sorted(confirmed_ids):
                destination = resolve_qtest_module(base_url, project_id, token, remote_id, "requirement", audit=audit)
                if not destination["module_name"]:
                    raise QTestError("The earlier qTest folder name could not be verified. No new folder was created.")
                if original is not None and original["module_id"] != destination["module_id"]:
                    raise QTestError("Earlier uploads for this report are in different qTest folders. Check qTest before retrying; no new folder was created.")
                original = {key: destination[key] for key in ("project_id", "module_id", "module_name")}
            if original is None:
                raise QTestError("The earlier qTest upload destination could not be confirmed. No new folder was created.")
            save_destination(original, "ready")
            return original
        except QTestError:
            release_reservation()
            raise

    def authorize_creation():
        if authorize is not None:
            try:
                authorize()
            except ValueError:
                release_reservation()
                raise

    try:
        module = create_qtest_module(
            base_url, project_id, token, name, None, audit=audit, authorize=authorize_creation,
            on_created=lambda created: save_destination(created, "pending"), task_id=task_id,
        )
    except _ModuleCreationRejected:
        release_reservation()
        raise
    mark_ready(module)
    return module


def create_qtest_module(base_url: str, project_id: int, token: str, name: str,
                        parent_id: int | None = None, *, audit=None, authorize=None,
                        on_created: Callable[[dict], None] | None = None, task_id: str | None = None) -> dict:
    if not base_url or not name.strip() or len(name.strip()) > 500:
        raise QTestError("Configure qTest and supply a module name of 1 to 500 characters.")
    endpoint = f"{_server_key(base_url)}/api/v3/projects/{project_id}"
    with httpx.Client(timeout=30, follow_redirects=False,
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}) as client:
        if parent_id is not None:
            _validate_import_module(client, endpoint, project_id, parent_id, None, audit)
        if authorize is not None:
            authorize()
        try:
            response = qtest_request(
                client, "POST", f"{endpoint}/modules",
                params={"parentId": parent_id} if parent_id is not None else {},
                json={"name": name.strip()}, audit=audit,
                operation="module_create", project_id=project_id, task_id=task_id,
            )
        except httpx.RequestError:
            raise QTestError("qTest module creation could not be confirmed. Check qTest before retrying; a module may have been created.") from None
    if response.status_code != 201:
        error_type = _ModuleCreationRejected if 400 <= response.status_code < 500 and response.status_code not in {408, 429} else QTestError
        raise error_type(
            f"qTest module creation returned HTTP {response.status_code}. "
            "Check module-creation permissions and qTest before retrying. The destination was not changed."
        )
    try:
        module = response.json()
    except ValueError:
        raise QTestError("qTest returned an invalid creation response. Check qTest before retrying; a module may have been created.") from None
    if (not isinstance(module, dict) or type(module.get("id")) is not int
            or not 0 < module["id"] <= 9007199254740991 or module.get("name") != name.strip()):
        raise QTestError("qTest did not confirm the new module. Check qTest before retrying; the destination was not changed.")
    created_parent = _module_parent_id(module)
    # With parentId omitted, qTest may assign its project-container ID rather
    # than null or zero. Only an explicitly requested parent must match.
    if parent_id is not None and created_parent not in (None, parent_id):
        raise QTestError("qTest did not confirm the new module's parent. Check qTest before retrying; the destination was not changed.")
    if on_created is not None:
        on_created({"project_id": project_id, "module_id": module["id"],
                    "module_name": module["name"], "parent_id": created_parent})
    # A successful POST is not sufficient: verify the destination exists
    # before any requirements are uploaded. If verification is inconclusive,
    # stop and ask the user to inspect qTest rather than creating again.
    with httpx.Client(timeout=30, follow_redirects=False,
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}) as client:
        confirmed = _validate_import_module(client, endpoint, project_id, module["id"], task_id, audit)
    confirmed_parent = _module_parent_id(confirmed)
    if (confirmed.get("name") != name.strip()
            or (parent_id is not None and confirmed_parent not in (None, parent_id))
            or (created_parent is not None and confirmed_parent is not None and created_parent != confirmed_parent)):
        raise QTestError("qTest created a module but its destination could not be verified. Check qTest before retrying; do not create another module.")
    return {"project_id": project_id, "module_id": module["id"], "module_name": module["name"]}


def check_import_access(base_url: str, project_id: int, token: str, *, audit=None) -> dict:
    if not base_url:
        raise QTestError("Configure TIP_QTEST_BASE_URL on the backend first.")
    server = _server_key(base_url)
    project_path = f"/api/v3/projects/{project_id}"
    checks = []
    project_accessible = False
    fields_readable = False
    with httpx.Client(
        timeout=10, follow_redirects=False,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    ) as client:
        for name, path in (
            ("Token status", "/oauth/status"),
            ("Project access", project_path),
            ("Project permissions", f"{project_path}/user-profiles/current"),
            ("Requirement fields", f"{project_path}/settings/requirements/fields"),
        ):
            try:
                response = qtest_request(client, "GET", f"{server}{path}", audit=audit,
                                         operation="access_check", project_id=project_id)
            except httpx.RequestError:
                checks.append({"name": name, "path": path, "http_status": None, "response_format": None})
                continue
            try:
                body = response.json()
                response_format = "JSON"
            except ValueError:
                body = None
                response_format = "HTML" if "text/html" in response.headers.get("content-type", "").lower() else "non-JSON"
            checks.append({"name": name, "path": path, "http_status": response.status_code,
                           "response_format": response_format})
            if name == "Project access":
                project_accessible = (response.status_code == 200 and isinstance(body, dict)
                                      and type(body.get("id")) is int and body["id"] == project_id)
            elif name == "Requirement fields":
                fields_readable = response.status_code == 200 and isinstance(body, list)
    if not project_accessible:
        message = "The saved session could not confirm project access. Reconnect qTest for this project."
    elif fields_readable:
        message = "Project access and field lookup succeeded. The import must still validate worksheet mappings and creation access."
    elif checks[-1]["http_status"] == 403:
        message = (
            "Project access succeeded, but requirement field lookup was denied (HTTP 403). "
            "Full field mapping needs approved definitions. An explicitly approved project-default import "
            "can instead preserve workbook values in Description using readable project requirements. "
            "This result does not establish whether requirement creation is permitted."
        )
    else:
        message = "Project access succeeded, but field lookup did not return usable definitions. Check the field endpoint result."
    return {"project_id": project_id, "project_accessible": project_accessible,
            "fields_readable": fields_readable, "checks": checks,
            "message": message + " No import was attempted."}


def _field_allowed_values(field, server, project_id, read_array):
    label = field["label"]
    if "allowed_values" in field:
        values = field["allowed_values"]
        if not isinstance(values, list) or any(not isinstance(item, dict) for item in values):
            raise QTestError(f"qTest {label} field returned invalid allowed_values.")
        return values
    links = field.get("links", [])
    value_links = [link.get("href") for link in links
                   if isinstance(link, dict) and link.get("rel") == "allowed-values"] if isinstance(links, list) else []
    if len(value_links) != 1 or not isinstance(value_links[0], str) or not value_links[0].strip():
        raise QTestError(f"qTest {label} field has no inline allowed_values or unique allowed-values link.")
    try:
        base = urlsplit(server)
        linked = urlsplit(urljoin(server + "/", value_links[0]))
        query = parse_qs(linked.query, keep_blank_values=True, strict_parsing=True)
        path_pattern = re.escape(base.path.rstrip("/")) + (
            rf"/api/v3/(?:fields/requirements|projects/{project_id}/settings/requirements/fields)"
            r"/[1-9][0-9]*/allowed-values"
        )
        valid_link = (
            linked.scheme == base.scheme and linked.hostname == base.hostname
            and (linked.port or (443 if linked.scheme == "https" else 80))
            == (base.port or (443 if base.scheme == "https" else 80))
            and linked.username is None and linked.password is None and not linked.fragment
            and re.fullmatch(path_pattern, linked.path)
            and set(query).issubset({"page", "pageSize"})
            and all(len(values) == 1 and re.fullmatch(r"[1-9][0-9]*", values[0]) for values in query.values())
        )
    except ValueError:
        valid_link = False
    if not valid_link:
        raise QTestError(f"qTest returned an unsafe or unsupported {label} allowed-values link.")
    values_path = linked.path[len(base.path.rstrip("/")):]
    values = []
    seen_pages = set()
    page = 1
    while True:
        batch = read_array(values_path, {"page": page, "pageSize": 100})
        fingerprint = hashlib.sha256(json.dumps(batch, sort_keys=True).encode()).hexdigest()
        if batch and fingerprint in seen_pages:
            raise QTestError(f"qTest repeated an {label.lower()} page; the complete list could not be loaded.")
        seen_pages.add(fingerprint)
        values.extend(batch)
        if len(batch) < 100:
            return values
        page += 1


def list_qtest_applications(base_url: str, project_id: int, token: str, *, audit=None) -> dict:
    if not base_url:
        raise QTestError("Configure TIP_QTEST_BASE_URL on the backend first.")
    server = _server_key(base_url)
    with httpx.Client(
        timeout=30, follow_redirects=False,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    ) as client:
        def read_array(path, params=None, allow_403_fallback=False):
            try:
                response = qtest_request(
                    client, "GET", f"{server}{path}", params=params, audit=audit,
                    operation="application_lookup", project_id=project_id,
                )
            except httpx.RequestError as error:
                raise QTestError("Could not reach qTest to load application names.") from error
            # If access to field definitions is denied, return empty list to allow manual entry
            if response.status_code == 403 and allow_403_fallback:
                return []
            if response.status_code != 200:
                raise QTestError(f"qTest application lookup returned HTTP {response.status_code} at {path}.")
            try:
                data = response.json()
            except ValueError as error:
                raise QTestError("qTest application lookup returned invalid JSON.") from error
            if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
                raise QTestError("qTest application lookup returned an invalid list.")
            return data

        fields = read_array(f"/api/v3/projects/{project_id}/settings/requirements/fields", allow_403_fallback=True)
        # If access denied, return empty application list to allow manual entry
        if not fields:
            return {"project_id": project_id, "field_id": None, "applications": []}
        matches = [field for field in fields
                   if field.get("is_active") is True and isinstance(field.get("label"), str)
                   and field["label"].strip().casefold() == "application"]
        if len(matches) != 1 or type(matches[0].get("id")) is not int or matches[0]["id"] <= 0:
            raise QTestError("qTest must provide one active Application requirement field for this project.")
        field_id = matches[0]["id"]
        applications = {}
        for item in _field_allowed_values(matches[0], server, project_id, read_array):
            label = item.get("label")
            if item.get("is_active") is not True or not isinstance(label, str) or not label.strip():
                continue
            value = item.get("value")
            if type(value) not in (int, str) or not str(value).strip():
                raise QTestError("An active qTest application has no valid option value.")
            key = label.strip().casefold()
            entry = {"label": label, "value": str(value)}
            if key not in applications:
                applications[key] = entry
            elif applications[key]["value"] != entry["value"]:
                applications[key]["value"] = None
    return {"project_id": project_id, "field_id": field_id,
            "applications": sorted(applications.values(), key=lambda item: item["label"].casefold())}


def _properties(
    fields: list, requirement: dict, *, preserve_unmapped: bool = False,
    preserved_fields: set[str] | None = None, omit_unmapped: bool = False,
) -> list:
    labels = {
        "description": _plain_description(requirement),
        "status": "New",
        "type": "Functional" if requirement["type"] == "FUNCTIONAL" else "Non-functional",
        "priority": _qtest_priority(requirement.get("priority"), requirement["requirementId"]),
    }
    if "qtest_fields" in requirement:
        labels = {label.strip().casefold(): value for label, value in requirement["qtest_fields"].items()}
    elif requirement.get("parentRequirementId"):
        labels["description"] += f"\n\nTIP parent requirement: {requirement['parentRequirementId']}"
    description_label = requirement.get("qtest_description_label", "description").strip().casefold()
    by_label = {}
    for field in fields:
        if not isinstance(field, dict) or not isinstance(field.get("label"), str):
            raise QTestError("qTest returned invalid field definitions; no requirements were uploaded.")
        if field.get("is_active") is False:
            continue
        label = field["label"].strip().casefold()
        if label in by_label:
            raise QTestError("qTest returned ambiguous field labels; no requirements were uploaded.")
        by_label[label] = field
    if preserve_unmapped or omit_unmapped:
        metadata_labels = {
            label.strip().casefold(): label
            for label in requirement.get("qtest_metadata_labels", [])
        }
        preserved = {}
        for label, original_label in metadata_labels.items():
            field = by_label.get(label)
            if labels.get(label) and (
                field is None or field.get("read_only") or field.get("is_read_only")
            ):
                preserved[original_label] = labels.pop(label)
        if preserved and not omit_unmapped:
            description_field = by_label.get(description_label)
            if (not description_field or not labels.get(description_label)
                    or description_field.get("read_only") or description_field.get("is_read_only")):
                raise QTestError(
                    "An editable Description field is required to preserve TIP metadata. "
                    "No requirements were uploaded."
                )
            labels[description_label] += "\n\nTIP metadata\n" + "\n".join(
                f"{label}: {value}" for label, value in preserved.items()
            )
        if preserved_fields is not None:
            preserved_fields.update(preserved)
    if description_label in labels:
        labels[description_label] = html.escape(labels[description_label]).replace("\n", "<br/>")
    if "qtest_fields" in requirement:
        missing = sorted(label for label, value in labels.items() if value and label not in by_label)
        if missing:
            raise QTestError("qTest is missing mappings for populated workbook columns: "
                             + ", ".join(missing) + ". No requirements were uploaded.")
    for name in (() if "qtest_fields" in requirement else ("description", "status", "type")):
        if name not in by_label:
            raise QTestError(f"qTest project is missing the {name} field; no requirements were uploaded.")
    if labels.get("priority") and "priority" not in by_label:
        raise QTestError("qTest project is missing the priority field; no requirements were uploaded.")
    properties = []
    for label, field in by_label.items():
        if label == requirement.get("qtest_name_label", "name").strip().casefold():
            continue
        value = labels.get(label)
        if field.get("read_only") or field.get("is_read_only"):
            if value is not None and value != "":
                raise QTestError(f"qTest field {field['label']} is read-only; no requirements were uploaded.")
            continue
        if value is None or value == "":
            if field.get("required") and not field.get("default_value"):
                raise QTestError(
                    f"qTest requires a value for field {field['label']}; "
                    "configure or supply it before uploading."
                )
            continue
        if type(field.get("id")) is not int:
            raise QTestError(f"qTest field {field['label']} has no valid ID.")
        allowed = field.get("allowed_values", [])
        if allowed is None:
            allowed = []
        if not isinstance(allowed, list) or any(not isinstance(item, dict) for item in allowed):
            raise QTestError(f"qTest field {field['label']} returned invalid allowed_values.")
        if allowed:
            matches = [
                item for item in allowed
                if (item.get("is_active") is True if label == "application" else item.get("is_active") is not False)
                and isinstance(item.get("label"), str)
                and item["label"].strip().casefold() == value.strip().casefold()
            ]
            if (len(matches) != 1 or type(matches[0].get("value")) not in (int, str)
                    or not str(matches[0]["value"]).strip()):
                raise QTestError(f"qTest field {field['label']} does not allow {value!r}.")
            option_value = matches[0]["value"]
            if field.get("multiple") is True:
                if field.get("attribute_type") == "ArrayNumber":
                    if not re.fullmatch(r"-?[0-9]+", str(option_value)):
                        raise QTestError(f"qTest field {field['label']} returned an invalid numeric option code.")
                    option_value = int(option_value)
                value = json.dumps([option_value], separators=(",", ":"))
            else:
                value = str(option_value)
        elif field.get("constrained") or label in {"status", "type", "priority"}:
            raise QTestError(f"qTest field {field['label']} has no available allowed values.")
        properties.append({"field_id": field["id"], "field_value": value})
    return properties


def supplied_fields(mapping: dict, base_url: str, project_id: int) -> list:
    if (not isinstance(mapping, dict)
            or not isinstance(mapping.get("server_url"), str)
            or _server_key(mapping["server_url"]) != _server_key(base_url)
            or type(mapping.get("project_id")) is not int
            or mapping["project_id"] != project_id
            or mapping.get("object_type") != "requirements"):
        raise QTestError("The field mapping must match this qTest server, project, and requirements object type.")
    fields = mapping.get("fields")
    if not isinstance(fields, list) or not fields or len(fields) > 500:
        raise QTestError("The field mapping must contain 1-500 complete project field definitions.")
    identifiers = set()
    labels = set()
    for field in fields:
        if (not isinstance(field, dict) or type(field.get("id")) is not int or field["id"] <= 0
                or not isinstance(field.get("label"), str) or not field["label"].strip()
                or field["id"] in identifiers or field["label"].strip().casefold() in labels):
            raise QTestError("The field mapping contains invalid or duplicate field IDs or labels.")
        identifiers.add(field["id"])
        labels.add(field["label"].strip().casefold())
        if any(type(field.get(flag)) is not bool for flag in ("required", "is_active", "constrained")):
            raise QTestError("Each mapped field must specify boolean required, is_active, and constrained flags.")
        if any(flag in field and type(field[flag]) is not bool for flag in ("read_only", "is_read_only")):
            raise QTestError("Mapped field read-only flags must be booleans.")
        allowed = field.get("allowed_values")
        if not isinstance(allowed, list) or any(
            not isinstance(item, dict) or not isinstance(item.get("label"), str)
            or type(item.get("value")) not in (str, int)
            or ("is_active" in item and type(item["is_active"]) is not bool)
            for item in allowed
        ):
            raise QTestError("Each mapped field must contain valid allowed_values, or an empty list for free text.")
    return fields


def _validate_import_module(client, endpoint, project_id, module_id, task_id, audit):
    try:
        response = qtest_request(
            client, "GET", f"{endpoint}/modules/{module_id}", audit=audit,
            operation="module_lookup", project_id=project_id, task_id=task_id,
        )
    except httpx.RequestError as error:
        raise QTestError(
            f"Could not verify qTest module {module_id} in project {project_id}. No requirements were uploaded."
        ) from error
    if response.status_code != 200:
        raise QTestError(
            f"Cannot verify qTest module {module_id} in project {project_id} (HTTP {response.status_code}). "
            "Check the destination folder in qTest: use its numeric API ID, "
            "not a requirement ID or its MD display number. The module must also be accessible to your token. "
            "No requirements were uploaded."
        )
    try:
        module = response.json()
    except ValueError as error:
        raise QTestError("qTest returned invalid module data. No requirements were uploaded.") from error
    if not isinstance(module, dict) or type(module.get("id")) is not int or module["id"] != module_id:
        raise QTestError("qTest did not confirm the selected module ID. No requirements were uploaded.")
    return module


def resolve_qtest_module(base_url: str, project_id: int, token: str, reference: str,
                         reference_type: str, *, audit=None) -> dict:
    if not base_url or reference_type not in {"requirement", "module", "url"}:
        raise QTestError("Configure qTest and select a requirement or module reference.")
    server = _server_key(base_url)
    source = reference.strip()
    if reference_type == "url" and re.fullmatch(r"[0-9]+", source):
        raise QTestError("Paste the full qTest URL, not a numeric ID.")
    if not re.fullmatch(r"[0-9]+", source):
        configured = urlsplit(server)
        supplied = urlsplit(source)
        if (supplied.scheme != configured.scheme or supplied.netloc.lower() != configured.netloc.lower()
                or supplied.username is not None or supplied.password is not None or supplied.query):
            raise QTestError("Use a qTest ID or URL from the configured server without credentials or query parameters.")
        prefix = configured.path.rstrip("/")
        api_match = re.fullmatch(re.escape(prefix) + r"/api/v3/projects/([0-9]+)/(requirements|modules)/([0-9]+)/?", supplied.path)
        if api_match:
            if int(api_match[1]) != project_id:
                raise QTestError("The qTest URL belongs to a different project.")
            reference_type = "requirement" if api_match[2] == "requirements" else "module"
            source = api_match[3]
        elif supplied.path == f"{prefix}/p/{project_id}/portal/project":
            fragment = parse_qs(supplied.fragment)
            if (fragment.get("tab") != ["requirements"] or fragment.get("object") not in (["0"], ["5"])
                    or len(fragment.get("id", [])) != 1):
                raise QTestError("Use a requirement or folder URL for the connected project.")
            reference_type = "module" if fragment["object"] == ["0"] else "requirement"
            source = fragment["id"][0]
        else:
            raise QTestError("Use a requirement or module URL for the connected project.")
    if not re.fullmatch(r"[0-9]+", source) or not 0 < int(source) <= 9007199254740991:
        raise QTestError("Enter a positive numeric qTest ID, not an RQ or MD display number.")
    source_id = int(source)
    endpoint = f"{server}/api/v3/projects/{project_id}"
    with httpx.Client(timeout=15, follow_redirects=False,
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}) as client:
        module_id = source_id
        if reference_type == "requirement":
            try:
                response = qtest_request(client, "GET", f"{endpoint}/requirements/{source_id}",
                                         audit=audit, operation="module_resolve", project_id=project_id)
                if response.status_code != 200:
                    raise QTestError(f"qTest requirement lookup returned HTTP {response.status_code}. The destination was not changed.")
                requirement = response.json()
            except httpx.RequestError:
                raise QTestError("Could not reach qTest to resolve the requirement. The destination was not changed.") from None
            except ValueError as error:
                if isinstance(error, QTestError):
                    raise
                raise QTestError("qTest returned invalid requirement data. The destination was not changed.") from None
            if (not isinstance(requirement, dict) or type(requirement.get("id")) is not int
                    or requirement["id"] != source_id or "parent_id" not in requirement):
                raise QTestError("qTest did not confirm the requirement and its parent module.")
            module_id = requirement["parent_id"]
            if module_id is None or (type(module_id) is int and module_id == 0):
                return {"project_id": project_id, "module_id": None, "module_name": "Requirements / Project root",
                        "source_id": source_id, "source_type": reference_type}
            if type(module_id) is not int or not 0 < module_id <= 9007199254740991:
                raise QTestError("qTest returned an invalid parent module ID.")
        module = _validate_import_module(client, endpoint, project_id, module_id, None, audit)
        return {"project_id": project_id, "module_id": module_id,
                "module_name": module.get("name") if isinstance(module.get("name"), str) else "",
                "source_id": source_id, "source_type": reference_type}


def _observed_core_properties(records: list, requirements: list[dict], *, omit_unmapped=False) -> list[list[dict]]:
    workbook_values = []
    for requirement in requirements:
        workbook = requirement.get("qtest_fields")
        if not isinstance(workbook, dict):
            raise QTestError("Field-value discovery requires a validated workbook; no requirements were uploaded.")
        workbook_values.append({label.strip().casefold(): value for label, value in workbook.items()})
    names = {"description", "status", "type", "application", "testable"}
    if any(values.get("priority", "").strip() for values in workbook_values):
        names.add("priority")
    identifiers: dict[str, set[int]] = {name: set() for name in names}
    options: dict[str, dict[str, set[str]]] = {name: {} for name in names}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("properties"), list):
            raise QTestError("qTest returned invalid field discovery data; no requirements were uploaded.")
        for field in record["properties"]:
            if not isinstance(field, dict):
                raise QTestError("qTest returned invalid field discovery data; no requirements were uploaded.")
            name = str(field.get("field_name", "")).strip().casefold()
            if name not in names:
                continue
            identifier = field.get("field_id")
            if type(identifier) is not int or identifier <= 0:
                raise QTestError("qTest returned an invalid field ID; no requirements were uploaded.")
            identifiers[name].add(identifier)
            if name == "description":
                continue
            display = field.get("field_value_name")
            value = field.get("field_value")
            if not isinstance(display, str) or not display.strip() or type(value) not in (str, int):
                continue
            value = str(value)
            if not value.strip():
                continue
            if name == "application" and display.startswith("[") and display.endswith("]"):
                try:
                    selected = json.loads(value)
                except ValueError:
                    continue
                if not isinstance(selected, list) or len(selected) != 1:
                    continue
                display = display[1:-1]
            key = "|".join(part.strip().casefold() for part in display.split("|"))
            options[name].setdefault(key, set()).add(value)
    missing = sorted(name for name in names if not identifiers[name])
    if missing:
        raise QTestError("Cannot discover qTest field IDs for: " + ", ".join(missing)
                         + ". Provide approved field definitions. No requirements were uploaded.")
    if any(len(values) != 1 for values in identifiers.values()):
        raise QTestError("qTest returned ambiguous field IDs; no requirements were uploaded.")
    field_ids = {name: next(iter(values)) for name, values in identifiers.items()}
    if len(set(field_ids.values())) != len(field_ids):
        raise QTestError("qTest returned conflicting field IDs; no requirements were uploaded.")
    prepared = []
    for requirement, values in zip(requirements, workbook_values):
        properties = _project_default_properties(
            requirement, field_ids["description"], use_defaults=False, omit_unmapped=omit_unmapped,
        )
        for name in ("status", "priority", "type", "application", "testable"):
            expected = values.get(name, "").strip()
            if name == "priority" and not expected:
                continue
            if not expected:
                raise QTestError(f"The workbook has no {name} value for {requirement['requirementId']}. "
                                 "Supply an approved value before importing; no requirements were uploaded.")
            key = "|".join(part.strip().casefold() for part in expected.split("|"))
            candidates = options[name].get(key, set())
            if name == "application" and "|" not in key and re.fullmatch(r"apm[0-9]+", key):
                matches = [codes for label, codes in options[name].items() if label.split("|", 1)[0] == key]
                candidates = matches[0] if len(matches) == 1 else set()
            if len(candidates) != 1:
                raise QTestError(f"No unambiguous qTest API value was found for workbook field {name} "
                                 f"on {requirement['requirementId']}. Provide approved field definitions or "
                                 "a readable requirement using that exact option. No requirements were uploaded.")
            properties.append({"field_id": field_ids[name], "field_value": next(iter(candidates))})
        prepared.append(properties)
    return prepared


def _discover_core_properties(client, endpoint, project_id, task_id, audit, requirements, *, omit_unmapped=False):
    records = []
    page = 1
    seen_pages: set[bytes] = set()
    while True:
        try:
            response = qtest_request(
                client, "GET", f"{endpoint}/requirements", audit=audit,
                operation="requirement_field_discovery", project_id=project_id, task_id=task_id,
                params={"page": page, "size": 100},
            )
            if response.status_code != 200:
                raise QTestError(f"qTest field-value discovery returned HTTP {response.status_code}; no requirements were uploaded.")
            batch = response.json()
        except httpx.RequestError:
            raise QTestError("Could not read qTest field values; no requirements were uploaded.") from None
        except ValueError as error:
            if isinstance(error, QTestError):
                raise
            raise QTestError("qTest returned invalid field-value discovery data; no requirements were uploaded.") from None
        if not isinstance(batch, list) or len(batch) > 100:
            raise QTestError("qTest returned invalid field-value discovery data; no requirements were uploaded.")
        if batch:
            fingerprint = hashlib.sha256(json.dumps(batch, sort_keys=True).encode("utf-8")).digest()
            if fingerprint in seen_pages:
                raise QTestError("qTest repeated a requirement discovery page; the complete scan could not be verified. No requirements were uploaded.")
            seen_pages.add(fingerprint)
        records.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return _observed_core_properties(records, requirements, omit_unmapped=omit_unmapped)


def _discover_description_field(client, endpoint, project_id, task_id, audit):
    try:
        response = qtest_request(
            client, "GET", f"{endpoint}/requirements", audit=audit,
            operation="requirement_field_discovery", project_id=project_id, task_id=task_id,
            params={"page": 1, "size": 20},
        )
    except httpx.RequestError as error:
        raise QTestError("Could not read qTest requirements for field discovery; no requirements were uploaded.") from error
    if response.status_code != 200:
        raise QTestError(f"qTest requirement discovery returned HTTP {response.status_code}; no requirements were uploaded.")
    try:
        records = response.json()
    except ValueError as error:
        raise QTestError("qTest returned invalid requirement discovery data; no requirements were uploaded.") from error
    if not isinstance(records, list):
        raise QTestError("qTest returned invalid requirement discovery data; no requirements were uploaded.")
    identifiers = set()
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("properties"), list):
            raise QTestError("qTest returned invalid requirement properties; no requirements were uploaded.")
        for field in record["properties"]:
            if not isinstance(field, dict):
                raise QTestError("qTest returned invalid requirement properties; no requirements were uploaded.")
            if str(field.get("field_name", "")).strip().casefold() == "description":
                identifier = field.get("field_id")
                if type(identifier) is not int or identifier <= 0:
                    raise QTestError("qTest returned an invalid Description field ID; no requirements were uploaded.")
                identifiers.add(identifier)
    if len(identifiers) != 1:
        raise QTestError(
            "Could not discover one unambiguous Description field from existing project requirements. "
            "Ask your qTest administrator for approved field definitions. No requirements were uploaded."
        )
    return identifiers.pop()


def _project_default_properties(requirement, description_id, *, use_defaults=True, omit_unmapped=False):
    values = requirement.get("qtest_fields")
    description_label = requirement.get("qtest_description_label")
    if not isinstance(values, dict) or not isinstance(description_label, str):
        raise QTestError("Project-default import requires the validated generated workbook; no requirements were uploaded.")
    description = values.get(description_label, "")
    if not omit_unmapped:
        details = [f"{label}: {value}" for label, value in values.items() if label != description_label]
        heading = "TIP source workbook values (qTest field defaults apply)" if use_defaults else "TIP source workbook values"
        description += "\n\n" + heading + "\n" + "\n".join(details)
    return [{"field_id": description_id, "field_value": html.escape(description).replace("\n", "<br/>")}]


def validate_qtest_upload(
    base_url: str, project_id: int, requirements: list[dict],
    *, field_mapping: dict | None = None, preserve_unmapped: bool = False,
    allow_project_defaults: bool = False, allow_observed_fields: bool = False,
    omit_unmapped: bool = False,
) -> list[dict] | None:
    if type(preserve_unmapped) is not bool:
        raise QTestError("Preserving TIP metadata must be explicitly enabled.")
    if type(omit_unmapped) is not bool or (omit_unmapped and preserve_unmapped):
        raise QTestError("Choose either preservation or omission of unmapped metadata, not both.")
    if omit_unmapped and any(not isinstance(item.get("qtest_fields"), dict) for item in requirements):
        raise QTestError("Omitting unmapped metadata requires a validated workbook.")
    if type(allow_project_defaults) is not bool or (allow_project_defaults and not (preserve_unmapped or omit_unmapped)):
        raise QTestError("Using qTest defaults requires explicit approval to preserve or omit unmapped workbook values.")
    if (type(allow_observed_fields) is not bool or (allow_observed_fields and not (preserve_unmapped or omit_unmapped))
            or (allow_observed_fields and allow_project_defaults)):
        raise QTestError("Observed-field import requires explicit metadata preservation or omission and cannot use the Name/Description-only fallback.")
    if not base_url:
        raise QTestError("Configure TIP_QTEST_BASE_URL on the backend before uploading.")
    if not requirements:
        raise QTestError("This analysis has no requirements to upload.")
    if len({item["requirementId"] for item in requirements}) != len(requirements):
        raise QTestError("The analysis has duplicate requirement IDs; no requirements were uploaded.")
    if any(not isinstance(item.get("name"), str) or not 1 <= len(item["name"]) <= 500
           for item in requirements):
        raise QTestError("Every requirement must have a name of 1–500 characters.")
    return supplied_fields(field_mapping, base_url, project_id) if field_mapping is not None else None


def upload_requirements(
    store: Store, base_url: str, task_id: str, project_id: int,
    token: str, requirements: list[dict], module_id: int | None,
    *, field_mapping: dict | None = None, preserve_unmapped: bool = False,
    allow_project_defaults: bool = False, allow_observed_fields: bool = False,
    omit_unmapped: bool = False, audit=None,
) -> dict:
    mapped_fields = validate_qtest_upload(
        base_url, project_id, requirements, field_mapping=field_mapping, preserve_unmapped=preserve_unmapped,
        allow_project_defaults=allow_project_defaults, allow_observed_fields=allow_observed_fields,
        omit_unmapped=omit_unmapped,
    )
    server = _server_key(base_url)
    endpoint = f"{server}/api/v3/projects/{project_id}"
    with httpx.Client(
        timeout=30, follow_redirects=False,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    ) as client:
        description_id = None
        observed_properties = None
        if mapped_fields is not None:
            fields = mapped_fields
        else:
            try:
                fields_response = qtest_request(client, "GET", f"{endpoint}/settings/requirements/fields",
                                                audit=audit, operation="field_lookup", project_id=project_id,
                                                task_id=task_id)
            except httpx.RequestError as error:
                raise QTestError("Could not reach qTest field settings; no requirements were uploaded.") from error
            # Auto-enable observed-field fallback when omit_unmapped is true and field-settings access is denied
            if fields_response.status_code == 403 and omit_unmapped and not allow_observed_fields:
                allow_observed_fields = True
            if fields_response.status_code == 403 and allow_observed_fields:
                if module_id is not None:
                    _validate_import_module(client, endpoint, project_id, module_id, task_id, audit)
                observed_properties = _discover_core_properties(
                    client, endpoint, project_id, task_id, audit, requirements, omit_unmapped=omit_unmapped,
                )
                description_id = observed_properties[0][0]["field_id"]
                fields = []
            elif fields_response.status_code == 403 and allow_project_defaults:
                if module_id is not None:
                    _validate_import_module(client, endpoint, project_id, module_id, task_id, audit)
                description_id = _discover_description_field(client, endpoint, project_id, task_id, audit)
                fields = []
            elif fields_response.status_code == 403:
                raise QTestError(
                    "Upload blocked: qTest returned HTTP 403 for requirement field mappings. "
                    "Ask your qTest administrator for field-settings access or complete, approved "
                    "project field definitions for the optional field mapping. "
                    "Creation permissions have not been tested. No requirements were uploaded."
                )
            elif fields_response.status_code != 200:
                raise QTestError(
                    f"qTest field settings returned HTTP {fields_response.status_code}; "
                    + ("qTest rejected the credentials or project access. " if fields_response.status_code == 401 else "")
                    + "check the token, project ID, and privileges. No requirements were uploaded."
                )
            else:
                try:
                    fields = fields_response.json()
                except ValueError as error:
                    raise QTestError("qTest returned invalid field settings; no requirements were uploaded.") from error
        if not isinstance(fields, list):
            raise QTestError("qTest returned invalid field settings; no requirements were uploaded.")

        def read_values(path, params):
            try:
                response = qtest_request(
                    client, "GET", f"{server}{path}", params=params, audit=audit,
                    operation="allowed_values_lookup", project_id=project_id, task_id=task_id,
                )
            except httpx.RequestError as error:
                raise QTestError("Could not reach qTest allowed values; no requirements were uploaded.") from error
            if response.status_code != 200:
                raise QTestError(f"qTest allowed-values lookup returned HTTP {response.status_code} at {path}; no requirements were uploaded.")
            try:
                values = response.json()
            except ValueError as error:
                raise QTestError("qTest returned invalid allowed-values JSON; no requirements were uploaded.") from error
            if not isinstance(values, list) or any(not isinstance(value, dict) for value in values):
                raise QTestError("qTest returned an invalid allowed-values list; no requirements were uploaded.")
            return values

        populated_labels = set()
        for item in requirements:
            if "qtest_fields" in item:
                populated_labels.update(label.strip().casefold() for label, value in item["qtest_fields"].items() if value)
            else:
                populated_labels.update({"description", "status", "type"})
                if item.get("priority"):
                    populated_labels.add("priority")
        resolved_fields = []
        for field in fields:
            if (isinstance(field, dict) and isinstance(field.get("label"), str)
                    and field["label"].strip().casefold() in populated_labels
                    and field.get("is_active") is not False
                    and not (field.get("read_only") or field.get("is_read_only"))
                    and isinstance(field.get("links"), list)
                    and any(isinstance(link, dict) and link.get("rel") == "allowed-values" for link in field["links"])):
                field = {**field, "allowed_values": _field_allowed_values(field, server, project_id, read_values),
                         "constrained": True}
            resolved_fields.append(field)
        fields = resolved_fields
        preserved_fields: set[str] = set()
        try:
            prepared = []
            for index, item in enumerate(requirements):
                if observed_properties is not None:
                    properties = observed_properties[index]
                elif description_id is not None:
                    properties = _project_default_properties(item, description_id, omit_unmapped=omit_unmapped)
                else:
                    properties = _properties(
                        fields, item, preserve_unmapped=preserve_unmapped, preserved_fields=preserved_fields,
                        omit_unmapped=omit_unmapped,
                    )
                prepared.append((item, {"name": item["name"], "properties": properties}))
        except ValueError as error:
            raise QTestError(str(error)) from error
        notices = {"warnings": [
            ("Unmapped or read-only TIP metadata was omitted from qTest and remains in the workbook: "
             if omit_unmapped else "TIP metadata was preserved in Description instead of separate qTest fields: ")
            + ", ".join(sorted(preserved_fields)) + ". qTest assigns its own system requirement IDs."
        ]} if preserved_fields else {}
        if observed_properties is not None:
            notices = {"warnings": [
                "Field settings were denied (HTTP 403). Name, Description, Status, Priority, Type, Application, "
                "and Testable are mapped when populated using exact field IDs and option values observed in existing project "
                     "requirements. "
                     + ("Description contains only the Excel Description cell. Other unmapped values remain in the workbook, not in qTest. "
                         if omit_unmapped else "Other populated workbook values, including optional Sprint and Project Details, are preserved in Description. ")
                     + "Observed values do not prove a complete writable schema; "
                "additional server-required fields can still reject creation. Saved mapped values are verified."
            ]}
            unspecified_priorities = sum(
                not any(label.strip().casefold() == "priority" and value.strip()
                        for label, value in item["qtest_fields"].items())
                for item in requirements
            )
            if unspecified_priorities:
                notices["warnings"].append(
                    f"Priority was unspecified for {unspecified_priorities} requirement(s) and was not assigned. "
                    "qTest may apply a default or reject creation if Priority is mandatory; TIP did not choose a value."
                )
        elif description_id is not None:
            notices = {"warnings": [
                "Field settings were denied (HTTP 403). This import sets Name and Description only. "
                     + ("Description contains only the Excel Description cell; other workbook values are not uploaded. "
                         if omit_unmapped else "Every other populated workbook value is preserved in Description, not assigned to its separate qTest field. ")
                     + "qTest applies its own defaults, including Status; review the created records."
            ]}
        created = []
        skipped = []

        def stopped(message: str) -> dict:
            return {"success": False, "message": message,
                    "created": created, "already_uploaded": skipped,
                    "total_requirements": len(requirements),
                    "remaining_requirements": len(requirements) - len(created) - len(skipped),
                    **notices}

        for item, payload in prepared:
            identity = (task_id, server, project_id, item["requirementId"])
            with store.connect() as db:
                row = db.execute(
                    "SELECT state, remote_id FROM qtest_uploads "
                    "WHERE task_id=? AND server=? AND project_id=? AND requirement_id=?",
                    identity,
                ).fetchone()
                if row and row["state"] == "created":
                    skipped.append({"requirement_id": identity[3], "qtest_id": row["remote_id"]})
                    continue
                if row and row["state"] == "pending":
                    return stopped(
                        f"Upload outcome for {identity[3]} is uncertain. Check qTest before "
                        "retrying; TIP will not risk creating a duplicate."
                    )
                try:
                    db.execute(
                        "INSERT INTO qtest_uploads VALUES (?, ?, ?, ?, 'pending', NULL)",
                        identity,
                    )
                except sqlite3.IntegrityError:
                    return stopped("A qTest upload is already in progress.")
            try:
                response = qtest_request(
                    client, "POST", f"{endpoint}/requirements", audit=audit,
                    operation="requirement_create", project_id=project_id, task_id=task_id,
                    params={"parentId": module_id} if module_id is not None else None,
                    json=payload,
                )
            except httpx.RequestError:
                return stopped(
                    f"Connection failed while uploading {identity[3]}; the outcome is uncertain. "
                    "Check qTest before retrying."
                )
            if not 200 <= response.status_code < 300:
                if 400 <= response.status_code < 500 and response.status_code not in {408, 429}:
                    with store.connect() as db:
                        db.execute(
                            "DELETE FROM qtest_uploads WHERE task_id=? AND server=? "
                            "AND project_id=? AND requirement_id=? AND state='pending'", identity,
                        )
                return stopped(
                    f"qTest returned HTTP {response.status_code} while uploading {identity[3]}. "
                    + (qtest_validation_error(response)["validation_hint"] + " " if response.status_code == 400 else "")
                    + ("qTest rejected the credentials or project access. " if response.status_code == 401 else "")
                    +
                    f"{len(created)} requirements were created in this attempt; check qTest "
                    "before retrying, especially after server errors."
                )
            try:
                remote = response.json()
                remote_id = remote["id"]
                if not isinstance(remote_id, int) or isinstance(remote_id, bool):
                    raise ValueError("Invalid qTest ID")
            except (ValueError, KeyError, TypeError):
                return stopped(
                    f"qTest accepted {identity[3]} but returned no valid ID; the outcome is "
                    "uncertain. Check qTest before retrying."
                )
            if description_id is not None:
                verification_error = (
                    f"qTest returned record ID {remote_id} for {identity[3]}, but its saved Name, "
                    "Description, or destination could not be verified. Check qTest before retrying; "
                    "TIP will not risk creating a duplicate."
                )
                try:
                    verified_response = qtest_request(
                        client, "GET", f"{endpoint}/requirements/{remote_id}", audit=audit,
                        operation="requirement_verify", project_id=project_id, task_id=task_id,
                    )
                    if verified_response.status_code != 200:
                        return stopped(verification_error)
                    verified = verified_response.json()
                    if (not isinstance(verified, dict) or verified.get("id") != remote_id
                            or verified.get("name") != payload["name"]
                            or (module_id is not None and verified.get("parent_id") != module_id)
                            or not isinstance(verified.get("properties"), list)):
                        return stopped(verification_error)
                    descriptions = [field.get("field_value") for field in verified["properties"]
                                    if isinstance(field, dict) and field.get("field_id") == description_id]
                    if (len(descriptions) != 1 or not isinstance(descriptions[0], str)
                            or " ".join(strip_html(descriptions[0]).split()) != " ".join(
                                strip_html(payload["properties"][0]["field_value"]).split()
                            )):
                        return stopped(verification_error)
                    if observed_properties is not None:
                        for expected in payload["properties"][1:]:
                            saved_values = [field.get("field_value") for field in verified["properties"]
                                            if isinstance(field, dict) and field.get("field_id") == expected["field_id"]]
                            if len(saved_values) != 1 or str(saved_values[0]) != expected["field_value"]:
                                return stopped(
                                    f"qTest returned record ID {remote_id}, but a mapped field did not match the workbook. "
                                    "Check qTest before retrying; TIP will not risk creating a duplicate."
                                )
                except (httpx.RequestError, ValueError):
                    return stopped(verification_error)
            with store.connect() as db:
                db.execute(
                    "UPDATE qtest_uploads SET state='created', remote_id=? "
                    "WHERE task_id=? AND server=? AND project_id=? AND requirement_id=?",
                    (str(remote_id), *identity),
                )
            created.append({"requirement_id": identity[3], "qtest_id": str(remote_id)})
        return {"success": True, "message": f"All {len(requirements)} requirements are uploaded.",
            "created": created, "already_uploaded": skipped,
            "total_requirements": len(requirements), "remaining_requirements": 0, **notices}
