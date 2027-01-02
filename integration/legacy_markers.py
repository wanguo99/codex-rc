"""Additional offline assertions for the historical ownership column, in a pinned test copy."""

from hashlib import sha256

from scripts.build.common import require

FIXTURE = "7f1066a0a58ce9188875bf96350d8e32476127b9b8b841aef94d7964401e6706"
ANCHOR = '    report = json.loads(command(binary, path, "check-socket-owners", *sources))["items"]'
EXTRA = r"""
    # A historical marker can describe the inventory. It cannot add a connection path or a grant.
    if binary:
        reply = subprocess.run([binary,"--check"],env={"HOME":str(root),"PATH":os.defpath},
                               capture_output=True, stdin=subprocess.DEVNULL, timeout=15)
        check(reply.returncode==1 and b"An isolated --data-dir or config_dir is required" in reply.stderr,
              "unexpected default state selection")
        print("PASS F01-002 explicit Rust state")
    baseline = manifest.read_text()
    owner = baseline[baseline.index("[[sockets]]"):]
    other = owner.replace('id="control"','id="secondary"').replace('linux_user="worker"','linux_user="another"').replace('paths=["/fixture/control"]','paths=["/fixture/secondary"]')
    marker = 'local_socket="/fixture/legacy"\n'
    def observe(value, valid):
        manifest.write_text(value)
        output=command(binary, path, "check-socket-owners", *sources, ok=valid)
        if valid:
            check(json.loads(output)["items"]==report, "legacy marker changed inventory assessment")
        check(snapshot()==before,"inspection changed state")
    observe(baseline+marker,True)
    observe(baseline+marker+other,True)
    observe(baseline+marker+other+'local_socket="/fixture/other"\n',False)
    observe(baseline+'local_socket="relative"\n',False)
    observe(baseline+'local_socket="/fixture/../legacy"\n',False)
    manifest.write_text(baseline)
    print("PASS F05-062", "Rust" if binary else "Python", "five historical marker checks")
"""


def extend(path):
    content = path.read_bytes()
    require(sha256(content).hexdigest() == FIXTURE, "Review changed offline inventory test")
    text = content.decode()
    require(text.count(ANCHOR) == 1, "Ambiguous inventory check")
    result = text.replace(ANCHOR, ANCHOR + "\n" + EXTRA)
    compile(result, path.name, "exec")
    path.write_text(result)
