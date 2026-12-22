"""Minimal explicit read-only tool plugin example. It is not auto-loaded.

The host passes a ToolRegistry. Using registry.executor.act keeps the plugin on
the same workspace boundary and approval pipeline as built-in tools. This is a
developer example, not an isolation mechanism for untrusted third-party code.
"""
from __future__ import annotations
from langchain_core.tools import tool

class WordCountPlugin:
    name="example-word-count"
    version="0.1.0"
    permissions=("workspace.read",)
    def register(self,registry):
        @tool
        def count_words(path: str) -> str:
            """Count whitespace-separated words in a workspace text file using Plume's scoped file reader."""
            registry.log("tool count_words · "+path)
            content=registry.execute({"action":"read_file","path":path})
            if not isinstance(content,str):return "Could not read file"
            if content.startswith("操作失败："):
                registry.log(content);return content
            if content.startswith("缓存提示："):
                return "File is unchanged in this task context; use the content already read or request a different line range."
            if content.startswith("["):
                content=content.split("\n",1)[1] if "\n" in content else ""
            result=str(len(content.split()))+" words in "+path
            registry.log(result)
            return result
        registry.register("count_words",count_words)
        return count_words
