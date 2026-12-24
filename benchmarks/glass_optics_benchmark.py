"""Run an isolated synthetic optical shader in real WebView2. No capture, API key, or user profile."""
import json, os, sys, time
from pathlib import Path
import webview
root=Path(__file__).resolve().parent
out=Path(sys.argv[1]).resolve()
window=webview.create_window("RyoLume · optical benchmark (synthetic)",html=(root/"glass_optics.html").read_text(encoding="utf8"),width=1120,height=760,frameless=True,easy_drag=False)
def run():
    result={"status":"FAIL","reason":"timeout"}
    try:
        window.events.loaded.wait(15)
        for _ in range(240):
            value=window.evaluate_js("window.__glassResult||null")
            if value:
                result=value
                break
            time.sleep(.1)
    except Exception as e: result={"status":"FAIL","error":str(e)[:300]}
    finally:
        print(json.dumps(result,ensure_ascii=True),flush=True)
        out.write_text(json.dumps(result,indent=2),encoding="utf8")
        window.destroy()
webview.start(run,gui="edgechromium",debug=False,private_mode=True)
