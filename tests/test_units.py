from scaler import units as kube_units


def test_parse_memory():
    assert kube_units.parse_memory("6442450Ki") == 6442450 * 1024
    assert kube_units.parse_memory("256Mi") == 256 * 2**20
    assert kube_units.parse_memory("1G") == 10**9
    assert kube_units.parse_memory("1024") == 1024


def test_parse_docker_memory():
    assert kube_units.parse_docker_memory("6g") == 6 * 2**30
    assert kube_units.parse_docker_memory("3072m") == 3072 * 2**20
