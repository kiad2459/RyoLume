from pathlib import Path
import os,uuid,hashlib,xml.etree.ElementTree as ET,importlib.metadata as md
import sys
root=Path(sys.argv[1]).resolve()
version=sys.argv[2]
minor=".".join(version.split(".")[:2])
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from release_version import installer_version,installer_family,installer_registry_key,installer_display_family
family=installer_family(version)
display_family=installer_display_family(version)
registry_key=installer_registry_key(version)
msi_version=installer_version(version)
payload=root/'payload'
deps=payload/'.deps'
assert list(deps.glob('langchain-*.dist-info')), 'dependencies not installed'
# Preserve all metadata and licenses, but exclude generated .pyc and script launchers with host-specific absolute paths.
def acceptable(p):
 r=p.relative_to(payload)
 assert p.resolve().is_relative_to(payload.resolve()),f'outside staging: {p}'
 return not any(x in {'__pycache__','.git'} for x in r.parts) and p.suffix.lower() not in {'.pyc','.pyo'} and not (len(r.parts)>1 and r.parts[:2]==('.deps','bin')) and p.name not in {'direct_url.json'}
dist=sorted(md.distributions(path=[str(deps)]),key=lambda d:(d.metadata.get('Name','').lower()))
assert all(d.metadata.get('Name') and d.version for d in dist)
report=['Bundled third-party dependency inventory','CPython 3.12.16 (x64): runtime/LICENSE.txt','Dependency licenses and copyright notices remain with package metadata; see .deps/<distribution>.dist-info.','']
report.append('Renderer dependencies and bundled licenses: vendor/README.md')
for d in dist:
 name=d.metadata['Name'];license_=d.metadata.get('License-Expression') or d.metadata.get('License') or 'See bundled metadata and license files'
 if len(license_)>100 or '\n' in license_:license_='See bundled metadata and license files'
 report.append(f'{name}=={d.version} | {license_}')
(payload/'bundled-dependencies.txt').write_text('\n'.join(report)+'\n',encoding='utf8')
# Use one component per directory, HKCU key path, non-advertised shortcuts.
ns='http://wixtoolset.org/schemas/v4/wxs'; ui='http://wixtoolset.org/schemas/v4/wxs/ui';ET.register_namespace('',ns);ET.register_namespace('ui',ui)
el=lambda parent,tag,attrs=None:ET.SubElement(parent,f'{{{ns}}}{tag}',attrs or {})
seed=uuid.uuid5(uuid.UUID('6f16383e-a5c7-4c8a-bf71-6cd9c7d55639'),family)
uid=lambda s:'{'+str(uuid.uuid5(seed,s)).upper()+'}'
hid=lambda prefix,s:prefix+hashlib.sha1(s.encode()).hexdigest()[:28]
w=ET.Element(f'{{{ns}}}Wix')
pkg=el(w,'Package',{'Name':'LumeGlide v'+version,'Manufacturer':'纸谢','Version':msi_version,'Language':'2052','Scope':'perUser','InstallerVersion':'500','UpgradeCode':uid(family+"-Upgrade")})
el(pkg,'MediaTemplate',{'EmbedCab':'yes','CompressionLevel':'high'})
el(pkg,'MajorUpgrade',{'Schedule':'afterInstallInitialize','DowngradeErrorMessage':'已安装更新的 LumeGlide。'})
el(pkg,'Icon',{'Id':'AppIcon','SourceFile':str(payload/'assets/branding/ryolume/plume.ico')})
el(pkg,'Icon',{'Id':'DesktopWordmark','SourceFile':str(payload/'assets/branding/ryolume/desktop-wordmark.ico')})
el(pkg,'Property',{'Id':'ARPPRODUCTICON','Value':'AppIcon'})
el(pkg,'Property',{'Id':'ARPURLINFOABOUT','Value':'https://github.com/kiad2459/RyoLume'})
install_prop=el(pkg,'Property',{'Id':'INSTALLFOLDER','Secure':'yes'})
el(install_prop,'RegistrySearch',{'Id':'ReadPreviousInstallFolder','Root':'HKCU','Key':registry_key,'Name':'InstallFolder','Type':'raw','Bitness':'always64'})
for id,name in [('NTMAJOR64','CurrentMajorVersionNumber'),('NTBUILD64','CurrentBuildNumber')]:
 prop=el(pkg,'Property',{'Id':id})
 el(prop,'RegistrySearch',{'Id':'Read'+id,'Root':'HKLM','Key':r'SOFTWARE\Microsoft\Windows NT\CurrentVersion','Name':name,'Type':'raw','Bitness':'always64'})
el(pkg,'Launch',{'Condition':'Installed OR (VersionNT64 AND NTMAJOR64 = "#10" AND NTBUILD64 >= "17763")','Message':'LumeGlide needs Windows 10 1809 or later, 64-bit.'})
ET.SubElement(pkg,f'{{{ui}}}WixUI',{'Id':'WixUI_InstallDir','InstallDirectory':'INSTALLFOLDER'})
el(pkg,'WixVariable',{'Id':'WixUILicenseRtf','Value':str(root/'setup-notice.rtf')})
local=el(pkg,'StandardDirectory',{'Id':'LocalAppDataFolder'})
prog=el(local,'Directory',{'Id':'LocalPrograms','Name':'Programs'})
install=el(prog,'Directory',{'Id':'INSTALLFOLDER','Name':family})
el(install,'Directory',{'Id':'GeneratedWorkspace','Name':'workspace'})
menu=el(pkg,'StandardDirectory',{'Id':'ProgramMenuFolder'})
el(menu,'Directory',{'Id':'RyoMenu','Name':display_family})
el(pkg,'StandardDirectory',{'Id':'DesktopFolder'})
files=sorted((f for f in payload.rglob('*') if f.is_file() and acceptable(f)),key=lambda p:p.as_posix().casefold())
bydir={}
for f in files:bydir.setdefault(f.parent,[]).append(f)
all_dirs={payload}
for d in bydir:
 for x in (d,*d.parents):
  if x==payload:break
  all_dirs.add(x)
nodes={payload:install}
for d in sorted(all_dirs-{payload},key=lambda x:(len(x.relative_to(payload).parts),x.as_posix().casefold())):
 rel=d.relative_to(payload).as_posix();nodes[d]=el(nodes[d.parent],'Directory',{'Id':hid('D',rel),'Name':d.name})
components=[]
ids={}
for d in sorted(bydir,key=lambda x:x.as_posix().casefold()):
 rel=d.relative_to(payload).as_posix();c=hid('C',rel);components.append(c)
 comp=el(nodes[d],'Component',{'Id':c,'Guid':uid('dir:'+rel)})
 for f in sorted(bydir[d],key=lambda p:p.name.casefold()):
  fr=f.relative_to(payload).as_posix();id=hid('F',fr);ids[fr]=id
  el(comp,'File',{'Id':id,'Name':f.name,'Source':str(f)})
 el(comp,'RegistryValue',{'Root':'HKCU','Key':registry_key+r'\Components','Name':c,'Type':'integer','Value':'1','KeyPath':'yes'})
 el(comp,'RemoveFolder',{'Id':hid('R',rel),'Directory':nodes[d].attrib['Id'],'On':'uninstall'})
# Explicitly include a key path for non-advertised per-user shortcuts.
c=el(install,'Component',{'Id':'Shortcuts','Guid':uid('shortcuts-lumeglide')})
native='LumeGlide.exe' in ids
assert native == ('LumeGlide.launcher.cfg' in ids), 'Incomplete native launcher'
for where,id in [('RyoMenu','MenuLaunch'),('DesktopFolder','DesktopLaunch')]:
 attrs={'Id':id,'Directory':where,'Name':display_family,'Target':'[#'+ids['LumeGlide.exe' if native else 'runtime/pythonw.exe']+']','WorkingDirectory':'INSTALLFOLDER','Icon':'DesktopWordmark' if where=='DesktopFolder' else 'AppIcon','Description':'LumeGlide v'+version}
 if not native:attrs['Arguments']='-I -B "[#'+ids['RyoLumeLauncher.pyw']+']"'
 el(c,'Shortcut',attrs)
el(c,'RemoveFolder',{'Id':'RemoveMenu','Directory':'RyoMenu','On':'uninstall'})
el(c,'RemoveFolder',{'Id':'RemoveEmptyWorkspace','Directory':'GeneratedWorkspace','On':'uninstall'})
el(c,'RemoveFolder',{'Id':'RemoveEmptyInstallFolder','Directory':'INSTALLFOLDER','On':'uninstall'})
el(c,'RegistryValue',{'Root':'HKCU','Key':registry_key,'Name':'InstallFolder','Type':'string','Value':'[INSTALLFOLDER]','KeyPath':'yes'})
feat=el(pkg,'Feature',{'Id':'Main','Title':'LumeGlide','Level':'1'})
for id in ['Shortcuts',*components]:el(feat,'ComponentRef',{'Id':id})
ET.indent(w)
ET.ElementTree(w).write(root/'RyoLumeSetup.wxs',encoding='utf-8',xml_declaration=True)
(root/'setup-notice.rtf').write_text(r'{\rtf1\ansi\deff0 {\fonttbl {\f0 Segoe UI;}}\f0\fs23 LumeGlide v'+version+r'\par\par Developer preview. MIT License for original code and documentation; see LICENSE. Bundled third-party license notices are retained. The software is provided without warranty.\par\par Windows 10 1809 or later x64; Microsoft Edge WebView2 Runtime is required. This installer is unsigned. Use only trusted workspaces and model providers; approved tool operations can affect files and may send data to the selected provider.\par\par See FIRST-RUN.txt after installation.}',encoding='ascii')
(root/'package-filelist.txt').write_text('\n'.join(f.relative_to(payload).as_posix() for f in files),encoding='utf8')
print('MSI payload:',len(files),'files',len(components),'components',sum(f.stat().st_size for f in files)//1048576,'MiB;',len(dist),'third-party distributions')
