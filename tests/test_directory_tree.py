"""Directory picker boundaries with synthetic SFTP listings and native responses."""

from unittest.mock import AsyncMock
from uuid import uuid4

import asyncssh

from codex_rc.central.directory_tree import PAGE_SIZE
from central_catalog_fixture import CatalogFixture


class DirectoryListing:
    def __init__(self, home, directories):
        self.home = home
        self.directories = directories
        self.visits = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def realpath(self, path):
        return self.home if path == "." else path

    async def lstat(self, path):
        return asyncssh.SFTPAttrs(type=asyncssh.FILEXFER_TYPE_DIRECTORY)

    async def scandir(self, path):
        self.visits.append(path)
        if path not in self.directories:
            raise asyncssh.SFTPPermissionDenied("private fixture error")
        for name in self.directories[path]:
            yield asyncssh.SFTPName(filename=name, attrs=await self.lstat(path))


class DirectoryTreeTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.entry = self.runtime.active[self.ids[0]]
        self.base = f"/api/v2/targets/{self.ids[0]}"
        self.path = self.base + "/directory-tree"
        self.epoch = self.entry.manager.epoch
        self.wire = self.wires["alpha"]

    async def browse(self, directory=None, cursor=None):
        response = await self.a.post(
            self.path, json=dict(connectionEpoch=self.epoch, directory=directory, cursor=cursor)
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_scoped_pagination_rejects_mixed_snapshots_and_cross_target_navigation(self):
        root = "/projects"
        names = [f"Project {n:03d}" for n in range(PAGE_SIZE + 1)]
        listing = DirectoryListing(root, {root: names[::-1], "/": ["projects"]})
        self.wire.open_project_sftp = AsyncMock(return_value=listing)
        first = await self.browse()
        self.assertEqual([node["name"] for node in first["items"]], names[:-1])
        self.assertEqual([node["name"] for node in first["breadcrumbs"]], ["/", "projects"])
        cursor = first["nextCursor"]
        last = await self.browse(cursor=cursor)
        self.assertEqual([node["name"] for node in last["items"]], names[-1:])
        self.assertIsNone(last["nextCursor"])
        self.assertEqual(first["selectionToken"], last["selectionToken"])
        root_token = first["breadcrumbs"][0]["token"]
        payload = {"connectionEpoch": self.epoch, "directory": root_token}
        self.assertEqual((await self.b.post(self.path, json=payload)).status_code, 404)
        self.assertEqual((await self.a.post(self.path, json={**payload, "cursor": cursor})).status_code, 409)
        listing.directories[root].append("another")
        stale = await self.a.post(self.path, json={"connectionEpoch": self.epoch, "cursor": cursor})
        self.assertEqual(stale.status_code, 409)
        second = self.ids[1]
        self.wires["beta"].open_project_sftp = AsyncMock(return_value=listing)
        payload["connectionEpoch"] = self.runtime.active[second].manager.epoch
        wrong = await self.a.post(f"/api/v2/targets/{second}/directory-tree", json=payload)
        self.assertEqual(wrong.status_code, 409)
        self.wires["beta"].open_project_sftp.assert_not_called()
        self.assertFalse(any(method in {"fs/getMetadata", "thread/start"} for method, _ in self.wire.calls))

    async def test_unavailable_paths_and_restricted_scope(self):
        payload = {"connectionEpoch": self.epoch}
        unavailable = await self.a.post(self.path, json=payload)
        self.assertEqual(unavailable.status_code, 409)
        self.assertIn("SFTP", unavailable.text)
        listing = DirectoryListing("/projects", {"/projects": ["private"]})
        self.wire.open_project_sftp = AsyncMock(return_value=listing)
        page = await self.browse()
        for token in (page["selectionToken"], page["items"][0]["token"] + "/other", "/projects"):
            response = await self.a.post(self.path, json={**payload, "directory": token})
            self.assertEqual(response.status_code, 409)
        self.assertEqual(listing.visits, ["/projects"])
        forbidden = await self.a.post(self.path, json={**payload, "directory": page["items"][0]["token"]})
        self.assertEqual(forbidden.status_code, 409)
        self.assertNotIn("private fixture error", forbidden.text)
        self.entry.manager.allowlist = frozenset({"allowed"})
        response = await self.a.post(self.path, json=payload)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(listing.visits, ["/projects", "/projects/private"])

    async def test_windows_drive_navigation_uses_native_cwd_and_rechecks_metadata(self):
        self.entry.windows = True
        listing = DirectoryListing(
            r"C:\Users\fixture",
            {
                "/C:/Users/fixture": ["..", ".", "AUX", "bad.", "bad:name", "a/b", "a\\b", "项目"],
                "/": ["D:", "C:", "network", "bad:"],
                "/D:/": ["project space"],
                "/D:/project space": [],
            },
        )
        self.wire.open_project_sftp = AsyncMock(return_value=listing)
        home = await self.browse()
        self.assertEqual(home["cwd"], listing.home)
        self.assertEqual([node["name"] for node in home["items"]], ["项目"])
        self.assertEqual(
            [node["name"] for node in home["breadcrumbs"]], ["此电脑", "C:\\", "Users", "fixture"]
        )
        drives = await self.browse(home["breadcrumbs"][0]["token"])
        self.assertIsNone(drives["selectionToken"])
        self.assertEqual([node["name"] for node in drives["items"]], ["C:\\", "D:\\"])
        drive = await self.browse(drives["items"][1]["token"])
        self.assertIsNone(drive["selectionToken"])
        selected = await self.browse(drive["items"][0]["token"])
        self.assertEqual(selected["cwd"], r"D:\project space")
        self.wire.cwd = selected["cwd"]
        self.wire.fail_catalog = True

        async def create():
            response = await self.a.post(
                self.base + "/threads",
                json={
                    "operationId": str(uuid4()),
                    "connectionEpoch": self.epoch,
                    "directoryToken": selected["selectionToken"],
                    "cwd": selected["cwd"],
                },
            )
            return response.json()["state"]

        self.wire.directory_info["isSymlink"] = True
        self.assertEqual(await create(), "rejected")
        self.assertFalse(any(method == "thread/start" for method, _ in self.wire.calls))
        self.wire.directory_info["isSymlink"] = False
        self.assertEqual(await create(), "confirmed")
        self.assertEqual(
            [params for method, params in self.wire.calls if method == "thread/start"],
            [{"cwd": r"D:\project space"}],
        )
