from pathlib import Path
import os, sys, site, runpy
root = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.path.insert(0, str(root))
site.addsitedir(str(root / '.deps'))
os.environ['PATH'] = str(root / 'runtime') + os.pathsep + os.environ.get('PATH', '')
os.environ['PLUME_DATA_DIR'] = str(Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'RyoLume')
os.chdir(root)
runpy.run_path(str(root / 'bootstrap.pyw'), run_name='__main__')
