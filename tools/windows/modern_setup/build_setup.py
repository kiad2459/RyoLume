"""Optional modern first-install front end for the exact already-verified MSI.

Not an update asset replacement. The same embedded MSI performs the transaction.
The wrapper and MSI are both unsigned unless separately signed by a trusted service.
"""
import argparse,hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT))
from release_version import installer_family,installer_registry_key
from version_info import APP_VERSION

def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def build(msi,output,expected):
    msi=msi.resolve(strict=True);output=output.resolve();assert msi.suffix.casefold()=='.msi' and expected==digest(msi)
    assert len(expected)==64 and not output.exists() and not output.is_relative_to(ROOT)
    assert output.suffix.casefold()=='.exe'
    compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    assert compiler.is_file(), 'Windows .NET Framework C# compiler unavailable'
    out=output.parent;out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lumeglide-setup-build-') as td:
        source=Path(td)/'Build.cs'
        constants={'Version':APP_VERSION,'Sha':expected,'RegistryKey':installer_registry_key(APP_VERSION),'Family':installer_family(APP_VERSION)}
        source.write_text('namespace LumeGlideSetup { static class Build {'+''.join('internal const string '+k+'='+json.dumps(v,ensure_ascii=False)+';' for k,v in constants.items())+'}}',encoding='utf-8-sig')
        subprocess.run([str(compiler),'/nologo','/target:winexe','/platform:x64','/optimize+','/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll','/win32icon:'+str(ROOT/'assets/branding/ryolume/desktop-wordmark.ico'),'/resource:'+str(msi)+',LumeGlide.Payload','/resource:'+str(ROOT/'assets/branding/ryolume/wordmark-startrack.svg')+',LumeGlide.Wordmark','/out:'+str(output),str(HERE/'SetupWizard.cs'),str(HERE/'InstallerVisuals.cs'),str(source)],check=True,timeout=120)
    return {'version':APP_VERSION,'msi_sha256':expected,'setup_sha256':digest(output),'bytes':output.stat().st_size,'authenticode':'NOT_SIGNED'}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--msi',type=Path,required=True);p.add_argument('--sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.msi,a.output,a.sha256.lower()),indent=2))
