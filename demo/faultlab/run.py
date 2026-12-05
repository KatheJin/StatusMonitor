"""Run one disposable fault study. No production project, port, bind mount or key is accepted."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import statistics
import subprocess
import time
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
ROLES = ("target", "observer", "witness")


def utc():
    return datetime.now(timezone.utc).isoformat()


def freeze(path, value):
    data = json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False).encode() + b"\n"
    with path.open("xb") as out:
        out.write(data)
    return hashlib.sha256(data).hexdigest()


class Study:
    def __init__(self, output, profile, guard):
        self.output = output.resolve()
        if self.output.is_relative_to(ROOT) or any((p/".git").exists() for p in self.output.parents):
            raise ValueError("Choose a new private directory outside Git")
        self.output.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.project = "sm-fault-" + secrets.token_hex(6)
        self.image = self.project + ":local"
        self.env = {k:os.environ[k] for k in ("PATH","SystemRoot","WINDIR","HOME","USERPROFILE","LOCALAPPDATA",
            "APPDATA","TEMP","TMP","DOCKER_CONFIG","DOCKER_CONTEXT","PROGRAMFILES","ProgramFiles(x86)") if k in os.environ}
        self.env.update(LAB_PASSWORD=secrets.token_hex(20), LAB_IMAGE=self.image)
        self.plan = json.loads((HERE/"protocol.json").read_text())
        self.profile = profile
        self.deadline = time.monotonic() + self.plan["maximum_minutes"]*60
        self.guard = guard
        self.guard_times = []
        self.limits = None
        self.ids = {}
        self.rpc = build_opener(ProxyHandler({}))

    def docker(self, *args, timeout=20):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Study deadline reached")
        proc = subprocess.run(["docker",*args], env=self.env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=min(timeout,remaining))
        if proc.returncode:
            raise RuntimeError(proc.stderr[-1400:].replace(self.env["LAB_PASSWORD"],"[redacted]"))
        return proc.stdout.strip()

    def compose(self, *args, timeout=20):
        return self.docker("compose","--env-file",str(HERE/"compose.env"),"--project-name",self.project,"--file",str(HERE/"compose.yaml"),*args,timeout=timeout)

    def healthy(self):
        if not self.guard:
            return
        start = time.monotonic()
        with self.rpc.open("http://127.0.0.1:8000/db-health",timeout=2) as res:
            if json.load(res).get("database") != "ok":
                raise RuntimeError("Core database health changed")
        elapsed = time.monotonic()-start
        self.guard_times.append(elapsed)
        if self.limits is not None and elapsed > self.limits:
            raise RuntimeError("Production health latency guard tripped")

    def wait(self, seconds):
        until = time.monotonic()+seconds
        while time.monotonic()<until:
            self.healthy()
            if time.monotonic()>self.deadline:
                raise TimeoutError("Study deadline reached")
            time.sleep(min(8,max(0,until-time.monotonic())))

    def node(self, role, *args):
        return self.compose("exec","-T",role,"python","-m","demo.faultlab.node",*args)

    def observe(self, role):
        return [json.loads(line) for line in self.node(role,"dump").splitlines()]

    def note(self, **record):
        with (self.output/"ground-truth.ndjson").open("a",encoding="utf-8") as out:
            out.write(json.dumps(dict(at=utc(),**record))+"\n")

    def assert_new(self):
        for kind,opts in (("ps",["-a"]),("volume",["ls"]),("network",["ls"])):
            if self.docker(kind,*opts,"-q","--filter","label=com.docker.compose.project="+self.project):
                raise RuntimeError("Project identity collision")
        if self.docker("image","ls","-q",self.image):
            raise RuntimeError("Image identity collision")

    def allocate_networks(self):
        ids = self.docker("network", "ls", "-q").split()
        raw = self.docker("network", "inspect", "-f", "{{range .IPAM.Config}}{{println .Subnet}}{{end}}", *ids) if ids else ""
        used = [ipaddress.ip_network(s, strict=False) for s in raw.split() if ":" not in s]
        for _ in range(256):
            candidate = ipaddress.ip_network(f"10.{64+secrets.randbelow(160)}.{secrets.randbelow(256)}.0/24")
            if all(not candidate.overlaps(net) for net in used):
                nets = candidate.subnets(new_prefix=28)
                for name in ("probe", "control", "store"):
                    self.env["LAB_"+name.upper()+"_SUBNET"] = str(next(nets))
                return
        raise RuntimeError("Could not reserve three isolated Docker subnets")

    def setup(self):
        self.compose("build","target",timeout=180)
        self.compose("up","-d","--no-build","--pull","never",timeout=90)
        for role in (*ROLES,"db"):
            cid=self.compose("ps","-q",role)
            label=self.docker("inspect","-f",'{{index .Config.Labels "com.docker.compose.project"}}',cid)
            if label!=self.project:
                raise RuntimeError("Unexpected container identity")
            self.ids[role]=cid
        self.net=self.project+"_probe"
        for n in ("probe","control","store"):
            if self.docker("network","inspect","-f","{{.Internal}}",self.project+"_"+n)!="true":
                raise RuntimeError("Expected only internal networks")
        # Only restore the same container endpoint on this privately owned subnet.
        self.ip=self.target_ip()
        if not self.ip:
            raise RuntimeError("Missing lab target")
        for _ in range(20):
            try:
                if any(x["metric"]=="committed" for x in self.observe("observer")):
                    return
            except RuntimeError:
                pass
            self.wait(.5)
        raise RuntimeError("Observer failed to persist baseline")

    def target_ip(self):
        return self.docker("inspect","-f",'{{(index .NetworkSettings.Networks "'+self.net+'").IPAddress}}',self.ids["target"])

    def trial(self, case):
        case_id=secrets.token_hex(8)
        length = self.plan["short_seconds"]
        if case["label"] in {"A","B"} and self.profile=="full":
            length=self.plan["long_seconds"]
        if case["target"]=="timeout":
            length=max(14,length)
        baseline=utc()
        self.wait(self.plan["baseline_seconds"])
        start=utc()
        self.note(case=case_id,action="inject",scenario=case["label"],config=case,baseline=baseline)
        if case["cut"]:
            self.docker("network","disconnect",self.net,self.ids["target"])
        for role in ("observer","target"):
            if case[role]!="off":
                self.node(role,"set",case[role],str(length+8))
        applied=utc()
        self.note(case=case_id,action="applied")
        self.wait(length)
        release=utc()
        if case["cut"]:
            self.docker("network","connect","--ip",self.ip,"--alias","target",self.net,self.ids["target"])
            if self.target_ip()!=self.ip:
                raise RuntimeError("Reconnected endpoint changed address")
        for role in ("observer","target"):
            if case[role]!="off":
                self.node(role,"set","off","1")
        cleared=utc()
        self.note(case=case_id,action="cleared")
        self.wait(self.plan["recovery_seconds"])
        end=utc()
        return dict(case=case_id,scenario=case["label"],baseline=baseline,start=start,applied=applied,
                    release=release,cleared=cleared,end=end,missing=case["missing"])

    def run(self):
        from demo.faultlab.assessment import assess, make_bundle
        endpoint = self.docker("context","inspect","--format","{{.Endpoints.docker.Host}}")
        if not endpoint.startswith(("npipe://", "unix://")):
            raise RuntimeError("This study requires a local Docker engine")
        self.assert_new()
        self.allocate_networks()
        commits=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        source_files=sorted(p for p in HERE.iterdir() if p.is_file())
        materials=[ROOT/"app"/f for f in ("worker.py","checker.py","models.py")]
        materials += [ROOT/"demo/incidents/fixture.py",ROOT/"requirements.txt",ROOT/"knowledge/manifest.json"]
        source_hashes={str(p.relative_to(ROOT)).replace(os.sep,"/"):hashlib.sha256(p.read_bytes().replace(b"\r\n",b"\n")).hexdigest()
                       for p in materials}
        source_hashes.update({p.name:hashlib.sha256(p.read_bytes().replace(b"\r\n",b"\n")).hexdigest() for p in source_files})
        manifest=dict(project=self.project,base_commit=commits,profile=self.profile,kind="real_time_isolated",
            shared_physical_host=True,source_hashes=source_hashes,
            protocol=self.plan)
        freeze(self.output/"frozen-protocol.json",manifest)
        hashes={}
        try:
            if self.guard:
                for _ in range(3):
                    self.healthy()
                self.limits=max(.75,8*statistics.median(self.guard_times))
            self.setup()
            self.note(action="ready", images={role:self.docker("inspect","-f","{{.Image}}",cid)
                                              for role,cid in self.ids.items()})
            windows=[self.trial(case) for case in self.plan["scenarios"]]
            streams={role:self.observe(role) for role in ROLES}
            hashes["observations.json"]=freeze(self.output/"observations.json",streams)
            scores=[]
            for w in windows:
                # Only time bounds and the acquisition mask cross this projection.
                bundle=make_bundle(streams,{k:w[k] for k in ("baseline","start","release","end")},w["missing"])
                filename=w["case"]+".json"
                hashes[filename]=freeze(self.output/filename,bundle)
                score=assess(bundle)
                complete=make_bundle(streams,{k:w[k] for k in ("baseline","start","release","end")})
                recovery=assess(complete)["measurements"]["recovery_commit_s"]
                recovered=(datetime.fromisoformat(w["release"])+timedelta(seconds=recovery)).isoformat() if recovery is not None else None
                self.note(case=w["case"],action="recovery_observation",healthy_committed_at=recovered)
                scores.append(dict(**w,**score,recovered_at=recovered))
            hashes["results.json"]=freeze(self.output/"results.json",scores)
            for name in ("frozen-protocol.json","ground-truth.ndjson"):
                hashes[name]=hashlib.sha256((self.output/name).read_bytes()).hexdigest()
            freeze(self.output/"manifest.json",dict(version=self.plan["version"],sha256=hashes,
                health_samples=len(self.guard_times),max_health_ms=round(1000*max(self.guard_times,default=0),2) if self.guard else None))
        except (Exception, KeyboardInterrupt):
            self.note(action="interrupted")
            for role in self.ids.keys() & set(ROLES):
                try:
                    freeze(self.output/("partial-"+role+".json"),self.observe(role))
                except (OSError, RuntimeError, TimeoutError, subprocess.TimeoutExpired):
                    pass
            raise
        finally:
            # Only a fresh random project passed assert_new. Preserve evidence on every exit.
            self.deadline=time.monotonic()+100
            self.compose("down","--volumes","--timeout","3",timeout=80)
            if self.docker("image","ls","-q",self.image):
                self.docker("image","rm",self.image)
            self.assert_new()
        return scores


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--profile",choices=("full","smoke"),default="full")
    parser.add_argument("--guard-production",action="store_true")
    args=parser.parse_args()
    run=Study(args.output,args.profile,args.guard_production)
    results=run.run()
    for row in results:
        print(row["scenario"],json.dumps(row["findings"]),row["measurements"])
