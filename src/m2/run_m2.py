"""Parallel, resumable end-to-end Milestone 2 runner."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib
import json
import logging
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from .gather import TEX_SUFFIXES
from .hierarchy import build_tree
from .models import Node
from .store import PublicationStore, normalize_arxiv_id

PARSER_SCHEMA_VERSION = 21
logger = logging.getLogger("m2")
BIBTEX_COLUMNS = (
    "arxiv_id",
    "citation_key",
    "entry_type",
    "title",
    "authors",
    "year",
    "doi",
    "journal",
    "url",
)


def _compute_source_fingerprint(paper_dir: Path, specs: list[dict[str, Any]]) -> str:
    hasher = hashlib.sha256()
    hasher.update(f"schema:{PARSER_SCHEMA_VERSION}".encode())
    hasher.update(b"parser:m2")
    for spec in specs:
        v = _version_number(spec["version"])
        hasher.update(f"v:{v}:{spec.get('source_status')}".encode())
        vdir = paper_dir / f"v{v}"
        if not vdir.is_dir():
            vdir = paper_dir / "sources" / f"v{v}"
        if vdir.is_dir():
            for fpath in sorted(vdir.rglob("*"), key=lambda path: path.relative_to(vdir).parts):
                if fpath.is_file():
                    rel = fpath.relative_to(vdir).as_posix()
                    size = fpath.stat().st_size
                    hasher.update(f"{rel}:{size}".encode())
                    try:
                        with fpath.open("rb") as f:
                            while chunk := f.read(65536):
                                hasher.update(chunk)
                    except OSError as err:
                        hasher.update(f"READ_ERROR:{rel}:{type(err).__name__}".encode())
                        return f"unreadable:{rel}:{uuid.uuid4().hex}"
    return hasher.hexdigest()[:24]


def _compute_file_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def _validate_publication_artifacts(pub_dir: Path, stats: dict[str, Any]) -> tuple[bool, str | None]:
    """Validate that on-disk artifacts exist, match stats metadata, and contain no dangling edges."""
    required_files = ("elements.jsonl", "hierarchy.jsonl", "bibtex.jsonl", "stats.json")
    for fname in required_files:
        f = pub_dir / fname
        if not f.is_file():
            return False, f"missing_artifact:{fname}"

    v_status = stats.get("version_status", {})
    all_empty = bool(v_status) and all(
        st in ("empty_no_tex", "blocked_input", "missing_directory")
        for st in v_status.values()
    )

    expected_elements = int(stats.get("elements_after_dedup", 0))
    expected_edges = int(stats.get("hierarchy_edges", 0))

    elem_file = pub_dir / "elements.jsonl"
    hier_file = pub_dir / "hierarchy.jsonl"
    bib_file = pub_dir / "bibtex.jsonl"

    artifacts_meta = stats.get("artifacts")
    if not isinstance(artifacts_meta, dict):
        return False, "missing_artifact_metadata"

    for name, fpath in (("elements", elem_file), ("hierarchy", hier_file), ("bibtex", bib_file)):
        meta = artifacts_meta.get(name)
        if not isinstance(meta, dict):
            return False, f"missing_artifact_meta:{name}"
        expected_bytes = meta.get("bytes")
        if expected_bytes is None or fpath.stat().st_size != expected_bytes:
            return False, f"artifact_size_mismatch:{name}"
        expected_sha256 = meta.get("sha256")
        if not expected_sha256:
            return False, f"missing_artifact_hash:{name}"
        try:
            actual_sha256 = _compute_file_sha256(fpath)
        except OSError as err:
            return False, f"unreadable_artifact:{name}:{err}"
        if actual_sha256 != expected_sha256:
            return False, f"hash_mismatch:{name}"

    # Check non-empty files when expected > 0
    if expected_elements > 0 and elem_file.stat().st_size == 0:
        return False, "empty_elements_artifact"
    if expected_edges > 0 and hier_file.stat().st_size == 0:
        return False, "empty_hierarchy_artifact"

    # For empty_no_tex publications, 0 elements is expected and valid
    if expected_elements == 0 and not all_empty:
        if any(st == "parsed" for st in v_status.values()):
            return False, "zero_elements_in_parsed_paper"

    # Verify structural cross-table integrity (nodes vs hierarchy parent/child IDs)
    element_ids: set[str] = set()
    elem_lines = 0
    try:
        with elem_file.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    elem_lines += 1
                    row = json.loads(line)
                    eid = row.get("element_id")
                    if eid:
                        element_ids.add(eid)
    except Exception as err:
        return False, f"corrupted_elements_jsonl:{err}"

    if elem_lines != expected_elements and not all_empty:
        return False, f"elements_count_mismatch:file={elem_lines}_stats={expected_elements}"

    # Verify hierarchy edges don't point to non-existent element IDs
    hier_lines = 0
    try:
        with hier_file.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    hier_lines += 1
                    row = json.loads(line)
                    cid = row.get("element_id")
                    pid = row.get("parent_id")
                    v = row.get("version")
                    if not cid or cid not in element_ids:
                        return False, f"dangling_child_edge:{cid}"
                    if not pid or (pid not in element_ids and not str(pid).endswith(f"#root-v{v}")):
                        return False, f"dangling_parent_edge:{pid}"
    except Exception as err:
        return False, f"corrupted_hierarchy_jsonl:{err}"

    if hier_lines != expected_edges and not all_empty:
        return False, f"hierarchy_count_mismatch:file={hier_lines}_stats={expected_edges}"

    return True, None


def _has_correctness_issues(diagnostics: list[str]) -> bool:
    critical_prefixes = (
        "multiple_root_candidates",
        "unmatched_math_opener",
        "unmatched_math_closer",
        "unmatched_delimited_macro",
        "missing_include",
        "cyclic_include",
        "no_document_body",
    )
    return any(
        any(d.startswith(p) for p in critical_prefixes)
        for d in diagnostics
    )


_LEAF_KINDS = frozenset({"sentence", "formula", "figure", "table"})
_HEADING_KINDS = frozenset({
    "document", "part", "chapter", "section", "subsection",
    "subsubsection", "paragraph", "subparagraph",
})
_STRICT_HEADING_KINDS = frozenset({
    "part", "chapter", "section", "subsection", "subsubsection", "subparagraph",
})
_REFERENCES_HEADING_RE = re.compile(
    r"^(?:supplementary\s+|supplemental\s+)?(?:references|bibliography|works\s+cited|literature\s+cited)\.?$",
    re.IGNORECASE,
)


def _validate_publication_store(store: PublicationStore) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not store.elements and not store.stats.empty_versions:
        return False, ["no_elements_in_store"]
    for eid, elem in store.elements.items():
        if not elem.element_id or not elem.kind:
            errors.append(f"malformed_element:{eid}")
        if elem.kind == "formula":
            content = elem.content
            # Check for proven broken math wrapper (e.g. \end{equation missing closing '}')
            if re.search(r"\\end\{[A-Za-z*]+(?![A-Za-z*\}])", content):
                errors.append(f"broken_math_wrapper:{eid}")
        elif elem.kind != "document" and elem.kind in _HEADING_KINDS:
            if _REFERENCES_HEADING_RE.match(elem.content.strip()):
                errors.append(f"references_heading_element:{eid}")

    elem_ids = set(store.elements.keys())
    edges_by_ver: dict[int, list[Any]] = defaultdict(list)
    for edge in store.hierarchy:
        edges_by_ver[edge.version].append(edge)
        if edge.element_id not in elem_ids:
            errors.append(f"dangling_child_id:{edge.element_id}")
        if edge.parent_id not in elem_ids and not edge.parent_id.endswith(f"#root-v{edge.version}"):
            errors.append(f"dangling_parent_id:{edge.parent_id}")
        if edge.element_id in store.elements and edge.parent_id in store.elements:
            c_kind = store.elements[edge.element_id].kind
            p_kind = store.elements[edge.parent_id].kind
            if p_kind in _LEAF_KINDS:
                errors.append(f"leaf_as_parent:{edge.parent_id}")
            if c_kind == "document":
                errors.append(f"document_as_child:{edge.element_id}")
            if c_kind == "item" and p_kind != "list":
                errors.append(f"invalid_item_parent:{edge.element_id}:{p_kind}")
            if p_kind == "list" and c_kind != "item":
                errors.append(f"invalid_list_child:{edge.parent_id}:{c_kind}")
            if c_kind in _STRICT_HEADING_KINDS and p_kind not in _HEADING_KINDS:
                errors.append(f"invalid_section_parent:{edge.element_id}:{p_kind}")
            if c_kind == "paragraph" and p_kind not in (_HEADING_KINDS | {"abstract", "item"}):
                errors.append(f"invalid_paragraph_parent:{edge.element_id}:{p_kind}")

    parsed_versions: set[int] = set()
    for eid, el in store.elements.items():
        if el.kind == "document" and "#root-v" in eid:
            ver_text = eid.split("#root-v", 1)[1]
            if ver_text.isdigit():
                parsed_versions.add(int(ver_text))
    parsed_versions.update(edges_by_ver.keys())

    for ver in sorted(parsed_versions):
        root_id = f"{store.arxiv_id}#root-v{ver}"
        if root_id not in store.elements or store.elements[root_id].kind != "document":
            errors.append(f"missing_version_root:v{ver}")
            continue
        parents_of: dict[str, list[str]] = defaultdict(list)
        nodes_in_ver: set[str] = {root_id}
        for edge in edges_by_ver.get(ver, ()):
            parents_of[edge.element_id].append(edge.parent_id)
            nodes_in_ver.add(edge.element_id)
            nodes_in_ver.add(edge.parent_id)
        if parents_of.get(root_id):
            errors.append(f"root_has_parent:v{ver}:{root_id}")

        state: dict[str, int] = {}
        reaches_root: dict[str, bool] = {root_id: True}

        def _visit(nid: str) -> bool:
            st = state.get(nid, 0)
            if st == 2:
                return reaches_root.get(nid, False)
            if st == 1:
                errors.append(f"cycle_detected:v{ver}:{nid}")
                return False
            state[nid] = 1
            ok = nid == root_id
            for pid in parents_of.get(nid, ()):
                if _visit(pid):
                    ok = True
            state[nid] = 2
            reaches_root[nid] = ok
            return ok

        for nid in sorted(nodes_in_ver):
            if state.get(nid, 0) == 0:
                _visit(nid)
            if not reaches_root.get(nid, False):
                errors.append(f"unreachable_from_root:v{ver}:{nid}")

    return len(errors) == 0, errors


def _version_number(value: str | int) -> int:
    return int(str(value).lower().removeprefix("v"))


def discover_papers(input_root: Path) -> list[Path]:
    """Discover all paper directories in input_root.

    Supports both flat corpora (<input_root>/<paper_dir>) and corpora
    described by manifest.json (from preparationM2).
    """
    input_root = input_root.resolve()
    manifest_path = input_root / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            papers_dict = manifest.get("papers")
            if isinstance(papers_dict, dict) and papers_dict:
                discovered: list[Path] = []
                for aid, pinfo in papers_dict.items():
                    mpath = pinfo.get("metadata_path") if isinstance(pinfo, dict) else None
                    if mpath:
                        pdir = input_root / Path(mpath).parent
                        if pdir.is_dir() and (pdir / "metadata.json").is_file():
                            discovered.append(pdir)
                            continue
                    escaped = aid.replace(".", "-")
                    for cand in (input_root / escaped, input_root / aid):
                        if cand.is_dir() and (cand / "metadata.json").is_file():
                            discovered.append(cand)
                            break
                if discovered:
                    return sorted(set(discovered), key=lambda p: p.name)
        except Exception:
            pass

    return sorted(
        (
            path
            for path in input_root.iterdir()
            if path.is_dir() and (path / "metadata.json").is_file()
        ),
        key=lambda path: path.name,
    )


def _has_tex_files(dir_path: Path) -> bool:
    if not dir_path.is_dir():
        return False
    return any(p.is_file() and p.suffix.lower() in TEX_SUFFIXES for p in dir_path.rglob("*"))


def load_version_specs(paper_dir: Path) -> tuple[str, list[dict[str, Any]]]:
    """Load paper version specifications.

    Supports:
    1. Direct metadata.json with 'versions' list.
    2. Parent manifest.json with 'record.versions' and 'version_states'.
    3. Filesystem scan of <paper_dir>/sources/v* and <paper_dir>/v*.
    """
    metadata = json.loads((paper_dir / "metadata.json").read_text(encoding="utf-8"))
    arxiv_id = normalize_arxiv_id(str(metadata.get("arxiv_id") or paper_dir.name))

    # Check manifest.json in corpus root if present
    manifest_path = paper_dir.parent / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            dotted = arxiv_id.replace("-", ".")
            paper_info = manifest.get("papers", {}).get(dotted) or manifest.get("papers", {}).get(arxiv_id)
            if paper_info:
                versions = paper_info.get("record", {}).get("versions", [])
                states = paper_info.get("version_states", {})
                specs = []
                for v in versions:
                    st = states.get(str(v), "unknown")
                    source_status = "ok" if st == "ready_tex" else st
                    specs.append({"version": v, "source_status": source_status})
                if specs:
                    return arxiv_id, sorted(specs, key=lambda item: _version_number(item["version"]))
        except Exception:
            pass

    specs = metadata.get("versions") or []
    if specs and isinstance(specs[0], dict):
        return arxiv_id, sorted(specs, key=lambda item: _version_number(item["version"]))

    # Scan directories: check sources/v* and v*
    sources_dir = paper_dir / "sources"
    search_dirs = [sources_dir, paper_dir] if sources_dir.is_dir() else [paper_dir]
    found_versions: set[int] = set()
    scanned_specs: list[dict[str, Any]] = []

    for sdir in search_dirs:
        for child in sdir.iterdir():
            if child.is_dir() and child.name.lower().startswith("v") and child.name[1:].isdigit():
                v_num = int(child.name[1:])
                if v_num not in found_versions:
                    found_versions.add(v_num)
                    receipt = sdir / f".{child.name}.receipt.json"
                    status = "ok"
                    if receipt.is_file():
                        try:
                            rdata = json.loads(receipt.read_text(encoding="utf-8"))
                            if rdata.get("status") in ("empty_no_tex", "error"):
                                status = rdata.get("status")
                        except Exception:
                            pass
                    elif not _has_tex_files(child):
                        status = "empty"
                    scanned_specs.append({"version": v_num, "source_status": status})

    return arxiv_id, sorted(scanned_specs, key=lambda item: _version_number(item["version"]))


def inventory(input_root: Path) -> dict[str, Any]:
    papers = discover_papers(input_root)
    status_counts: dict[str, int] = {}
    missing_version_dirs: list[str] = []
    versions = 0
    tex_files = 0
    bib_files = 0
    for paper_dir in papers:
        arxiv_id, specs = load_version_specs(paper_dir)
        versions += len(specs)
        for spec in specs:
            status = str(spec.get("source_status") or "unknown")
            status_counts[status] = status_counts.get(status, 0) + 1
            number = _version_number(spec["version"])
            version_dir = paper_dir / f"v{number}"
            if not version_dir.is_dir():
                version_dir = paper_dir / "sources" / f"v{number}"
            if not version_dir.is_dir():
                missing_version_dirs.append(f"{arxiv_id}/v{number}")
                continue
            tex_files += sum(
                1 for p in version_dir.rglob("*")
                if p.is_file() and p.suffix.lower() in TEX_SUFFIXES
            )
            bib_files += sum(
                1 for p in version_dir.rglob("*")
                if p.is_file() and p.suffix.lower() == ".bib"
            )
    return {
        "papers": len(papers),
        "versions": versions,
        "version_status_counts": dict(sorted(status_counts.items())),
        "missing_version_directories": missing_version_dirs,
        "tex_files": tex_files,
        "bib_files": bib_files,
    }


def _load_tv2_modules() -> tuple[Any, Any, Any, Any]:
    try:
        from . import gather, normalize, bib, macros
        return gather, normalize, bib, macros
    except ImportError:
        package = __package__ or "src.m2"
        gather = importlib.import_module(f"{package}.gather")
        normalize = importlib.import_module(f"{package}.normalize")
        bib = importlib.import_module(f"{package}.bib")
        macros = importlib.import_module(f"{package}.macros")
        return gather, normalize, bib, macros
    except ImportError:
        package = __package__ or "src.m2"
        gather = importlib.import_module(f"{package}.gather")
        normalize = importlib.import_module(f"{package}.normalize")
        bib = importlib.import_module(f"{package}.bib")
        return gather, normalize, bib


def _find_repo_dir() -> Path | None:
    current = Path(__file__).resolve().parent
    for parent in [current] + list(current.parents):
        if (parent / ".git").is_dir() or (parent / ".git").is_file():
            return parent
    return None


def _get_git_info() -> dict[str, Any]:
    repo_dir = _find_repo_dir()
    if repo_dir is None:
        return {
            "revision": "unverified",
            "dirty": "unverified",
            "diff_stat": "",
            "error": "not_a_git_repository",
        }

    cmd_prefix = ["git", "-C", str(repo_dir)]
    rev = "unverified"
    dirty: bool | str = "unverified"
    diff_stat = ""
    error = None

    try:
        proc = subprocess.run(
            cmd_prefix + ["rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            rev = proc.stdout.strip()
        else:
            error = proc.stderr.strip() or "rev_parse_failed"

        p_status = subprocess.run(
            cmd_prefix + ["status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
        if p_status.returncode == 0:
            dirty = bool(p_status.stdout.strip())
        else:
            dirty = "unverified"

        p_diff = subprocess.run(
            cmd_prefix + ["diff", "--stat"],
            capture_output=True,
            text=True,
            check=False,
        )
        if p_diff.returncode == 0:
            diff_stat = p_diff.stdout.strip()
    except Exception as exc:
        error = str(exc)

    res: dict[str, Any] = {"revision": rev, "dirty": dirty, "diff_stat": diff_stat}
    if error:
        res["error"] = error
    return res


def _get_git_revision() -> str:
    return _get_git_info()["revision"]


def _detect_environment() -> dict[str, Any]:
    colab_env_vars = {
        k: os.environ[k]
        for k in ("COLAB_GPU", "COLAB_RELEASE_TAG", "COLAB_BACKEND_VERSION")
        if k in os.environ
    }
    has_content_dir = os.path.exists("/content")
    can_import_colab = False
    try:
        import google.colab  # type: ignore

        can_import_colab = True
    except (ImportError, ModuleNotFoundError):
        pass

    is_colab_runtime = bool(colab_env_vars) or can_import_colab

    has_gpu = False
    torch_available = False
    try:
        import torch  # type: ignore

        torch_available = True
        has_gpu = bool(torch.cuda.is_available())
    except (ImportError, ModuleNotFoundError, Exception):
        pass

    has_nvidia_smi = shutil.which("nvidia-smi") is not None

    colab_cpu_verified = False
    if is_colab_runtime:
        if os.environ.get("COLAB_GPU") == "0":
            colab_cpu_verified = True
        elif torch_available and not has_gpu and not has_nvidia_smi:
            colab_cpu_verified = True

    if is_colab_runtime:
        if colab_cpu_verified:
            env_type = "colab_cpu"
        elif has_gpu or os.environ.get("COLAB_GPU") == "1":
            env_type = "colab_gpu"
        else:
            env_type = "colab_unverified"
    elif has_content_dir:
        env_type = "container_unverified"
    else:
        env_type = "local_workstation"

    deps: dict[str, str] = {}
    for mod in ("pyarrow", "bibtexparser", "psutil"):
        try:
            m = importlib.import_module(mod)
            deps[mod] = getattr(m, "__version__", "installed")
        except (ImportError, ModuleNotFoundError):
            deps[mod] = "not_installed"

    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "python_version": sys.version,
        "cpu_count": os.cpu_count(),
        "is_colab": is_colab_runtime,
        "colab_cpu_verified": colab_cpu_verified,
        "environment_type": env_type,
        "runtime_evidence": {
            "has_content_dir": has_content_dir,
            "colab_env_vars": colab_env_vars,
            "can_import_colab": can_import_colab,
            "torch_available": torch_available,
            "has_gpu": has_gpu,
            "has_nvidia_smi": has_nvidia_smi,
        },
        "dependencies": deps,
        "hostname": socket.gethostname(),
    }


def _entry_to_dict(entry: Any, arxiv_id: str) -> dict[str, Any]:
    if is_dataclass(entry):
        row = asdict(entry)
    elif isinstance(entry, dict):
        row = dict(entry)
    else:
        row = dict(vars(entry))
    row["arxiv_id"] = arxiv_id
    return row


class MemorySampler:
    """Periodically sample RSS for the runner and all worker descendants."""

    def __init__(self, interval_s: float = 0.25) -> None:
        self.interval_s = interval_s
        self.samples_mb: list[float] = []
        self.samples: list[tuple[float, float]] = []  # (elapsed_s, rss_mb)
        self.started_at: float | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        try:
            import psutil  # type: ignore

            self._psutil = psutil
        except ImportError:
            self._psutil = None

    def _sample_once(self) -> float:
        if self._psutil is None:
            return 0.0
        process = self._psutil.Process(os.getpid())
        processes = [process]
        try:
            processes.extend(process.children(recursive=True))
        except self._psutil.Error:
            pass
        total = 0
        for child in processes:
            try:
                total += child.memory_info().rss
            except self._psutil.Error:
                continue
        return total / (1024 * 1024)

    def _record_sample(self) -> float:
        val = self._sample_once()
        self.samples_mb.append(val)
        elapsed = round(time.perf_counter() - (self.started_at or time.perf_counter()), 4)
        self.samples.append((elapsed, val))
        return val

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            self._record_sample()

    def start(self) -> None:
        if self._psutil is None:
            return
        self.started_at = time.perf_counter()
        self._record_sample()
        self._thread = threading.Thread(target=self._run, name="rss-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=max(1.0, self.interval_s * 4))
        self._record_sample()

    def save_csv(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as f:
            f.write("elapsed_seconds,rss_mb\n")
            for elapsed, rss in self.samples:
                f.write(f"{elapsed:.4f},{rss:.3f}\n")

    @property
    def peak_mb(self) -> float | None:
        return round(max(self.samples_mb), 3) if self.samples_mb else None

    @property
    def average_mb(self) -> float | None:
        return round(sum(self.samples_mb) / len(self.samples_mb), 3) if self.samples_mb else None


def _is_empty_formula(content: str) -> bool:
    c = content.strip()
    if not c or c in ("$$$$", "$$", r"\[\]", r"\(\)"):
        return True
    m = re.fullmatch(
        r"\\begin\{(?:(?:equation|equation\*|align|align\*|gather|gather\*|multline|multline\*|eqnarray|eqnarray\*)\}|(?:alignat|alignat\*)\}(?:\s*\{\s*\d+\s*\})?)\s*"
        r"(?:\\begin\{(?:aligned|alignedat|gathered|split)\}(?:\s*\{\s*\d+\s*\})?\s*)?"
        r"(.*?)"
        r"(?:\\end\{(?:aligned|alignedat|gathered|split)\}\s*)?"
        r"\\end\{(?:equation|equation\*|align|align\*|alignat|alignat\*|gather|gather\*|multline|multline\*|eqnarray|eqnarray\*)\}",
        c,
        re.DOTALL,
    )
    if m:
        body = m.group(1).strip()
        body = re.sub(r"\\(?:label|tag)\{[^{}]*\}", "", body)
        body = re.sub(r"\\(?:nonumber|notag)", "", body)
        body = re.sub(r"\\\\", "", body)
        if not body.strip():
            return True
    return False


def _normalize_tree(node: Node, normalize_module: Any, rename_map: dict[str, str]) -> None:
    if not getattr(node, "is_literal", False):
        content = node.content
        content = normalize_module.rename_cites(content, rename_map)
        content = normalize_module.normalize_math(content)
        content = normalize_module.clean(content)
        node.content = content
    for child in node.children:
        _normalize_tree(child, normalize_module, rename_map)
    node.children = [
        child for child in node.children
        if (child.kind != "sentence" or child.content.strip())
        and (child.kind != "formula" or not _is_empty_formula(child.content))
    ]


def _rename_map_for_version(rename_maps: Any, version: int) -> dict[str, str]:
    if not isinstance(rename_maps, dict):
        return {}
    per_version = rename_maps.get(version) or rename_maps.get(f"v{version}")
    if isinstance(per_version, dict):
        return per_version
    if all(isinstance(value, str) for value in rename_maps.values()):
        return rename_maps
    return {}


def _load_title_hint(paper_dir: Path) -> str | None:
    meta_file = paper_dir / "metadata.json"
    if not meta_file.is_file():
        return None
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(meta, dict):
        return None
    title = meta.get("title")
    if not title and isinstance(meta.get("publication"), dict):
        title = meta["publication"].get("title")
    return title.strip() if isinstance(title, str) and title.strip() else None


def process_paper(
    paper_dir_text: str,
    output_root_text: str,
    force: bool | set[str] | list[str] = False,
    recovery_manifest: str | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    paper_dir = Path(paper_dir_text)
    output_root = Path(output_root_text)
    arxiv_id, specs = load_version_specs(paper_dir)
    title_hint = _load_title_hint(paper_dir)
    publication_dir = output_root / arxiv_id
    source_fingerprint = _compute_source_fingerprint(paper_dir, specs)

    recovery_store = None
    if recovery_manifest:
        try:
            from ..parsing.recovery import load_recovery
        except ImportError:
            from parsing.recovery import load_recovery
        manifest_p = Path(recovery_manifest).resolve()
        if manifest_p.is_dir():
            manifest_p = manifest_p / "manifest.json"
        if not manifest_p.is_file():
            raise FileNotFoundError(f"Recovery manifest not found: {manifest_p}")
        recovery_store = load_recovery(manifest_p)
        if recovery_store is None:
            raise RuntimeError(f"Failed to load recovery store from {manifest_p}")

    should_force = bool(force is True)
    if not should_force and isinstance(force, (set, list, tuple)):
        aid_dot = arxiv_id.replace("-", ".")
        aid_dash = arxiv_id.replace(".", "-")
        should_force = (arxiv_id in force) or (aid_dot in force) or (aid_dash in force)

    if (publication_dir / "_SUCCESS").is_file() and not should_force:
        previous: dict[str, Any] | None = None
        stats_file = publication_dir / "stats.json"
        if stats_file.is_file():
            try:
                previous = json.loads(stats_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                previous = None

        if previous is not None:
            artifacts_exist = all(
                (publication_dir / fname).is_file()
                for fname in ("elements.jsonl", "hierarchy.jsonl", "bibtex.jsonl", "stats.json")
            )
            schema_ok = previous.get("parser_schema_version") == PARSER_SCHEMA_VERSION
            fingerprint_ok = previous.get("source_fingerprint") == source_fingerprint
            expected_versions = {str(_version_number(s["version"])) for s in specs}
            status_keys = set(str(k) for k in (previous.get("version_status") or {}).keys())
            versions_ok = expected_versions.issubset(status_keys)
            disk_export_marker = (publication_dir / "_EXPORT_READY").is_file()
            recorded_export = bool(previous.get("export_ready", False))
            marker_consistent = (disk_export_marker == recorded_export)

            # Bind cache explicitly to the active recovery manifest digest
            current_recovery_digest = recovery_store.digest if recovery_store else None
            cached_recovery_digest = previous.get("recovery_manifest_digest")
            recovery_digest_ok = (cached_recovery_digest == current_recovery_digest)

            # Deep-verify that underlying recovery bundle files on disk have not been deleted or tampered with
            recovery_files_ok = True
            if recovery_store is not None and cached_recovery_digest is not None:
                for spec in specs:
                    v_num = _version_number(spec["version"])
                    aid_dot = arxiv_id.replace("-", ".")
                    entry = recovery_store.entries.get(f"{aid_dot}v{v_num}") or recovery_store.entries.get(f"{arxiv_id}v{v_num}")
                    if entry:
                        arch_rel = entry.get("archive")
                        if arch_rel:
                            arch_file = recovery_store.path.parent / arch_rel
                            if not arch_file.is_file() or _compute_file_sha256(arch_file) != entry.get("archive_sha256"):
                                recovery_files_ok = False
                                break
                        for art in entry.get("artifacts", []):
                            art_rel = art.get("path")
                            if art_rel:
                                art_file = recovery_store.path.parent / art_rel
                                if not art_file.is_file() or _compute_file_sha256(art_file) != art.get("sha256"):
                                    recovery_files_ok = False
                                    break
                    if not recovery_files_ok:
                        break

            artifacts_valid, artifact_err = _validate_publication_artifacts(publication_dir, previous)

            if (
                artifacts_exist
                and artifacts_valid
                and schema_ok
                and fingerprint_ok
                and versions_ok
                and marker_consistent
                and recovery_digest_ok
                and recovery_files_ok
            ):
                unresolved = previous.get("unresolved_citation_keys") or {}
                unresolved_nocite = previous.get("unresolved_nocite_keys") or {}
                v_status = {str(k): v for k, v in (previous.get("version_status") or {}).items()}
                return {
                    "arxiv_id": arxiv_id,
                    "status": "skipped",
                    "seconds": 0.0,
                    "versions": int(previous.get("versions_seen", len(specs))),
                    "versions_parsed": sum(1 for st in v_status.values() if st == "parsed"),
                    "versions_partial": sum(1 for st in v_status.values() if st == "partial"),
                    "versions_failed": sum(1 for st in v_status.values() if st == "failed"),
                    "empty_versions": len(previous.get("empty_versions") or []),
                    "version_status_counts": dict(Counter(v_status.values())),
                    "export_ready": recorded_export,
                    "elements_before_dedup": int(previous.get("elements_before_dedup", 0)),
                    "elements_after_dedup": int(previous.get("elements_after_dedup", 0)),
                    "bibtex_entries_before_dedup": int(
                        previous.get("bibtex_entries_before_dedup", 0)
                    ),
                    "bibtex_entries_after_dedup": int(
                        previous.get("bibtex_entries_after_dedup", 0)
                    ),
                    "unresolved_citation_keys": (
                        sum(len(keys) for keys in unresolved.values())
                        if isinstance(unresolved, dict)
                        else int(unresolved)
                    ),
                    "unresolved_nocite_keys": sum(len(keys) for keys in unresolved_nocite.values()),
                }
            else:
                (publication_dir / "_SUCCESS").unlink(missing_ok=True)
                (publication_dir / "_EXPORT_READY").unlink(missing_ok=True)
        else:
            (publication_dir / "_SUCCESS").unlink(missing_ok=True)
            (publication_dir / "_EXPORT_READY").unlink(missing_ok=True)
    elif force:
        (publication_dir / "_SUCCESS").unlink(missing_ok=True)
        (publication_dir / "_EXPORT_READY").unlink(missing_ok=True)

    gather_module, normalize_module, bib_module, macros_module = _load_tv2_modules()
    gathered: dict[int, Any] = {}
    entries_by_version: dict[int, Any] = {}
    raw_bib_texts: dict[int, str] = {}
    version_dirs: dict[int, Path] = {}
    version_status: dict[int, str] = {}
    gather_stats: dict[str, Any] = {}

    for spec in specs:
        version = _version_number(spec["version"])
        status = str(spec.get("source_status") or "unknown")
        version_dir = paper_dir / f"v{version}"
        if not version_dir.is_dir():
            version_dir = paper_dir / "sources" / f"v{version}"

        has_tex = _has_tex_files(version_dir)
        if not has_tex:
            version_status[version] = (
                "empty_no_tex" if status in ("empty", "empty_no_tex", "pdf_only") else "blocked_input"
            )
            continue

        if title_hint:
            result = gather_module.flatten(version_dir, title_hint=title_hint)
        else:
            result = gather_module.flatten(version_dir)
        if result.root is None or not getattr(result, "text", "").strip():
            version_status[version] = "failed"
            gather_stats[f"v{version}"] = {
                "root": result.root if result else None,
                "used_files": [str(path) for path in getattr(result, "used_files", [])],
                "unused_files": [str(path) for path in getattr(result, "unused_files", [])],
                "used_file_count": len(getattr(result, "used_files", [])),
                "unused_file_count": len(getattr(result, "unused_files", [])),
                "missing_files": list(getattr(result, "missing_files", [])),
                "cyclic_includes": list(getattr(result, "cyclic_includes", [])),
                "non_utf8_files": list(getattr(result, "non_utf8_files", [])),
                "root_candidates": list(getattr(result, "root_candidates", [])),
                "diagnostics": list(getattr(result, "diagnostics", [])),
                "failure_reason": "empty_gathered_text",
            }
            continue

        # Expand verified equation macro aliases before hierarchy building and bib extraction
        expanded_text, macro_diags = macros_module.expand_equation_macros(result.text)
        result.text = expanded_text
        if hasattr(result, "diagnostics"):
            result.diagnostics.extend(macro_diags)

        from .harvmac import is_harvmac_source, adapt_harvmac_text
        raw_for_bib = result.text
        if is_harvmac_source(result.text):
            result.text = adapt_harvmac_text(result.text)

        gathered[version] = result
        raw_bib_texts[version] = raw_for_bib
        version_dirs[version] = version_dir
        version_status[version] = "gathered"

    publication_cite_keys = {
        key for text in raw_bib_texts.values() for key in normalize_module.cite_keys(text)
    }
    for version, text in raw_bib_texts.items():
        rec_bbls: list[tuple[str, str]] | None = None
        if recovery_store is not None:
            v_receipt_file = paper_dir / "sources" / f".v{version}.receipt.json"
            if not v_receipt_file.is_file():
                v_receipt_file = paper_dir / f".v{version}.receipt.json"
            source_fp = None
            if v_receipt_file.is_file():
                try:
                    r_data = json.loads(v_receipt_file.read_text(encoding="utf-8"))
                    f_hashes = r_data.get("files_sha256", {})
                    source_fp = hashlib.sha256(
                        json.dumps(dict(status="success", files=f_hashes), ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
                    ).hexdigest()
                except Exception as exc:
                    raise ValueError(f"Failed to read receipt for {arxiv_id} v{version}: {exc}")

            from types import SimpleNamespace
            v_ref = SimpleNamespace(
                arxiv_id=arxiv_id.replace("-", "."),
                version=version,
                source_fingerprint=source_fp,
                source_status="tex",
            )
            # Only match the exact compilation root bibliography; NEVER take supplement .bbl
            root_file = getattr(gathered.get(version), "root", None)
            rec_list = recovery_store.bibliographies(v_ref, root=root_file, allow_root=True)
            if rec_list:
                rec_bbls = [(m, t) for m, t, _ in rec_list]

        entries_by_version[version] = bib_module.extract(
            version_dirs[version],
            text,
            extra_citation_keys=publication_cite_keys,
            recovery_bbls=rec_bbls,
        )

    unified_entries, rename_maps, bibtex_conflicts = bib_module.dedup(
        entries_by_version, return_conflicts=True
    )
    conflicted_keys_by_version: dict[int, set[str]] = {}
    for item in bibtex_conflicts:
        v = item.get("version")
        k = item.get("citation_key")
        if v is not None and k is not None:
            conflicted_keys_by_version.setdefault(v, set()).add(k)
    if isinstance(unified_entries, dict):
        unified_entries = list(unified_entries.values())

    bibtex_rows = [
        {col: _entry_to_dict(entry, arxiv_id).get(col) for col in BIBTEX_COLUMNS}
        for entry in unified_entries
    ]
    unified_keys = {
        str(row.get("citation_key"))
        for row in bibtex_rows
        if row.get("citation_key") is not None
    }
    cite_keys = getattr(normalize_module, "cite_keys", None)
    unresolved_citation_keys: dict[str, list[str]] = {}
    unresolved_nocite_keys: dict[str, list[str]] = {}
    nocite_keys = getattr(normalize_module, "nocite_keys", None)
    store = PublicationStore(arxiv_id)

    for spec in specs:
        version = _version_number(spec["version"])
        if version not in gathered:
            store.record_empty_version(version)
            continue
        result = gathered[version]
        tree = build_tree(result.text, normalize_module.split_sentences)
        if callable(nocite_keys):
            requested = {
                key
                for node, _ in tree.walk()
                if not getattr(node, "is_literal", False)
                for key in nocite_keys(node.content)
            }
            missing_nocite = sorted(requested - unified_keys)
            if missing_nocite:
                unresolved_nocite_keys[f"v{version}"] = missing_nocite
        _normalize_tree(tree, normalize_module, _rename_map_for_version(rename_maps, version))

        semantic_count = sum(
            1 for node, _ in tree.walk()
            if node.kind in ("sentence", "formula", "list", "item", "table", "figure")
        )
        if semantic_count == 0:
            version_status[version] = "failed"
            store.record_empty_version(version)
            gather_stats[f"v{version}"] = {
                "root": result.root,
                "used_files": [str(path) for path in result.used_files],
                "unused_files": [str(path) for path in result.unused_files],
                "used_file_count": len(result.used_files),
                "unused_file_count": len(result.unused_files),
                "missing_files": list(getattr(result, "missing_files", [])),
                "cyclic_includes": list(getattr(result, "cyclic_includes", [])),
                "non_utf8_files": list(getattr(result, "non_utf8_files", [])),
                "root_candidates": list(getattr(result, "root_candidates", [])),
                "diagnostics": list(getattr(result, "diagnostics", [])),
                "failure_reason": "empty_tree_semantic_count_zero",
            }
            continue

        cited: set[str] = set()
        missing: list[str] = []
        if callable(cite_keys):
            cited = {
                key
                for node, _ in tree.walk()
                if not getattr(node, "is_literal", False)
                for key in cite_keys(node.content)
            }
            missing = sorted(key for key in cited if key != "*" and key not in unified_keys)
            if missing:
                unresolved_citation_keys[f"v{version}"] = missing

        store.add_version(version, tree)
        gather_stats[f"v{version}"] = {
            "root": result.root,
            "used_files": [str(path) for path in result.used_files],
            "unused_files": [str(path) for path in result.unused_files],
            "used_file_count": len(result.used_files),
            "unused_file_count": len(result.unused_files),
            "missing_files": list(getattr(result, "missing_files", [])),
            "cyclic_includes": list(getattr(result, "cyclic_includes", [])),
            "non_utf8_files": list(getattr(result, "non_utf8_files", [])),
            "root_candidates": list(getattr(result, "root_candidates", [])),
            "diagnostics": list(getattr(result, "diagnostics", [])),
        }

        has_correctness_issues = _has_correctness_issues(getattr(result, "diagnostics", []))
        has_cited_conflicts = bool(cited.intersection(conflicted_keys_by_version.get(version, set())))
        if missing or has_correctness_issues or has_cited_conflicts:
            version_status[version] = "partial"
        else:
            version_status[version] = "parsed"

    entries_before_dedup = sum(len(entries) for entries in entries_by_version.values())
    source_counter = getattr(bib_module, "source_counts", None)
    bibtex_source_counts = source_counter(entries_by_version) if callable(source_counter) else {}

    tree_valid, val_errors = _validate_publication_store(store)
    all_clean = all(st in ("parsed", "empty_no_tex") for st in version_status.values())
    has_parsed = any(st == "parsed" for st in version_status.values())
    all_empty_expected = all(
        str(spec.get("source_status") or "") in ("empty", "empty_no_tex", "pdf_only")
        for spec in specs
    )
    zero_unresolved = not unresolved_citation_keys

    export_ready = (
        len(version_status) == len(specs)
        and all_clean
        and (has_parsed or all_empty_expected)
        and zero_unresolved
        and tree_valid
    )

    store.write(
        output_root,
        bibtex_rows,
        {
            "parser_schema_version": PARSER_SCHEMA_VERSION,
            "source_fingerprint": source_fingerprint,
            "recovery_manifest_digest": recovery_store.digest if recovery_store else None,
            "version_status": {str(k): v for k, v in version_status.items()},
            "export_ready": export_ready,
            "validation_errors": val_errors,
            "versions_parsed": sum(1 for st in version_status.values() if st == "parsed"),
            "versions_partial": sum(1 for st in version_status.values() if st == "partial"),
            "versions_failed": sum(1 for st in version_status.values() if st == "failed"),
            "versions_empty_no_tex": sum(1 for st in version_status.values() if st == "empty_no_tex"),
            "versions_blocked_input": sum(1 for st in version_status.values() if st == "blocked_input"),
            "gather": gather_stats,
            "bibtex_entries_before_dedup": entries_before_dedup,
            "bibtex_entries_after_dedup": len(bibtex_rows),
            "bibtex_source_counts_before_dedup": bibtex_source_counts,
            "bibtex_conflicts": bibtex_conflicts,
            "unresolved_citation_keys": unresolved_citation_keys,
            "unresolved_nocite_keys": unresolved_nocite_keys,
        },
    )
    return {
        "arxiv_id": arxiv_id,
        "status": "ok",
        "seconds": round(time.perf_counter() - started, 6),
        "versions": len(specs),
        "versions_parsed": sum(1 for st in version_status.values() if st == "parsed"),
        "versions_partial": sum(1 for st in version_status.values() if st == "partial"),
        "versions_failed": sum(1 for st in version_status.values() if st == "failed"),
        "empty_versions": len(store.stats.empty_versions),
        "version_status_counts": dict(Counter(version_status.values())),
        "export_ready": export_ready,
        "elements_before_dedup": store.stats.elements_before_dedup,
        "elements_after_dedup": len(store.elements),
        "bibtex_entries_before_dedup": entries_before_dedup,
        "bibtex_entries_after_dedup": len(bibtex_rows),
        "unresolved_citation_keys": sum(
            len(keys) for keys in unresolved_citation_keys.values()
        ),
        "unresolved_nocite_keys": sum(len(keys) for keys in unresolved_nocite_keys.values()),
    }


def _directory_size(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _write_paper_stats_jsonl(output_root: Path, arxiv_ids: list[str]) -> int:
    """Collect every completed publication's full ``stats.json`` into one file."""
    destination = output_root / "paper_stats.jsonl"
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    records = 0
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        for arxiv_id in sorted(set(arxiv_ids)):
            source = output_root / arxiv_id / "stats.json"
            try:
                stats = json.loads(source.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            handle.write(json.dumps(stats, ensure_ascii=False) + "\n")
            records += 1
    os.replace(temporary, destination)
    return records


def _verify_handoff_tables(dest: Path, manifest: dict[str, Any]) -> None:
    import pyarrow.parquet as pq
    files = manifest.get("files") or []
    expected_paths = {f["path"] for f in files}
    actual_paths = {p.relative_to(dest).as_posix() for p in dest.rglob("*.parquet")}
    if expected_paths != actual_paths or len(expected_paths) != len(files):
        raise ValueError(f"Handoff parquet inventory mismatch: expected {expected_paths}, got {actual_paths}")
    for file_info in files:
        fpath = dest / file_info["path"]
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing parquet file from manifest: {fpath}")
        if fpath.stat().st_size != file_info["bytes"]:
            raise ValueError(f"Parquet file size mismatch for {fpath}: expected {file_info['bytes']}, got {fpath.stat().st_size}")
        computed_sha = _compute_file_sha256(fpath)
        if computed_sha != file_info["sha256"]:
            raise ValueError(f"Parquet checksum mismatch for {fpath}: expected {file_info['sha256']}, got {computed_sha}")
        pf = pq.ParquetFile(fpath)
        if pf.metadata.num_rows != file_info["rows"]:
            raise ValueError(f"Parquet row count verification mismatch for {fpath}: expected {file_info['rows']}, got {pf.metadata.num_rows}")


def export_parquet_tables(
    output_root: Path,
    input_root: Path | None = None,
    destination: Path | None = None,
    shard_size: int = 50,
    export_mode: str = "handoff",
    run_id: str | None = None,
    snapshot_id: str | None = None,
) -> Path:
    """Publish verified Parquet tables from completed M2 runs.

    Args:
        output_root: Directory containing per-publication outputs.
        input_root: Optional M1 raw corpus directory.
        destination: Output directory for Parquet tables (default: output_root / 'tables').
        shard_size: Number of publications per Parquet shard.
        export_mode: 'handoff' (default, verified export-ready only for M3) or
                     'working' (all completed publications, for audit review).
        run_id: Optional M2 run ID (auto-detected from output_root / 'm2_stats.json' if omitted).
        snapshot_id: Optional snapshot ID (auto-detected from input_root / 'manifest.json' or 'preparation.json').
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    output_root = output_root.resolve()
    dest = (destination or (output_root / "tables")).resolve()
    dest.mkdir(parents=True, exist_ok=True)

    prepared_papers: dict[str, Any] = {}
    preparation_run_id = None
    input_manifest_sha256 = None
    if input_root:
        preparation_file = input_root / "preparation.json"
        input_manifest_file = input_root / "manifest.json"
        if preparation_file.is_file() != input_manifest_file.is_file():
            raise ValueError("Prepared input requires both preparation.json and manifest.json")
        if preparation_file.is_file():
            preparation = json.loads(preparation_file.read_text(encoding="utf-8"))
            source_manifest = json.loads(input_manifest_file.read_text(encoding="utf-8"))
            if not preparation.get("run_id") or preparation["run_id"] != source_manifest.get("run_id"):
                raise ValueError("Prepared input manifests disagree on M1 run ID")
            if not preparation.get("snapshot_id") or not isinstance(source_manifest.get("papers"), dict):
                raise ValueError("Prepared input is missing snapshot ID or paper inventory")
            if snapshot_id and snapshot_id != preparation["snapshot_id"]:
                raise ValueError("Requested snapshot ID disagrees with prepared input")
            snapshot_id = preparation["snapshot_id"]
            preparation_run_id = preparation["run_id"]
            prepared_papers = source_manifest["papers"]
            input_manifest_sha256 = _compute_file_sha256(input_manifest_file)

    if not run_id:
        stats_f = output_root / "m2_stats.json"
        if stats_f.is_file():
            try:
                run_id = json.loads(stats_f.read_text(encoding="utf-8")).get("run_id")
            except Exception:
                pass
        if not run_id:
            run_id = f"m2-{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"

    code_revision = _get_git_info().get("revision") or "unknown"

    completed_ids = sorted([
        p.name for p in output_root.iterdir()
        if p.is_dir() and (p / "_SUCCESS").is_file()
    ])

    excluded: list[dict[str, Any]] = []
    if export_mode == "handoff":
        target_ids: list[str] = []
        for cid in completed_ids:
            pub_dir = output_root / cid
            is_marker_ready = (pub_dir / "_EXPORT_READY").is_file()
            stats_file = pub_dir / "stats.json"
            is_stats_ready = False
            reason = "not_export_ready"
            if stats_file.is_file():
                try:
                    st = json.loads(stats_file.read_text(encoding="utf-8"))
                    is_stats_ready = bool(st.get("export_ready", False))
                    if not is_stats_ready:
                        v_status = st.get("version_status", {})
                        unres = st.get("unresolved_citation_keys")
                        val_errors = st.get("validation_errors")
                        if unres:
                            reason = "unresolved_citations"
                        elif any(v == "partial" for v in v_status.values()):
                            reason = "partial_version"
                        elif any(v == "failed" for v in v_status.values()):
                            reason = "failed_version"
                        elif val_errors:
                            reason = f"validation_error:{val_errors[0]}"
                        else:
                            reason = "gate_not_passed"
                    else:
                        artifacts_valid, artifact_err = _validate_publication_artifacts(pub_dir, st)
                        if not artifacts_valid:
                            is_stats_ready = False
                            reason = f"corrupted_artifact:{artifact_err}"
                except Exception:
                    reason = "invalid_stats_json"
            if is_marker_ready and is_stats_ready:
                target_ids.append(cid)
            else:
                excluded.append({"arxiv_id": cid, "reason": reason})
    else:
        target_ids = completed_ids

    string, strings, integer = pa.string(), pa.list_(pa.string()), pa.int64()
    arxiv_id_field = pa.field("arxiv_id", string, nullable=False)
    element_id_field = pa.field("element_id", string, nullable=False)

    schemas = {
        "papers": pa.schema([
            arxiv_id_field,
            ("title", string),
            ("authors", strings),
            ("submission_date", string),
            ("revised_dates", strings),
            ("venue", string),
        ]),
        "references": pa.schema([
            arxiv_id_field,
            pa.field("ref_arxiv_id", string, nullable=False),
            ("ref_title", string),
            ("ref_authors", strings),
            ("ref_submission_date", string),
            ("ref_s2_id", string),
        ]),
        "elements": pa.schema([
            element_id_field,
            arxiv_id_field,
            ("kind", string),
            ("content", string),
        ]),
        "hierarchy": pa.schema([
            arxiv_id_field,
            ("version", integer),
            element_id_field,
            pa.field("parent_id", string, nullable=False),
        ]),
        "bibtex": pa.schema([
            arxiv_id_field,
            pa.field("citation_key", string, nullable=False),
            ("entry_type", string),
            ("title", string),
            ("authors", strings),
            ("year", integer),
            ("doi", string),
            ("journal", string),
            ("url", string),
        ]),
    }

    total_rows: dict[str, int] = dict.fromkeys(schemas, 0)
    files_inventory: list[dict[str, Any]] = []

    for table_name, schema in schemas.items():
        table_dir = dest / table_name
        table_dir.mkdir(parents=True, exist_ok=True)
        # Clear existing shards to eliminate leftover/stale files from previous runs
        for old_part in table_dir.glob("*.parquet"):
            old_part.unlink()

        use_dict = {"elements": ["kind"], "bibtex": ["entry_type"]}.get(table_name, False)

        if not target_ids:
            empty_dict = {field.name: [] for field in schema}
            table = pa.Table.from_pydict(empty_dict, schema=schema)
            part_file = table_dir / "part-00000.parquet"
            pq.write_table(table, part_file, compression="zstd", use_dictionary=use_dict)
            if pq.ParquetFile(part_file).metadata.num_rows != 0:
                raise ValueError(f"Parquet row count mismatch: {part_file}")
            files_inventory.append({
                "path": part_file.relative_to(dest).as_posix(),
                "rows": 0,
                "bytes": part_file.stat().st_size,
                "sha256": _compute_file_sha256(part_file),
            })
            continue

        for shard_idx, start in enumerate(range(0, len(target_ids), shard_size)):
            shard_ids = target_ids[start:start + shard_size]
            rows: list[dict[str, Any]] = []
            for cid in shard_ids:
                if table_name == "papers":
                    if input_root:
                        paper_dir = input_root / cid
                        if not paper_dir.is_dir():
                            paper_dir = input_root / cid.replace(".", "-")
                        if not paper_dir.is_dir():
                            paper_dir = input_root / cid.replace("-", ".")
                        if not paper_dir.is_dir():
                            raise FileNotFoundError(f"Missing input directory for export-ready paper {cid}")
                        meta_file = paper_dir / "metadata.json"
                        if not meta_file.is_file():
                            raise FileNotFoundError(f"Missing metadata.json for export-ready paper {cid}")
                        try:
                            meta = json.loads(meta_file.read_text(encoding="utf-8"))
                        except Exception as exc:
                            raise ValueError(f"Failed to read metadata.json for {cid}: {exc}")

                        prep_paper = prepared_papers.get(cid) or prepared_papers.get(cid.replace("-", ".")) or prepared_papers.get(cid.replace(".", "-"))
                        if prep_paper:
                            prep_meta = prep_paper.get("record", {}).get("metadata") or prep_paper.get("metadata") or {}
                            if prep_meta and prep_meta.get("arxiv_id"):
                                if str(prep_meta["arxiv_id"]).replace("-", ".") != str(meta.get("arxiv_id") or cid).replace("-", "."):
                                    raise ValueError(f"Prepared metadata disagrees with M2 record for {cid}")

                        rows.append({
                            "arxiv_id": str(meta.get("arxiv_id") or cid).replace("-", "."),
                            "title": meta.get("title") or "",
                            "authors": meta.get("authors") or [],
                            "submission_date": meta.get("submission_date") or "",
                            "revised_dates": meta.get("revised_dates") or [],
                            "venue": meta.get("venue") or "",
                        })
                elif table_name == "references":
                    if input_root:
                        paper_dir = input_root / cid
                        if not paper_dir.is_dir():
                            paper_dir = input_root / cid.replace(".", "-")
                        if not paper_dir.is_dir():
                            paper_dir = input_root / cid.replace("-", ".")
                        if not paper_dir.is_dir():
                            raise FileNotFoundError(f"Missing input directory for export-ready paper {cid}")
                        meta_file = paper_dir / "metadata.json"
                        if not meta_file.is_file():
                            raise FileNotFoundError(f"Missing metadata.json for export-ready paper {cid}")
                        try:
                            meta = json.loads(meta_file.read_text(encoding="utf-8"))
                        except Exception as exc:
                            raise ValueError(f"Failed to read metadata.json for {cid}: {exc}")
                        aid = str(meta.get("arxiv_id") or cid).replace("-", ".")

                        ref_file = paper_dir / "reference_result.json"
                        if not ref_file.is_file():
                            ref_file = paper_dir / "references.json"
                        if ref_file.is_file():
                            try:
                                ref_data = json.loads(ref_file.read_text(encoding="utf-8"))
                            except Exception as exc:
                                raise ValueError(f"Failed to read reference data for {cid}: {exc}")

                            prep_paper = prepared_papers.get(cid) or prepared_papers.get(cid.replace("-", ".")) or prepared_papers.get(cid.replace(".", "-"))
                            if str(ref_data.get("arxiv_id", "")).replace("-", ".") != aid:
                                raise ValueError(f"M1 reference receipt disagrees with prepared manifest for {cid}: arxiv_id")
                            if prep_paper and isinstance(prep_paper.get("references"), dict):
                                expected_status = prep_paper["references"].get("status")
                                if ref_data.get("status") != expected_status:
                                    raise ValueError(f"M1 reference receipt disagrees with prepared manifest for {cid}")

                            for ref_key, item in sorted((ref_data.get("references") or {}).items()):
                                ref_aid = ref_key if "/" in ref_key else ref_key.replace("-", ".")
                                rows.append({
                                    "arxiv_id": aid,
                                    "ref_arxiv_id": ref_aid,
                                    "ref_title": item.get("title") or "",
                                    "ref_authors": item.get("authors") or [],
                                    "ref_submission_date": item.get("submission_date") or "",
                                    "ref_s2_id": item.get("semantic_scholar_id") or "",
                                })
                else:
                    jsonl_file = output_root / cid / f"{table_name}.jsonl"
                    if not jsonl_file.is_file():
                        raise FileNotFoundError(f"Missing {table_name}.jsonl for export-ready paper {cid}")
                    with jsonl_file.open("r", encoding="utf-8") as f:
                        for line_idx, line in enumerate(f):
                            if line.strip():
                                try:
                                    rows.append(json.loads(line))
                                except Exception as exc:
                                    raise ValueError(f"Corrupted line {line_idx} in {jsonl_file}: {exc}")

            part_file = table_dir / f"part-{shard_idx:05d}.parquet"
            if rows:
                pydict = {field.name: [r.get(field.name) for r in rows] for field in schema}
                table = pa.Table.from_pydict(pydict, schema=schema)
                pq.write_table(table, part_file, compression="zstd", use_dictionary=use_dict)
                actual_num_rows = pq.ParquetFile(part_file).metadata.num_rows
                if actual_num_rows != len(rows):
                    raise ValueError(f"Parquet row count mismatch in {part_file}: expected {len(rows)}, got {actual_num_rows}")
                total_rows[table_name] += len(rows)
                files_inventory.append({
                    "path": part_file.relative_to(dest).as_posix(),
                    "rows": len(rows),
                    "bytes": part_file.stat().st_size,
                    "sha256": _compute_file_sha256(part_file),
                })
            else:
                empty_dict = {field.name: [] for field in schema}
                table = pa.Table.from_pydict(empty_dict, schema=schema)
                pq.write_table(table, part_file, compression="zstd", use_dictionary=use_dict)
                if pq.ParquetFile(part_file).metadata.num_rows != 0:
                    raise ValueError(f"Parquet row count mismatch in {part_file}")
                files_inventory.append({
                    "path": part_file.relative_to(dest).as_posix(),
                    "rows": 0,
                    "bytes": part_file.stat().st_size,
                    "sha256": _compute_file_sha256(part_file),
                })

    run_status = "partial" if excluded or len(completed_ids) < len(prepared_papers) else "success"
    if not re.fullmatch(r"[A-Za-z0-9._-]+", run_id):
        raise ValueError(f"Invalid run ID: {run_id!r}")
    run_manifest = {
        "kind": "m2-run-1.0",
        "run_id": run_id,
        "snapshot_id": snapshot_id,
        "preparation_run_id": preparation_run_id,
        "input_manifest_sha256": input_manifest_sha256,
        "code_revision": code_revision,
        "status": run_status,
        "publications_expected": len(prepared_papers) if prepared_papers else len(completed_ids),
        "publications_processed": len(completed_ids),
        "publications_export_ready": len(target_ids) if export_mode == "handoff" else sum(
            (output_root / cid / "_EXPORT_READY").is_file() for cid in completed_ids
        ),
    }
    run_manifest_path = Path("run_manifests") / f"{run_id}.json"
    run_manifest_file = output_root / run_manifest_path
    run_manifest_file.parent.mkdir(parents=True, exist_ok=True)
    run_manifest_bytes = (json.dumps(run_manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if run_manifest_file.is_file():
        if run_manifest_file.read_bytes() != run_manifest_bytes:
            raise ValueError(f"Run manifest already exists with different contents: {run_manifest_file}")
    else:
        temporary = run_manifest_file.with_suffix(".tmp")
        temporary.write_bytes(run_manifest_bytes)
        os.replace(temporary, run_manifest_file)

    manifest = {
        "kind": "m2-handoff-tables-1.0",
        "schema_version": "m2-published-tables-2.0",
        "run_id": run_id,
        "snapshot_id": snapshot_id,
        "code_revision": code_revision,
        "run_status": run_status,
        "run_manifest_path": run_manifest_path.as_posix(),
        "run_manifest_sha256": _compute_file_sha256(run_manifest_file),
        "export_mode": export_mode,
        "publications_expected": len(prepared_papers) if prepared_papers else len(completed_ids),
        "publications_considered": len(completed_ids),
        "publications_processed": len(completed_ids),
        "publications_included": len(target_ids),
        "publications_export_ready": sum(
            1 for cid in completed_ids if (output_root / cid / "_EXPORT_READY").is_file()
        ),
        "publications_excluded": len(excluded),
        "excluded_publications": excluded,
        "excluded": excluded,
        "rows": total_rows,
        "tables": {name: {"rows": total_rows[name]} for name in schemas},
        "files": files_inventory,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    _verify_handoff_tables(dest, manifest)
    return dest


def _auto_discover_reprocess_context(reprocess_arg: Any) -> tuple[Path, Path, bool]:
    ids: list[str] = []
    if isinstance(reprocess_arg, (list, tuple, set)):
        for x in reprocess_arg:
            if isinstance(x, str):
                if (x.endswith(".txt") or x.endswith(".json")) and Path(x).is_file():
                    p = Path(x)
                    if p.suffix == ".json":
                        data = json.loads(p.read_text(encoding="utf-8"))
                        ids.extend(list(data) if isinstance(data, (list, dict)) else [])
                    elif p.suffix == ".txt":
                        ids.extend([line.strip() for line in p.read_text(encoding="utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")])
                else:
                    for part in x.split(","):
                        if part.strip():
                            ids.append(part.strip())
    elif isinstance(reprocess_arg, str):
        p = Path(reprocess_arg)
        if p.is_file():
            if p.suffix == ".json":
                data = json.loads(p.read_text(encoding="utf-8"))
                ids.extend(list(data) if isinstance(data, (list, dict)) else [])
            elif p.suffix == ".txt":
                ids.extend([line.strip() for line in p.read_text(encoding="utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")])
        else:
            for part in reprocess_arg.split(","):
                if part.strip():
                    ids.append(part.strip())

    if not ids:
        raise ValueError("reprocess_papers must contain at least one non-empty arXiv ID")

    target_dir_names = {ids[0].replace(".", "-"), ids[0].replace("-", ".")}
    candidate_roots = [
        Path("data-M3/workspace/accounts"),
        Path.cwd() / "data-M3" / "workspace" / "accounts",
    ]
    for root in candidate_roots:
        if root.is_dir():
            for raw_dir in root.glob("*/*/raw"):
                if any((raw_dir / name).is_dir() for name in target_dir_names):
                    out_dir = raw_dir.parent / "m2" / "full"
                    return raw_dir.resolve(), out_dir.resolve(), True

    raise FileNotFoundError(f"Could not automatically locate raw input directory for papers: {ids[:3]}. Please pass --input explicitly.")


def run(args: argparse.Namespace) -> int:
    workers_opt = getattr(args, "workers", None)
    if workers_opt is not None and workers_opt < 0:
        raise ValueError(f"--workers must be >= 0 (got {workers_opt})")
    if getattr(args, "input", None) is None:
        reprocess_arg = getattr(args, "reprocess_papers", None)
        if reprocess_arg:
            discovered_input, discovered_output, auto_parquet = _auto_discover_reprocess_context(reprocess_arg)
            args.input = str(discovered_input)
            if getattr(args, "output", "processed") == "processed":
                args.output = str(discovered_output)
            if auto_parquet and not getattr(args, "parquet", False):
                args.parquet = True
        else:
            raise ValueError("--input is required")

    input_root = Path(args.input).resolve()
    if not input_root.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_root}")

    if args.inventory:
        result = inventory(input_root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    _load_tv2_modules()
    output_root = Path(args.output).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    stats_path = output_root / "m2_stats.json"
    try:
        previous_summary = json.loads(stats_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        previous_summary = {}

    run_id = f"m2-{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"
    all_papers = discover_papers(input_root)
    total_corpus_papers = len(all_papers)
    is_subset = (args.limit is not None and args.limit < total_corpus_papers)
    run_scope = "subset" if is_subset else "full_corpus"
    papers = all_papers[: args.limit] if args.limit is not None else all_papers
    versions_requested = sum(len(load_version_specs(paper)[1]) for paper in papers)

    recovery_manifest_str: str | None = None
    recovery_manifest_digest: str | None = None
    if getattr(args, "recovery", None):
        rec_path = Path(args.recovery).resolve()
        if rec_path.is_dir():
            rec_path = rec_path / "manifest.json"
        if not rec_path.is_file():
            raise FileNotFoundError(f"Recovery manifest not found: {rec_path}")
        recovery_manifest_str = str(rec_path)
        try:
            from ..parsing.recovery import load_recovery
        except ImportError:
            from parsing.recovery import load_recovery
        rec_store = load_recovery(rec_path)
        if rec_store is None:
            raise RuntimeError(f"Failed to load recovery store from {rec_path}")
        recovery_manifest_digest = rec_store.digest

    reprocess_set: set[str] = set()
    reprocess_arg = getattr(args, "reprocess_papers", None)
    if reprocess_arg is not None:
        if isinstance(reprocess_arg, (list, set, tuple)):
            if len(reprocess_arg) == 1 and isinstance(reprocess_arg[0], str) and (reprocess_arg[0].endswith(".json") or reprocess_arg[0].endswith(".txt")) and Path(reprocess_arg[0]).is_file():
                reprocess_arg = reprocess_arg[0]
            else:
                flat = []
                for item in reprocess_arg:
                    if isinstance(item, str) and "," in item:
                        flat.extend(x.strip() for x in item.split(",") if x.strip())
                    elif isinstance(item, str):
                        flat.append(item.strip())
                    else:
                        flat.append(item)
                requested = flat
        if isinstance(reprocess_arg, str):
            p = Path(reprocess_arg)
            if p.is_file():
                if p.suffix == ".json":
                    try:
                        data = json.loads(p.read_text(encoding="utf-8"))
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"Invalid reprocess JSON file: {p}") from exc
                    if not isinstance(data, (list, dict)):
                        raise ValueError(f"Reprocess JSON must be an ID list or object: {p}")
                    requested = list(data)
                elif p.suffix == ".txt":
                    requested = [line.strip() for line in p.read_text(encoding="utf-8").splitlines()
                                 if line.strip() and not line.lstrip().startswith("#")]
                else:
                    raise ValueError(f"Reprocess file must be .txt or .json: {p}")
            elif p.suffix in {".txt", ".json"}:
                raise FileNotFoundError(f"Reprocess ID file not found: {p}")
            else:
                requested = [x.strip() for x in reprocess_arg.split(",") if x.strip()]
        elif not isinstance(reprocess_arg, (list, set, tuple)):
            raise ValueError("reprocess_papers must be an ID sequence, comma-separated IDs, or .txt/.json path")

        if not requested or any(not isinstance(value, str) or not value.strip() for value in requested):
            raise ValueError("reprocess_papers must contain at least one non-empty arXiv ID")
        reprocess_set = {value.strip().replace(".", "-") for value in requested}
        all_ids = {paper.name for paper in all_papers}
        selected_ids = {paper.name for paper in papers}
        unknown = reprocess_set - all_ids
        excluded = reprocess_set - selected_ids
        if unknown:
            raise ValueError(f"reprocess papers not found in input corpus: {sorted(unknown)}")
        if excluded:
            raise ValueError(f"reprocess papers excluded by --limit: {sorted(excluded)}")
        if getattr(args, "force", False):
            raise ValueError("--force cannot be combined with --reprocess-papers")

    started = time.perf_counter()
    memory = MemorySampler()
    memory.start()
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    workers = args.workers or max(1, (os.cpu_count() or 2) - 1)

    def _is_paper_forced(paper_path: Path) -> bool:
        if getattr(args, "force", False):
            return True
        if not reprocess_set:
            return False
        return paper_path.name in reprocess_set

    try:
        if workers == 1:
            for index, paper in enumerate(papers, start=1):
                try:
                    result = process_paper(
                        str(paper),
                        str(output_root),
                        _is_paper_forced(paper),
                        recovery_manifest=recovery_manifest_str,
                    )
                    results.append(result)
                    print(f"[{index}/{len(papers)}] {result['arxiv_id']}: {result['status']}")
                except Exception as error:
                    record = {
                        "paper": paper.name,
                        "error": f"{type(error).__name__}: {error}",
                        "traceback": traceback.format_exc(),
                    }
                    errors.append(record)
                    print(f"[{index}/{len(papers)}] {paper.name}: ERROR {error}", file=sys.stderr)
        else:
            with ProcessPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(
                        process_paper,
                        str(paper),
                        str(output_root),
                        _is_paper_forced(paper),
                        recovery_manifest_str,
                    ): paper
                    for paper in papers
                }
                for index, future in enumerate(as_completed(futures), start=1):
                    paper = futures[future]
                    try:
                        result = future.result()
                        results.append(result)
                        print(f"[{index}/{len(futures)}] {result['arxiv_id']}: {result['status']}")
                    except Exception as error:
                        record = {
                            "paper": paper.name,
                            "error": f"{type(error).__name__}: {error}",
                            "traceback": traceback.format_exc(),
                        }
                        errors.append(record)
                        print(f"[{index}/{len(futures)}] {paper.name}: ERROR {error}", file=sys.stderr)
        parse_wall_time = time.perf_counter() - started
        parse_sample_count = len(memory.samples_mb) if args.parquet else None
        freshly_processed = [row for row in results if row["status"] == "ok"]
        not_reprocessed = reprocess_set - {str(row["arxiv_id"]).replace(".", "-") for row in freshly_processed}
        if not_reprocessed:
            errors.append({"paper": ", ".join(sorted(not_reprocessed)),
                           "error": "Requested papers were not reprocessed", "traceback": ""})
        completed = [row for row in results if row["status"] in {"ok", "skipped"}]
        skipped = [row for row in results if row["status"] == "skipped"]
        paper_stats_records = _write_paper_stats_jsonl(
            output_root, [str(row["arxiv_id"]) for row in completed]
        )

        benchmark_dir = output_root / "benchmark"
        benchmark_dir.mkdir(parents=True, exist_ok=True)

        export_wall_time = 0.0
        export_mode = getattr(args, "export_mode", "handoff")
        if args.parquet:
            export_started = time.perf_counter()
            try:
                parquet_dest = export_parquet_tables(
                    output_root, input_root=input_root, export_mode=export_mode, run_id=run_id
                )
                print(f"Parquet tables exported ({export_mode} mode) to: {parquet_dest}")
            except Exception as p_err:
                print(f"Parquet export failed: {p_err}", file=sys.stderr)
                errors.append({"paper": "corpus_parquet_export", "error": str(p_err), "traceback": traceback.format_exc()})
            export_wall_time = time.perf_counter() - export_started
    finally:
        memory.stop()

    memory.save_csv(benchmark_dir / f"resource_samples_{run_id}.csv")
    parse_ram_samples = memory.samples_mb[:parse_sample_count]

    total_wall_time = parse_wall_time + export_wall_time
    parse_wall_time_s = round(parse_wall_time, 3)
    export_wall_time_s = round(export_wall_time, 3)
    total_wall_time_s = round(total_wall_time, 3)

    wall_seconds_per_pub = round(parse_wall_time / len(papers), 6) if papers else 0.0
    worker_task_avg = (
        round(
            sum(row["seconds"] for row in freshly_processed) / len(freshly_processed),
            6,
        )
        if freshly_processed
        else None
    )
    throughput_pubs_per_sec = round(len(papers) / parse_wall_time, 3) if parse_wall_time > 0 else 0.0

    last_run = {
        "run_id": run_id,
        "run_scope": run_scope,
        "wall_time_s": parse_wall_time_s,
        "export_wall_time_s": export_wall_time_s,
        "total_wall_time_s": total_wall_time_s,
        "wall_seconds_per_publication": wall_seconds_per_pub,
        "worker_task_avg_seconds": worker_task_avg,
        "avg_seconds_per_processed_paper": worker_task_avg,
        "throughput_publications_per_second": throughput_pubs_per_sec,
        "peak_ram_mb": memory.peak_mb,
        "avg_ram_mb": memory.average_mb,
        "workers": workers,
        "recovery_manifest": recovery_manifest_str,
        "recovery_manifest_digest": recovery_manifest_digest,
        "papers_freshly_processed": len(freshly_processed),
        "papers_skipped": len(skipped),
        "receipt_file": f"benchmark_receipt_{run_id}.json",
        "samples_file": f"resource_samples_{run_id}.csv",
    }

    complete_corpus_run = (not is_subset) and (len(completed) == total_corpus_papers) and not errors
    previous_benchmark = previous_summary.get("benchmark")
    if not isinstance(previous_benchmark, dict) and previous_summary:
        previous_benchmark = {
            "run_id": previous_summary.get("run_id", "legacy"),
            "run_scope": previous_summary.get("run_scope", "full_corpus" if previous_summary.get("papers_processed") == previous_summary.get("papers_requested") else "subset"),
            "complete_corpus_run": (
                previous_summary.get("papers_processed")
                == previous_summary.get("papers_requested")
                and previous_summary.get("papers_failed", 0) == 0
                and not is_subset
            ),
            "wall_time_s": previous_summary.get("wall_time_s"),
            "export_wall_time_s": previous_summary.get("export_wall_time_s", 0.0),
            "total_wall_time_s": previous_summary.get("total_wall_time_s", previous_summary.get("wall_time_s")),
            "wall_seconds_per_publication": previous_summary.get(
                "wall_seconds_per_publication",
                round(previous_summary.get("wall_time_s", 0) / max(1, previous_summary.get("papers_requested", 1)), 6)
                if previous_summary.get("wall_time_s") else None
            ),
            "worker_task_avg_seconds": previous_summary.get(
                "worker_task_avg_seconds",
                previous_summary.get("avg_seconds_per_processed_paper"),
            ),
            "avg_seconds_per_processed_paper": previous_summary.get(
                "avg_seconds_per_processed_paper"
            ),
            "throughput_publications_per_second": previous_summary.get("throughput_publications_per_second"),
            "peak_ram_mb": previous_summary.get("peak_ram_mb"),
            "avg_ram_mb": previous_summary.get("avg_ram_mb"),
            "workers": previous_summary.get("workers"),
            "papers_requested": previous_summary.get("papers_requested"),
            "versions_requested": previous_summary.get("versions_requested"),
            "total_corpus_papers": previous_summary.get("total_corpus_papers", len(papers)),
        }
    if isinstance(previous_benchmark, dict) and (
        previous_benchmark.get("papers_requested", len(papers)) != len(papers)
        or previous_benchmark.get("versions_requested", versions_requested) != versions_requested
        or is_subset
    ):
        previous_benchmark = None

    is_new_benchmark = (
        (not is_subset and len(freshly_processed) == len(papers) and not errors)
        or not isinstance(previous_benchmark, dict)
    )

    if is_new_benchmark:
        benchmark = {
            "run_id": run_id,
            "run_scope": run_scope,
            "complete_corpus_run": complete_corpus_run,
            "papers_requested": len(papers),
            "total_corpus_papers": total_corpus_papers,
            "versions_requested": versions_requested,
            "wall_time_s": parse_wall_time_s,
            "export_wall_time_s": export_wall_time_s,
            "total_wall_time_s": total_wall_time_s,
            "wall_seconds_per_publication": wall_seconds_per_pub,
            "worker_task_avg_seconds": worker_task_avg,
            "avg_seconds_per_processed_paper": worker_task_avg,
            "throughput_publications_per_second": throughput_pubs_per_sec,
            "peak_ram_mb": memory.peak_mb,
            "avg_ram_mb": memory.average_mb,
            "workers": workers,
            "receipt_file": "benchmark_receipt.json",
            "samples_file": "resource_samples.csv",
        }
    else:
        benchmark = previous_benchmark

    versions_parsed = sum(row.get("versions_parsed", 0) for row in completed)
    versions_partial = sum(row.get("versions_partial", 0) for row in completed)
    versions_failed = sum(row.get("versions_failed", 0) for row in completed)
    papers_export_ready = sum(1 for row in completed if row.get("export_ready"))

    version_status_counts: Counter[str] = Counter()
    for row in completed:
        version_status_counts.update(row["version_status_counts"])

    # First write errors so errors.jsonl is on disk
    with (output_root / "errors.jsonl").open("w", encoding="utf-8") as handle:
        for error in errors:
            handle.write(json.dumps(error, ensure_ascii=False) + "\n")

    tables_dir = output_root / "tables"
    parquet_bytes = _directory_size(tables_dir) if tables_dir.is_dir() else 0
    all_disk_bytes_pre = _directory_size(output_root)
    working_bytes = all_disk_bytes_pre - parquet_bytes

    # Save detailed benchmark receipt with git, environment, and boundary metadata
    git_info = _get_git_info()
    env_info = _detect_environment()
    receipt = {
        "schema_version": "m2-benchmark-receipt-2.0",
        "run_id": run_id,
        "run_scope": run_scope,
        "complete_corpus_run": complete_corpus_run,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "git": git_info,
        "environment": env_info,
        "boundaries": {
            "parse_phase": {
                "wall_time_s": parse_wall_time_s,
                "wall_seconds_per_publication": wall_seconds_per_pub,
                "worker_task_avg_seconds": worker_task_avg,
                "throughput_publications_per_second": throughput_pubs_per_sec,
                "peak_ram_mb": round(max(parse_ram_samples), 3) if parse_ram_samples else None,
                "avg_ram_mb": round(sum(parse_ram_samples) / len(parse_ram_samples), 3) if parse_ram_samples else None,
                "ram_samples_count": len(parse_ram_samples),
            },
            "export_phase": {
                "enabled": bool(args.parquet),
                "export_mode": export_mode if args.parquet else None,
                "wall_time_s": export_wall_time_s,
            },
            "total_wall_time_s": total_wall_time_s,
            "ram_sampling_scope": "parse_and_export" if args.parquet else "parse",
        },
        "config": {
            "workers": workers,
            "sampling_interval_s": memory.interval_s,
            "limit": args.limit,
            "force": args.force,
            "parquet": args.parquet,
            "export_mode": export_mode,
            "recovery_manifest": recovery_manifest_str,
            "recovery_manifest_digest": recovery_manifest_digest,
        },
        "metrics": {
            "wall_time_s": parse_wall_time_s,
            "export_wall_time_s": export_wall_time_s,
            "total_wall_time_s": total_wall_time_s,
            "wall_seconds_per_publication": wall_seconds_per_pub,
            "worker_task_avg_seconds": worker_task_avg,
            "throughput_publications_per_second": throughput_pubs_per_sec,
            "peak_ram_mb": memory.peak_mb,
            "avg_ram_mb": memory.average_mb,
        },
    }
    receipt_text = json.dumps(receipt, ensure_ascii=False, indent=2)
    (benchmark_dir / f"benchmark_receipt_{run_id}.json").write_text(
        receipt_text, encoding="utf-8"
    )
    if is_new_benchmark:
        (benchmark_dir / "benchmark_receipt.json").write_text(
            receipt_text, encoding="utf-8"
        )
        memory.save_csv(benchmark_dir / "resource_samples.csv")

    summary = {
        "run_id": run_id,
        "run_scope": run_scope,
        "complete_corpus_run": complete_corpus_run,
        "recovery_manifest": recovery_manifest_str,
        "recovery_manifest_digest": recovery_manifest_digest,
        "parser_schema_version": PARSER_SCHEMA_VERSION,
        "papers_requested": len(papers),
        "total_corpus_papers": total_corpus_papers,
        "papers_processed": len(completed),
        "papers_freshly_processed": len(freshly_processed),
        "papers_skipped": len(skipped),
        "papers_failed": len(errors),
        "papers_export_ready": papers_export_ready,
        "export_ready_rate": papers_export_ready / len(papers) if papers else 0.0,
        "task_completion_rate": len(completed) / len(papers) if papers else 0.0,
        "parse_success_rate": len(completed) / len(papers) if papers else 0.0,
        "versions_requested": versions_requested,
        "version_parse_coverage": (
            (versions_parsed + versions_partial) / versions_requested
            if versions_requested
            else 0.0
        ),
        "versions_parsed": versions_parsed,
        "versions_partial": versions_partial,
        "versions_failed": versions_failed,
        "empty_versions": sum(row.get("empty_versions", 0) for row in completed),
        "version_status_counts": dict(sorted(version_status_counts.items())),
        "elements_before_dedup": sum(
            row.get("elements_before_dedup", 0) for row in completed
        ),
        "elements_after_dedup": sum(
            row.get("elements_after_dedup", 0) for row in completed
        ),
        "bibtex_entries_before_dedup": sum(
            row.get("bibtex_entries_before_dedup", 0) for row in completed
        ),
        "bibtex_entries_after_dedup": sum(
            row.get("bibtex_entries_after_dedup", 0) for row in completed
        ),
        "unresolved_citation_keys": sum(
            row.get("unresolved_citation_keys", 0) for row in completed
        ),
        "unresolved_nocite_keys": sum(
            row.get("unresolved_nocite_keys", 0) for row in completed
        ),
        "paper_stats_file": "paper_stats.jsonl",
        "paper_stats_records": paper_stats_records,
        "wall_time_s": benchmark.get("wall_time_s"),
        "export_wall_time_s": benchmark.get("export_wall_time_s", 0.0),
        "total_wall_time_s": benchmark.get("total_wall_time_s", benchmark.get("wall_time_s")),
        "wall_seconds_per_publication": benchmark.get("wall_seconds_per_publication"),
        "worker_task_avg_seconds": benchmark.get("worker_task_avg_seconds"),
        "avg_seconds_per_processed_paper": benchmark.get(
            "avg_seconds_per_processed_paper"
        ),
        "throughput_publications_per_second": benchmark.get("throughput_publications_per_second"),
        "peak_ram_mb": benchmark.get("peak_ram_mb"),
        "avg_ram_mb": benchmark.get("avg_ram_mb"),
        "output_bytes": 0,
        "output_bytes_breakdown": {
            "total_disk_bytes": 0,
            "working_bytes": 0,
            "parquet_bytes": 0,
        },
        "workers": benchmark.get("workers"),
        "benchmark": benchmark,
        "last_run": last_run,
    }

    # Stabilize output_bytes and output_bytes_breakdown exactly with directory size on disk
    stats_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    for _ in range(5):
        total = _directory_size(output_root)
        pq_bytes = _directory_size(tables_dir) if tables_dir.is_dir() else 0
        wk_bytes = total - pq_bytes
        if (
            summary["output_bytes"] == total
            and summary["output_bytes_breakdown"]["total_disk_bytes"] == total
            and summary["output_bytes_breakdown"]["working_bytes"] == wk_bytes
            and summary["output_bytes_breakdown"]["parquet_bytes"] == pq_bytes
        ):
            break
        summary["output_bytes"] = total
        summary["output_bytes_breakdown"]["total_disk_bytes"] = total
        summary["output_bytes_breakdown"]["working_bytes"] = wk_bytes
        summary["output_bytes_breakdown"]["parquet_bytes"] = pq_bytes
        stats_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if errors:
        return 1

    if args.archive:
        archive = archive_output(output_root, None if args.archive == "auto" else Path(args.archive))
        print(f"Archive written: {archive} ({archive.stat().st_size / 1e6:.1f} MB)")

    return 0


def archive_output(output_root: Path, archive_path: Path | None = None) -> Path:
    """Pack ``output_root`` into ``<output>.tar.gz`` for sharing (Drive, M3)."""
    import tarfile

    output_root = output_root.resolve()
    if archive_path is None:
        archive_path = output_root.parent / f"{output_root.name}.tar.gz"
    archive_path = archive_path.resolve()
    if output_root in archive_path.parents:
        raise ValueError(f"Archive must be outside the output directory: {archive_path}")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = archive_path.with_name(archive_path.name + ".part")
    with tarfile.open(temporary, "w:gz", compresslevel=6) as tar:
        tar.add(output_root, arcname=output_root.name)
    os.replace(temporary, archive_path)
    return archive_path


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=None, help="M1 raw directory")
    parser.add_argument("--output", default="processed", help="M2 output directory")
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--limit", type=int, default=None, help="Process the first N papers")
    parser.add_argument("--force", action="store_true", help="Reprocess completed papers")
    parser.add_argument(
        "--reprocess-papers",
        nargs="*",
        default=None,
        help="Comma-separated or space-separated arXiv IDs, or path to a text/json file with IDs to selectively force reprocess even if _SUCCESS exists",
    )
    parser.add_argument(
        "--parquet",
        action="store_true",
        help="Export Parquet tables (papers, references, elements, hierarchy, bibtex) after parsing",
    )
    parser.add_argument(
        "--recovery",
        type=Path,
        default=None,
        help="Path to verified recovery bundle directory or manifest.json",
    )
    parser.add_argument(
        "--export-mode",
        choices=["handoff", "working"],
        default="handoff",
        help="Parquet export mode: 'handoff' (default: verified export-ready only for M3) or 'working' (all completed publications for audit)",
    )
    parser.add_argument(
        "--archive",
        nargs="?",
        const="auto",
        default=None,
        metavar="PATH",
        help="After the run, also pack the output folder into a .tar.gz "
        "(default: <output>.tar.gz next to the output folder)",
    )
    parser.add_argument(
        "--inventory",
        action="store_true",
        help="Inspect M1 data without requiring the teammate modules",
    )
    return parser


def main() -> int:
    parser = build_argument_parser()
    args = parser.parse_args()
    if args.workers is not None and args.workers < 0:
        parser.error(f"--workers must be >= 0 (got {args.workers})")
    if args.input is None and not getattr(args, "reprocess_papers", None):
        parser.error("the following arguments are required: --input")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
