"""No-console launcher for RyoLume. Legacy UI is still available."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/".deps"))
sys.path.insert(0,str(ROOT/".ui-deps"))
if __name__=="__main__":
    try:
        (ROOT/"workspace").mkdir(exist_ok=True)
        if "--legacy" in sys.argv:
            from app import App
            app=App()
            if "--self-check" in sys.argv:app.withdraw();app.update_idletasks();app.destroy()
            else:app.mainloop()
        else:
            from desktop_shell import main
            main("--self-check" in sys.argv)
    except Exception as exc:
        if "--self-check" not in sys.argv:
            try:
                import tkinter as tk
                from tkinter import messagebox
                root=tk.Tk();root.withdraw()
                messagebox.showerror("LumeGlide 启动失败",str(exc)+"\n可使用 Launch.cmd 打开旧界面进行排错。")
                root.destroy()
            except Exception:pass
        sys.exit(1)
