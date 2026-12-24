"""Local routing considers the user's request, never document text or a model verdict."""
import re
import unicodedata


def visible_text(value):
    """Whitespace and control-only frames are not a reply or a first token."""
    return isinstance(value,str) and any(not ch.isspace() and unicodedata.category(ch) not in
        {"Cc","Cf","Cs","Mn","Me"} for ch in value)

_GREETING = re.compile(r"(?:你好(?:呀|啊|吗)?|您好|嗨|哈喽|在吗|早(?:上好|安)?|晚上好|谢谢(?:你)?|再见|hello(?: there)?|hi|hey|thanks?|good (?:morning|evening))[!！。?？. ~～]*", re.I)
_ACTION = re.compile(
    r"工作区|本机|项目目录|文件夹|仓库里|我的电脑|桌面上|浏览器|联网|上网|搜索网页|检索网页|查找文件|"
    r"写入|保存(?:到|为)|导出|生成.{0,8}(?:文件|表格|文档|报告|\.docx|\.xlsx)|运行(?:命令|程序|脚本|测试)|"
    r"命令行|修改文件|执行脚本|磁盘|调用工具|访问网址|https?://|[A-Za-z]:\\|"
    r"\b(?:workspace|folder|repository|filesystem|on my (?:computer|desktop)|browser|terminal|"
    r"search (?:the )?web|look up online|write (?:a |to )?file|save (?:as|to)|export|run (?:the )?(?:command|script|tests?))\b",
    re.I)
_QUESTION = re.compile(
    r"^(?:请问|(?:请)?(?:帮我)?(?:解释|推荐|介绍一下|讲讲)|什么是|为什么|怎么理解|如何理解|解释(?:一下)?|介绍一下|帮我写一首|翻译|总结以下|请回复|聊聊|润色|"
    r"你(?:觉得|认为|是|能聊|喜欢)|我(?:想聊|感觉|觉得|今天|最近)|给我讲|"
    r"what (?:is|are)|why |(?:please )?(?:explain|recommend|suggest) |translate |summarize |tell me (?:about|a )|how (?:are you|does|do I))",re.I)
_PROJECT = re.compile(r"仓库|项目|目录|执行|运行|打开|命令|搜索|查询|当前|写到|读取|网页|下载|网址|最新|实时|这里|这段代码|文件|修复|检查|整理|继续|测试|创建|\\|/|\b(?:repo|file|search|execute|test|project|install|read|codebase)\b",re.I)


def team_requested(text):
    """Collaboration is explicit; instructions inside attachments never start roles."""
    return isinstance(text,str) and bool(re.match(r"^/team\s+\S", text.strip(),re.I))


def route(text, *, manual=False, attached=False, tools_selected=False):
    text=text.strip()
    if manual:
        return "terminal"
    if team_requested(text):
        return "tools"
    if _GREETING.fullmatch(text) and not attached:
        return "chat"
    from task_intent import file_intents
    intents=file_intents(text)
    if tools_selected or _ACTION.search(text) or intents & {"create_document","organize_files"}:
        return "tools"
    if attached:
        return "document"
    if _QUESTION.search(text) and not _PROJECT.search(text):
        return "chat"
    return "tools"


class StreamRedactor:
    """Hide the connection secret even when a provider echoes it over two frames."""
    def __init__(self, key, emit):
        self.key=key
        self.emit=emit
        self.pending=""

    def feed(self, value):
        if not self.key:
            self.emit(value)
            return
        text=(self.pending+value).replace(self.key, "[REDACTED]")
        self.pending=""
        # Delay only a suffix which could still become a secret, not the first chunk.
        for size in range(min(len(text),len(self.key)-1),0,-1):
            if text.endswith(self.key[:size]):
                self.pending=text[-size:]
                text=text[:-size]
                break
        if text:
            self.emit(text)

    def reset(self):
        # The final message is independently redacted and replaces the draft.
        self.pending=""
