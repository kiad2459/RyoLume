"""Short-lived official SDK connections. No client roots, sampling or shell."""
import asyncio
import json
import os
import re
import sys
from contextlib import AsyncExitStack
from pathlib import Path


import site
from pathlib import Path
deps = Path(__file__).resolve().parents[0] / ".deps"
if deps.is_dir():
    import sys
    sys.path.insert(0,str(deps))
    site.addsitedir(str(deps))

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


async def exchange(cfg, token, call):
    async with AsyncExitStack() as stack:
        if cfg["transport"] == "stdio":
            params = StdioServerParameters(command=cfg["command"], args=cfg["args"],
                                           cwd=os.getcwd(), env={"PYTHONUTF8":"1"})
            streams = await stack.enter_async_context(stdio_client(params))
        else:
            headers = {"Authorization": "Bearer " + token} if token else {}
            http = await stack.enter_async_context(httpx.AsyncClient(
                headers=headers, follow_redirects=False, trust_env=False, timeout=cfg["timeout"]))
            streams = await stack.enter_async_context(streamable_http_client(cfg["url"], http_client=http))
        session = await stack.enter_async_context(ClientSession(*streams[:2]))
        info = await session.initialize()
        if info.capabilities.tools is None:
            return {"error":"MCP: tools capability not advertised"}
        tools = []
        cursor = None
        for _ in range(12):
            page = await session.list_tools(cursor=cursor)
            for tool in page.tools:
                if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", tool.name):
                    continue
                tools.append(dict(name=tool.name, description=(tool.description or "")[:800],
                                  schema=tool.inputSchema))
            cursor = page.nextCursor
            if not cursor:
                break
        if cursor or len(tools)>64 or len(json.dumps(tools))>100000:
            return {"error":"MCP: discovery limit exceeded"}
        if call is None:
            return {"tools":tools, "protocol":info.protocolVersion}
        if tools != call["tools"]:
            return {"error":"MCP: tool definitions changed. Test and enable again."}
        response = await session.call_tool(call["name"], arguments=call["args"])
        text = "\n".join(c.text for c in response.content if c.type == "text")
        if not text and response.structuredContent is not None:
            text = json.dumps(response.structuredContent, ensure_ascii=False)
        return {"error" if response.isError else "result":text[:8000] or "[No text content]"}


if __name__ == "__main__":
    config, secret, action = json.load(sys.stdin)
    try:
        data = asyncio.run(exchange(config, secret, action))
        encoded = json.dumps(data, ensure_ascii=False)
        if secret and secret in encoded:
            encoded = '{"error":"MCP: credential reflection blocked"}'
        print(encoded)
    except Exception as exc:
        while isinstance(exc, BaseExceptionGroup):
            exc = exc.exceptions[0]
        print(json.dumps({"error":"MCP: " + type(exc).__name__}))

