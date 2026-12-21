#!/usr/bin/env python3
"""env-guard: decide whether a DIGIT-DevOps env-branch pull request can merge on its own.

Every changed file is read from git objects (``git show <sha>:<path>``) and parsed with
yaml.SafeLoader. Nothing from the pull request is ever executed, so this can run with a
write-capable token under pull_request_target.

Verdicts, strictest wins across all findings:
  auto    every change matches a self-service pattern -> the bot may approve and merge
  devops  at least one change needs a DevOps code owner
  fail    a hard error (plaintext secret, request > limit, `latest` tag, unparsable YAML)

Policy: policy.yaml next to this file. Docs: docs/pr-guardrails/README.md.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
import re
import subprocess
import sys
import urllib.request
from collections import Counter
from dataclasses import dataclass, field

import yaml

ORDER = {"auto": 0, "devops": 1, "fail": 2}
TAG_KEYS = {"image.tag", "initContainers.dbMigration.image.tag", "chart-version"}
RESOURCE_KEYS = {
    "replicas", "memory_limits", "memory_requests", "cpu_limits", "cpu_requests", "heap",
    "resources", "resources.limits.memory", "resources.limits.cpu",
    "resources.requests.memory", "resources.requests.cpu",
}
PROBE_RE = re.compile(
    r"(^|\.)(healthChecks|livenessProbe|readinessProbe|startupProbe)(\.|$)"
    r"|(initialDelaySeconds|periodSeconds|timeoutSeconds|failureThreshold|successThreshold)$"
)
SECRET_VALUE_RES = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{40,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"AccountKey=[A-Za-z0-9+/=]{40,}"),
    re.compile(r"sk-[A-Za-z0-9]{32,}"),
]
# Where a service names a Kubernetes Secret it reads (env, envFrom, volumes, image pulls).
SECRET_REF_RE = re.compile(
    r"(?:^|\.)(?:secretKeyRef\.name|secretRef\.name|secret\.secretName|existingSecret|secretName"
    r"|imagePullSecrets\.\[[^\]]*\]\.name)$")
CLUSTER_CONFIGS_VALUES = "deploy-as-code/helm/charts/cluster-configs/values.yaml"
SECRET_KEY_RE = re.compile(r"(password|passwd|secret|token|api[-_]?key|private[-_]?key|client[-_]?secret)$", re.I)


# --------------------------------------------------------------------------- utilities

def glob_re(pattern: str) -> re.Pattern:
    """Glob with ** (any depth), * (one segment) and {a,b} alternatives."""
    out, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"; i += 3; continue
        if pattern.startswith("**", i):
            out += ".*"; i += 2; continue
        if c == "*":
            out += "[^/]*"
        elif c == "?":
            out += "[^/]"
        elif c == "{":
            j = pattern.index("}", i)
            out += "(?:" + "|".join(re.escape(x) for x in pattern[i + 1:j].split(",")) + ")"
            i = j
        else:
            out += re.escape(c)
        i += 1
    return re.compile("^" + out + "$")


def matches(path: str, patterns) -> bool:
    return any(glob_re(p).match(path) for p in patterns or [])


def name_matches(name: str, patterns) -> bool:
    return any(fnmatch.fnmatchcase(name, p) for p in patterns or [])


def mem_bytes(v) -> float | None:
    if v is None or v == "":
        return None
    s = str(v).strip().strip('"')
    m = re.fullmatch(r"([0-9.]+)\s*(Ki|Mi|Gi|Ti|k|K|M|G|T|m)?", s)
    if not m:
        return math.nan
    n = float(m.group(1))
    mult = {None: 1, "Ki": 1024, "Mi": 1024**2, "Gi": 1024**3, "Ti": 1024**4,
            "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "m": 1e-3}[m.group(2)]
    return n * mult


def cpu_milli(v) -> float | None:
    if v is None or v == "":
        return None
    s = str(v).strip().strip('"')
    m = re.fullmatch(r"([0-9.]+)\s*(m)?", s)
    if not m:
        return math.nan
    return float(m.group(1)) * (1 if m.group(2) else 1000)


def heap_bytes(v) -> float | None:
    if not v:
        return None
    m = re.search(r"-Xmx([0-9]+)([kKmMgG])?", str(v))
    if not m:
        return None
    return float(m.group(1)) * {"k": 1024, "m": 1024**2, "g": 1024**3, None: 1}[(m.group(2) or "").lower() or None]


def fmt_mem(b: float) -> str:
    return f"{b / 1024**2:+.0f}Mi" if abs(b) < 1024**3 else f"{b / 1024**3:+.2f}Gi"


def fmt_cpu(m: float) -> str:
    return f"{m:+.0f}m"


def entropy(s: str) -> float:
    if not s:
        return 0.0
    c = Counter(s)
    return -sum(n / len(s) * math.log2(n / len(s)) for n in c.values())


def walk(o, prefix=()):
    """Leaf paths. Lists of dicts that all carry `name` become [name] segments, other lists are leaves."""
    if isinstance(o, dict):
        if not o and prefix:
            yield prefix, {}
        for k, v in o.items():
            yield from walk(v, prefix + (str(k),))
    elif isinstance(o, list) and o and all(isinstance(x, dict) and "name" in x for x in o):
        for x in o:
            yield from walk({k: v for k, v in x.items() if k != "name"} or {"name": x["name"]},
                            prefix + (f"[{x['name']}]",))
    else:
        yield prefix, o


def expand(o):
    """Parse multi-line strings that hold YAML (extraEnv.app, resources: |) so each
    entry is checked by name instead of as one opaque string."""
    if isinstance(o, dict):
        return {k: expand(v) for k, v in o.items()}
    if isinstance(o, list):
        return [expand(x) for x in o]
    if isinstance(o, str) and "\n" in o and o.lstrip().startswith(("-", "{", "[")) or \
            (isinstance(o, str) and "\n" in o and re.match(r"^\s*[A-Za-z0-9_.-]+:\s", o)):
        try:
            v = yaml.safe_load(o)
        except yaml.YAMLError:
            return o
        if isinstance(v, (dict, list)):
            return expand(v)
    return o


def gen(path) -> str:
    return ".".join("[*]" if p.startswith("[") and p.endswith("]") else p for p in path)


def ydiff(a, b):
    """Yield (op, path, old, new) for leaf differences between two parsed YAML values."""
    A = dict(walk(a)) if a is not None else {}
    B = dict(walk(b)) if b is not None else {}
    for k in sorted(set(A) | set(B)):
        if k not in A:
            yield "add", k, None, B[k]
        elif k not in B:
            yield "del", k, A[k], None
        elif A[k] != B[k]:
            if isinstance(A[k], list) and isinstance(B[k], list) and len(B[k]) < len(A[k]):
                yield "shrink", k, A[k], B[k]
            else:
                yield "chg", k, A[k], B[k]


# --------------------------------------------------------------------------- git access

class Repo:
    def __init__(self, path: str):
        self.path = path
        self._cache = {}

    def git(self, *args) -> str:
        return subprocess.run(["git", "-C", self.path, *args], check=True,
                              capture_output=True, text=True).stdout

    def raw(self, sha: str, path: str) -> str | None:
        key = (sha, path)
        if key not in self._cache:
            r = subprocess.run(["git", "-C", self.path, "show", f"{sha}:{path}"], capture_output=True)
            self._cache[key] = r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
        return self._cache[key]

    def load(self, sha: str, path: str):
        """(parsed, error). Missing file -> (None, None). Multi-doc -> list of docs."""
        text = self.raw(sha, path)
        if text is None:
            return None, None
        try:
            docs = [d for d in yaml.safe_load_all(text) if d is not None]
        except yaml.YAMLError as e:
            return None, str(e).splitlines()[0]
        return (docs[0] if len(docs) == 1 else (docs or {})), None

    def changes(self, base: str, head: str):
        out = self.git("diff", "--name-status", "--no-renames", f"{base}...{head}")
        for line in out.splitlines():
            st, path = line.split("\t", 1)
            yield st[0], path

    def merge_base(self, base: str, head: str) -> str:
        return self.git("merge-base", base, head).strip()


# --------------------------------------------------------------------------- findings

@dataclass
class Finding:
    level: str
    rule: str
    file: str
    msg: str


@dataclass
class Result:
    findings: list = field(default_factory=list)
    services: set = field(default_factory=set)
    onboarded: set = field(default_factory=set)
    resource_rows: list = field(default_factory=list)

    def add(self, level, rule, file, msg):
        self.findings.append(Finding(level, rule, file, msg))

    @property
    def verdict(self):
        return max((f.level for f in self.findings), key=ORDER.get, default="auto")


# --------------------------------------------------------------------------- guard

class Guard:
    def __init__(self, repo: Repo, policy: dict, branch: str, base: str, head: str,
                 base_7d: str | None = None, online: bool = False):
        self.repo, self.branch, self.head, self.online = repo, branch, head, online
        self.tip = base  # the base branch as it is now; values merged there since the PR branched count
        self.base = repo.merge_base(base, head)
        self.base_7d = base_7d
        bpol = policy["branches"].get(branch)
        if bpol is None:
            raise SystemExit(f"no policy for branch {branch}")
        self.p = {**policy["defaults"], **{k: v for k, v in bpol.items() if k != "files"}}
        self.p["resources"] = {**policy["defaults"]["resources"], **bpol.get("resources", {})}
        self.files = bpol["files"]
        self.r = Result()
        # {env file: set of Kargo-managed service keys, or {"*"} for the whole file}
        self.kargo_owned = {f: {"*"} for f in self.p.get("kargo_owned", [])}
        for f, svcs in self._discover_kargo_owned().items():
            self.kargo_owned.setdefault(f, set()).update(svcs)
        self._indexes = {}
        self._dup = {}            # handler -> {name: {files}} on the base branch
        self._secret_defaults = None
        self._branch_ns = None

    # ---- policy helpers
    def handler_for(self, path):
        for rule in self.files:
            if matches(path, [rule["pattern"]]):
                return rule
        return {"handler": "devops", "reason": "not a self-service path"}

    def cfg_level(self):
        return "auto" if self.p.get("config_changes") == "auto" else "devops"

    def protected_svc(self, name):
        return name_matches(name, self.p.get("protected_services"))

    def sensitive(self, relpath, pattern_key="sensitive_key_pattern"):
        pat = re.sub(r"\s+", "", self.p.get(pattern_key) or "")  # policy folds long patterns over lines
        return bool(pat and re.search(pat, relpath, re.I))

    def structural(self, path_tuple):
        """Chart-structure keys (image, ingress, volumes, ...) must copy an existing service.
        Anything else is the service's own application config."""
        return bool(path_tuple) and path_tuple[0] in set(self.p.get("structural_keys", []))

    def _discover_kargo_owned(self):
        owned = {}
        tree = self.repo.git("ls-tree", "-r", "--name-only", self.base).splitlines()
        for glob in self.p.get("kargo_config_globs", []):
            for path in tree:
                if not matches(path, [glob]):
                    continue
                doc, _ = self.repo.load(self.base, path)
                for scope in _kargo_scopes(doc):
                    svcs = set()
                    for s in scope.get("services") or []:
                        if isinstance(s, dict):
                            svcs.add(s.get("valuesKey") or s.get("name"))
                        else:
                            svcs.add(s)
                    for st in _find_stages(scope.get("_stages_from", scope)):
                        if st.get("envFile") and st.get("branch", self.branch) == self.branch:
                            owned.setdefault(st["envFile"], set()).update(svcs)
        return owned

    # ---- entry
    def run(self):
        changes = list(self.repo.changes(self.base, self.head))
        if not changes:
            self.r.add("devops", "empty", "-", "No file changes found.")
        lim = self.p.get("limits", {})
        if len(changes) > lim.get("max_files", 25):
            self.r.add("devops", "size", "-", f"{len(changes)} files changed (self-service limit {lim.get('max_files')}). Split the PR.")
        for status, path in changes:
            rule = self.handler_for(path)
            h = rule["handler"]
            if status == "D":
                self.r.add("devops", "delete", path, "Deleting a file needs DevOps review.")
                continue
            if h == "devops":
                self.r.add("devops", "path", path, rule.get("reason", "Not a self-service path."))
                self._scan_text_for_secrets(path)
                continue
            getattr(self, "h_" + h)(path, status, rule)
        if len(self.r.services) > lim.get("max_services", 10):
            self.r.add("devops", "size", "-", f"{len(self.r.services)} services changed (self-service limit {lim.get('max_services')}). Split the PR.")
        return self.r

    # ---- handlers -------------------------------------------------------------

    def _load_pair(self, path):
        a, ea = self.repo.load(self.base, path)
        b, eb = self.repo.load(self.head, path)
        if eb:
            self.r.add("fail", "yaml", path, f"YAML does not parse: {eb}")
            return None, None, False
        if ea:
            self.r.add("devops", "yaml", path, f"Base version does not parse ({ea}); cannot compare.")
            return None, None, False
        return a, b, True

    def _scan_text_for_secrets(self, path):
        strip = lambda t: "\n".join(l for l in (t or "").splitlines() if not l.lstrip().startswith("#"))
        text, old = strip(self.repo.raw(self.head, path)), strip(self.repo.raw(self.base, path))
        for rx in SECRET_VALUE_RES:
            new_hits = set(rx.findall(text)) - set(rx.findall(old))
            if new_hits:
                self.r.add("fail", "secret", path, f"Looks like a credential was added in plain text (pattern `{rx.pattern[:24]}…`). Put it in the SOPS secrets file.")

    def _secret_like_values(self, path, relbase, old, new):
        for p, v in walk(new):
            if isinstance(v, str) and SECRET_KEY_RE.search(p[-1] if p else "") \
                    and len(v) >= 16 and " " not in v and entropy(v) > 3.5 and not v.startswith(("ENC[", "${", "{{")) \
                    and re.search(r"[0-9]", v) and re.search(r"[A-Za-z]", v) \
                    and not re.fullmatch(r"[a-z0-9]([-a-z0-9.]*[a-z0-9])?", v):
                o = dict(walk(old)).get(p) if old is not None else None
                if o != v:
                    self.r.add("fail", "secret", path, f"`{relbase}{'.'.join(p)}` looks like a literal secret. Put it in the SOPS secrets file.")

    def h_secrets(self, path, status, rule):
        self.r.add("devops", "secrets", path, "Secrets file: DevOps reviews every change.")
        doc, err = self.repo.load(self.head, path)
        if err:
            self.r.add("fail", "yaml", path, f"Secrets file does not parse: {err}")
            return
        if not isinstance(doc, dict) or "sops" not in doc:
            self.r.add("fail", "sops", path, "File is not SOPS-encrypted (no `sops:` block). Encrypt it with `sops` before pushing.")
            return
        plain = [".".join(p) for p, v in walk({k: v for k, v in doc.items() if k != "sops"})
                 if isinstance(v, str) and v and not v.startswith("ENC[")]
        if plain:
            self.r.add("fail", "sops", path, f"{len(plain)} value(s) are not encrypted, e.g. `{plain[0]}`. Re-encrypt with `sops`.")

    # env values file: one top-level block per service ---------------------------
    def h_env_values(self, path, status, rule):
        a, b, ok = self._load_pair(path)
        if not ok:
            return
        self._scan_text_for_secrets(path)
        if not isinstance(b, dict) or (a is not None and not isinstance(a, dict)):
            self.r.add("devops", "shape", path, "Not a single-document map; cannot check it.")
            return
        a, b = expand(a or {}), expand(b)
        reserved = set(self.p.get("reserved_top_keys", []))
        owned = self.kargo_owned.get(path, set())
        siblings = self._sibling_paths(a, reserved)
        self._doc = b
        for key in sorted(set(a) | set(b)):
            old, new = a.get(key), b.get(key)
            if old == new:
                continue
            if key in reserved:
                self._reserved_block(path, key, old, new, a, b)
                continue
            self.r.services.add(key)
            if not isinstance(new, dict) and new is not None or (old is not None and not isinstance(old, dict)):
                self.r.add("devops", "shape", path, f"`{key}` is not a service block.")
                continue
            if new is None:
                self.r.add("devops", "remove-service", path, f"Removes service `{key}`.")
                continue
            if self.protected_svc(key):
                self.r.add("devops", "protected", path, f"`{key}` is platform / backbone / monitoring / analytics / open-source: DevOps reviews it.")
                continue
            self._secret_like_values(path, f"{key}.", old, new)
            self._secret_refs(path, key, old, new, b)
            if old is None:
                self._duplicate(path, "env_values", key, "env file")
                self._new_service(path, key, new, siblings)
            else:
                self._changed_service(path, key, old, new, siblings, "*" in owned or key in owned)
            self._resources(path, key, old, new)

    # ---- duplicates: a service that already runs somewhere else on this branch
    def _names_in(self, handler, path):
        doc, err = self.repo.load(self.base, path)
        if err or doc is None:
            return set()
        if handler == "env_values":
            reserved = set(self.p.get("reserved_top_keys", []))
            return {k for k, v in doc.items() if k not in reserved and isinstance(v, dict)} if isinstance(doc, dict) else set()
        if handler == "appset_list":
            names = set()
            for lst in _pop_list_elements(doc)[0]:
                names |= {x.get("name") if isinstance(x, dict) else x for x in lst}
            return names
        if handler == "kargo_project":
            return {s.get("name") if isinstance(s, dict) else s for s in ((doc.get("kargo") or {}).get("services") or [])}
        if handler == "kargo_pipelines":
            names = set()
            for proj in ((doc.get("kargo-pipelines") or {}).get("projects") or {}).values():
                names |= {s.get("name") if isinstance(s, dict) else s for s in ((proj or {}).get("services") or [])}
            return names
        return set()

    def _duplicate(self, path, handler, name, kind):
        """A new service whose name already runs from another file of the same kind on this branch
        (another product, namespace or project): a second copy shares or clashes on databases,
        Kafka topics, routes and cost. DevOps decides. Returns True when flagged."""
        if handler not in self._dup:
            idx = {}
            for f in self.repo.git("ls-tree", "-r", "--name-only", self.base).splitlines():
                if self.handler_for(f).get("handler") == handler:
                    for n in self._names_in(handler, f):
                        idx.setdefault(n, set()).add(f)
            self._dup[handler] = idx
        others = sorted(f for f in self._dup[handler].get(name, ()) if f != path)
        if not others:
            return False
        where = ", ".join(f"`{f.rsplit('/', 1)[-1]}`" for f in others[:3]) + (" …" if len(others) > 3 else "")
        self.r.add("devops", "duplicate", path,
                   f"`{name}` already runs from {where} on this branch. A second copy can clash on database "
                   f"tables, Kafka topics and routes, and doubles its cost. If you only need to call it, use the "
                   f"existing one through `egov-service-host`; DevOps reviews a second {kind} entry.")
        return True

    # ---- Secrets a service reads must exist in its own namespace, in this environment
    def _secret_defaults_map(self):
        if self._secret_defaults is None:
            doc, _ = self.repo.load(self.head, CLUSTER_CONFIGS_VALUES)
            self._secret_defaults = (((doc or {}).get("cluster-configs") or {}).get("secrets") or {}) if isinstance(doc, dict) else {}
        return self._secret_defaults

    def _secrets_created(self, envdoc):
        """{Secret name: namespaces or None} that cluster-configs creates for this env file:
        the chart defaults, merged with the file's `cluster-configs.secrets` (null removes one)."""
        merged = {k: dict(v) if isinstance(v, dict) else v for k, v in self._secret_defaults_map().items()}
        for k, v in (((envdoc.get("cluster-configs") or {}).get("secrets")) or {}).items():
            if v is None:
                merged[k] = None
            elif isinstance(v, dict):
                merged[k] = {**(merged.get(k) or {}), **v}
            else:
                merged[k] = v
        out = {}
        for k, v in merged.items():
            if v is None:
                continue
            v = v if isinstance(v, dict) else {}
            ns = v.get("namespace")
            out[v.get("name") or k] = [ns] if isinstance(ns, str) else (list(ns) if ns else None)
        return out

    def _secret_refs(self, path, svc, old, new, envdoc):
        refs_old = {(".".join(p), v) for p, v in walk(old) if isinstance(v, str)} if old is not None else set()
        ns = (new.get("namespace") if isinstance(new, dict) else None) or ((envdoc.get("global") or {}).get("namespace"))
        created = None
        seen = set()
        for p, v in walk(new):
            raw = ".".join(p)
            if not isinstance(v, str) or not SECRET_REF_RE.search(raw) or (raw, v) in refs_old or v in seen:
                continue
            seen.add(v)
            if v == svc or v.startswith("{{"):
                continue  # the service's own Secret, or templated by the chart
            created = created if created is not None else self._secrets_created(envdoc)
            fix = (f" Secret names and namespaces differ per environment, so reference a Secret this environment "
                   f"creates for your namespace. To reuse the same values, ask DevOps to replicate it: "
                   f"`cluster-configs.secrets.<name>` with `namespace: [{ns or '<your namespace>'}]` in this file and "
                   f"the values in its `-secrets.yaml`.")
            if v not in created:
                why = "is turned off (`null`) in this file" if v in (((envdoc.get("cluster-configs") or {}).get("secrets")) or {}) \
                    else "is not created by this environment's cluster-configs"
                self.r.add("devops", "secret-ref", path, f"`{svc}` reads Secret `{v}`, which {why}; it would have to be made by hand.{fix}")
            elif ns and created[v] and ns not in created[v]:
                self.r.add("devops", "secret-ref", path, f"`{svc}` (namespace `{ns}`) reads Secret `{v}`, which this environment creates only in {', '.join(f'`{n}`' for n in created[v])}.{fix}")

    def _sibling_paths(self, doc, reserved):
        paths = set()
        for k, v in (doc or {}).items():
            if k in reserved or not isinstance(v, dict):
                continue
            paths |= {gen(p) for p, _ in walk(v)}
        return paths

    def _check_tag(self, path, svc, rel, value):
        if rel.endswith("image.tag"):
            # An empty tag is a Kargo seed (filled on first promotion); a moving tag is not allowed.
            if str(value).strip().lower() in ("latest", "master", "main", "develop") or str(value).endswith(":latest"):
                self.r.add("fail", "tag", path, f"`{svc}.{rel}` is `{value}`. Use an immutable build tag.")

    def _new_service(self, path, svc, block, siblings):
        if self.p.get("onboarding") != "auto":
            self.r.add("devops", "onboarding", path, f"New service `{svc}`: onboarding on this branch is DevOps-reviewed.")
            return
        before = len([f for f in self.r.findings if f.level != "auto"])
        for p, v in walk(block):
            rel, raw = gen(p), ".".join(p)
            if rel in TAG_KEYS:
                self._check_tag(path, svc, rel, v)
            if siblings and self.structural(p) and rel not in siblings and rel not in TAG_KEYS:
                self.r.add("devops", "new-pattern", path, f"New service `{svc}` sets `{rel}`, which no other service in this file uses.")
            elif self.sensitive(raw, "new_service_sensitive_pattern"):
                self.r.add("devops", "sensitive", path, f"New service `{svc}` sets `{rel}` (security-relevant).")
            elif rel.startswith("ingress.") and rel not in ("ingress.enabled", "ingress.zuul", "ingress.gateway"):
                self.r.add("devops", "ingress", path, f"New service `{svc}` sets `{rel}`; only ingress.enabled / zuul / gateway are self-service.")
        if not siblings:
            self.r.add("devops", "new-pattern", path, f"`{svc}` is the first service in this file; nothing to compare it with.")
        if len([f for f in self.r.findings if f.level != "auto"]) == before:
            self.r.onboarded.add(svc)
            self.r.add("auto", "onboarding", path, f"Onboards `{svc}` following the existing pattern.")

    def _changed_service(self, path, svc, old, new, siblings, owned):
        cfg = self.cfg_level()
        for op, p, ov, nv in ydiff(old, new):
            rel, raw = gen(p), ".".join(p)
            where = f"`{svc}.{raw}`"
            if rel in TAG_KEYS:
                if owned and self.p.get("kargo_hand_edit", "redirect") != "redirect":
                    self.r.add("devops", "kargo-owned", path, f"{where}: Kargo promotes `{svc}` here; a hand edit needs DevOps.")
                elif owned:
                    self.r.add("fail", "use-kargo", path, f"{where}: Kargo promotes `{svc}` here, and its next promotion overwrites a hand edit. Promote the Freight in Kargo instead and close this PR.")
                elif op == "del":
                    self.r.add("devops", "delete-key", path, f"Removes {where}.")
                else:
                    self._check_tag(path, svc, rel, nv)
                    if rel == "chart-version":
                        self._chart_exists(path, svc, nv)
                    self.r.add("auto", "tag", path, f"{where} {ov} → {nv}")
                continue
            if rel in RESOURCE_KEYS or rel.startswith("resources."):
                continue  # handled by _resources
            if PROBE_RE.search(rel):
                self.r.add("auto", "probe", path, f"{where} {ov} → {nv}")
                continue
            if self.sensitive(raw) and ".valueFrom.configMapKeyRef." not in raw:
                self.r.add("devops", "sensitive", path, f"{where} is security / exposure / data related.")
                continue
            if self.is_product(path) and "extraEnv" in p:
                self._product_env(path, svc, op, p, new, where)
                continue
            if op == "del":
                self.r.add("devops", "delete-key", path, f"Removes {where} (falls back to the chart default).")
            elif op == "shrink":
                self.r.add("devops", "list-shrink", path, f"{where} loses items. Helm replaces lists, so this can drop values.")
            elif op == "add" and self.structural(p) and rel not in siblings:
                self.r.add("devops", "new-pattern", path, f"Adds {where}, which no service in this file uses.")
            else:
                self.r.add(cfg, "config", path, f"{op} {where}" + ("" if cfg == "auto" else " (config changes are DevOps-reviewed on this branch)"))

    def _reserved_block(self, path, key, old, new, a, b):
        if key == "cluster-configs":
            so = ((old or {}).get("secrets") or {}) if isinstance(old, dict) else {}
            sn = ((new or {}).get("secrets") or {}) if isinstance(new, dict) else {}
            changed = sorted(k for k in set(so) | set(sn) if (k in so) != (k in sn) or so.get(k) != sn.get(k))
            for name in changed:
                self._cluster_secret(path, name, so.get(name), sn.get(name), b)
            strip = lambda d: {**d, "secrets": {k: v for k, v in ((d or {}).get("secrets") or {}).items() if k not in changed}} \
                if isinstance(d, dict) else d
            old, new = strip(old), strip(new)
            for op, p, ov, nv in ydiff(old, new):
                rel = ".".join(p)
                m = re.fullmatch(r"configmaps\.(egov-config|egov-service-host)\.data\.([A-Za-z0-9_.-]+)", rel)
                if m and self.is_product(path):
                    self._product_cm(path, m.group(1), m.group(2), op, nv, b)
                    continue
                m = re.fullmatch(r"configmaps\.(?:egov-config|egov-service-host)\.data\.([A-Za-z0-9-]+)", rel)
                if op == "add" and m and self._host_entry_ok(m.group(1), nv):
                    self.r.add("auto", "service-host", path, f"Adds service host `{m.group(1)}` = {nv}")
                else:
                    self.r.add("devops", "cluster-configs", path, f"{op} `cluster-configs.{rel}`: shared cluster configuration.")
            return
        if key == "deployment":
            self._deployment_apps(path, old or {}, new or {})
            return
        self.r.add("devops", "global", path, f"Changes `{key}`, which applies to every service in this file.")

    def _env_namespaces(self, envdoc):
        """Namespaces this env file deploys to: `global.namespace` and per-service `namespace`."""
        out = {(envdoc.get("global") or {}).get("namespace")}
        out |= {v.get("namespace") for v in envdoc.values() if isinstance(v, dict) and isinstance(v.get("namespace"), str)}
        apps = ((envdoc.get("deployment") or {}).get("apps") or {}) if isinstance(envdoc.get("deployment"), dict) else {}
        out |= {v.get("namespace") for v in apps.values() if isinstance(v, dict)}
        return {n for n in out if isinstance(n, str) and "{{" not in n}

    def _branch_namespaces(self):
        """Namespaces this environment (the branch, at the PR head) deploys to: every env file's namespaces
        plus every literal Argo CD `destination.namespace`. An env file often takes its namespace from the
        Application that reads it (sdip, studio), and the base env file's cluster-configs serves them all."""
        if self._branch_ns is None:
            out = set()
            for f in self.repo.git("ls-tree", "-r", "--name-only", self.head).splitlines():
                if not f.endswith((".yaml", ".yml")):
                    continue
                if self.handler_for(f).get("handler") == "env_values":
                    doc, err = self.repo.load(self.head, f)
                    if not err and isinstance(doc, dict):
                        out |= self._env_namespaces(doc)
                elif f.startswith("deploy-as-code/helm/charts/argo-cd/"):
                    doc, err = self.repo.load(self.head, f)
                    for d in ([] if err else doc if isinstance(doc, list) else [doc]):
                        out |= {v for p, v in walk(d) if len(p) >= 2 and p[-2:] == ("destination", "namespace")
                                and isinstance(v, str) and "{{" not in v}
            self._branch_ns = out
        return self._branch_ns

    def _cluster_secret(self, path, name, old, new, envdoc):
        """`cluster-configs.secrets.<name>`: turning a Secret on, off, or into another namespace of this
        environment is self-service; its values and wrong references are not."""
        where = f"`cluster-configs.secrets.{name}`"
        meta = {"name", "namespace"}
        o = old if isinstance(old, dict) else {}
        if new is None:
            readers = {s for s, blk in envdoc.items() if isinstance(blk, dict)
                       for p, v in walk(expand(blk)) if v == name and SECRET_REF_RE.search(".".join(p))}
            if readers:
                self.r.add("devops", "secret-ref", path, f"Turns off {where}, but {', '.join(f'`{x}`' for x in sorted(readers))} still read it.")
            else:
                self.r.add("auto", "cluster-secret", path, f"Turns off {where}; nothing in this file reads it.")
            return
        if not isinstance(new, dict) or set(new) - meta or set(o) - meta:
            self.r.add("devops", "cluster-configs", path, f"Changes {where} values: DevOps reviews Secret contents.")
            return
        default = (self._secret_defaults_map().get(name) or {})
        default_name = default.get("name", name) if isinstance(default, dict) else name
        if new.get("name", default_name) not in (name, default_name):
            self.r.add("devops", "secret-ref", path, f"{where} renames the Secret to `{new.get('name')}`; services and other environments look for `{default_name}`.")
            return
        want = default.get("namespace") if isinstance(default, dict) else None
        got = new.get("namespace")
        if want is not None and got is not None and isinstance(want, str) != isinstance(got, str):
            self.r.add("devops", "secret-ref", path,
                       f"{where}.namespace is a {'list' if isinstance(got, list) else 'single value'}, but this Secret's "
                       f"template expects a {'single value' if isinstance(want, str) else 'list'} (chart default `{want}`).")
            return
        ns_new = got or []
        ns_new = [ns_new] if isinstance(ns_new, str) else list(ns_new)
        ns_old = o.get("namespace") or []
        ns_old = [ns_old] if isinstance(ns_old, str) else list(ns_old)
        added = [n for n in ns_new if n not in ns_old]
        mine = self._env_namespaces(envdoc) | self._branch_namespaces()
        prot = [n for n in added if name_matches(n, self.p.get("protected_namespaces"))]
        if prot:
            self.r.add("devops", "secret-ref", path,
                       f"{where} creates the Secret in {', '.join(f'`{n}`' for n in prot)}, a platform namespace: DevOps reviews it.")
            return
        bad = [n for n in added if n not in mine]
        if bad:
            self.r.add("devops", "secret-ref", path,
                       f"{where} creates the Secret in {', '.join(f'`{n}`' for n in bad)}, where nothing in this environment "
                       f"deploys (no env file or Argo CD app uses it). Check the namespace name.")
            return
        if [n for n in ns_old if n not in ns_new]:
            self.r.add("devops", "secret-ref", path, f"{where} drops namespace(s) {', '.join(f'`{n}`' for n in ns_old if n not in ns_new)}; services there may still read it.")
            return
        secrets_file = path[:-len(".yaml")] + "-secrets.yaml"
        def has_values(sha):
            sdoc, _ = self.repo.load(sha, secrets_file)
            return isinstance(sdoc, dict) and isinstance(((sdoc.get("cluster-configs") or {}).get("secrets") or {}).get(name), dict)
        has_values = has_values(self.head) or has_values(self.tip)
        if not has_values:
            self.r.add("devops", "secret-ref", path,
                       f"{where} is switched on for {', '.join(f'`{n}`' for n in added) or 'its namespaces'}, but "
                       f"`{secrets_file.rsplit('/', 1)[-1]}` has no `{name}` values, so cluster-configs renders no Secret. "
                       f"Add the values (DevOps, SOPS) in the same PR, or the service keeps reading a Secret made by hand.")
            return
        src = secrets_file.rsplit('/', 1)[-1]
        self.r.add("auto", "cluster-secret", path,
                   f"Creates Secret `{name}` in {', '.join(f'`{n}`' for n in added)} from values already in `{src}`." if added
                   else f"Reshapes {where} (same namespaces, values in `{src}`).")

    # ---- product env files (one product's own namespaces): its env vars and its own
    # egov-config / egov-service-host entries are self-service; values that break references are not.
    def is_product(self, path):
        return any(fnmatch.fnmatch(path, g) for g in self.p.get("product_env_files", []))

    @staticmethod
    def _cm_data(doc, cm):
        cc = (doc or {}).get("cluster-configs") or {}
        d = ((cc.get("configmaps") or {}).get(cm) or {}) if isinstance(cc, dict) else {}
        return (d.get("data") or {}) if isinstance(d, dict) else {}

    @staticmethod
    def _cm_readers(doc, cm, key):
        """Services in this file whose env reads ConfigMap `cm` key `key`."""
        out = set()
        for svc, blk in (doc or {}).items():
            if not isinstance(blk, dict):
                continue
            leaves = dict(walk(blk))
            for lp, v in leaves.items():
                if lp[-2:] == ("configMapKeyRef", "key") and v == key and leaves.get(lp[:-1] + ("name",)) == cm:
                    out.add(svc)
        return out

    def _product_env(self, path, svc, op, p, new, where):
        if "configMapKeyRef" in p and op in ("add", "chg"):
            i = p.index("configMapKeyRef")
            leaves = dict(walk(new))
            cm, key = leaves.get(p[:i + 1] + ("name",)), leaves.get(p[:i + 1] + ("key",))
            if cm in ("egov-config", "egov-service-host") and key is not None \
                    and key not in self._cm_data(self._doc, cm):
                self.r.add("devops", "config-ref", path,
                           f"{where} reads `{cm}` key `{key}`, which this file's `cluster-configs.configmaps.{cm}.data` "
                           f"does not define. Add the key in the same PR, or fix the name.")
                return
        cfg = self.cfg_level()
        self.r.add(cfg, "config", path, f"{op} {where} (product env var)"
                   + ("" if cfg == "auto" else " (config changes are DevOps-reviewed on this branch)"))

    HOST_URL_RE = re.compile(r"https?://[a-z0-9-]+\.[a-z0-9-]+(?:\.svc(?:\.cluster\.local)?)?(?::\d+)?(?:/[^\s]*)?")

    def _product_cm(self, path, cm, key, op, value, doc):
        where = f"`cluster-configs.configmaps.{cm}.data.{key}`"
        if op == "del":
            readers = self._cm_readers(doc, cm, key)
            if readers:
                self.r.add("devops", "config-ref", path, f"Removes {where}, but {', '.join(f'`{x}`' for x in sorted(readers))} still read it.")
            else:
                self.r.add(self.cfg_level(), "service-host", path, f"Removes {where}; nothing in this file reads it.")
            return
        if self.sensitive(key):
            self.r.add("devops", "sensitive", path, f"{op} {where}: the key is security / exposure / data related.")
            return
        if cm == "egov-service-host":
            m = self.HOST_URL_RE.fullmatch(str(value))
            if not m:
                self.r.add("devops", "service-host", path, f"{op} {where} = `{value}` is not an in-cluster service URL (`http://<service>.<namespace>:<port>/`).")
                return
            ns = str(value).split("://", 1)[1].split(".")[1].split(":")[0].split("/")[0]
            if ns not in self._branch_namespaces():
                self.r.add("devops", "service-host", path, f"{op} {where} = `{value}`: `{ns}` is not a namespace this environment deploys to. Use `http://<service>.<namespace>:<port>/` inside the cluster.")
                return
            if name_matches(ns, self.p.get("protected_namespaces")):
                self.r.add("devops", "service-host", path, f"{op} {where} = `{value}` points into platform namespace `{ns}`: DevOps reviews it.")
                return
        cfg = self.cfg_level()
        self.r.add(cfg, "service-host" if cm == "egov-service-host" else "config", path,
                   f"{op} {where} = `{value}` (product config)" + ("" if cfg == "auto" else " (config changes are DevOps-reviewed on this branch)"))

    def _host_entry_ok(self, key, value):
        m = re.fullmatch(r"https?://([a-z0-9-]+)\.([a-z0-9-]+)(?:\.svc(?:\.cluster\.local)?)?:\d+/?", str(value))
        if not m:
            return False
        svc, ns = m.groups()
        base_key = re.sub(r"(-service)?-host$", "", key)
        return svc in (key, base_key) and not name_matches(ns, self.p.get("protected_namespaces")) \
            and not self.protected_svc(svc)

    def _deployment_apps(self, path, old, new):
        oa, na = (old.get("apps") or {}), (new.get("apps") or {})
        rest_o = {k: v for k, v in old.items() if k != "apps"}
        rest_n = {k: v for k, v in new.items() if k != "apps"}
        if rest_o != rest_n:
            self.r.add("devops", "deployment", path, "Changes `deployment` settings other than `apps`.")
        combos = {(v.get("project"), v.get("namespace"), v.get("chartRepo")) for v in oa.values() if isinstance(v, dict)}
        keys = set().union(*[set(v) for v in oa.values() if isinstance(v, dict)]) if oa else set()
        for name in sorted(set(oa) | set(na)):
            o, n = oa.get(name), na.get(name)
            if o == n:
                continue
            if n is None:
                self.r.add("devops", "remove-service", path, f"Removes app `{name}` from deployment.apps.")
            elif o is not None:
                self.r.add("devops", "deployment", path, f"Changes deployment.apps `{name}` (project/namespace/repo).")
            elif self.protected_svc(name) or n.get("project") in self.p.get("protected_projects", []):
                self.r.add("devops", "protected", path, f"New app `{name}` in project `{n.get('project')}`: DevOps reviews it.")
            elif (n.get("project"), n.get("namespace"), n.get("chartRepo")) not in combos or not set(n) <= keys:
                self.r.add("devops", "new-pattern", path, f"New app `{name}` uses a project/namespace/chart repo combination no other app uses.")
            elif self.p.get("onboarding") != "auto":
                self.r.add("devops", "onboarding", path, f"New app `{name}`: onboarding on this branch is DevOps-reviewed.")
            else:
                self.r.add("auto", "onboarding", path, f"Adds app `{name}` ({n.get('project')}/{n.get('namespace')}).")

    # resources ---------------------------------------------------------------------
    def _res(self, block):
        d = self.p["resources"]["chart_defaults"]
        block = block or {}
        res = block.get("resources")
        if isinstance(res, str):
            try:
                res = yaml.safe_load(res) or {}
            except yaml.YAMLError:
                res = {}
        res = res if isinstance(res, dict) else {}
        lim, req = res.get("limits") or {}, res.get("requests") or {}
        rep = block.get("replicas", 1)
        try:
            rep = int(rep)
        except (TypeError, ValueError):
            rep = 1
        return {
            "replicas": rep,
            "mem_lim": mem_bytes(lim.get("memory") or block.get("memory_limits") or d["memory_limits"]),
            "mem_req": mem_bytes(req.get("memory") or block.get("memory_requests") or d["memory_requests"]),
            "cpu_lim": cpu_milli(lim.get("cpu") or block.get("cpu_limits") or d["cpu_limits"]),
            "cpu_req": cpu_milli(req.get("cpu") or block.get("cpu_requests") or d["cpu_requests"]),
            "heap": heap_bytes(block.get("heap")),
            "explicit_mem_lim": bool(lim.get("memory") or block.get("memory_limits")),
        }

    def _resources(self, path, svc, old, new, history=None):
        rp = self.p["resources"]
        pick = lambda b: {k: v for k, v in (b or {}).items() if k in ("replicas", "memory_limits", "memory_requests", "cpu_limits", "cpu_requests", "heap", "resources")}
        if old is not None and pick(old) == pick(new):
            return  # this PR does not touch the service's sizing
        n = self._res(new)
        if any(isinstance(v, float) and math.isnan(v) for v in n.values()):
            self.r.add("fail", "resources", path, f"`{svc}` has a CPU or memory value that is not a Kubernetes quantity.")
            return
        if n["mem_req"] > n["mem_lim"] or n["cpu_req"] > n["cpu_lim"]:
            self.r.add("fail", "resources", path, f"`{svc}`: a request is larger than its limit.")
        if n["heap"] and n["explicit_mem_lim"] and n["heap"] >= n["mem_lim"]:
            self.r.add("fail", "resources", path, f"`{svc}`: Java heap (-Xmx) is not below memory_limits; the pod will be OOM-killed.")
        ceil = rp["ceiling"]
        if n["mem_lim"] > mem_bytes(ceil["memory_limit"]) or n["cpu_lim"] > cpu_milli(ceil["cpu_limit"]):
            self.r.add("devops", "ceiling", path, f"`{svc}` per-pod limit is above this branch's ceiling ({ceil['memory_limit']} / {ceil['cpu_limit']} CPU).")
        if n["replicas"] > self.p.get("replicas_max", 2):
            self.r.add("devops", "replicas", path, f"`{svc}` replicas {n['replicas']} > {self.p.get('replicas_max')}.")
        if old is None:
            ns = rp["new_service"]
            if n["mem_lim"] > mem_bytes(ns["memory_limit"]) or n["cpu_lim"] > cpu_milli(ns["cpu_limit"]) or n["replicas"] > ns["replicas"]:
                self.r.add("devops", "new-service-size", path, f"New service `{svc}` is bigger than the self-service size ({ns['memory_limit']}, {ns['cpu_limit']} CPU, {ns['replicas']} replica).")
            self.r.resource_rows.append((svc, n["replicas"] * n["mem_req"], n["replicas"] * n["cpu_req"], n["replicas"] * n["mem_lim"], n["replicas"] * n["cpu_lim"]))
            return
        o = self._res(old)
        if any(isinstance(v, float) and math.isnan(v) for v in o.values()):
            o = {**n}
        d = {k: n["replicas"] * n[k] - o["replicas"] * o[k] for k in ("mem_req", "mem_lim", "cpu_req", "cpu_lim")}
        if not any(d.values()) and n["replicas"] == o["replicas"]:
            return
        self.r.resource_rows.append((svc, d["mem_req"], d["cpu_req"], d["mem_lim"], d["cpu_lim"]))
        mx_m, mx_c = mem_bytes(rp["max_increase"]["memory"]), cpu_milli(rp["max_increase"]["cpu"])
        over = [f"memory {fmt_mem(d[k])}" for k in ("mem_req", "mem_lim") if d[k] > mx_m] + \
               [f"CPU {fmt_cpu(d[k])}" for k in ("cpu_req", "cpu_lim") if d[k] > mx_c]
        if over:
            self.r.add("devops", "resource-increase", path, f"`{svc}` grows by {', '.join(sorted(set(over)))} (× replicas); self-service allows +{rp['max_increase']['memory']} / +{rp['max_increase']['cpu']}.")
        else:
            self.r.add("auto", "resources", path, f"`{svc}` resources within self-service limits.")
        for k, label in (("mem_lim", "memory limit"), ("cpu_lim", "CPU limit")):
            if n[k] < o[k] * (1 - rp.get("max_decrease_ratio", 0.5)):
                self.r.add("devops", "resource-decrease", path, f"`{svc}` {label} drops by more than half (risk of OOM kills / throttling).")
        self._resources_7d(path, svc, n, mx_m, mx_c)

    def _resources_7d(self, path, svc, n, mx_m, mx_c):
        if not self.base_7d:
            return
        doc, err = self.repo.load(self.base_7d, path)
        if err or not isinstance(doc, dict) or not isinstance(doc.get(svc), dict):
            return
        o = self._res(doc[svc])
        rp = self.p["resources"]["max_increase_7d"]
        m7, c7 = mem_bytes(rp["memory"]), cpu_milli(rp["cpu"])
        dm = n["replicas"] * n["mem_lim"] - o["replicas"] * o["mem_lim"]
        dc = n["replicas"] * n["cpu_lim"] - o["replicas"] * o["cpu_lim"]
        if dm > m7 or dc > c7:
            self.r.add("devops", "resource-increase-7d", path, f"`{svc}` has grown {fmt_mem(dm)} / {fmt_cpu(dc)} in 7 days (self-service cap {rp['memory']} / {rp['cpu']}).")

    def _chart_exists(self, path, svc, version):
        if not self.online or not version:
            return
        for url in self.p.get("chart_indexes", []):
            idx = self._index(url)
            if any(str(e.get("version")) == str(version) for e in (idx.get(svc) or [])):
                return
        self.r.add("devops", "chart-missing", path, f"`{svc}` chart version {version} was not found in the configured Helm repositories.")

    def _index(self, url):
        if url not in self._indexes:
            try:
                with urllib.request.urlopen(url.rstrip("/") + "/index.yaml", timeout=20) as r:
                    self._indexes[url] = (yaml.safe_load(r.read()) or {}).get("entries", {})
            except Exception:
                self._indexes[url] = {}
        return self._indexes[url]

    # Kargo project config (charts/kargo/config/projects/*.yaml) ----------------------
    def h_kargo_project(self, path, status, rule):
        a, b, ok = self._load_pair(path)
        if not ok:
            return
        self._scan_text_for_secrets(path)
        if a is None:
            self.r.add("devops", "kargo-new-project", path, "New Kargo project: DevOps sets up namespaces, AppProject and RBAC.")
            return
        ka, kb = (a or {}).get("kargo", {}), (b or {}).get("kargo", {})
        if {k: v for k, v in ka.items() if k != "services"} != {k: v for k, v in kb.items() if k != "services"} \
                or {k: v for k, v in a.items() if k != "kargo"} != {k: v for k, v in b.items() if k != "kargo"}:
            self.r.add("devops", "kargo-project", path, "Changes project-level Kargo settings (stages, teams, git, Argo CD).")
        project_ns = {ka.get("argocd", {}).get("namespace")} | set(ka.get("argocd", {}).get("namespaces") or [])
        self._service_list(path, ka.get("services") or [], kb.get("services") or [], project_ns)

    def h_kargo_pipelines(self, path, status, rule):
        a, b, ok = self._load_pair(path)
        if not ok:
            return
        self._scan_text_for_secrets(path)
        a, b = a or {}, b or {}
        pa = (a.get("kargo-pipelines") or {}).get("projects") or {}
        pb = (b.get("kargo-pipelines") or {}).get("projects") or {}
        strip = lambda d, p: {**d, "kargo-pipelines": {**(d.get("kargo-pipelines") or {}), "projects": {
            k: {kk: vv for kk, vv in (v or {}).items() if kk != "services"} for k, v in p.items()}}}
        if strip(a, pa) != strip(b, pb):
            self.r.add("devops", "kargo-project", path, "Changes Kargo pipeline settings other than service lists.")
        for proj in sorted(set(pa) | set(pb)):
            if proj not in pa:
                self.r.add("devops", "kargo-new-project", path, f"New Kargo project `{proj}`.")
                continue
            if proj not in pb:
                self.r.add("devops", "kargo-project", path, f"Removes Kargo project `{proj}`.")
                continue
            norm = lambda lst: [x if isinstance(x, dict) else {"name": x} for x in (lst or [])]
            sa, sb = norm(pa[proj].get("services")), norm(pb[proj].get("services"))
            if sa == sb:
                continue
            if proj in self.p.get("protected_projects", []):
                self.r.add("devops", "protected", path, f"Kargo project `{proj}` is platform/backbone/security.")
                continue
            self._service_list(path, sa, sb, None)

    def _service_list(self, path, sa, sb, project_ns):
        ma = {s.get("name"): s for s in sa if isinstance(s, dict)}
        mb = {s.get("name"): s for s in sb if isinstance(s, dict)}
        keys = {gen(p) for s in sa for p, _ in walk({k: v for k, v in s.items() if k != "name"})}
        layouts = {(s.get("deploy") or {}).get("layout") for s in sa}
        namespaces = {(s.get("deploy") or {}).get("namespace") for s in sa} | (project_ns or set())
        repos = {s.get("chartRepo") for s in sa}
        mutable = set(self.p.get("kargo_service_mutable_keys", []))
        for name in sorted(set(ma) | set(mb), key=str):
            o, n = ma.get(name), mb.get(name)
            if o == n:
                continue
            self.r.services.add(name)
            if n is None:
                self.r.add("devops", "remove-service", path, f"Removes Kargo service `{name}`.")
                continue
            if self.protected_svc(str(name)):
                self.r.add("devops", "protected", path, f"Kargo service `{name}` is platform/backbone/monitoring/analytics/open-source.")
                continue
            if o is not None:
                for op, p, ov, nv in ydiff({k: v for k, v in o.items() if k != "name"}, {k: v for k, v in n.items() if k != "name"}):
                    rel = gen(p)
                    lvl = self.cfg_level() if rel in mutable and op != "del" else "devops"
                    self.r.add(lvl, "kargo-service", path, f"{op} `{name}.{rel}`")
                continue
            if self._duplicate(path, self.handler_for(path)["handler"], name, "Kargo project"):
                continue
            if self.p.get("onboarding") != "auto":
                self.r.add("devops", "onboarding", path, f"New Kargo service `{name}`: onboarding on this branch is DevOps-reviewed.")
                continue
            self.r.onboarded.add(name)
            new_keys = {gen(p) for p, _ in walk({k: v for k, v in n.items() if k != "name"})}
            dep = n.get("deploy") or {}
            if new_keys - keys:
                self.r.add("devops", "new-pattern", path, f"Kargo service `{name}` uses keys no other service uses: {', '.join(sorted(new_keys - keys))}.")
            elif dep.get("layout") == "cluster" or (dep.get("layout") and dep.get("layout") not in layouts):
                self.r.add("devops", "privilege", path, f"Kargo service `{name}` uses layout `{dep.get('layout')}` (cluster-scoped objects).")
            elif dep.get("namespace") and dep.get("namespace") not in namespaces:
                self.r.add("devops", "namespace", path, f"Kargo service `{name}` deploys to a namespace this project does not use: {dep.get('namespace')}.")
            elif n.get("chartRepo") and n.get("chartRepo") not in repos:
                self.r.add("devops", "chart-repo", path, f"Kargo service `{name}` pulls from a new chart repository {n.get('chartRepo')}.")
            else:
                self.r.add("auto", "onboarding", path, f"Adds Kargo service `{name}` following the existing pattern.")

    # Argo CD ApplicationSet with a list generator ------------------------------------
    def h_appset_list(self, path, status, rule):
        a, b, ok = self._load_pair(path)
        if not ok:
            return
        if a is None:
            self.r.add("devops", "argocd", path, "New ApplicationSet: DevOps reviews it.")
            return
        ea, ra = _pop_list_elements(a)
        eb, rb = _pop_list_elements(b)
        if ra != rb or len(ea) != len(eb):
            self.r.add("devops", "argocd", path, "Changes the ApplicationSet itself, not only its service list.")
            return
        for la, lb in zip(ea, eb):
            names_a = {json.dumps(x, sort_keys=True) for x in la}
            keys = set().union(*[set(x) for x in la if isinstance(x, dict)]) if la else set()
            for x in lb:
                if json.dumps(x, sort_keys=True) in names_a:
                    continue
                nm = x.get("name") if isinstance(x, dict) else x
                if not isinstance(x, dict) or not set(x) <= keys:
                    self.r.add("devops", "new-pattern", path, f"List element `{nm}` has keys other elements do not.")
                elif self.protected_svc(str(nm)):
                    self.r.add("devops", "protected", path, f"`{nm}` is platform/backbone/monitoring/analytics/open-source.")
                elif self._duplicate(path, "appset_list", nm, "ApplicationSet"):
                    pass
                elif self.p.get("onboarding") != "auto":
                    self.r.add("devops", "onboarding", path, f"Adds `{nm}`: onboarding on this branch is DevOps-reviewed.")
                else:
                    self.r.onboarded.add(nm)
                    self.r.services.add(nm)
                    self.r.add("auto", "onboarding", path, f"Adds `{nm}` to the ApplicationSet list.")
            removed = names_a - {json.dumps(x, sort_keys=True) for x in lb}
            if removed:
                self.r.add("devops", "remove-service", path, f"Removes or edits {len(removed)} ApplicationSet list element(s).")


def _kargo_scopes(doc):
    """Yield {services, stages} scopes: kargo-project configs (one scope) and
    kargo-pipelines charts (one scope per project, stages falling back to defaults)."""
    if not isinstance(doc, dict):
        return
    if isinstance(doc.get("kargo"), dict):
        k = doc["kargo"]
        yield {"services": k.get("services"), "stages": k.get("stages") or []}
    kp = doc.get("kargo-pipelines")
    if isinstance(kp, dict):
        defaults = kp.get("defaults") or {}
        for proj in (kp.get("projects") or {}).values():
            proj = proj or {}
            yield {"services": proj.get("services"), "stages": proj.get("stages") or defaults.get("stages") or []}


def _find_stages(doc):
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k == "stages" and isinstance(v, list):
                for s in v:
                    if isinstance(s, dict):
                        yield s
            else:
                yield from _find_stages(v)
    elif isinstance(doc, list):
        for x in doc:
            yield from _find_stages(x)


def _pop_list_elements(doc):
    """Return ([elements lists], doc with every `list.elements` emptied)."""
    found = []

    def rec(o):
        if isinstance(o, dict):
            out = {}
            for k, v in o.items():
                if k == "list" and isinstance(v, dict) and isinstance(v.get("elements"), list):
                    found.append(v["elements"])
                    out[k] = {**v, "elements": "<elements>"}
                else:
                    out[k] = rec(v)
            return out
        if isinstance(o, list):
            return [rec(x) for x in o]
        return o

    rest = rec(doc)
    return found, rest


# --------------------------------------------------------------------------- report

ICON = {"auto": "✅", "devops": "👀", "fail": "⛔"}
HEAD = {
    "auto": "Self-service: this PR can merge automatically",
    "devops": "Needs DevOps review",
    "fail": "Blocked: fix the errors below",
}
DOC = "https://github.com/egovernments/DIGIT-DevOps/blob/unified-dev/docs/pr-guardrails/README.md"
# One line per rule: what the author does about it. Shown once per rule under the findings.
FIX = {
    "use-kargo": "Promote the Freight in Kargo instead of editing the tag, then close this PR.",
    "yaml": "Fix the YAML syntax at the line shown, then push again.",
    "secret": "Remove the value, rotate it if it was ever pushed, and add it to the SOPS `-secrets.yaml` file.",
    "sops": "Encrypt the file with `sops` before pushing.",
    "resources": "Keep each request at or below its limit, and `-Xmx` below `memory_limits`.",
    "tag": "Pin an immutable build tag such as `master-1a2b3c4`.",
    "secret-ref": "Reference a Secret created for your namespace in this environment, or ask DevOps to replicate it.",
    "duplicate": "Reuse the running service, or explain in the PR why a second copy is needed.",
    "new-pattern": "Copy the keys an existing service in the same file uses, or ask DevOps to add the new pattern.",
    "size": "Split the PR into smaller ones.",
}
NEXT = {
    ("auto", "enforce"): "**What happens next:** nothing for you to do. The bot approves and merges once the other checks pass.",
    ("auto", "report"): "**What happens next:** every change is self-service. While this branch is in report mode, a DevOps owner still merges it.",
    ("devops", "enforce"): "**What happens next:** a DevOps code owner reviews the 👀 items. Nothing to fix unless they ask.",
    ("devops", "report"): "**What happens next:** a DevOps code owner reviews the 👀 items. Nothing to fix unless they ask.",
    ("fail", "enforce"): "**What happens next:** fix the ⛔ items and push again; this check stays red until then.",
    ("fail", "report"): "**What happens next:** fix the ⛔ items and push again. Report mode: nothing is blocked yet, but DevOps will ask for the fix.",
}


def _table(findings):
    out = ["| | Rule | File | Detail |", "|---|---|---|---|"]
    for f in findings[:60]:
        out.append(f"| {ICON[f.level]} | {f.rule} | `{f.file.rsplit('/', 1)[-1]}` | {f.msg.replace('|', '/')} |")
    if len(findings) > 60:
        out.append(f"| | | | …{len(findings) - 60} more |")
    return out


def report_md(res: Result, branch: str, mode: str, tool: str = "env-guard") -> str:
    v = res.verdict
    # Lines 1-4 are a fixed layout: the workflow rewrites line 2 and 4 for fork PRs.
    lines = [f"<!-- {tool} -->", f"### {ICON[v]} {tool}: {HEAD[v]}", "", NEXT[(v, mode if mode == "enforce" else "report")], ""]
    files = sorted({f.file for f in res.findings if f.file != "-"})
    meta = f"Branch `{branch}` · mode `{mode}` · {len(files)} file(s)"
    if res.services:
        svcs = sorted(map(str, res.services))
        meta += " · services " + ", ".join(f"`{x}`" for x in svcs[:8]) + (" …" if len(svcs) > 8 else "")
    lines += [meta, ""]
    hard = [f for f in res.findings if f.level == "fail"]
    review = [f for f in res.findings if f.level == "devops"]
    ok = [f for f in res.findings if f.level == "auto"]
    if hard:
        lines += [f"#### ⛔ Must fix ({len(hard)})", ""] + _table(hard) + [""]
    if review:
        lines += [f"#### 👀 Needs a DevOps decision ({len(review)})", ""] + _table(review) + [""]
    todo = [r for r in dict.fromkeys(f.rule for f in hard + review) if r in FIX]
    if todo:
        lines += ["**What you can do**", ""] + [f"- `{r}`: {FIX[r]}" for r in todo] + [""]
    if ok:
        body = ["", *_table(ok), ""]
        if hard or review:
            lines += [f"<details><summary>✅ Self-service changes ({len(ok)})</summary>", *body, "</details>", ""]
        else:
            lines += [f"#### ✅ Self-service changes ({len(ok)})", *body]
    if res.resource_rows:
        lines += ["**Resource change (× replicas)**", "",
                  "| Service | Mem request | CPU request | Mem limit | CPU limit |", "|---|---|---|---|---|"]
        for s, mr, cr, ml, cl in res.resource_rows:
            lines.append(f"| `{s}` | {fmt_mem(mr)} | {fmt_cpu(cr)} | {fmt_mem(ml)} | {fmt_cpu(cl)} |")
        lines.append("")
    lines += ["---", f"<sub>The bot re-checks on every push. Rules, recipes and how to fix: [PR guardrails guide]({DOC}). "
              f"Verdict looks wrong? Ask DevOps: a DevOps owner can add `{tool}/override` to a blocked PR.</sub>"]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--policy", required=True)
    ap.add_argument("--branch", required=True)
    ap.add_argument("--base", required=True, help="base branch tip (sha or ref)")
    ap.add_argument("--head", required=True, help="PR head sha")
    ap.add_argument("--base-7d", help="base branch as of 7 days ago, for cumulative resource growth")
    ap.add_argument("--online", action="store_true", help="look chart versions up in Helm repositories")
    ap.add_argument("--json", help="write result JSON here")
    ap.add_argument("--md", help="write the PR comment here")
    args = ap.parse_args(argv)
    policy = yaml.safe_load(open(args.policy))
    g = Guard(Repo(args.repo), policy, args.branch, args.base, args.head, args.base_7d, args.online)
    res = g.run()
    mode = g.p.get("mode", "report")
    out = {"verdict": res.verdict, "mode": mode, "branch": args.branch,
           "services": sorted(map(str, res.services)), "onboarded": sorted(map(str, res.onboarded)),
           "findings": [f.__dict__ for f in res.findings]}
    if args.json:
        json.dump(out, open(args.json, "w"), indent=2)
    if args.md:
        open(args.md, "w").write(report_md(res, args.branch, mode))
    print(json.dumps({k: out[k] for k in ("verdict", "mode", "services")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
