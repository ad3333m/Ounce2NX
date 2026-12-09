"""Builds the Switch 1 form of NVN2 mesh shaders (tools/shaders/o2n_mesh.py) from their translation.

usage: o2n_meshbuild.py <uam> <jobs.json> <glsl dir> <out dir>

jobs.json: the translator jobs of the mesh and task shaders (o2n_mesh.job and task_job, with
"ctl" and "area": the control section and code area files). <glsl dir>: the translator's
<key>.glsl and <key>.json. Writes into <out dir>: dksh/<key>.dksh (the wrapped compute shader)
and, for a mesh shader, dksh/<vs key>.dksh (its pass-through vertex shader), meta/<key>.json and
meta/<vs key>.json for tools/host/o2n_shpack.py, glsl/ the sources compiled, and failed.txt. The
pack entry of the compute shader is marked as a mesh or task shader's (o2n_shpack.py: "mesh",
"task").
"""
import concurrent.futures as cf
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import o2n_mesh as om  # noqa: E402


def compile_one(uam, out, name, text, stage):
    g = os.path.join(out, "glsl", name + ".glsl")
    open(g, "w").write(text)
    r = subprocess.run([uam, "-s", stage, "-o", os.path.join(out, "dksh", name + ".dksh"), g],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError("uam (%s): %s" % (stage, (r.stdout + r.stderr).strip().replace("\n", " | ")[:400]))


def build(uam, gdir, out, j):
    """One job's shaders, written and compiled; a ValueError or OSError says why not."""
    k = j["key"]
    ctl = open(j["ctl"], "rb").read()
    area = open(j["area"], "rb").read()
    task = j.get("stage") == "ts"
    i, why = (om.task_info if task else om.mesh_info)(ctl, area)
    if why:
        raise ValueError(why)
    src = open(os.path.join(gdir, k + ".glsl")).read()
    meta = json.load(open(os.path.join(gdir, k + ".json")))
    own = om.SB_TPAY if task or i["task"] else om.SB_PARAM
    if any(b.get("binding", 0) >= own for b in meta.get("sbufs", [])):
        raise ValueError("a storage buffer of the game's at binding %d or above" % own)
    if task:
        compile_one(uam, out, k, om.wrap_task(src, i), "comp")
        meta["stage"] = "cs"
        meta["task"] = True
        json.dump(meta, open(os.path.join(out, "meta", k + ".json"), "w"))
        return
    vk = om.vs_key(k)
    compile_one(uam, out, k, om.wrap_compute(src, i), "comp")
    compile_one(uam, out, vk, om.vertex_shader(i), "vert")
    meta["stage"] = "cs"  # its storage buffer table is compute's (the translator's c0_ssbo)
    meta["mesh"] = True
    meta["mesh_words"] = om.words_of(i)
    json.dump(meta, open(os.path.join(out, "meta", k + ".json"), "w"))
    json.dump({"key": vk, "stage": "vs", "cbufs": [], "sbufs": [], "textures": [], "images": []},
              open(os.path.join(out, "meta", vk + ".json"), "w"))


def main():
    uam, jobs_path, gdir, out = sys.argv[1:5]
    for d in ("dksh", "meta", "glsl"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    jobs = json.load(open(jobs_path))
    ok, failed = 0, []
    # uam runs as its own process: one a CPU at a time.
    with cf.ThreadPoolExecutor(os.cpu_count() or 4) as ex:
        futs = [(j["key"], ex.submit(build, uam, gdir, out, j)) for j in jobs]
        for k, f in futs:
            try:
                f.result()
                ok += 1
            except (OSError, ValueError) as e:
                failed.append("%s\t%s" % (k, e))
    open(os.path.join(out, "failed.txt"), "w").write("".join(f + "\n" for f in failed))
    print("mesh and task shaders built: %d ok, %d failed" % (ok, len(failed)))
    for f in failed[:20]:
        print("FAIL", f)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
