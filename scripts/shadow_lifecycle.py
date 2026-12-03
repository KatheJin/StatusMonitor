"""Cleanup only the uniquely-created project for this invocation, after successful acceptance."""
import re
from ipaddress import ip_network
import json
import os

from scripts.ml_rehearsal import mounted_volume, require


def network_overlay(folder, project, private_network):
    """Two small per-run Docker subnets from the operator's reserved RFC1918 test pool."""
    pool = ip_network(os.environ.get("SHADOW_TEST_POOL","10.203.0.0/16"))
    allowed = any(pool.version==4 and pool.subnet_of(ip_network(block))
                  for block in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
    require(allowed and 16<=pool.prefixlen<=24,"Reserve a private /16 through /24 for test networks.")
    pairs=list(pool.subnets(new_prefix=27))
    pair=pairs[int(project.rsplit("-",1)[1],16)%len(pairs)]
    nets=dict(zip(("default",private_network),pair.subnets(new_prefix=28)))
    path=folder/"network.json"
    path.write_text(json.dumps({"networks":{k:{"ipam":{"config":[{"subnet":str(v)}]}}
                                            for k,v in nets.items()}}), encoding="ascii")
    return str(path)


def finish(compose, project, database_container, success):
    require(re.fullmatch(r"sm-(?:shadow|ready)-[a-f0-9]{12}", project), "Unexpected test project.")
    # Recheck the running/stopped container label and exact owned data volume before removal.
    mounted_volume(database_container, project, project+"_lab_data")
    if success:
        compose("--profile", "*", "down", "--volumes")
    else:
        compose("--profile", "*", "stop")
