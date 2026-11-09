"""Record the identity of an image just imported into the cluster (O6).

    python3 image_record.py <image> <agent-node> <out.json>

Writes the local Docker image ID and the image ID/digests as the agent's containerd sees
them; fails if the agent does not have the image. Every run copies this record into run.json
and compares it with the imageID each Pod actually ran.

Stdlib only (runs with the host python3).
"""

import datetime
import json
import subprocess
import sys
from pathlib import Path


def run_json(*cmd: str) -> object:
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise SystemExit(f"ERROR: {' '.join(cmd[:3])} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def matches(tag: str, want: str) -> bool:
    return tag == want or tag.endswith("/" + want)


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    image, agent, out = sys.argv[1:]
    docker = run_json("docker", "image", "inspect", image)[0]
    images = run_json("docker", "exec", agent, "crictl", "images", "-o", "json")["images"]
    on_agent = [i for i in images if any(matches(t, image) for t in i.get("repoTags") or [])]
    if not on_agent:
        print(f"ERROR: {image} is not present on {agent} after import", file=sys.stderr)
        return 1
    record = {
        "image": image,
        "recorded_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "docker_image_id": docker["Id"],
        "docker_repo_digests": docker.get("RepoDigests") or [],
        "size_bytes": docker.get("Size"),
        "agent_node": agent,
        "agent_image_id": on_agent[0]["id"],
        "agent_repo_digests": on_agent[0].get("repoDigests") or [],
    }
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n")
    print(f"==> {image}: docker {record['docker_image_id'][:19]}..., "
          f"agent {record['agent_image_id'][:19]}... -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
