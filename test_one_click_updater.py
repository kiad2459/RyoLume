import io, hashlib, tempfile, unittest, zipfile, subprocess, os, json
from pathlib import Path
from release_updates import UpdateService, fixture_channels, choose_release, PAGE
from update_install import portable_root, extract_portable, build_portable_request, sha

class OneClickUpdaterTests(unittest.TestCase):
    def fixture(self):
        releases=fixture_channels()
        for release in releases:
            version=release['tag_name'][1:]
            name=f'RyoLume-v{version}-Windows-x64-portable.zip'
            release['assets'].append({'name':name,'state':'uploaded','size':4,'digest':'sha256:'+hashlib.sha256(b'test').hexdigest(),'browser_download_url':PAGE+'/download/'+release['tag_name']+'/'+name})
        return releases

    def test_portable_selects_zip_and_verifies(self):
        with tempfile.TemporaryDirectory() as td:
            service=UpdateService('0.4.2.05beta',td,fetcher=self.fixture,opener=lambda _:io.BytesIO(b'test'),asset_kind='portable')
            result=service.check(channel='beta')
            self.assertTrue(result['asset']['name'].endswith('-portable.zip'))
            self.assertTrue(service.download(result['version'],'beta')['ok'])
            self.assertIsNotNone(service.verified_installer(result['version'],'beta'))
            self.assertIsNone(service.verified_installer(result['version'],'stable'))

    def test_portable_stable_switch_remains_msi(self):
        with tempfile.TemporaryDirectory() as td:
            service=UpdateService('999.0.0.02beta',td,fetcher=self.fixture,asset_kind='portable')
            result=service.check(channel='stable')
            self.assertEqual(result['status'],'switch_available')
            self.assertTrue(result['asset']['name'].endswith('.msi'))

    def test_no_zip_does_not_fall_back_to_automatic(self):
        result=choose_release(fixture_channels(),'0.4.2.05beta',only_preview=True,asset_kind='portable')
        self.assertIsNone(result['asset'])

    def test_portable_detection_requires_packaged_root_and_external_profile(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); root=p/'RyoLume'; root.mkdir(); profile=p/'profile'; profile.mkdir()
            (root/'runtime').mkdir(); (root/'runtime'/'pythonw.exe').touch()
            (root/'RyoLumeLauncher.pyw').touch(); (root/'PUBLIC-MANIFEST.json').write_text('[]',encoding='utf8')
            (root/'version_info.py').write_text('APP_VERSION="0.4.2.05beta"\n',encoding='utf8')
            self.assertTrue(portable_root(root,'0.4.2.05beta',profile,root/'runtime'/'pythonw.exe',root/'RyoLumeLauncher.pyw'))
            self.assertFalse(portable_root(root,'0.4.2.06beta',profile,root/'runtime'/'pythonw.exe',root/'RyoLumeLauncher.pyw'))
            self.assertFalse(portable_root(root,'0.4.2.05beta',root/'data',root/'runtime'/'pythonw.exe',root/'RyoLumeLauncher.pyw'))
            self.assertFalse(portable_root(root,'0.4.2.05beta',profile,p/'other.exe',root/'RyoLumeLauncher.pyw'))
            (root/'LumeGlide.exe').touch()
            self.assertFalse(portable_root(root,'0.4.2.05beta',profile,root/'LumeGlide.exe',root/'RyoLumeLauncher.pyw'))
            (root/'LumeGlide.launcher.cfg').touch()
            self.assertTrue(portable_root(root,'0.4.2.05beta',profile,root/'LumeGlide.exe',root/'RyoLumeLauncher.pyw'))

    def make_zip(self, target, version='0.4.2.06beta', extra=()):
        with zipfile.ZipFile(target,'w') as z:
            for name,data in [('RyoLume/runtime/pythonw.exe',b'fixture never execute'),('RyoLume/RyoLumeLauncher.pyw',b'fixture'),('RyoLume/PUBLIC-MANIFEST.json',b'[]'),('RyoLume/version_info.py',f'APP_VERSION="{version}"\n'.encode()),*extra]:
                z.writestr(name,data)

    def test_zip_path_and_duplicates_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            for i,extra in enumerate([('RyoLume/../escape.txt',b'x'),('RyoLume/runtime/PYTHONW.EXE',b'x'),('RyoLume/file:stream',b'x'),('RyoLume/NUL.txt',b'x')]):
                source=p/f'{i}.zip';candidate=p/f'candidate{i}';candidate.mkdir();self.make_zip(source,extra=[extra])
                with self.assertRaises(ValueError):extract_portable(source,candidate,'0.4.2.06beta')
                self.assertEqual(list(candidate.iterdir()),[])
            self.assertFalse((p/'escape.txt').exists())

    def test_native_launcher_pair_required_in_zip(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);source=p/'new.zip';candidate=p/'candidate';candidate.mkdir()
            self.make_zip(source,extra=[('RyoLume/LumeGlide.exe',b'fixture')])
            with self.assertRaisesRegex(ValueError,'Incomplete native launcher'):
                extract_portable(source,candidate,'0.4.2.06beta')
            self.assertEqual(list(candidate.iterdir()),[])
            self.make_zip(source,extra=[('RyoLume/LumeGlide.exe',b'fixture'),('RyoLume/LumeGlide.launcher.cfg',b'fixture')])
            records=extract_portable(source,candidate,'0.4.2.06beta')
            self.assertIn('LumeGlide.exe',[r['path'] for r in records])

    @unittest.skipUnless(os.name=='nt','Windows worker')
    def test_actual_portable_worker_preflight(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);root=p/'RyoLume';root.mkdir();profile=p/'profile';profile.mkdir();stage=p/'request';stage.mkdir()
            old=p/'old.zip';self.make_zip(old,version='0.4.2.05beta');extract_portable(old,root,'0.4.2.05beta')
            source=p/'new.zip';self.make_zip(source);req=build_portable_request(stage,source,sha(source),'0.4.2.06beta','0.4.2.05beta',root,os.getpid(),profile,root/'RyoLumeLauncher.pyw')
            worker=Path(__file__).parent/'tools'/'windows'/'install-portable-and-restart.ps1';pwsh=Path(os.environ['SystemRoot'])/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
            args=[str(pwsh),'-NoProfile','-NonInteractive','-File',str(worker),'-RequestPath',str(stage/'request.json'),'-CheckOnly']
            result=subprocess.run(args,capture_output=True,timeout=25)
            self.assertEqual(result.returncode,0,(result.stdout,result.stderr,(stage/'done.json').read_text('utf-8-sig') if (stage/'done.json').exists() else ''))
            self.assertEqual(json.loads((stage/'ready.json').read_text('utf-8-sig'))['nonce'],req['nonce'])
            self.assertIn('05beta',(root/'version_info.py').read_text('utf8'))
            self.assertFalse(Path(req['backup']).exists())
            (Path(req['candidate'])/'runtime'/'pythonw.exe').write_bytes(b'tampered')
            result=subprocess.run(args,capture_output=True,timeout=25)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('05beta',(root/'version_info.py').read_text('utf8'))

if __name__=='__main__':unittest.main()
