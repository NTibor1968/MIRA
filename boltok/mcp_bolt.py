"""Általános MCP-alapú bolt (pl. Kifli). Minden hívás külön MCP-munkamenetet nyit."""
import asyncio
import json
from contextlib import asynccontextmanager

from mcp import ClientSession

from .alap import Bolt, tiltott


class McpBolt(Bolt):
    def __init__(self, kod: str, nev: str, url: str, fejlecek: dict[str, str], leiras: str = ""):
        """fejlecek: HTTP-fejléc neve -> a Secrets-szekció kulcsa, pl. {"rhl-email": "email"}."""
        self.kod, self.nev, self.url, self._fejlecek, self.leiras = kod, nev, url, fejlecek, leiras

    def _headers(self) -> dict:
        b = self.beallitas
        return {fejlec: b[kulcs] for fejlec, kulcs in self._fejlecek.items()}

    @asynccontextmanager
    async def _session(self):
        """MCP-munkamenet – az mcp csomag 1.x és 2.x változatával is működik."""
        import mcp.client.streamable_http as sh

        headers = self._headers()
        if hasattr(sh, "streamablehttp_client"):  # mcp 1.x
            async with sh.streamablehttp_client(self.url, headers=headers) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
                    yield session
        else:  # mcp 2.x
            async with sh.create_mcp_http_client(headers=headers) as http_client:
                async with sh.streamable_http_client(self.url, http_client=http_client) as streams:
                    async with ClientSession(streams[0], streams[1]) as session:
                        await session.initialize()
                        yield session

    async def _eszkozok(self):
        async with self._session() as s:
            res = await s.list_tools()
            out = []
            for t in res.tools:
                schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {"type": "object"}
                out.append({"name": t.name, "description": t.description or "", "input_schema": schema})
            return out

    async def _hiv(self, nev: str, args: dict):
        async with self._session() as s:
            res = await s.call_tool(nev, args)
            hiba = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
            parts = []
            for c in res.content or []:
                if getattr(c, "type", "") == "text":
                    parts.append(c.text)
                else:
                    parts.append(json.dumps(c.model_dump(), ensure_ascii=False, default=str))
            structured = getattr(res, "structuredContent", None) or getattr(res, "structured_content", None)
            if not parts and structured:
                parts.append(json.dumps(structured, ensure_ascii=False, default=str))
            return hiba, "\n".join(parts)

    def eszkozok(self) -> list[dict]:
        return asyncio.run(self._eszkozok())

    def hiv(self, nev: str, args: dict) -> tuple[bool, str]:
        if tiltott(nev):
            return True, f"A(z) '{nev}' eszköz tiltott: rendelést csak Zsuzsa véglegesíthet a bolt saját felületén."
        return asyncio.run(self._hiv(nev, args or {}))
