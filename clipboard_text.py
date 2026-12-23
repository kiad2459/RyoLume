"""Local text clipboard bridge; reads only on the explicit Paste menu action."""
MAX_CLIPBOARD_CHARS=1_000_000
class WindowsClipboard:
    def __init__(self,window):self.window=window
    def _invoke(self,fn):
        from System import Action
        from System.Windows.Forms import Clipboard
        result={}
        def action():
            try:result["value"]=fn(Clipboard)
            except Exception:result["error"]="Clipboard busy or unavailable"
        native=self.window.native
        if native.InvokeRequired:native.Invoke(Action(action))
        else:action()
        if "error" in result:raise RuntimeError(result["error"])
        return result.get("value")
    def read(self):
        value=self._invoke(lambda c:c.GetText() if c.ContainsText() else "")
        if not isinstance(value,str):value=str(value or "")
        if len(value)>MAX_CLIPBOARD_CHARS:raise ValueError("Clipboard text exceeds local limit")
        return value
    def write(self,text):
        if not isinstance(text,str) or not text or len(text)>MAX_CLIPBOARD_CHARS:raise ValueError("Invalid clipboard text")
        self._invoke(lambda c:c.SetText(text))
        return True
