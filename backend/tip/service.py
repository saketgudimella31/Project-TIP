import hashlib
import logging
import threading
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from itertools import islice
from pathlib import PurePosixPath
from typing import BinaryIO, Callable

import httpx
from pydantic import ValidationError

from .config import Settings
from .consolidation import consolidate_analysis
from .batching import AnalysisAccumulator, iter_artifact_batches
from .documents import (
    DocumentBundle,
    create_document,
    ensure_source_component_diagram,
    render_generated_diagrams,
)
from .extraction import Extractor, jira_stories, safe_path, source_directory
from .gateway import QUOTA_EXHAUSTED_CODES, Gateway, GatewayError, model_body
from .models import AnalysisOptions, AnalysisResult, Artifact, InputContext, SourceType, SupportingInputs
from .storage import Store, now
from .validation import add_backend_warnings, validate_merged_result, validate_result
from codebase_rag.services.knowledge.local_store import EmbeddingError
from .outputs import (
    OutputBundle,
    canonical_json_bytes,
    canonical_requirements,
    create_final_document,
    create_qtest_workbook,
)

logger = logging.getLogger(__name__)
MIN_ADAPTIVE_CHUNK_CHARACTERS = 1_000


class Cancelled(Exception):
    pass


class AdaptiveGatewayLimiter:
    def __init__(self, maximum: int):
        self.maximum = maximum
        self.limit = min(2, maximum)
        self.active = 0
        self.cooldown_until = 0.0
        self.successes_since_change = 0
        self.condition = threading.Condition()

    def acquire(self, check):
        while True:
            check()
            with self.condition:
                now = time.monotonic()
                if now >= self.cooldown_until and self.active < self.limit:
                    self.active += 1
                    return
                self.condition.wait(timeout=0.1)

    def release(self, *, success: bool, retry_after: float | None = None):
        with self.condition:
            if self.active < 1:
                raise RuntimeError("Gateway limiter released without an active request")
            self.active -= 1
            now = time.monotonic()
            if retry_after is not None:
                self.limit = max(1, self.limit // 2)
                self.successes_since_change = 0
                self.cooldown_until = max(
                    self.cooldown_until, now + max(0.0, retry_after),
                )
            elif success and now >= self.cooldown_until and self.limit < self.maximum:
                self.successes_since_change += 1
                if self.successes_since_change >= self.limit:
                    self.limit += 1
                    self.successes_since_change = 0
            self.condition.notify_all()


@dataclass
class Upload:
    name: str
    content: bytes
    kind: SourceType
    stream: BinaryIO | None = None
    size: int = 0

    def artifacts(self, extractor: Extractor):
        if self.stream is None:
            yield from extractor.extract(self.name, self.content, self.kind)
            return
        self.stream.seek(0)
        yield from extractor.iter_file(
            self.name, self.stream, self.kind, file_size=self.size,
        )

    def close(self):
        if self.stream is not None:
            self.stream.close()


def repo_identifier(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()[:20]


class TaskManager:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        gateway: Gateway,
    ):
        self.settings = settings
        self.store = store
        self.gateway = gateway
        self.executor = ThreadPoolExecutor(
            max_workers=settings.max_concurrent_tasks, thread_name_prefix="tip"
        )
        self.gateway_slots = AdaptiveGatewayLimiter(
            settings.analysis_batch_concurrency
        )
        self.lock = threading.RLock()
        self.events: dict[str, threading.Event] = {}
        self.cleanups: dict[str, Callable[[], None]] = {}

    def submit(self, metadata: dict, operation, cleanup: Callable[[], None] | None = None):
        with self.lock:
            if len(self.events) >= self.settings.max_concurrent_tasks * 4:
                raise ValueError("Task queue is full; wait for an existing task to finish")
            task = self.store.create(metadata)
            event = threading.Event()
            self.events[task["task_id"]] = event
            if cleanup is not None:
                self.cleanups[task["task_id"]] = cleanup
            self.executor.submit(self.run, task["task_id"], event, operation)
        return task

    def check(self, task_id: str):
        event = self.events.get(task_id)
        if event and event.is_set():
            raise Cancelled()

    def _wait_for_gateway_retry(self, task_id: str, delay: float):
        event = self.events.get(task_id)
        if event is not None and event.wait(delay):
            raise Cancelled()
        if event is None:
            time.sleep(delay)
        self.check(task_id)

    def progress(self, task_id: str, progress: int, message: str):
        with self.lock:
            self.check(task_id)
            self.store.update(task_id, status="running", progress=progress, message=message)

    def run(self, task_id, event, operation):
        start = time.monotonic()
        try:
            with self.lock:
                self.check(task_id)
                self.store.update(task_id, status="running", started_at=now())
            result, document = operation(task_id)   
            business_document = None
            canonical_json = None
            qtest_xlsx = None
            if isinstance(document, OutputBundle):
                canonical_json = document.canonical_json
                qtest_xlsx = document.qtest_xlsx
                document = document.document
            elif isinstance(document, DocumentBundle):
                canonical_json = document.canonical_json
                qtest_xlsx = document.qtest_xlsx
                business_document = document.business
                document = document.technical   
            result["duration_ms"] = round((time.monotonic() - start) * 1000)
            with self.lock:
                self.check(task_id)
                self.store.complete(
                    task_id,
                    result,
                    document,
                    business_document,
                    canonical_json=canonical_json,
                    qtest_xlsx=qtest_xlsx,
                )
        except Cancelled:
            pass
        except Exception as error:
            missing_name = None
            if isinstance(error, ValidationError):
                message = "Model/input schema validation failed: " + "; ".join(
                    f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
                    for item in error.errors(include_input=False)[:8]
                )
            elif isinstance(error, httpx.RemoteProtocolError):
                message = (
                    "Remote service closed the connection without a valid HTTP response "
                    "(RemoteProtocolError); verify the configured endpoint, request signing, "
                    "and network/proxy/VPN connectivity."
                )
            elif isinstance(error, httpx.HTTPError):
                message = f"An integration request failed ({type(error).__name__}); check connectivity"
            elif isinstance(error, FileNotFoundError):
                missing_name = (
                    PurePosixPath(str(error.filename).replace("\\", "/")).name
                    if error.filename else "unknown item"
                )
                message = f"Required file or executable not found: {missing_name}"
            elif isinstance(error, (ValueError, EmbeddingError)):
                message = str(error)
            else:
                message = f"Processing failed ({type(error).__name__}); see backend configuration"
            # Keep diagnostics useful without logging secrets, source content, or absolute paths.
            if missing_name:
                logger.error(
                    "Task %s failed: %s (missing %s)",
                    task_id, type(error).__name__, missing_name,
                )
            elif isinstance(error, httpx.RemoteProtocolError):
                logger.error("Task %s failed: %s", task_id, message)
            else:
                logger.error("Task %s failed: %s", task_id, type(error).__name__)
            with self.lock:
                if not event.is_set():
                    self.store.update(
                        task_id, status="failed", progress=100, message="Failed",
                        error=message, completed_at=now(),
                    )
        finally:
            with self.lock:
                self.events.pop(task_id, None)
                cleanup = self.cleanups.pop(task_id, None)
            if cleanup is not None:
                try:
                    cleanup()
                except OSError:
                    logger.exception("Task %s could not clean up staged uploads", task_id)

    def cancel(self, task_id: str):
        with self.lock:
            task = self.store.get(task_id)
            if not task:
                raise KeyError(task_id)
            if task["status"] not in {"pending", "running"}:
                raise ValueError("Only queued or running tasks can be cancelled")
            event = self.events.get(task_id)
            if event:
                event.set()
            return self.store.update(
                task_id, status="cancelled", completed_at=now(),
                message="Cancelled; any in-flight integration call may finish but will not publish results",
            )

    def close(self):
        with self.lock:
            for task_id in list(self.events):
                task = self.store.get(task_id)
                if task and task["status"] in {"pending", "running"}:
                    self.cancel(task_id)
        self.executor.shutdown(wait=True, cancel_futures=False)
        close_gateway = getattr(self.gateway, "close", None)
        if callable(close_gateway):
            close_gateway()

    def retrieve(
        self, repo_id: str, focus: str, limit: int | None = None,
        path_prefix: str | None = None,
    ) -> list[Artifact]:
        limit = min(limit or self.settings.max_analysis_files, self.settings.max_analysis_files)
        if not self.settings.rag_base_url or not focus:
            artifacts = self.store.rag_retrieve(
                repo_id, focus, limit=limit, path_prefix=path_prefix,
            )
        else:
            with httpx.Client(timeout=30, follow_redirects=False) as client:
                response = client.get(
                    f"{self.settings.rag_base_url}/context/pack",
                    params={"repoId": repo_id, "focus": focus, "keywords": focus, "budget": 12000},
                )
            if response.status_code != 200:
                raise ValueError(f"External source selector returned HTTP {response.status_code}")
            pack = response.json()
            paths = []
            seen_paths = set()
            for item in pack.get("items", []):
                if not isinstance(item, dict):
                    raise ValueError("External source selector returned an invalid item")
                path = (item.get("extra") or {}).get("path") or item.get("ref")
                if (
                    isinstance(path, str) and path not in seen_paths
                    and (not path_prefix or path.startswith(path_prefix))
                ):
                    paths.append(path)
                    seen_paths.add(path)
            paths = paths[:limit]
            artifacts = self.store.retrieve_refs(repo_id, paths)
            matched_paths = {a.filePath for a in artifacts}
            if not paths or set(paths) - matched_paths:
                raise ValueError(
                    "External source selector returned missing or unknown source paths. Index the same "
                    "readable code locally before analysis; summaries alone cannot verify implementation."
                )
        if not artifacts:
            raise ValueError("No matching indexed source content; ingest the repository or change the focus")
        return artifacts

    def analyze(self, task_id: str, options: AnalysisOptions, uploads: list[Upload],
                settings: Settings | None = None):
        selected = (settings or self.settings).for_analysis(**options.model_settings())
        if settings is None and not self.settings.require_connection_sessions and all(
            value is None for value in options.model_settings().values()
        ):
            return self._analyze(task_id, options, uploads, self.gateway, selected)
        gateway = Gateway(selected)
        try:
            return self._analyze(task_id, options, uploads, gateway, selected)
        finally:
            gateway.close()

    def _analyze(self, task_id: str, options: AnalysisOptions, uploads: list[Upload],
                 gateway: Gateway, settings: Settings):
        extractor = Extractor(self.settings)
        self.progress(task_id, 10, "Extracting and normalizing source artifacts")
        code_uploads = [u for u in uploads if u.kind == "CODE"]
        if options.code_source != "uploads" and code_uploads:
            raise ValueError("Code uploads cannot be combined with a different code source")
        if options.selected_path and options.code_source == "uploads":
            raise ValueError("Use folder/file selection for uploads instead of a repository path")
        supporting_artifacts: list[Artifact] = []
        for upload in uploads:
            if upload.kind == "CODE":
                continue
            self.check(task_id)
            supporting_artifacts.extend(upload.artifacts(extractor))
        supporting_artifacts.extend(jira_stories(options.jira_issue_keys, settings, extractor))
        source = {
            "repository": options.repo_url, "local": options.local_path,
            "indexed": options.indexed_repo_id, "uploads": None,
        }[options.code_source]
        repository_id = None
        index_result = {"files_indexed": 0, "characters_indexed": 0, "warnings": []}
        indexed_scope_prefix = None
        code_file_count = 0
        code_character_count = 0
        code_factory = lambda: iter(())
        if options.code_source in {"repository", "local"}:
            if source is None:
                raise ValueError("Repository or local source is required")
            repository_id = repo_identifier(source)
            with source_directory(
                self.settings, repo_url=options.repo_url if options.code_source == "repository" else None,
                local_path=options.local_path if options.code_source == "local" else None,
                branch=options.branch, selected_path=options.selected_path,
            ) as root:
                index_result = self.store.index_batches(
                    repository_id,
                    extractor.iter_directory(root, options.selected_path or ""),
                    batch_size=self.settings.repository_index_batch_files,
                    check=lambda: self.check(task_id),
                    progress=lambda count: self.progress(
                        task_id,
                        min(25, 12 + count * 13 // self.settings.max_repository_files),
                        f"Indexed {count:,} repository files locally",
                    ),
                )
            code_file_count = index_result["files_indexed"]
            code_character_count = index_result["characters_indexed"]
            if code_file_count:
                code_factory = lambda: self.store.iter_artifacts(
                    repository_id, batch_size=self.settings.repository_index_batch_files,
                )
            else:
                repository_id = None
                code_factory = lambda: iter(())
                index_result["warnings"].append(
                    "No readable code files were found in the repository source."
                )
        elif options.code_source == "indexed":
            repository_id = options.indexed_repo_id
            if options.selected_path:
                selected_path = safe_path(options.selected_path)
                if selected_path != ".":
                    indexed_scope_prefix = selected_path.rstrip("/") + "/"
            self.progress(task_id, 18, "Preparing complete indexed source scope")
            code_file_count, code_character_count = self.store.index_stats(
                repository_id, indexed_scope_prefix,
            )
            if not code_file_count:
                raise ValueError(
                    "No matching indexed source content; ingest the repository or change the selected path"
                )
            code_factory = lambda: self.store.iter_artifacts(
                repository_id, indexed_scope_prefix,
                batch_size=self.settings.repository_index_batch_files,
            )
        elif code_uploads:
            source = "uploads:" + task_id + ":" + "|".join(
                f"{upload.name}:{upload.size or len(upload.content)}"
                for upload in code_uploads
            )
            repository_id = repo_identifier(source)
            self.progress(task_id, 20, "Indexing uploaded code in bounded local batches")

            def uploaded_code_artifacts():
                for upload in code_uploads:
                    self.check(task_id)
                    yield from upload.artifacts(extractor)

            index_result = self.store.index_batches(
                repository_id, uploaded_code_artifacts(),
                batch_size=self.settings.repository_index_batch_files,
                check=lambda: self.check(task_id),
                progress=lambda count: self.progress(
                    task_id,
                    min(35, 20 + count * 15 // max(self.settings.max_files, 1)),
                    f"Indexed {count:,} uploaded code files locally",
                ),
            )
            code_file_count = index_result["files_indexed"]
            code_character_count = index_result["characters_indexed"]
            code_factory = lambda: self.store.iter_artifacts(
                repository_id, batch_size=self.settings.repository_index_batch_files,
            )
        if not code_file_count and not supporting_artifacts:
            raise ValueError("NO_ANALYZABLE_INPUT: provide readable code, design, stories, or requirements")

        graph_context_available = (
            self.store.graph is not None
            and code_file_count <= self.store.max_graph_files
            and code_character_count <= self.store.max_graph_characters
            and not any(
                "Code graph indexing was skipped" in warning
                or "Code graph indexing failed" in warning
                for warning in index_result["warnings"]
            )
        )
        supporting_ids = {
            (artifact.sourceType, artifact.sourceName, artifact.externalId)
            for artifact in supporting_artifacts
        }
        total_artifact_count = code_file_count + len(supporting_artifacts)
        total_artifact_characters = (
            code_character_count + sum(len(a.content) for a in supporting_artifacts)
        )
        knowledge_warnings = []
        if self.store.knowledge:
            if (
                total_artifact_count <= self.settings.max_knowledge_index_files
                and total_artifact_characters <= self.settings.max_knowledge_index_characters
            ):
                self.progress(task_id, 30, "Preparing supplied evidence for model analysis")
                knowledge_artifacts = [*code_factory(), *supporting_artifacts]
                knowledge_documents = [
                    {
                        "ref": f"{index}:{artifact.filePath or artifact.sourceName}",
                        "content": artifact.content,
                        "metadata": artifact.model_dump(exclude={"content"}),
                    }
                    for index, artifact in enumerate(knowledge_artifacts)
                ]
                with self.store.connect() as db:
                    self.store.knowledge.index(db, f"analysis:{task_id}", knowledge_documents)
            else:
                knowledge_warnings.append(
                    "Analysis-specific semantic indexing was skipped because the complete input "
                    "exceeds the configured knowledge-index size limits."
                )
        host = (options.repo_url or "").lower() if options.code_source == "repository" else ""
        provider = (
            "GITHUB" if "://github.com/" in host else
            "GITLAB" if "gitlab" in host else
            "BITBUCKET" if "://bitbucket.org/" in host else
            "OTHER" if options.code_source == "repository" else None
        )
        input_type = {
            "repository": "REPOSITORY_PATH" if options.selected_path else "REPOSITORY",
            "local": "LOCAL_FOLDER", "indexed": "INTEGRATION", "uploads": options.upload_kind,
        }[options.code_source]
        if options.code_source == "uploads" and any(u.name.lower().endswith(".zip") for u in code_uploads):
            input_type = "ARCHIVE"
        context = InputContext(
            analysisMode=options.analysis_mode, inputType=input_type,
            sourceProvider=provider,
            repository=source if options.code_source in {"repository", "indexed"} else None,
            branch=options.branch if options.code_source == "repository" else None,
            selectedPath=options.selected_path,
            supportingInputs=SupportingInputs(
                designDocumentsProvided=any(
                    a.sourceType == "DESIGN_DOCUMENT" for a in supporting_artifacts
                ),
                jiraUserStoriesProvided=any(
                    a.sourceType == "JIRA_USER_STORY" for a in supporting_artifacts
                ),
                rawRequirementsProvided=any(
                    a.sourceType == "RAW_REQUIREMENT" for a in supporting_artifacts
                ),
            ),
            analysisFocus=options.focus,
        )
        self.progress(task_id, 40, "Analyzing all eligible artifacts in bounded model batches")
        accumulator = AnalysisAccumulator()
        completed_characters = 0
        successful_batches = 0
        progress_value = [40]
        progress_lock = threading.Lock()
        request_lock = threading.Lock()
        cache_hits = [0]

        def smaller_batches(batch: list[Artifact]) -> list[list[Artifact]]:
            if len(batch) > 1:
                midpoint = len(batch) // 2
                return [batch[:midpoint], batch[midpoint:]]
            if batch and len(batch[0].content) > MIN_ADAPTIVE_CHUNK_CHARACTERS:
                return list(iter_artifact_batches(
                    batch, max_files=1,
                    max_characters=max(
                        MIN_ADAPTIVE_CHUNK_CHARACTERS,
                        len(batch[0].content) // 2,
                    ),
                ))
            return []

        def analyze_batch(batch: list[Artifact]):
            batch_code = [item for item in batch if item.sourceType == "CODE"]
            batch_paths = {
                item.filePath or item.sourceName for item in batch_code
            }
            relationship_index = (
                self.store.graph_relationships(
                    repository_id, batch_paths, indexed_scope_prefix,
                )
                if repository_id and batch_paths and graph_context_available
                else None
            )
            relationships = relationship_index or {
                "relationships": [], "truncated": False,
            }
            for relationship in relationships["relationships"]:
                relationship["crossBatch"] = (
                    relationship["source"] not in batch_paths
                    or relationship["target"] not in batch_paths
                )
            batch_coverage = {
                "indexedCodeFiles": code_file_count,
                "retrievedCodeFiles": len({
                    item.filePath or item.sourceName for item in batch_code
                }),
                "retrievedCharacters": sum(len(item.content) for item in batch_code),
                "selectionMethod": "all-file bounded batch analysis",
                "crossFileRelationshipStatus": (
                    "available" if relationship_index is not None else "unavailable"
                ),
                "crossFileRelationships": relationships["relationships"],
                "crossFileRelationshipsTruncated": relationships["truncated"],
            }

            batch_context = context.model_copy(update={
                "supportingInputs": SupportingInputs(
                    designDocumentsProvided=any(
                        item.sourceType == "DESIGN_DOCUMENT" for item in batch
                    ),
                    jiraUserStoriesProvided=any(
                        item.sourceType == "JIRA_USER_STORY" for item in batch
                    ),
                    rawRequirementsProvided=any(
                        item.sourceType == "RAW_REQUIREMENT" for item in batch
                    ),
                ),
            })
            timeout_attempt = 0
            while True:
                self.check(task_id)
                rate_limit_delay = None
                try:
                    body = model_body(
                        options.target_application, batch_context, batch,
                        settings, batch_coverage,
                    )
                    cache_key = hashlib.sha256(
                        b"tip-analysis-cache-v2\0"
                        + self.settings.gateway_url.encode() + b"\0" + body
                    ).hexdigest()
                    if self.settings.analysis_cache_enabled:
                        cached = self.store.cached_analysis(cache_key)
                        if cached is not None:
                            result = AnalysisResult.model_validate(cached)
                            validate_result(result, batch, batch_context, options.target_application)
                            self.check(task_id)
                            with request_lock:
                                cache_hits[0] += 1
                            return ("complete", (result, sum(len(item.content) for item in batch)))
                    self.gateway_slots.acquire(lambda: self.check(task_id))
                    request_succeeded = False
                    try:
                        self.check(task_id)
                        with request_lock:
                            request_count_holder[0] += 1
                            batch_coverage["batchRequestNumber"] = request_count_holder[0]
                        result = gateway.analyze(
                            options.target_application, batch_context, batch,
                            coverage=batch_coverage,
                        )
                        request_succeeded = True
                    except GatewayError as error:
                        if error.status_code == 429:
                            rate_limit_delay = max(error.retry_after or 0.0, 1.0)
                        raise
                    finally:
                        self.gateway_slots.release(
                            success=request_succeeded,
                            retry_after=rate_limit_delay,
                        )
                except GatewayError as error:
                    if error.status_code == 429:
                        if error.error_code in QUOTA_EXHAUSTED_CODES:
                            raise ValueError(
                                "The AI gateway reports exhausted model quota "
                                f"({error.error_code}). Check the model deployment's "
                                "quota or billing; reducing parallelism cannot resolve it."
                            ) from error
                        error_code = (
                            f" ({error.error_code})" if error.error_code else ""
                        )
                        retry_after = (
                            f" The gateway requested a wait of at least "
                            f"{error.retry_after:g} seconds before another request."
                            if error.retry_after is not None else ""
                        )
                        raise ValueError(
                            "The AI gateway rejected this request with HTTP 429"
                            f"{error_code}. This is an upstream request/token rate "
                            "limit, not the number of uploaded files. TIP stopped this "
                            "analysis instead of retrying automatically. Check the "
                            "gateway/model quota and retry when capacity is available."
                            f"{retry_after}"
                        ) from error
                    if error.status_code != 504:
                        raise
                    smaller = smaller_batches(batch)
                    if smaller:
                        return ("split", smaller)
                    timeout_attempt += 1
                    delay = min(60.0, 2 ** min(timeout_attempt - 1, 6))
                    message = (
                        "The AI gateway timed out on the smallest batch; "
                        f"retrying in {delay:g} seconds (attempt {timeout_attempt})"
                    )
                    logger.warning("Task %s: %s", task_id, message)
                    with progress_lock:
                        self.progress(task_id, progress_value[0], message)
                    self._wait_for_gateway_retry(task_id, delay)
                    continue
                except ValueError as error:
                    if str(error).startswith("Model input exceeds the configured context limit"):
                        smaller = smaller_batches(batch)
                        if smaller:
                            return ("split", smaller)
                    raise
                break

            self.check(task_id)
            validate_result(result, batch, batch_context, options.target_application)
            if self.settings.analysis_cache_enabled:
                self.store.cache_analysis(cache_key, result.model_dump())
            return ("complete", (result, sum(len(item.content) for item in batch)))

        request_count_holder = [0]
        batch_iterator = iter(iter_artifact_batches(
            _all_artifacts(code_factory, supporting_artifacts),
            max_files=self.settings.analysis_batch_files,
            max_characters=min(
                self.settings.analysis_batch_characters,
                self.settings.max_analysis_characters,
            ),
        ))
        batch_parallelism = self.settings.analysis_batch_concurrency
        batch_executor = ThreadPoolExecutor(
            max_workers=batch_parallelism,
            thread_name_prefix=f"tip-batch-{task_id[:8]}",
        )
        active_futures = set()
        try:
            while True:
                initial_batches = list(islice(batch_iterator, batch_parallelism))
                if not initial_batches:
                    break
                pending = deque(
                    ((root_index,), batch)
                    for root_index, batch in enumerate(initial_batches)
                )
                futures = {}
                leaf_results = {}
                split_counts = {}
                while pending or futures:
                    self.check(task_id)
                    while pending and len(futures) < batch_parallelism:
                        path, batch = pending.popleft()
                        future = batch_executor.submit(analyze_batch, batch)
                        futures[future] = path
                        active_futures.add(future)
                    completed, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in completed:
                        path = futures.pop(future)
                        active_futures.discard(future)
                        outcome, value = future.result()
                        if outcome == "split":
                            split_counts[path] = len(value)
                            for child_index in reversed(range(len(value))):
                                pending.appendleft((
                                    path + (child_index,), value[child_index],
                                ))
                            continue

                        result, characters = value
                        leaf_results[path] = result
                        successful_batches += 1
                        completed_characters += characters
                        progress = 40 + min(
                            32,
                            completed_characters * 32 // max(total_artifact_characters, 1),
                        )
                        with progress_lock:
                            if progress > progress_value[0]:
                                progress_value[0] = progress
                                self.progress(
                                    task_id, progress, f"Analyzed {completed_characters:,} of "
                                    f"{total_artifact_characters:,} source characters "
                                    f"across {successful_batches:,} model batches",
                                )

                def ordered_results(path):
                    if path in leaf_results:
                        yield leaf_results[path]
                        return
                    child_count = split_counts.get(path)
                    if child_count is None:
                        raise RuntimeError("Parallel batch result was incomplete")
                    for child_index in range(child_count):
                        yield from ordered_results(path + (child_index,))

                for root_index in range(len(initial_batches)):
                    for result in ordered_results((root_index,)):
                        accumulator.add(result)
        except BaseException:
            for future in active_futures:
                future.cancel()
            raise
        finally:
            batch_executor.shutdown(wait=True, cancel_futures=True)

        result = accumulator.finish(
            context,
            expected_code_files=code_file_count,
            expected_supporting_artifacts=len(supporting_ids),
        )
        validate_merged_result(
            result, context, options.target_application,
            expected_code_files=code_file_count,
            expected_supporting_artifacts=len(supporting_ids),
        )
        if code_file_count:
            ensure_source_component_diagram(result)
        coverage = None
        if code_file_count:
            coverage = {
                "indexedCodeFiles": code_file_count,
                "retrievedCodeFiles": code_file_count,
                "retrievedCharacters": code_character_count,
                "selectionMethod": "all-file bounded batch analysis",
                "analysisBatchCount": successful_batches,
            }
        self.progress(task_id, 75, "Validating merged output and preparing the report")
        extraction_warnings = [
            *extractor.warnings, *index_result["warnings"], *knowledge_warnings,
        ]
        if code_file_count and not graph_context_available:
            extraction_warnings.append(
                "Static cross-file relationship context was unavailable for this analysis."
            )
        if extractor.excluded_count:
            extraction_warnings.append(
                f"Excluded {extractor.excluded_count} sensitive, generated, or dependency paths."
            )
        if extractor.unsupported_count:
            extraction_warnings.append(
                f"Omitted {extractor.unsupported_count} unsupported or unreadable files."
            )
        if options.focus:
            extraction_warnings.append(
                "Analysis focus was supplied as guidance and did not exclude eligible files."
            )
        warning_artifacts = list(supporting_artifacts)
        if code_file_count:
            warning_artifacts.append(next(iter(code_factory())))
        add_backend_warnings(result, context, warning_artifacts, extraction_warnings)
        result.analysisScope.excludedFiles = list(dict.fromkeys([
            *result.analysisScope.excludedFiles, *extractor.excluded_files,
        ]))
        result.analysisScope.unsupportedFiles = list(dict.fromkeys([
            *result.analysisScope.unsupportedFiles, *extractor.unsupported_files,
        ]))
        if code_file_count:
            result.analysisScope.scopeDescription = (
                f"Analyzed all {code_file_count:,} eligible readable code files across "
                f"{successful_batches:,} bounded model batches."
            )
        else:
            result.analysisScope.scopeDescription = (
                f"Analyzed all {len(supporting_ids):,} supplied supporting artifacts."
            )
        if options.selected_path:
            result.analysisScope.scopeDescription += (
                f" Repository path scope: {options.selected_path}."
            )
        if options.focus:
            result.analysisScope.scopeDescription += f" Analysis focus: {options.focus}"
        self.progress(task_id, 77, "Consolidating requirements and review items across the final scope")
        self.gateway_slots.acquire(lambda: self.check(task_id))
        consolidation_succeeded = False
        try:
            self.check(task_id)

            def complete_consolidation(system: str, payload: dict, *, max_output_tokens: int) -> dict:
                self.check(task_id)
                request_count_holder[0] += 1
                return gateway.complete_json(system, payload, max_output_tokens=max_output_tokens)

            result, consolidation_audit = consolidate_analysis(
                result, complete_consolidation, output_cap=settings.model_output_token_reserve,
            )
            consolidation_succeeded = True
        finally:
            self.gateway_slots.release(success=consolidation_succeeded)
        self.check(task_id)
        self.progress(
            task_id, 80, "Rendering UML locally and generating the consolidated Word document",
        )
        rendered_diagrams = render_generated_diagrams(result) 
        canonical = canonical_requirements(result)
        document = create_final_document(result, canonical, rendered_diagrams)
        canonical_json = canonical_json_bytes(canonical)
        qtest_xlsx = create_qtest_workbook(canonical)
        outputs = OutputBundle(
            document=document,
            canonical_json=canonical_json, qtest_xlsx=qtest_xlsx,
        )   
        self.check(task_id)
        indexed_files = (
            self.store.index_stats(repository_id, indexed_scope_prefix)[0]
            if repository_id and options.code_source == "indexed"
            else index_result["files_indexed"]
        )
        return {
            "analysis": result.model_dump(),
            "consolidation_audit": consolidation_audit,
            "memory_project_id": options.memory_project_id,
            "canonical": canonical,
            "files_processed": extractor.file_count,
            "artifacts_processed": total_artifact_count,
            "files_indexed": indexed_files or code_file_count,
            "files_analyzed": code_file_count,
            "repository_coverage": coverage,
            "repo_id": repository_id,
            "analysis_efficiency": {
                "modelRequests": request_count_holder[0], "cachedBatches": cache_hits[0],
                "completedBatches": successful_batches,
                "inputTokenBudget": self.settings.model_input_token_budget,
                "outputTokenReserve": self.settings.model_output_token_reserve,
                "tokenCounting": "UTF-8 byte upper bound plus framing allowance",
            },
            "document_url": f"/api/v1/tasks/{task_id}/document",
            "json_url": f"/api/v1/tasks/{task_id}/analysis",
            "rag_scope": f"analysis:{task_id}",
        },outputs

def _all_artifacts(code_factory, supporting_artifacts):
    yield from code_factory()
    yield from supporting_artifacts