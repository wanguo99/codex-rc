import asyncio
import base64
import unittest
from pathlib import PurePosixPath, PureWindowsPath
from types import SimpleNamespace

from codex_rc.domain import StaleScope
from codex_rc.goal_files import (
    DIRECT_LIMIT,
    FILE_LIMIT,
    GoalFileError,
    is_reference,
    parse_reference,
    read_goal_file,
    supports_attachments,
    write_goal_file,
)
from codex_rc.rpc import RpcError

HOME = "/synthetic/.codex"
WINDOWS_HOME = r"C:\Test User\.codex"
KEY = "abc01234-1234-4567-babc-0123456789ab"
TEXT = "目标😀" * 1500


class GoalFileRpc:
    """In-memory App Server FS. The attachments directory does not exist initially."""

    def __init__(self, home=HOME):
        self.codex_home = home
        self.path = PurePosixPath if home.startswith("/") else PureWindowsPath
        self.calls = []
        self.files = {}
        self.directories = {home, *map(str, self.path(home).parents)}
        self.responses = {}
        self.metadata = {}
        self.links = set()

    async def call(self, method, params, *, before_send):
        before_send()
        self.calls.append((method, params))
        if method in self.responses:
            result = self.responses[method]
            if isinstance(result, Exception):
                raise result
            return result
        return self.respond(method, params)

    def respond(self, method, params):
        path = params["path"]
        if method == "fs/writeFile":
            assert str(self.path(path).parent) in self.directories
            assert path not in self.files and path not in self.links
            self.files[path] = base64.b64decode(params["dataBase64"], validate=True)
            return {}
        assert params == {"path": path}
        if method == "fs/createUniqueDirectory":
            if path in self.directories:
                path += "-2"
            self.directories.update(map(str, self.path(path).parents))
            self.directories.add(path)
            return {"path": path, "subdirectoriesCreated": True}
        if method == "fs/getMetadata":
            if path in self.metadata:
                return self.metadata[path]
            return {
                "isDirectory": path in self.directories,
                "isFile": path in self.files,
                "isSymlink": path in self.links,
                "sizeBytes": len(self.files[path]) if path in self.files else None,
            }
        if method == "fs/readDirectory":
            assert path in self.directories
            return {
                "entries": [
                    {"fileName": self.path(entry).name}
                    for entry in self.links | set(self.files)
                    if str(self.path(entry).parent) == path
                ]
            }
        if method == "fs/readFile":
            return {"dataBase64": base64.b64encode(self.files[path]).decode()}
        raise AssertionError(method)


class GoalFiles(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rpc = GoalFileRpc()
        self.file = f"{HOME}/attachments/{KEY}/goal-objective.md"
        self.reference = f"Read the Codex goal objective file at {self.file} before continuing."
        self.checks = 0

    def check(self):
        self.checks += 1

    async def write(self, text=TEXT):
        return await write_goal_file(self.rpc, KEY, text, before_send=self.check)

    async def read(self):
        return await read_goal_file(self.rpc, KEY, before_send=self.check)

    def test_rejects_unsafe_or_missing_native_homes(self):
        self.assertFalse(supports_attachments(SimpleNamespace()))
        for raw in (
            None,
            1,
            "",
            "/",
            "//example/home",
            "./.codex",
            "/a//b",
            "/a/../b",
            "/a/./b",
            "/a/",
            "/a\0b",
            "/a\nb",
            "/x\ud800",
            "/x\\y",
            "/" + "a" * DIRECT_LIMIT,
            "C:\\",
            "C:relative",
            r"\\host\share\.codex",
            r"\\?\C:\test",
            r"C:\home\..",
            r"C:\home\CON",
            r"C:\home\nul.txt",
            r"C:\COM¹",
            r"C:\dir.",
            r"C:\a:b",
            r"C:\*.txt",
        ):
            with self.subTest(raw=raw):
                rpc = SimpleNamespace(codex_home=raw)
                self.assertFalse(supports_attachments(rpc))
                self.assertIsNone(parse_reference(rpc, self.reference))

    async def test_strict_reference_and_key_never_open_an_arbitrary_path(self):
        self.assertTrue(is_reference(self.reference))
        self.assertTrue(is_reference(self.reference.replace(self.file, "unverified")))
        self.assertFalse(is_reference(self.file))
        self.assertFalse(is_reference(None))
        self.assertFalse(is_reference(self.reference + " suffix"))
        for value in (
            None,
            self.reference + "\n",
            " " + self.reference,
            self.file,
            self.reference.replace(HOME, "/other/.codex"),
            self.reference.replace("attachments", "attachments/../attachments"),
            self.reference.replace("goal-objective.md", "approved-plan.md"),
        ):
            self.assertIsNone(parse_reference(self.rpc, value))
        for key in (
            "",
            KEY.upper(),
            KEY.replace("-", ""),
            KEY.replace("4567", "1567"),
            KEY.replace("babc", "4abc"),
            "../" + KEY,
            KEY + "-2",
        ):
            self.assertIsNone(parse_reference(self.rpc, self.reference.replace(KEY, key)))
            with self.assertRaises(GoalFileError):
                await write_goal_file(self.rpc, key, TEXT, before_send=self.check)
            with self.assertRaises(GoalFileError):
                await read_goal_file(self.rpc, key, before_send=self.check)
        self.assertEqual(self.rpc.calls, [])

    async def test_official_template_round_trip_and_per_rpc_authorization(self):
        for home, filename, text in (
            (HOME, self.file, "😀" * FILE_LIMIT),
            (WINDOWS_HOME, rf"{WINDOWS_HOME}\attachments\{KEY}\goal-objective.md", "中" * (DIRECT_LIMIT + 1)),
        ):
            self.rpc = GoalFileRpc(home)
            self.checks = 0
            self.assertTrue(supports_attachments(self.rpc))
            reference = await self.write(text)
            self.assertEqual(
                reference, f"Read the Codex goal objective file at {filename} before continuing."
            )
            self.assertEqual(parse_reference(self.rpc, reference), KEY)
            self.assertEqual(self.rpc.files, {filename: text.encode()})
            self.assertEqual(self.rpc.calls[0][0], "fs/createUniqueDirectory")
            self.assertEqual(self.rpc.calls[-1][0], "fs/readFile")
            self.assertEqual(await self.read(), text)
            self.assertEqual(self.checks, len(self.rpc.calls))

    async def test_invalid_text_never_creates_a_directory(self):
        for text in (
            "a" * DIRECT_LIMIT,
            "a" * (FILE_LIMIT + 1),
            " " * FILE_LIMIT,
            TEXT + "\ud800",
            TEXT + "\0",
        ):
            with self.assertRaises(GoalFileError):
                await self.write(text)
        self.assertEqual(self.rpc.calls, [])

    async def test_collision_nonempty_or_unverified_directory_never_writes_or_removes(self):
        directory = str(PurePosixPath(self.file).parent)
        for responses in (
            {"fs/createUniqueDirectory": {"path": directory, "subdirectoriesCreated": False}},
            {"fs/createUniqueDirectory": {"path": "/elsewhere", "subdirectoriesCreated": True}},
            {"fs/createUniqueDirectory": RpcError(-32601, self.file)},
            {"fs/readDirectory": {"entries": [{"fileName": "goal-objective.md"}]}},
            {"fs/readDirectory": {}},
            {},
        ):
            self.rpc = GoalFileRpc()
            self.rpc.responses = responses
            if not responses:
                self.rpc.directories.add(directory)
            with self.assertRaises(GoalFileError) as exc:
                await self.write()
            self.assertNotIn(HOME, str(exc.exception))
            self.assertFalse(self.rpc.files)

    async def test_links_at_any_depth_fail_closed(self):
        for path in ("/synthetic", HOME, HOME + "/attachments", HOME + "/attachments/" + KEY, self.file):
            self.rpc = GoalFileRpc()
            self.rpc.links.add(path)
            with self.assertRaises(GoalFileError):
                await self.write()
            self.assertFalse(self.rpc.files)
            self.rpc.files[self.file] = TEXT.encode()
            with self.assertRaises(GoalFileError):
                await self.read()
            self.assertNotIn("fs/readFile", [name for name, _ in self.rpc.calls])

    async def test_rpc_errors_and_malformed_responses_do_not_retry_or_leak(self):
        for method, response in (
            ("fs/createUniqueDirectory", None),
            ("fs/getMetadata", {"isDirectory": True, "isFile": False}),
            ("fs/getMetadata", {"isDirectory": 1, "isFile": False, "isSymlink": False}),
            ("fs/writeFile", TimeoutError(self.file)),
            ("fs/writeFile", {"unexpected": TEXT}),
            ("fs/readFile", RpcError(-32000, TEXT)),
            ("fs/readFile", ConnectionResetError(self.file)),
        ):
            self.rpc = GoalFileRpc()
            self.rpc.responses[method] = response
            with self.assertRaises(GoalFileError) as exc:
                await self.write()
            self.assertEqual(str(exc.exception), "")
            self.assertEqual([name for name, _ in self.rpc.calls].count(method), 1)
            self.assertEqual(self.rpc.calls[-1][0], method)

    async def test_missing_invalid_or_excessive_file_size_prevents_read(self):
        await self.write()
        self.rpc.calls.clear()
        for size in (None, True, -1, 0, "123", 1.0, FILE_LIMIT * 4 + 1):
            info = {"isDirectory": False, "isFile": True, "isSymlink": False}
            if size is not None:
                info["sizeBytes"] = size
            self.rpc.metadata[self.file] = info
            with self.assertRaises(GoalFileError):
                await self.read()
        self.assertNotIn("fs/readFile", [name for name, _ in self.rpc.calls])

    async def test_strict_base64_utf8_content_and_readback(self):
        self.rpc.responses["fs/readFile"] = {
            "dataBase64": base64.b64encode(b"x" * len(TEXT.encode())).decode()
        }
        with self.assertRaises(GoalFileError):
            await self.write()
        self.rpc.files[self.file] = b"a"
        for value in (None, "!!!!", "YWJj", "YR==", "YQ==\n", "/w==", "AA==", "IA=="):
            self.rpc.responses["fs/readFile"] = {"dataBase64": value}
            with self.assertRaises(GoalFileError):
                await self.read()
        self.rpc.responses.clear()
        self.rpc.files[self.file] = b"a" * (FILE_LIMIT + 1)
        with self.assertRaises(GoalFileError):
            await self.read()

    async def test_cancellation_authorization_and_scope_changes_abort_before_write(self):
        for error in (asyncio.CancelledError(), StaleScope(), PermissionError(), TimeoutError()):
            self.rpc = GoalFileRpc()

            def stop():
                if self.rpc.calls and self.rpc.calls[-1][0] == "fs/readDirectory":
                    raise error

            with self.assertRaises(type(error)) as exc:
                await write_goal_file(self.rpc, KEY, TEXT, before_send=stop)
            self.assertIs(exc.exception, error)
            self.assertFalse(self.rpc.files)

        def move():
            self.rpc.codex_home = "/other/.codex"

        with self.assertRaises(GoalFileError):
            await read_goal_file(self.rpc, KEY, before_send=move)
