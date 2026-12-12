"""Use the optional official MCP Python client with a local stdio process."""
import asyncio
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import mdoctor
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run():
    with TemporaryDirectory() as root:
        target = Path(root) / "cv.dat"
        original = (Path(mdoctor.__file__).parent / "example/cv.dat").read_bytes()
        target.write_bytes(original)
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "mdoctor.agent_server",
                "--table",
                str(target),
                "--interval",
                "1",
                "--field",
                "q",
                "--a",
                "-2",
                "-0.5",
                "--b",
                "0.5",
                "2",
                "--reference",
                "label",
                "--max-jump",
                "1",
            ],
            env={
                "PYTHONPATH": str(Path(mdoctor.__file__).parents[1])
                + os.pathsep
                + str(Path(sys.modules["mcp"].__file__).parents[1]),
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "TMPDIR": root,
            },
        )
        async with stdio_client(params) as (reader, writer), ClientSession(
            reader, writer
        ) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == {"observe", "next_checks", "select_check"}
            assert all(t.annotations.readOnlyHint for t in tools)

            async def call(name, args=None):
                r = await client.call_tool(name, args or {})
                assert not r.isError
                return r.structuredContent or json.loads(r.content[0].text)

            snapshot = await call("observe")
            assert "path_id" not in snapshot and str(target) not in json.dumps(snapshot)
            assert snapshot["cv"]["support"]["round_trips"] == 1
            menu = await call(
                "next_checks",
                dict(
                    snapshot_sha256=snapshot["report_sha256"], goal="Are there committed returns?"
                ),
            )
            index = next(
                i for i, c in enumerate(menu["choices"]) if c["action"] == "review_support"
            )
            pick = dict(menu_sha256=menu["menu_sha256"], index=index)
            checked = await call("select_check", pick)
            assert checked["selected"]["value"] == 1
            assert (await call("select_check", dict(pick, index=None)))["abstained"]
            assert target.read_bytes() == original
            with target.open("ab") as out:
                out.write(b"8 0 2\n9 0.")
            newer = await call("observe")
            assert newer["progress"] == "advanced" and newer["partial_bytes"] == 4
            assert (await client.call_tool("select_check", pick)).isError
            assert target.read_bytes() == original + b"8 0 2\n9 0."
            print(
                json.dumps(
                    dict(
                        tools=[t.name for t in tools],
                        status="passed",
                        rows=snapshot["rows"],
                        selected=checked["selected"]["action"],
                        abstention=True,
                        appended_progress=newer["progress"],
                        ignored_bytes=newer["partial_bytes"],
                        stale_rejected=True,
                    ),
                    indent=2,
                )
            )


if __name__ == "__main__":
    asyncio.run(run())
