"""Workload spec: workloads/<name>/workflow.yaml, validated on load, expanded into task instances.

The shape reads like an Argo Workflow (tasks with `name`, `template`, `dependencies`) but it is
our own schema. Nothing here knows about any particular workload.

    name: <dir name>
    image: <repo>:<tag>                 # built from workloads/<name>/Dockerfile by `make build`
    build: {args: [ENV_VAR, ...]}       # build args taken from versions.env / cluster.env
    features: features.py               # optional: input file -> feature dict
    warmup: {volumes: [database]}       # optional: data volumes read fully at run start
    posthoc: posthoc.py                 # optional: parse(log) -> dict of post-hoc outputs
    defaults:
      resources: {cpu: "1", memory: 2560Mi}
      timeout_seconds: 1800
    volumes:
      - {name: database, data_path: <dir under WORKLOAD_DATA_DIR>, mount_path: /database}
      - {name: output, scratch: true, mount_path: /output}       # emptyDir
    templates:
      - {name: predict, command: [..., "{{item.path}}", ...]}
    tasks:
      - name: assess
        template: predict
        for_each: {volume: inputs, glob: "bins/*.fa"}            # fan-out: one task per file
        dependencies: []                                           # task names
        params: {k: v}                                             # used as {{params.k}}
        resources: {...}                                           # overrides defaults

Placeholders in commands: {{item.path}} (path inside the Pod), {{item.name}}, {{item.stem}},
{{task.id}}, {{params.<key>}}. Data volumes are mounted read-only from the agent node
(hostPath under WORKLOAD_DATA_NODE_DIR); scratch volumes are emptyDirs.
"""

from __future__ import annotations

import glob as globlib
import hashlib
import importlib.util
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

WORKFLOW_FILE = "workflow.yaml"
NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
ENV_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
CPU_RE = re.compile(r"^(\d+(\.\d+)?|\d+m)$")
MEMORY_RE = re.compile(r"^\d+(\.\d+)?(Ki|Mi|Gi|Ti|k|M|G|T)?$")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([^}]*?)\s*\}\}")
TASK_ID_MAX = 63


class SpecError(ValueError):
    """All problems found in one workflow.yaml, one per line."""

    def __init__(self, path: Path, problems: list[str]):
        self.path = path
        self.problems = problems
        super().__init__(f"{path}: invalid workflow spec:\n" + "\n".join(f"  - {p}" for p in problems))


@dataclass(frozen=True)
class Volume:
    name: str
    mount_path: str
    data_path: str | None = None      # relative to WORKLOAD_DATA_DIR; None for scratch
    scratch: bool = False


@dataclass(frozen=True)
class ForEach:
    volume: str
    glob: str


@dataclass(frozen=True)
class Task:
    name: str
    template: str
    dependencies: tuple[str, ...] = ()
    for_each: ForEach | None = None
    params: dict = field(default_factory=dict)
    resources: dict | None = None


@dataclass(frozen=True)
class Workflow:
    name: str
    directory: Path
    image: str
    build_args: tuple[str, ...]
    features_file: str | None
    resources: dict
    timeout_seconds: int
    volumes: dict[str, Volume]
    templates: dict[str, list[str]]
    tasks: dict[str, Task]
    task_order: tuple[str, ...]       # topological order of task names
    warmup_volumes: tuple[str, ...] = ()   # data volumes the warm-up Pod reads at run start
    posthoc_file: str | None = None


@dataclass(frozen=True)
class Item:
    host_path: Path
    path: str                         # inside the Pod
    name: str
    stem: str


@dataclass(frozen=True)
class TaskInstance:
    id: str
    task: str
    command: tuple[str, ...]
    dependencies: tuple[str, ...]     # task instance ids
    resources: dict
    item: Item | None = None


# ------------------------------------------------------------------ validation helpers


class _Checker:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def add(self, msg: str) -> None:
        self.problems.append(msg)

    def mapping(self, value: object, where: str, required: set[str], optional: set[str]) -> dict:
        if not isinstance(value, dict):
            self.add(f"{where}: expected a mapping, got {type(value).__name__}")
            return {}
        for key in sorted(required - value.keys()):
            self.add(f"{where}: missing required key '{key}'")
        for key in sorted(value.keys() - required - optional):
            self.add(f"{where}: unknown key '{key}' (allowed: {', '.join(sorted(required | optional))})")
        return value

    def string(self, value: object, where: str, pattern: re.Pattern | None = None, hint: str = "") -> str:
        if not isinstance(value, str) or not value:
            self.add(f"{where}: expected a non-empty string, got {value!r}")
            return ""
        if pattern and not pattern.match(value):
            self.add(f"{where}: {value!r} is not valid{(' (' + hint + ')') if hint else ''}")
        return value

    def str_list(self, value: object, where: str) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(v, str | int | float) for v in value):
            self.add(f"{where}: expected a list of strings, got {value!r}")
            return []
        return [str(v) for v in value]

    def resources(self, value: object, where: str) -> dict:
        res = self.mapping(value, where, {"cpu", "memory"}, set())
        out = {}
        if "cpu" in res:
            out["cpu"] = self.string(str(res["cpu"]), f"{where}.cpu", CPU_RE, 'e.g. "1" or "500m"')
        if "memory" in res:
            out["memory"] = self.string(str(res["memory"]), f"{where}.memory", MEMORY_RE, "e.g. 2560Mi")
        return out


def _topological(tasks: dict[str, Task], chk: _Checker) -> tuple[str, ...]:
    indegree = {n: 0 for n in tasks}
    for t in tasks.values():
        for d in t.dependencies:
            if d in tasks:
                indegree[t.name] += 1
    order: list[str] = []
    ready = sorted(n for n, k in indegree.items() if k == 0)
    while ready:
        n = ready.pop(0)
        order.append(n)
        for t in sorted(tasks.values(), key=lambda t: t.name):
            if n in t.dependencies:
                indegree[t.name] -= 1
                if indegree[t.name] == 0:
                    ready.append(t.name)
    if len(order) != len(tasks):
        chk.add(f"tasks: dependency cycle among {sorted(set(tasks) - set(order))}")
    return tuple(order)


# ------------------------------------------------------------------ loading


def load_workflow(directory: Path) -> Workflow:
    """Load and validate workloads/<name>/workflow.yaml; raise SpecError listing every problem."""
    directory = Path(directory)
    path = directory / WORKFLOW_FILE
    try:
        raw = yaml.safe_load(path.read_text())
    except OSError as exc:
        raise SpecError(path, [f"cannot read: {exc.strerror}"]) from exc
    except yaml.YAMLError as exc:
        raise SpecError(path, [f"not valid YAML: {exc}"]) from exc

    chk = _Checker()
    top = chk.mapping(raw, "workflow", {"name", "image", "templates", "tasks"},
                      {"build", "features", "defaults", "volumes", "warmup", "posthoc"})

    name = chk.string(top.get("name"), "name", NAME_RE, "lowercase letters, digits, '-'")
    if name and name != directory.name:
        chk.add(f"name: {name!r} must equal the directory name {directory.name!r}")
    image = chk.string(top.get("image"), "image", re.compile(r"^[^\s:@]+(:[\w][\w.-]*)$"),
                       "<repository>:<tag>")

    build = chk.mapping(top.get("build", {}), "build", set(), {"args"})
    build_args = chk.str_list(build.get("args", []), "build.args")
    for a in build_args:
        if not ENV_RE.match(a):
            chk.add(f"build.args: {a!r} is not an environment variable name")

    features_file = top.get("features")
    if features_file is not None:
        features_file = chk.string(features_file, "features")
        if features_file and not (directory / features_file).is_file():
            chk.add(f"features: file {features_file!r} not found in {directory}")

    posthoc_file = top.get("posthoc")
    if posthoc_file is not None:
        posthoc_file = chk.string(posthoc_file, "posthoc")
        if posthoc_file and not (directory / posthoc_file).is_file():
            chk.add(f"posthoc: file {posthoc_file!r} not found in {directory}")

    defaults = chk.mapping(top.get("defaults", {}), "defaults", set(), {"resources", "timeout_seconds"})
    resources = chk.resources(defaults.get("resources", {"cpu": "1", "memory": "1Gi"}), "defaults.resources")
    timeout = defaults.get("timeout_seconds", 3600)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
        chk.add(f"defaults.timeout_seconds: expected a positive integer, got {timeout!r}")
        timeout = 0

    volumes: dict[str, Volume] = {}
    raw_volumes = top.get("volumes", [])
    if not isinstance(raw_volumes, list):
        chk.add("volumes: expected a list")
        raw_volumes = []
    mounts: set[str] = set()
    for i, v in enumerate(raw_volumes):
        where = f"volumes[{i}]"
        v = chk.mapping(v, where, {"name", "mount_path"}, {"data_path", "scratch"})
        vname = chk.string(v.get("name"), f"{where}.name", NAME_RE, "lowercase letters, digits, '-'")
        mount = chk.string(v.get("mount_path"), f"{where}.mount_path")
        if mount and not mount.startswith("/"):
            chk.add(f"{where}.mount_path: {mount!r} must be absolute")
        if mount in mounts:
            chk.add(f"{where}.mount_path: {mount!r} is used twice")
        mounts.add(mount)
        scratch = v.get("scratch", False)
        if not isinstance(scratch, bool):
            chk.add(f"{where}.scratch: expected true/false")
            scratch = False
        data_path = v.get("data_path")
        if scratch == (data_path is not None):
            chk.add(f"{where}: set exactly one of 'data_path' or 'scratch: true'")
        if data_path is not None:
            data_path = chk.string(data_path, f"{where}.data_path")
            p = PurePosixPath(data_path)
            if p.is_absolute() or ".." in p.parts:
                chk.add(f"{where}.data_path: {data_path!r} must be relative to WORKLOAD_DATA_DIR, "
                        "without '..'")
        if vname in volumes:
            chk.add(f"{where}.name: duplicate volume {vname!r}")
        volumes[vname] = Volume(name=vname, mount_path=mount, data_path=data_path, scratch=bool(scratch))

    warmup_volumes: list[str] = []
    if "warmup" in top:
        wu = chk.mapping(top["warmup"], "warmup", {"volumes"}, set())
        warmup_volumes = chk.str_list(wu.get("volumes", []), "warmup.volumes")
        if "volumes" in wu and not warmup_volumes:
            chk.add("warmup.volumes: must not be empty")
        for vn in warmup_volumes:
            if vn not in volumes or volumes[vn].scratch:
                chk.add(f"warmup.volumes: {vn!r} is not a data volume")
        if len(set(warmup_volumes)) != len(warmup_volumes):
            chk.add("warmup.volumes: a volume is listed twice")

    templates: dict[str, list[str]] = {}
    raw_templates = top.get("templates", [])
    if not isinstance(raw_templates, list) or not raw_templates:
        chk.add("templates: expected a non-empty list")
        raw_templates = []
    for i, t in enumerate(raw_templates):
        where = f"templates[{i}]"
        t = chk.mapping(t, where, {"name", "command"}, set())
        tname = chk.string(t.get("name"), f"{where}.name", NAME_RE, "lowercase letters, digits, '-'")
        command = chk.str_list(t.get("command"), f"{where}.command")
        if "command" in t and not command:
            chk.add(f"{where}.command: must not be empty")
        if tname in templates:
            chk.add(f"{where}.name: duplicate template {tname!r}")
        templates[tname] = command

    tasks: dict[str, Task] = {}
    raw_tasks = top.get("tasks", [])
    if not isinstance(raw_tasks, list) or not raw_tasks:
        chk.add("tasks: expected a non-empty list")
        raw_tasks = []
    for i, t in enumerate(raw_tasks):
        where = f"tasks[{i}]"
        t = chk.mapping(t, where, {"name", "template"}, {"dependencies", "for_each", "params", "resources"})
        tname = chk.string(t.get("name"), f"{where}.name", NAME_RE, "lowercase letters, digits, '-'")
        template = chk.string(t.get("template"), f"{where}.template")
        if template and template not in templates:
            chk.add(f"{where}.template: unknown template {template!r}")
        deps = chk.str_list(t.get("dependencies", []), f"{where}.dependencies")
        for_each = None
        if "for_each" in t:
            fe = chk.mapping(t["for_each"], f"{where}.for_each", {"volume", "glob"}, set())
            fvol = chk.string(fe.get("volume"), f"{where}.for_each.volume")
            fglob = chk.string(fe.get("glob"), f"{where}.for_each.glob")
            if fvol and (fvol not in volumes or volumes[fvol].scratch):
                chk.add(f"{where}.for_each.volume: {fvol!r} is not a data volume")
            if fglob and (fglob.startswith("/") or ".." in PurePosixPath(fglob).parts):
                chk.add(f"{where}.for_each.glob: {fglob!r} must be relative to the volume, without '..'")
            for_each = ForEach(volume=fvol, glob=fglob)
        params = t.get("params", {})
        if not isinstance(params, dict):
            chk.add(f"{where}.params: expected a mapping")
            params = {}
        task_res = chk.resources(t["resources"], f"{where}.resources") if "resources" in t else None
        if tname in tasks:
            chk.add(f"{where}.name: duplicate task {tname!r}")
        tasks[tname] = Task(name=tname, template=template, dependencies=tuple(deps), for_each=for_each,
                            params={str(k): v for k, v in params.items()}, resources=task_res)

    for t in tasks.values():
        for d in t.dependencies:
            if d not in tasks:
                chk.add(f"task {t.name!r}: unknown dependency {d!r}")
            if d == t.name:
                chk.add(f"task {t.name!r}: depends on itself")
        if t.template in templates:
            for arg in templates[t.template]:
                for ph in PLACEHOLDER_RE.findall(arg):
                    if ph in ("item.path", "item.name", "item.stem"):
                        if t.for_each is None:
                            chk.add(f"task {t.name!r}: template uses {{{{{ph}}}}} "
                                    "but the task has no for_each")
                    elif ph == "task.id":
                        pass
                    elif ph.startswith("params."):
                        if ph.removeprefix("params.") not in t.params:
                            chk.add(f"task {t.name!r}: template uses {{{{{ph}}}}} but params has no "
                                    f"{ph.removeprefix('params.')!r}")
                    else:
                        chk.add(f"template {t.template!r}: unknown placeholder {{{{{ph}}}}}")
    order = _topological(tasks, chk) if not chk.problems else ()

    if chk.problems:
        raise SpecError(path, chk.problems)
    return Workflow(name=name, directory=directory, image=image, build_args=tuple(build_args),
                    features_file=features_file, resources=resources, timeout_seconds=timeout,
                    volumes=volumes, templates=templates, tasks=tasks, task_order=order,
                    warmup_volumes=tuple(warmup_volumes), posthoc_file=posthoc_file)


# ------------------------------------------------------------------ expansion


def task_id(task: str, stem: str | None) -> str:
    """A valid label value, unique per input: '<task>-<stem>' or, if too long, truncated + hash."""
    if stem is None:
        return task
    clean = re.sub(r"[^A-Za-z0-9_.-]", "_", stem)
    tid = f"{task}-{clean}"
    if len(tid) > TASK_ID_MAX:
        digest = hashlib.sha256(stem.encode()).hexdigest()[:8]
        tid = f"{tid[:TASK_ID_MAX - 9]}-{digest}"
    return tid.rstrip("-_.") or task


def render(arg: str, *, item: Item | None, tid: str, params: dict) -> str:
    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key.startswith("item."):
            assert item is not None
            return str(getattr(item, key.removeprefix("item.")))
        if key == "task.id":
            return tid
        return str(params[key.removeprefix("params.")])
    return PLACEHOLDER_RE.sub(sub, arg)


def expand(workflow: Workflow, data_dir: Path, input_glob: str | None = None) -> list[TaskInstance]:
    """Task instances in dependency order. `input_glob` (relative to the for_each volume)
    replaces the glob of every fan-out task. Raises SpecError if a fan-out matches no files."""
    data_dir = Path(data_dir)
    instances: dict[str, list[TaskInstance]] = {}
    problems: list[str] = []
    for name in workflow.task_order:
        t = workflow.tasks[name]
        resources = t.resources or workflow.resources
        deps = tuple(i.id for d in t.dependencies for i in instances[d])
        command = workflow.templates[t.template]
        if t.for_each is None:
            instances[name] = [TaskInstance(id=name, task=name, dependencies=deps, resources=resources,
                                            command=tuple(render(a, item=None, tid=name, params=t.params)
                                                          for a in command))]
            continue
        vol = workflow.volumes[t.for_each.volume]
        root = data_dir / vol.data_path
        pattern = input_glob or t.for_each.glob
        files = sorted(Path(p) for p in globlib.glob(str(root / pattern)) if Path(p).is_file())
        if not files:
            problems.append(f"task {name!r}: no files match {pattern!r} under {root}")
            instances[name] = []
            continue
        out = []
        seen: set[str] = set()
        for f in files:
            rel = f.relative_to(root).as_posix()
            item = Item(host_path=f, path=f"{vol.mount_path.rstrip('/')}/{rel}", name=f.name, stem=f.stem)
            tid = task_id(name, f.stem)
            if tid in seen:
                problems.append(f"task {name!r}: two inputs map to the same task id {tid!r}")
            seen.add(tid)
            out.append(TaskInstance(id=tid, task=name, dependencies=deps, resources=resources, item=item,
                                    command=tuple(render(a, item=item, tid=tid, params=t.params)
                                                  for a in command)))
        instances[name] = out
    if problems:
        raise SpecError(workflow.directory / WORKFLOW_FILE, problems)
    return [i for name in workflow.task_order for i in instances[name]]


def _load_hook_module(workflow: Workflow, filename: str, tag: str):
    path = workflow.directory / filename
    spec = importlib.util.spec_from_file_location(f"capstone_{tag}_{workflow.name}", path)
    if spec is None or spec.loader is None:
        raise SpecError(path, [f"cannot import the {tag} file"])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_features(workflow: Workflow) -> Callable[[Path], dict] | None:
    """The workload's `features(path) -> dict`, or None if it has no features file."""
    if workflow.features_file is None:
        return None
    fn = getattr(_load_hook_module(workflow, workflow.features_file, "features"), "features", None)
    if not callable(fn):
        raise SpecError(workflow.directory / workflow.features_file,
                        ["the features file must define features(path) -> dict"])
    return fn


def load_input_group(workflow: Workflow) -> Callable[[Path], str] | None:
    """The optional `input_group(path) -> str` hook of the features file, else None
    (the engine then uses the input's sha256)."""
    if workflow.features_file is None:
        return None
    fn = getattr(_load_hook_module(workflow, workflow.features_file, "features"), "input_group", None)
    return fn if callable(fn) else None


def load_posthoc(workflow: Workflow) -> Callable[[str], dict] | None:
    """The workload's `parse(log) -> dict`, or None if it has no posthoc file."""
    if workflow.posthoc_file is None:
        return None
    fn = getattr(_load_hook_module(workflow, workflow.posthoc_file, "posthoc"), "parse", None)
    if not callable(fn):
        raise SpecError(workflow.directory / workflow.posthoc_file,
                        ["the posthoc file must define parse(log: str) -> dict"])
    return fn


def main(argv: list[str] | None = None) -> int:
    """Small CLI for the shell scripts: `python -m scaler.spec <check|image|build-args> <workload dir>`."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(prog="python -m scaler.spec")
    parser.add_argument("command", choices=["check", "image", "build-args"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        wf = load_workflow(args.directory)
    except SpecError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.command == "image":
        print(wf.image)
    elif args.command == "build-args":
        print("\n".join(wf.build_args))
    else:
        print(f"{wf.name}: OK ({len(wf.tasks)} task(s), image {wf.image})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
