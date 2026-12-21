"""Digests, pin checks and the machine record (STANDARD.md §4.6, §11.1, §12; AGENTS.md hard
rule 11). The byte definitions of each digest are the functions below.
"""

import contextlib
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import HostedRuntime, ProverProfile

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
HASH_THREADS = 8  # a limit: more readers than this gain little on one NVMe device


def check_digest(value: str) -> str:
    """Return `value` if it is a well-formed digest string, else raise ErrorKind.integrity."""
    if not DIGEST_RE.fullmatch(value):
        raise IProofsError(ErrorKind.INTEGRITY, f"malformed digest {value!r}, want sha256:<64 hex>")
    return value


def _hex(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def file_digest(path: Path) -> str:
    """Digest of the file's bytes as stored, streamed."""
    return "sha256:" + _hex(path)


def hex_digests(entries: Mapping[str, Path]) -> dict[str, str]:
    """The sha256 hex of each file, each read once, several at a time: hashlib releases the
    interpreter lock while it hashes, so the files of a model or a proof are read and hashed on
    as many CPUs as the process may use, up to `HASH_THREADS`. The result is the one a loop
    gives; no caller reads a clock around a single file."""
    threads = min(HASH_THREADS, len(entries), _usable_cpus())
    if threads <= 1:
        return {name: _hex(path) for name, path in entries.items()}
    with ThreadPoolExecutor(max_workers=threads) as pool:
        return dict(zip(entries, pool.map(_hex, entries.values()), strict=True))


def _usable_cpus() -> int:
    if sys.platform.startswith("linux"):
        return len(os.sched_getaffinity(0))  # a container's share, not the host's count
    return os.cpu_count() or 1


def listing_digest(hexes: Mapping[str, str]) -> str:
    """sha256 over `<name>\\t<hex>\\n` lines sorted by the UTF-8 bytes of the name."""
    h = hashlib.sha256()
    for name in sorted(hexes, key=lambda n: n.encode("utf-8")):
        h.update(f"{name}\t{hexes[name]}\n".encode())
    return "sha256:" + h.hexdigest()


def _listing_digest(entries: Mapping[str, Path]) -> str:
    return listing_digest(hex_digests(entries))


def checked_tree_digest(root: Path, hexes: Mapping[str, str]) -> str:
    """`tree_digest(root)` without a second read of the files `hexes` already covers (their
    names relative to `root`); any other file under `root` is hashed here."""
    files = _files(root)
    rest = hex_digests({name: path for name, path in files.items() if name not in hexes})
    return listing_digest({name: hexes[name] if name in hexes else rest[name] for name in files})


def _files(root: Path) -> dict[str, Path]:
    if root.is_symlink():  # rglob would follow it to wherever it points
        raise IProofsError(ErrorKind.INTEGRITY, f"{root}: a hashed tree is not a symlink")
    files: dict[str, Path] = {}
    for p in root.rglob("*"):
        if p.is_symlink():
            raise IProofsError(
                ErrorKind.INTEGRITY, f"{p}: symlinks are not allowed in a hashed tree"
            )
        if p.is_file():
            files[p.relative_to(root).as_posix()] = p
        elif not p.is_dir():
            raise IProofsError(ErrorKind.INTEGRITY, f"{p}: not a regular file")
    return files


def tree_digest(root: Path) -> str:
    """Digest of every file under `root`; empty subdirectories do not count."""
    return _listing_digest(_files(root))


def model_digest(model_root: Path) -> str:
    return tree_digest(model_root)


def proof_digest(proof_dir: Path) -> str:
    """Digest over the part files of one proof directory, named by file name."""
    files = _files(proof_dir)
    nested = [name for name in files if "/" in name]
    if nested:
        raise IProofsError(ErrorKind.INTEGRITY, f"{proof_dir}: nested part files {nested}")
    return _listing_digest(files)


def corpus_digest(entries: Mapping[str, Path]) -> str:
    """Digest over the corpus files, each named by its corpus entry `id`."""
    return _listing_digest(entries)


def prompt_set_digest(prompts_jsonl: Path) -> str:
    return file_digest(prompts_jsonl)


# ---------------------------------------------------------------- git state (§12)


def git_state(root: Path, paths: Sequence[str] = ()) -> tuple[str, bool]:
    """(HEAD commit, dirty) of the checkout; `paths` limits the dirty check."""
    try:
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--", *paths],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        raise IProofsError(ErrorKind.ENVIRONMENT, f"{root} is not a git checkout") from e
    return head, bool(status.strip())


def file_records(paths: Sequence[Path]) -> list[dict[str, object]]:
    """`{name, digest, bytes}` per file, as manifest.json lists commitment and proof files."""
    return [{"name": p.name, "digest": file_digest(p), "bytes": p.stat().st_size} for p in paths]


# ---------------------------------------------------------------- machine record (§4.6)


class Host:
    """The allowlisted probes of the machine record (§4.6), and nothing else: `/proc`, `/sys`,
    `/etc/os-release`, `uname -r`, `docker version`, `docker info`, `nvidia-ctk --version`
    and NVML. `root` is `/` on a host and a fixture tree in tests; `run` and `nvml` are
    replaced in tests. A probe that fails leaves its field out (CPU-only hosts, macOS)."""

    def __init__(
        self,
        root: Path = Path("/"),
        run: Callable[[list[str]], str | None] | None = None,
        nvml: Callable[[int], dict[str, object] | None] | None = None,
        dev_of: Callable[[Path], tuple[int, int]] | None = None,
        *,
        hosted: bool = False,
        usage: Callable[[int], dict[str, object] | None] | None = None,
        shm: Callable[[Path], int | None] | None = None,
    ) -> None:
        self.root = root
        self.run = run or _run
        self.nvml = nvml or _nvml
        self.dev_of = dev_of or _dev_of
        self.usage = usage or _nvml_usage  # PC-GPU-IDLE and PC-GPU-LINK readings (§4.6)
        self.shm = shm or _statvfs_bytes
        self.hosted = hosted  # §4.6: a hosted harness runs in the adapter image

    def read(self, rel: str) -> str | None:
        try:
            return (self.root / rel).read_text().strip()
        except OSError:
            return None

    def cpu(self) -> dict[str, object]:
        out: dict[str, object] = {}
        info = self.read("proc/cpuinfo") or ""
        if m := re.search(r"^model name\s*:\s*(.+)$", info, re.M):
            out["model"] = m.group(1).strip()
        cpus = self.root / "sys/devices/system/cpu"
        topo = sorted(cpus.glob("cpu[0-9]*/topology")) if cpus.is_dir() else []
        if topo:
            packages = [(p / "physical_package_id").read_text().strip() for p in topo]
            cores = {
                (pkg, (p / "core_id").read_text().strip())
                for pkg, p in zip(packages, topo, strict=True)
            }
            out |= {
                "sockets": len(set(packages)),
                "physical_cores": len(cores),
                "logical_cpus": len(topo),
            }
        if (smt := self.read("sys/devices/system/cpu/smt/active")) is not None:
            out["smt_active"] = smt == "1"
        quota, _, period = (self.read("sys/fs/cgroup/cpu.max") or "max").partition(" ")
        if quota != "max" and period:  # a CPU time quota on this cgroup, in CPUs
            out["cgroup_quota_cpus"] = round(int(quota) / int(period), 2)
        return out

    def memory(self) -> dict[str, object]:
        info = self.read("proc/meminfo") or ""
        out: dict[str, object] = {}
        for key, field_name in (
            ("MemTotal", "total_bytes"),
            ("MemAvailable", "available_bytes_at_start"),
        ):
            if m := re.search(rf"^{key}:\s*(\d+) kB$", info, re.M):
                out[field_name] = int(m.group(1)) * 1024
        if (limit := self.read("sys/fs/cgroup/memory.max")) not in (None, "max"):
            out["cgroup_limit_bytes"] = int(limit)
        return out

    def disk(self, path: Path) -> dict[str, object]:
        out: dict[str, object] = {}
        path = next((p for p in [path, *path.absolute().parents] if p.exists()), path)
        try:  # the results directory may not exist yet: its nearest existing parent
            out["free_bytes_at_start"] = shutil.disk_usage(path).free
            major, minor = self.dev_of(path)
        except OSError:
            return out
        device = (self.root / f"sys/dev/block/{major}:{minor}").resolve()
        if (device / "partition").exists():
            device = device.parent
        rotational = self.read(str((device / "queue/rotational").relative_to(self.root.resolve())))
        if device.name.startswith("nvme"):
            out["type"] = "nvme"
        elif rotational is not None:
            out["type"] = "hdd" if rotational == "1" else "ssd"
        return out

    def os_release(self) -> dict[str, object]:
        if self.hosted:  # /etc/os-release is the image's; the host's is not visible
            return {}
        text = self.read("etc/os-release") or ""
        fields = dict(re.findall(r'^(ID|VERSION_ID)="?([^"\n]*)"?$', text, re.M))
        return {k.lower(): v for k, v in fields.items()}

    def container(self) -> dict[str, object]:
        if self.hosted:  # no engine to ask: the provider started this container
            mounts = self.read("proc/self/mounts") or ""
            v2 = re.search(r"^\S+ /sys/fs/cgroup cgroup2 ", mounts, re.M) is not None
            return {"execution": "hosted", "cgroup_version": "2" if v2 else "1"}
        out: dict[str, object] = {}
        if engine := self.run(["docker", "version", "--format", "{{.Server.Version}}"]):
            out["docker_engine"] = engine
        if info := self.run(["docker", "info", "--format", "{{.CgroupDriver}} {{.CgroupVersion}}"]):
            driver, _, version = info.partition(" ")
            out |= {"cgroup_driver": driver, "cgroup_version": version}
        ctk = self.run(["nvidia-ctk", "--version"]) or ""
        if m := re.search(r"version\s+(\d+(?:\.\d+)+)", ctk):
            out["nvidia_container_toolkit"] = m.group(1)
        return out

    def gpu(self, index: int) -> dict[str, object]:
        """NVML fields of the bound GPU (and the visible count); never its UUID or serial."""
        found = self.nvml(index)
        if not found:
            return {}
        out = {k: found[k] for k in GPU_FIELDS if k in found and k != "numa_node"}
        bus = found.get("pci_bus_id")
        if isinstance(bus, str) and (
            node := self.read(f"sys/bus/pci/devices/{sysfs_bus_id(bus)}/numa_node")
        ):
            out["numa_node"] = int(node)
        out["bound_index"] = index
        return out

    def gpu_usage(self, index: int) -> dict[str, object] | None:
        """One GPU's compute processes, memory used, utilisation and active NVLink links."""
        return self.usage(index)

    def shm_bytes(self) -> int | None:
        """PC-SHM: the size of /dev/shm (statvfs)."""
        return self.shm(self.root / "dev/shm")


def _statvfs_bytes(path: Path) -> int | None:
    try:
        st = os.statvfs(path)
    except OSError:
        return None
    return st.f_frsize * st.f_blocks


def _nvml_usage(index: int) -> dict[str, object] | None:
    try:
        import pynvml  # noqa: PLC0415 (optional extra, INV-ARCH-6)

        pynvml.nvmlInit()
    except Exception:
        return None
    try:
        handle = pynvml.nvmlDeviceGetHandleByIndex(index)
        links = 0
        try:
            for link in range(int(pynvml.NVML_NVLINK_MAX_LINKS)):
                links += int(
                    pynvml.nvmlDeviceGetNvLinkState(handle, link) == pynvml.NVML_FEATURE_ENABLED
                )
            nvlink: int | None = links
        except pynvml.NVMLError:
            nvlink = None  # PC-GPU-LINK: recorded as unread, never failed
        return {
            "compute_processes": len(pynvml.nvmlDeviceGetComputeRunningProcesses(handle)),
            "memory_used_mib": int(pynvml.nvmlDeviceGetMemoryInfo(handle).used) // (1024 * 1024),
            "util_percent": float(pynvml.nvmlDeviceGetUtilizationRates(handle).gpu),
            "nvlink_active_links": nvlink,
        }
    except Exception:
        return None
    finally:
        with contextlib.suppress(Exception):  # every nvmlInit is matched by a shutdown
            pynvml.nvmlShutdown()


def sysfs_bus_id(bus: str) -> str:
    """NVML's `busId` has an 8-digit PCI domain (NVML_DEVICE_PCI_BUS_ID_FMT, `%08X:%02X:%02X.0`);
    sysfs names the device with a 4-digit domain, in lower case."""
    domain, sep, rest = bus.strip().partition(":")
    try:
        return f"{int(domain, 16):04x}{sep}{rest}".lower()
    except ValueError:
        return bus.strip().lower()


GPU_FIELDS = (
    "model",
    "count_visible",
    "memory_total_mib",
    "numa_node",
    "driver_version",
    "cuda_driver_api",
)


def machine_record(  # noqa: PLR0913 (one keyword per record input)
    host: Host,
    *,
    results: Path,
    gpu_index: int | None,
    cpus: Mapping[str, Sequence[int]],
    mems: Sequence[int],
    provider: str,
    verifier_host: str = "same_as_prover",
    redact: Callable[[str], str] = lambda s: s,
    gpu_indices: Sequence[int] = (),
    shm_bytes: int | None = None,
) -> dict[str, object]:
    """§4.6: the machine record, exactly the listed fields, every string redacted.
    `gpu_indices` lists every bound GPU of a serving job (§4.6); with more than one, the record
    adds `bound_indices`, `numa_nodes` and `nvlink_active_links`. Every visible unbound GPU is
    read for PC-GPU-IDLE (`unbound_samples`), and `/dev/shm` for PC-SHM (unless `shm_bytes`
    gives the container's configured Docker `--shm-size`)."""
    cpu = host.cpu() | {
        "bound_prover": list(cpus.get("prover", ())),
        "bound_verifier": list(cpus.get("verifier", ())),
    }
    nodes = host.root / "sys/devices/system/node"
    numa: dict[str, object] = {"bound_mems": list(mems)}
    if nodes.is_dir():
        numa["nodes"] = len(list(nodes.glob("node[0-9]*")))
    record: dict[str, object] = {
        "cpu": cpu,
        "numa": numa,
        "memory": host.memory(),
        "disk": host.disk(results),
        "os": host.os_release(),
        "container": host.container(),
        "provider": provider,
        "verifier_host": verifier_host,
    }
    if (release := host.run(["uname", "-r"])) is not None:
        record["kernel"] = {"release": release}
    if gpu_index is not None and (gpu := host.gpu(gpu_index)):
        bound = list(gpu_indices) or [gpu_index]
        if len(bound) > 1:
            gpu["bound_indices"] = bound
            gpu["numa_nodes"] = [int(str(host.gpu(i).get("numa_node", -1))) for i in bound]
            gpu["nvlink_active_links"] = [
                (host.gpu_usage(i) or {}).get("nvlink_active_links") for i in bound
            ]
        unbound = []
        for i in range(int(str(gpu.get("count_visible", 0)))):
            reading = None if i in bound else host.gpu_usage(i)
            if reading is not None:
                unbound.append({"index": i, "samples": 1,
                                "compute_processes_max": reading["compute_processes"],
                                "memory_used_mib_max": reading["memory_used_mib"],
                                "util_percent_max": reading["util_percent"]})  # fmt: skip
        if unbound:
            gpu["unbound_samples"] = unbound
        record["gpu"] = gpu
        if (
            shm_bytes is None
            and (shm := host.shm_bytes()) is not None
            and isinstance(record["container"], dict)
        ):
            record["container"]["shm_bytes"] = shm
    if shm_bytes is not None and isinstance(record["container"], dict):
        record["container"]["shm_bytes"] = shm_bytes
    clean: dict[str, object] = _redacted(record, redact)
    return clean


def _redacted(value: object, redact: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redacted(v, redact) for k, v in value.items()}
    if isinstance(value, list):
        return [_redacted(v, redact) for v in value]
    return value


MACHINE_DRIFT = (("gpu", "driver_version"), ("kernel", "release"), ("cpu", "bound_prover"))


def machine_drift(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """INV-MR-2: the fields that may not change between the two collections."""
    return [
        f"{a}.{b}: {before.get(a, {}).get(b)!r} -> {after.get(a, {}).get(b)!r}"
        for a, b in MACHINE_DRIFT
        if before.get(a, {}).get(b) != after.get(a, {}).get(b)
    ]


def _run(argv: list[str]) -> str | None:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() or None if done.returncode == 0 else None


def _dev_of(path: Path) -> tuple[int, int]:
    dev = os.stat(path).st_dev
    return os.major(dev), os.minor(dev)


def _nvml(index: int) -> dict[str, object] | None:
    try:
        import pynvml  # noqa: PLC0415 (optional extra, INV-ARCH-6)

        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(index)
        cuda = pynvml.nvmlSystemGetCudaDriverVersion_v2()
        return {
            "model": str(pynvml.nvmlDeviceGetName(handle)),
            "count_visible": int(pynvml.nvmlDeviceGetCount()),
            "memory_total_mib": int(pynvml.nvmlDeviceGetMemoryInfo(handle).total) // (1024 * 1024),
            "driver_version": str(pynvml.nvmlSystemGetDriverVersion()),
            "cuda_driver_api": f"{cuda // 1000}.{cuda % 1000 // 10}",
            "pci_bus_id": str(pynvml.nvmlDeviceGetPciInfo(handle).busId),
        }
    except Exception:
        return None


def gpu_identifiers() -> list[str]:
    """The serial and UUID of every visible GPU, for the redactor only (never recorded); none
    without NVML."""
    found: list[str] = []
    try:
        import pynvml  # noqa: PLC0415 (optional extra, INV-ARCH-6)

        pynvml.nvmlInit()
    except Exception:
        return found
    try:
        for index in range(int(pynvml.nvmlDeviceGetCount())):
            handle = pynvml.nvmlDeviceGetHandleByIndex(index)
            for read in (pynvml.nvmlDeviceGetSerial, pynvml.nvmlDeviceGetUUID):
                with contextlib.suppress(Exception):  # a serial is not every board's
                    found.append(str(read(handle)))
    except Exception:
        pass
    finally:
        with contextlib.suppress(Exception):
            pynvml.nvmlShutdown()
    return [v for v in found if len(v) >= 8]  # a short one would rewrite common text


# ---------------------------------------------------------------- CPU selection (§4.6)


@dataclass(frozen=True, slots=True)
class Cpu:
    id: int
    package: int
    core: int
    node: int


@dataclass(frozen=True, slots=True)
class Topology:
    cpus: tuple[Cpu, ...]


@dataclass(frozen=True, slots=True)
class CpuBinding:
    """A host holding a GPU: the prover's CPUs and memory nodes. It binds no verifier, since no
    job that holds a GPU verifies (STANDARD.md §6.4)."""

    prover: tuple[int, ...]
    mems: tuple[int, ...]


def _ranges(text: str) -> list[int]:
    out: list[int] = []
    for part in filter(None, text.strip().split(",")):
        low, _, high = part.partition("-")
        out += range(int(low), int(high or low) + 1)
    return out


def read_topology(root: Path = Path("/")) -> Topology:
    """`/sys/devices/system/cpu/cpuN/topology` and `/sys/devices/system/node/nodeK/cpulist`."""
    node_of: dict[int, int] = {}
    for cpulist in (root / "sys/devices/system/node").glob("node[0-9]*/cpulist"):
        node = int(cpulist.parent.name.removeprefix("node"))
        node_of |= dict.fromkeys(_ranges(cpulist.read_text()), node)
    cpus = []
    for topo in (root / "sys/devices/system/cpu").glob("cpu[0-9]*/topology"):
        cpu_id = int(topo.parent.name.removeprefix("cpu"))
        package = int((topo / "physical_package_id").read_text())
        core = int((topo / "core_id").read_text())
        cpus.append(Cpu(cpu_id, package, core, node_of.get(cpu_id, 0)))
    return Topology(tuple(sorted(cpus, key=lambda c: c.id)))


def usable_topology(host: Host, allowed: Iterable[int] | None = None) -> Topology:
    """§4.6: the host's topology, reduced to the CPUs `allowed`.
    Without `allowed`, a hosted container on the real root keeps the CPUs of this process's
    scheduler affinity (a provider's cpuset), so no CPU outside the container's set is bound; a
    docker host, or a fixture tree, keeps every CPU."""
    topology = read_topology(host.root)
    if allowed is None and host.hosted and host.root == Path("/"):
        allowed = os.sched_getaffinity(0) if hasattr(os, "sched_getaffinity") else None
    if allowed is None:
        return topology
    keep = set(allowed)
    return Topology(tuple(c for c in topology.cpus if c.id in keep))


def _ordered(cpus: Iterable[Cpu]) -> list[int]:
    """One logical CPU per physical core first (lowest id of each core), then SMT siblings."""
    groups: dict[tuple[int, int], list[int]] = {}
    for c in sorted(cpus, key=lambda c: c.id):
        groups.setdefault((c.package, c.core), []).append(c.id)
    cores = sorted(groups.values(), key=min)
    return [g[0] for g in cores] + [cpu for g in cores for cpu in g[1:]]


def select_cpus(topology: Topology, gpu_numa_node: int, n_prover: int) -> CpuBinding:
    """§4.6: CPU and memory selection, a pure function of the topology. `n_prover` is the
    profile's `cpu.logical_cpus_on_gpu_numa_node` and has no default, so no caller binds 24 on a
    profile that asks for fewer. A node with fewer CPUs gives the prover what it has: PC-CPU-NUMA
    records the shortfall and refuses nothing."""
    ordered = _ordered(c for c in topology.cpus if c.node == gpu_numa_node)
    if n_prover and not ordered:
        raise IProofsError(ErrorKind.ENVIRONMENT, f"no CPU on GPU NUMA node {gpu_numa_node}")
    return CpuBinding(tuple(ordered[:n_prover]), (gpu_numa_node,))


def select_verifier_cpus(topology: Topology, n_verifier: int) -> tuple[int, ...]:
    """A host that only verifies, with no GPU and no prover (§6.4): `n_verifier` CPUs, NUMA
    nodes in order and one logical CPU per physical core before SMT siblings."""
    nodes = sorted({c.node for c in topology.cpus})
    ordered = [cpu for n in nodes for cpu in _ordered(c for c in topology.cpus if c.node == n)]
    if len(ordered) < n_verifier:
        raise IProofsError(
            ErrorKind.ENVIRONMENT,
            f"not enough CPUs for the verifier profile: {len(ordered)} < {n_verifier}",
        )
    return tuple(ordered[:n_verifier])


# ---------------------------------------------------------------- profile conformance (§4.6)


@dataclass(frozen=True, slots=True)
class ConformanceFailure:
    check: str  # the check id, PC-*
    message: str

    def line(self) -> str:
        return f"{self.check}: {self.message}"


def _version(text: object) -> tuple[int, ...]:
    """Leading dotted numbers: "6.8.0-45-generic" -> (6, 8, 0); "" -> ()."""
    m = re.match(r"\d+(?:\.\d+)*", str(text or ""))
    return tuple(int(p) for p in m.group(0).split(".")) if m else ()


# PC-GPU-IDLE: the idle baseline of a visible unbound GPU, an assumption until the
# first captures set it (a limit, not a measurement)
IDLE_MIB = 1024
IDLE_UTIL = 5.0


def idle_use(during: Sequence[Mapping[str, Any]], record: Mapping[str, Any]) -> list[str]:
    """PC-GPU-IDLE during a step (`measure.IdleWatch` maxima): a visible unbound GPU that ran a
    compute process, used more than IDLE_MIB above its reading in the machine record taken
    before `info`, or rose above IDLE_UTIL. Each problem is one message."""
    gpu = record.get("gpu")
    if not isinstance(gpu, Mapping):
        gpu = {}
    before = {int(r["index"]): float(r["memory_used_mib_max"])
              for r in gpu.get("unbound_samples") or ()}  # fmt: skip
    out = []
    for row in during:
        i = int(row["index"])
        procs, mib, util = (row["compute_processes_max"], float(row["memory_used_mib_max"]),
                            float(row["util_percent_max"]))  # fmt: skip
        if procs or mib > before.get(i, 0.0) + IDLE_MIB or util > IDLE_UTIL:
            out.append(f"unbound GPU {i} in use during the step: {procs} process(es), "
                       f"{mib:g} MiB, {util:g} % over {row['samples']} reading(s) "
                       "(PC-GPU-IDLE)")  # fmt: skip
    return out


def fewest_on_gpu_nodes(record: Mapping[str, Any], node_of_cpu: Sequence[int]) -> int | None:
    """§4.6 PC-CPU-NUMA: the fewest of `node_of_cpu` (the NUMA node of each CPU this process
    may use) on the node of any bound GPU of the machine record (`numa_nodes` when several are
    bound, else `numa_node`; -1, sysfs's "none", counts no CPU); None when the record names no
    node for a bound GPU."""
    gpu = record.get("gpu")
    if not isinstance(gpu, Mapping):
        return None
    nodes: list[object] = list(gpu.get("numa_nodes") or [gpu.get("numa_node")])
    found = [n for n in nodes if isinstance(n, int) and not isinstance(n, bool)]
    if len(found) != len(nodes):
        return None
    return min(sum(c == n for c in node_of_cpu) for n in found)


def check_profile(  # noqa: PLR0912, PLR0915 (one branch per profile check)
    record: Mapping[str, Any],
    profile: ProverProfile,
    *,
    numa_node_cpus: int | None = None,
    gpu_processes: int | None = None,
) -> list[ConformanceFailure]:
    """The profile conformance check (§4.6). `numa_node_cpus` (the fewest logical CPUs on the
    NUMA node of any bound GPU, from the topology: `fewest_on_gpu_nodes`) and `gpu_processes`
    (NVML) are probes the record does not hold."""
    found: list[ConformanceFailure] = []

    def fail(check: str, message: str) -> None:
        found.append(ConformanceFailure(check, message))

    gpu, cpu, mem = record.get("gpu", {}), record.get("cpu", {}), record.get("memory", {})
    disk, osr, box = record.get("disk", {}), record.get("os", {}), record.get("container", {})
    if profile.gpu is not None:
        spec = profile.gpu
        if gpu.get("model") != spec.model:
            fail(
                "PC-GPU-MODEL",
                f"bound GPU is {gpu.get('model')!r}, the profile needs {spec.model!r}",
            )
        if gpu.get("memory_total_mib", 0) < spec.memory_mib_min:
            fail("PC-GPU-MEM", f"{gpu.get('memory_total_mib')} MiB < {spec.memory_mib_min} MiB")
        if gpu.get("count_visible", 0) < spec.count:
            fail("PC-GPU-COUNT", f"{gpu.get('count_visible')} visible GPUs < {spec.count}")
        bound = gpu.get("bound_indices") or ([gpu["bound_index"]] if "bound_index" in gpu else [])
        # §4.6: a serving profile, and a prover profile of several GPUs, binds every one
        if (profile.kind == "serving" or spec.count > 1) and len(bound) != spec.count:
            fail("PC-GPU-COUNT", f"{len(bound)} bound GPU(s), the {profile.kind} profile binds "
                 f"{spec.count}")  # fmt: skip
        for idle in gpu.get("unbound_samples") or []:  # PC-GPU-IDLE, every profile
            if (idle["compute_processes_max"] or idle["memory_used_mib_max"] > IDLE_MIB
                    or idle["util_percent_max"] > IDLE_UTIL):  # fmt: skip
                use = (
                    f"{idle['compute_processes_max']} process(es), "
                    f"{idle['memory_used_mib_max']} MiB, {idle['util_percent_max']} %"
                )
                fail("PC-GPU-IDLE", f"unbound GPU {idle['index']} is in use: {use}")
        if gpu_processes:
            fail("PC-GPU-BUSY", f"{gpu_processes} compute process(es) hold the bound GPU")
        if gpu.get("driver_version") != profile.driver:
            fail(
                "PC-DRIVER",
                f"driver {gpu.get('driver_version')!r}, the profile pins {profile.driver!r}",
            )
        need = profile.cpu.logical_cpus_on_gpu_numa_node
        if numa_node_cpus is None or numa_node_cpus < need:
            fail("PC-CPU-NUMA", f"{numa_node_cpus} logical CPUs on a bound GPU's NUMA node "
                 f"< {need}")  # fmt: skip
    if cpu.get("logical_cpus", 0) < profile.cpu.logical_cpus_total_min:
        fail(
            "PC-CPU-TOTAL",
            f"{cpu.get('logical_cpus')} logical CPUs < {profile.cpu.logical_cpus_total_min}",
        )
    quota = cpu.get("cgroup_quota_cpus")
    if quota is not None and quota < profile.cpu.logical_cpus_on_gpu_numa_node:
        fail("PC-CPU-QUOTA", f"a CPU quota of {quota} CPUs < the prover's"
             f" {profile.cpu.logical_cpus_on_gpu_numa_node}")  # fmt: skip
    usable = min(mem.get("available_bytes_at_start", 0), mem.get("cgroup_limit_bytes", 2**63))
    if usable < profile.host_memory_gib_min * 1024**3:
        fail("PC-MEM", f"{usable} B available or allowed < {profile.host_memory_gib_min} GiB")
    free_gib = disk.get("free_bytes_at_start", 0) / 1024**3
    if free_gib < profile.disk.free_gib_min or (
        "nvme" in profile.disk.type.lower() and disk.get("type") != "nvme"
    ):
        fail(
            "PC-DISK",
            f"{free_gib:.1f} GiB free on a {disk.get('type')!r} disk; the profile needs"
            f" {profile.disk.free_gib_min} GiB on {profile.disk.type}",
        )
    hosted = isinstance(profile.container_runtime, HostedRuntime)
    shm_min = getattr(profile, "shm_gib_min", None)
    if hosted and shm_min is not None and box.get("shm_bytes", 0) < shm_min * 1024**3:  # PC-SHM
        fail("PC-SHM", f"/dev/shm holds {box.get('shm_bytes')} B < {shm_min} GiB")
    if not hosted and (osr.get("id"), osr.get("version_id")) != (
        profile.os.id,
        profile.os.version_id,
    ):
        fail(
            "PC-OS",
            f"{osr.get('id')} {osr.get('version_id')}, the profile needs"
            f" {profile.os.id} {profile.os.version_id}",
        )
    kernel = _version(record.get("kernel", {}).get("release"))
    if not kernel or kernel < _version(profile.kernel_min):
        fail(
            "PC-KERNEL",
            f"kernel {record.get('kernel', {}).get('release')!r} older than {profile.kernel_min}",
        )
    runtime = profile.container_runtime
    if isinstance(runtime, HostedRuntime):
        if box.get("execution") != "hosted":
            fail("PC-RUNTIME", "the profile needs hosted execution (--hosted)")
        if box.get("cgroup_version") != runtime.cgroup_version:
            fail("PC-CGROUP", f"cgroup v{box.get('cgroup_version')}; the profile needs v2")
        return found
    if box.get("execution") == "hosted":
        fail("PC-RUNTIME", "the profile needs docker on the host, not hosted execution")
    if box.get("cgroup_version") != "2" or box.get("cgroup_driver") != runtime.cgroup_driver:
        fail(
            "PC-CGROUP",
            f"cgroup v{box.get('cgroup_version')} with {box.get('cgroup_driver')!r};"
            f" the profile needs v2 with {runtime.cgroup_driver!r}",
        )
    if _version(box.get("docker_engine")) < _version(runtime.docker_engine_min) or not box.get(
        "docker_engine"
    ):
        fail(
            "PC-RUNTIME",
            f"Docker Engine {box.get('docker_engine')!r} below {runtime.docker_engine_min}",
        )
    toolkit_min = _version(runtime.nvidia_container_toolkit_min)
    if any(toolkit_min) and _version(box.get("nvidia_container_toolkit")) < toolkit_min:
        fail(
            "PC-RUNTIME",
            f"NVIDIA Container Toolkit {box.get('nvidia_container_toolkit')!r}"
            f" below {runtime.nvidia_container_toolkit_min}",
        )
    return found


# ---------------------------------------------------------------- Dockerfile rules (§11.1)


def _instructions(text: str) -> list[tuple[int, str, str]]:
    """(first line number, instruction, arguments), with continuation lines joined."""
    out, buf, start = [], "", 0
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not buf and (not line or line.startswith("#")):
            continue
        start = start or n
        if line.endswith("\\"):
            buf += line[:-1] + " "
            continue
        word, *rest = (buf + line).split(None, 1)  # a tab separates as a space does
        out.append((start, word.upper(), rest[0].strip() if rest else ""))
        buf, start = "", 0
    return out


def dockerfile_problems(dockerfile: str, inputs_lock: str = "") -> list[str]:
    """Rules B1 and B2 for an adapter Dockerfile (§11.1, AGENTS.md hard rule 11), each problem
    as `<line>: B<n> <what>`.

    B1 every FROM names a digest (or an earlier stage); B2 a downloaded input (`ADD` of a URL)
    sits in the stage named `fetch`, carries `--checksum`, and is listed in inputs.lock with
    that digest. B3 (a build with no network after `fetch`) is advice since 2026-12-04, not
    checked."""
    locked = {
        parts[1]: parts[2]
        for line in inputs_lock.splitlines()
        if line.strip() and not line.startswith("#") and len(parts := line.split("\t")) == 3
    }
    problems, stages, stage, fetches = [], set(), "", 0
    for n, word, args in _instructions(dockerfile):
        tokens = args.split()
        flags = list(itertools.takewhile(lambda t: t.startswith("--"), tokens))
        if word == "FROM":
            image = next(t for t in tokens if not t.startswith("--"))
            if not _PINNED_IMAGE.search(image) and image not in stages:
                problems.append(f"{n}: B1 FROM {image} has no digest")
            stage = tokens[-1] if len(tokens) >= 3 and tokens[-2].upper() == "AS" else ""
            stages.add(stage)
            fetches += stage == "fetch"
            if fetches == 2 and stage == "fetch":
                problems.append(f"{n}: B2 a second fetch stage")
        elif word == "COPY":
            source = next((t.split("=", 1)[1] for t in flags if t.startswith("--from=")), None)
            pinned = source is None or source in stages or source.isdigit()
            if not pinned and not _PINNED_IMAGE.search(str(source)):
                problems.append(f"{n}: B1 COPY --from={source} has no digest")
        elif word == "ADD":
            problems += _add_problems(n, args, flags, stage, locked)
    return problems


_PINNED_IMAGE = re.compile(r"@sha256:[0-9a-f]{64}$")
_GIT_AT_COMMIT = re.compile(r"\.git#[0-9a-f]{40}$")  # a git source pinned by its commit (B2)


def _add_problems(
    n: int, args: str, flags: Sequence[str], stage: str, locked: Mapping[str, str]
) -> list[str]:
    """B2 for one ADD: a download sits in the fetch stage, is locked, and its checksum is the
    lock's (a git source pinned by its commit carries none)."""
    problems = []
    checksum = next((t.split("=", 1)[1] for t in flags if t.startswith("--checksum=")), None)
    for src in _add_sources(args, len(flags)):
        if not src.startswith(("http://", "https://", "git@")):
            continue
        if stage != "fetch":
            problems.append(f"{n}: B2 {src} downloaded outside the fetch stage")
        elif locked.get(src) is None:
            problems.append(f"{n}: B2 {src} is not in inputs.lock")
        elif checksum != locked[src] and not _GIT_AT_COMMIT.search(src):
            problems.append(f"{n}: B2 {src} checksum differs from inputs.lock")
    return problems


def _add_sources(args: str, flag_count: int) -> list[str]:
    """The sources of an ADD: every argument after its flags but the last, in shell form or in
    exec form (a JSON array)."""
    rest = args.split(None, flag_count)[-1] if flag_count else args
    if rest.lstrip().startswith("["):
        try:
            form = json.loads(rest)
        except ValueError:
            return rest.split()[:-1]
        if isinstance(form, list):
            return [str(a) for a in form[:-1]]
    return rest.split()[:-1]
