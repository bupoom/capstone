"""Parse Kubernetes resource quantities (stdlib only)."""

_BINARY = {"Ki": 2**10, "Mi": 2**20, "Gi": 2**30, "Ti": 2**40}
_DECIMAL = {"k": 10**3, "M": 10**6, "G": 10**9, "T": 10**12}


def parse_memory(quantity: str) -> int:
    """Return bytes for a memory quantity such as '6442450Ki', '256Mi' or '1G'."""
    for suffix, factor in (_BINARY | _DECIMAL).items():
        if quantity.endswith(suffix):
            return int(float(quantity[: -len(suffix)]) * factor)
    if quantity.endswith("m"):
        return int(quantity[:-1]) // 1000
    return int(float(quantity))


def parse_docker_memory(size: str) -> int:
    """Return bytes for a docker-style size such as '6g' or '3072m' (binary units)."""
    factors = {"b": 1, "k": 2**10, "m": 2**20, "g": 2**30}
    lowered = size.lower()
    if lowered[-1] in factors:
        return int(lowered[:-1]) * factors[lowered[-1]]
    return int(lowered)


def mib(num_bytes: int) -> float:
    return num_bytes / 2**20
