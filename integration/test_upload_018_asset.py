"""Publish only a public candidate path digest and a fixed network category."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import upload_018_asset as asset


class AssetObservation(unittest.TestCase):
    def test_url_query_and_message_are_never_recorded(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "events"
            js = (
                "import { writeFileSync } from 'node:fs'\nimport { EventEmitter } from 'node:events'\n"
                + asset.ASSETS
                + "\nconst CODES = "
                + json.dumps(asset.CODES)
                + "\n"
                + """
const start = performance.now()
const page = new EventEmitter()
watchAssets(page, 'https://test.invalid', 1)
const url = 'https://test.invalid/assets/public.js?private'
page.emit('requestfailed', {url:()=>url, failure:()=>({errorText:'net::ERR_FAILED'})})
page.emit('console', {type:()=> 'error', location:()=>({url}), text:()=> 'private'})
"""
            )
            subprocess.run(
                ["node", "--input-type=module"],
                input=js.encode(),
                env=os.environ | {"RC_TRACE_PATH": str(path)},
                check=True,
            )
            data = json.loads(path.with_suffix(".assets").read_bytes())
            digest = sha256(b"/assets/public.js").hexdigest()
            self.assertEqual(
                [x[2:] for x in data], [["failed", digest, "ERR_FAILED"], ["console", digest, "other"]]
            )
