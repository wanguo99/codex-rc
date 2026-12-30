"""001 Firefox diagnostic companion. Observe only local response categories and statuses."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
import d_only as original
from scripts.build.common import digest

ROUTES = (
    "session",
    "project-files",
    "control",
    "operations",
    "targets",
    "environments",
    "pending",
    "interactions",
    "state",
    "read",
    "seen",
    "messages",
    "details",
    "threads",
    "active-threads",
    "preferences",
    "history",
    "goal",
    "status",
    "events",
    "usage",
    "presence",
    "catalog",
    "reading",
    "notifications",
    "devices",
    "limits",
    "plans",
    "plan-tool",
    "history-search",
    "window",
)
LABELS = ["D-upload", "C-upload"]


def project(name):
    code = original.project(name)
    if name != "upload_receipt_pair.mjs":
        return code
    marker = "const m=globalThis.trace={control:0,control401:0,files:0,files401:0,sessions:0};"
    extra = """m.replies=[];page.on('response',r=>{if(r.status()!==401&&r.url()!==url&&r.url()!==api+'auth/session')return; const k=new URL(r.url()).pathname.split('/').at(-1);const method=r.request().method();m.replies.push([['GET','POST'].includes(method)?method:'other',NAMES.includes(k)?k:'other',r.status()])});"""
    require(code.count(marker.encode()) == 1, "Unexpected expiry fixture")
    extra = extra.replace("NAMES", original.json.dumps(ROUTES))
    return code.replace(marker.encode(), (marker + extra).encode())


def inputs(matrix):
    targets, source = bound(original.inputs, project=project)(matrix)
    return targets, dict(**source, expiry=digest(Path(__file__)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    bound(original.run, project=project, inputs=inputs)(a.matrix.absolute(), a.folder.absolute(), LABELS)
