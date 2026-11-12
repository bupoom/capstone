"""Workload spec loader: validation errors, fan-out, dependencies (fixture directories only)."""

from pathlib import Path

import pytest
import yaml

from scaler.spec import SpecError, expand, load_features, load_posthoc, load_workflow, task_id

ROOT = Path(__file__).resolve().parent.parent


def write(tmp_path: Path, doc: dict, name: str = "wl") -> Path:
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    (d / "workflow.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    return d


def base(**over) -> dict:
    doc = {
        "name": "wl",
        "image": "capstone/wl:0.1.0",
        "defaults": {"resources": {"cpu": "1", "memory": "1Gi"}, "timeout_seconds": 60},
        "volumes": [{"name": "inputs", "data_path": "wl/in", "mount_path": "/data"},
                    {"name": "out", "scratch": True, "mount_path": "/out"}],
        "templates": [{"name": "run", "command": ["prog", "{{item.path}}", "--id", "{{task.id}}"]},
                      {"name": "agg", "command": ["agg", "--x", "{{params.x}}"]}],
        "tasks": [{"name": "each", "template": "run", "for_each": {"volume": "inputs", "glob": "*.fa"}},
                  {"name": "summary", "template": "agg", "dependencies": ["each"], "params": {"x": 3}}],
    }
    doc.update(over)
    return doc


def problems(tmp_path: Path, doc: dict) -> list[str]:
    with pytest.raises(SpecError) as exc:
        load_workflow(write(tmp_path, doc))
    return exc.value.problems


def make_inputs(tmp_path: Path, names: list[str]) -> Path:
    data = tmp_path / "data"
    (data / "wl" / "in").mkdir(parents=True)
    for n in names:
        (data / "wl" / "in" / n).write_text(">c\nACGT\n")
    return data


def test_repository_workloads_are_valid():
    for name in ("checkm2", "dummy"):
        wf = load_workflow(ROOT / "workloads" / name)
        assert wf.name == name
    assert load_workflow(ROOT / "workloads" / "checkm2").templates["predict"][-1] == "--lowmem"


def test_fan_out_dependencies_and_rendering(tmp_path):
    data = make_inputs(tmp_path, ["b.fa", "a.fa", "skip.txt"])
    wf = load_workflow(write(tmp_path, base()))
    assert wf.task_order == ("each", "summary")
    inst = expand(wf, data)
    assert [i.id for i in inst] == ["each-a", "each-b", "summary"]
    assert inst[0].command == ("prog", "/data/a.fa", "--id", "each-a")
    assert inst[0].item.host_path == data / "wl" / "in" / "a.fa"
    assert inst[2].dependencies == ("each-a", "each-b")
    assert inst[2].command == ("agg", "--x", "3")
    assert inst[2].resources == {"cpu": "1", "memory": "1Gi"}


def test_input_glob_override_and_empty_match(tmp_path):
    data = make_inputs(tmp_path, ["a.fa", "b.fa"])
    wf = load_workflow(write(tmp_path, base()))
    assert [i.id for i in expand(wf, data, "b.*")] == ["each-b", "summary"]
    with pytest.raises(SpecError, match="no files match"):
        expand(wf, data, "*.none")


def test_task_id_is_label_safe_and_bounded():
    assert task_id("assess", "bin 1+x") == "assess-bin_1_x"
    long = task_id("assess", "x" * 100)
    assert len(long) <= 63 and long != task_id("assess", "x" * 99)
    assert task_id("solo", None) == "solo"


@pytest.mark.parametrize("mutate, expected", [
    (lambda d: d.pop("image"), "missing required key 'image'"),
    (lambda d: d.update(imagee="x"), "unknown key 'imagee'"),
    (lambda d: d.update(name="other"), "must equal the directory name"),
    (lambda d: d.update(image="no-tag"), "image: 'no-tag' is not valid"),
    (lambda d: d["tasks"][1].update(dependencies=["nope"]), "unknown dependency 'nope'"),
    (lambda d: d["tasks"][0].update(template="missing"), "unknown template 'missing'"),
    (lambda d: d["tasks"][0].update(for_each={"volume": "out", "glob": "*"}), "is not a data volume"),
    (lambda d: d["tasks"][0].update(for_each={"volume": "inputs", "glob": "../*"}), "without '..'"),
    (lambda d: d["volumes"][0].update(data_path="/abs"), "must be relative"),
    (lambda d: d["volumes"][1].update(data_path="x"), "exactly one of"),
    (lambda d: d["defaults"]["resources"].update(memory="2GB"), "memory: '2GB' is not valid"),
    (lambda d: d["defaults"].update(timeout_seconds=0), "positive integer"),
    (lambda d: d["templates"][0].update(command=["p", "{{item.size}}"]), "unknown placeholder"),
    (lambda d: d["tasks"][1].update(params={}), "params has no 'x'"),
    (lambda d: d["tasks"].append({"name": "each", "template": "run"}), "duplicate task 'each'"),
    (lambda d: d.update(build={"args": ["lower"]}), "not an environment variable name"),
])
def test_validation_errors(tmp_path, mutate, expected):
    doc = base()
    mutate(doc)
    assert any(expected in p for p in problems(tmp_path, doc)), problems(tmp_path, doc)


def test_item_placeholder_without_for_each(tmp_path):
    doc = base()
    doc["tasks"][0].pop("for_each")
    assert any("has no for_each" in p for p in problems(tmp_path, doc))


def test_cycle_is_reported(tmp_path):
    doc = base()
    doc["tasks"] = [{"name": "a", "template": "agg", "params": {"x": 1}, "dependencies": ["b"]},
                    {"name": "b", "template": "agg", "params": {"x": 1}, "dependencies": ["a"]}]
    assert any("dependency cycle" in p for p in problems(tmp_path, doc))


def test_all_problems_reported_at_once(tmp_path):
    doc = base(imagee="x")
    doc.pop("image")
    assert len(problems(tmp_path, doc)) >= 2


def test_bad_yaml_and_missing_file(tmp_path):
    d = tmp_path / "wl"
    d.mkdir()
    with pytest.raises(SpecError, match="cannot read"):
        load_workflow(d)
    (d / "workflow.yaml").write_text("name: [unclosed\n")
    with pytest.raises(SpecError, match="not valid YAML"):
        load_workflow(d)


def test_features_loading(tmp_path):
    for sub in ("one", "two", "three"):
        (tmp_path / sub).mkdir()
    with pytest.raises(SpecError, match="features"):
        load_workflow(write(tmp_path / "one", base(features="missing.py")))
    d = write(tmp_path / "two", base(features="feat.py"))
    (d / "feat.py").write_text("def features(path):\n    return {'n': len(str(path))}\n")
    with pytest.raises(SpecError):  # written after the spec: loading checks it exists
        load_workflow(write(tmp_path / "three", base(features="feat.py")))
    assert load_features(load_workflow(d))("abc") == {"n": 3}
    assert load_features(load_workflow(write(tmp_path / "three", base()))) is None


def test_hooks_are_optional_and_validated(tmp_path):
    for sub in ("a", "b", "c", "d", "e"):
        (tmp_path / sub).mkdir()
    wf = load_workflow(write(tmp_path / "a", base()))
    assert wf.warmup_volumes == () and wf.posthoc_file is None and load_posthoc(wf) is None
    d = write(tmp_path / "b", base(warmup={"volumes": ["inputs"]}, posthoc="post.py"), name="wl")
    assert any("posthoc: file 'post.py' not found" in p
               for p in problems(tmp_path / "c", base(posthoc="post.py")))
    (d / "post.py").write_text("def parse(log):\n    return {'lines': len(log.splitlines())}\n")
    wf = load_workflow(d)
    assert wf.warmup_volumes == ("inputs",)
    assert load_posthoc(wf)("a\nb\n") == {"lines": 2}


@pytest.mark.parametrize("warmup,expected", [
    ({"volumes": ["out"]}, "'out' is not a data volume"),
    ({"volumes": ["nope"]}, "'nope' is not a data volume"),
    ({"volumes": []}, "must not be empty"),
    ({"volumes": ["inputs", "inputs"]}, "listed twice"),
    ({"volume": ["inputs"]}, "unknown key 'volume'"),
    ({}, "missing required key 'volumes'"),
])
def test_warmup_validation(tmp_path, warmup, expected):
    assert any(expected in p for p in problems(tmp_path, base(warmup=warmup))), warmup


def test_posthoc_file_without_parse_is_an_error(tmp_path):
    d = write(tmp_path, base(posthoc="post.py"))
    (d / "post.py").write_text("x = 1\n")
    with pytest.raises(SpecError, match="must define parse"):
        load_posthoc(load_workflow(d))


def test_checkm2_declares_warmup_and_posthoc():
    wf = load_workflow(ROOT / "workloads" / "checkm2")
    assert wf.warmup_volumes == ("database",) and wf.posthoc_file == "posthoc.py"
    assert load_workflow(ROOT / "workloads" / "dummy").warmup_volumes == ()
