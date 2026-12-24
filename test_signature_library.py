import base64,json,tempfile,unittest,shutil,subprocess
from pathlib import Path
from desktop_shell import Bridge,html_content
from config_store import ConfigStore
from credential_store import InMemoryCredentialStore
from signature_assets import read_signature,store_signature,parse_signature

SVG=b'<svg viewBox="0 0 100 60"><path d="M4 48 Q20 3 48 40 L92 18"/></svg>'
SVG2=SVG.replace(b'L92 18',b'L93 22')

class SignatureLibraryTests(unittest.TestCase):
    def bridge(self,td):
        return Bridge(td,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
    def test_legacy_active_appearance_and_restart(self):
        with tempfile.TemporaryDirectory() as td:
            legacy=store_signature(td,parse_signature(SVG))
            store=ConfigStore(Path(td)/'settings.json')
            cfg=store.load();cfg['appearance'].update(signature_id=legacy['id'],accent_color='#E889AD',signature_startup=False,signature_sidebar=True,signature_animate=False,signature_flow=False)
            cfg['appearance'].pop('signature_presets',None)
            store.path.write_text(json.dumps(cfg),encoding='utf8')
            b=self.bridge(td);ap=b._config['appearance']
            self.assertEqual(ap['signature_id'],legacy['id'])
            self.assertEqual(ap['accent_color'],'#E889AD')
            self.assertFalse(ap['signature_startup']);self.assertFalse(ap['signature_animate']);self.assertFalse(ap['signature_flow'])
            self.assertTrue(any(p['id']==legacy['id'] for p in ap['signature_presets']))
            self.assertTrue(any(p.get('builtin') for p in ap['signature_presets']))
            self.assertTrue(b.save_preferences({'appearance':{'signature_id':''}})['ok'])
            b=self.bridge(td);self.assertEqual(b._config['appearance']['signature_id'],'')
            self.assertTrue(b.save_preferences({'appearance':{'signature_id':legacy['id']}})['ok'])
            b=self.bridge(td);self.assertEqual(b.personal_signature(),legacy['signature'])
            self.assertEqual(b._config['appearance']['accent_color'],'#E889AD')
            self.assertFalse(b._config['appearance']['signature_animate'])
    def test_custom_multiple_dedup_removal_and_official_immutable(self):
        with tempfile.TemporaryDirectory() as td:
            b=self.bridge(td);official=b._config['appearance']['signature_presets'][0]
            self.assertTrue(official['builtin'])
            one=b.import_personal_signature(base64.b64encode(SVG).decode())
            two=b.import_personal_signature(base64.b64encode(SVG2).decode())
            duplicate=b.import_personal_signature(base64.b64encode(SVG).decode())
            self.assertEqual(one['id'],duplicate['id'])
            rows=[{'id':one['id'],'name':'First'},{'id':two['id'],'name':'Second'},{'id':duplicate['id'],'name':'Duplicate'}]
            b.save_preferences({'appearance':{'signature_id':two['id'],'signature_presets':rows}})
            b=self.bridge(td);ap=b._config['appearance'];self.assertEqual(len(ap['signature_presets']),3);self.assertEqual(ap['signature_id'],two['id'])
            b.save_preferences({'appearance':{'signature_id':official['id'],'signature_presets':[{'id':official['id'],'name':'Changed'},rows[0]]}})
            b=self.bridge(td);ap=b._config['appearance'];self.assertEqual(ap['signature_presets'][0],official);self.assertEqual(ap['signature_id'],official['id'])
            self.assertEqual(read_signature(td,two['id']),two['signature'])
            self.assertEqual(b.personal_signature(one['id']),one['signature'])
            self.assertIn('LumeGlide personal signature',html_content(ap,td))
    def test_preferences_reset_keeps_local_signature_library(self):
        with tempfile.TemporaryDirectory() as td:
            b=self.bridge(td);one=b.import_personal_signature(base64.b64encode(SVG).decode())
            b.save_preferences({'appearance':{'signature_id':one['id'],'signature_presets':[{'id':one['id'],'name':'One'}]}})
            result=b.reset_settings();self.assertTrue(result['ok'])
            ap=result['config']['appearance'];self.assertEqual(ap['signature_id'],'')
            self.assertTrue(ap['signature_presets'][0]['builtin'])
            self.assertEqual(ap['signature_presets'][1],{'id':one['id'],'name':'One'})
            b=self.bridge(td);self.assertTrue(b.save_preferences({'appearance':{'signature_id':one['id']}})['ok'])
            self.assertEqual(b.personal_signature(),one['signature'])
    def test_missing_corrupt_guard_and_reimport(self):
        with tempfile.TemporaryDirectory() as td:
            b=self.bridge(td);one=b.import_personal_signature(base64.b64encode(SVG).decode())
            b.save_preferences({'appearance':{'signature_id':one['id'],'signature_presets':[{'id':one['id'],'name':'One'}]}})
            path=Path(td)/'appearance-signatures'/(one['id']+'.json');path.write_bytes(b'bad')
            b=self.bridge(td);self.assertEqual(b._config['appearance']['signature_id'],'')
            self.assertEqual(len(b._config['appearance']['signature_presets']),1)
            self.assertIsNone(b.personal_signature(one['id']))
            self.assertEqual(b.import_personal_signature(base64.b64encode(SVG).decode()),one)
            self.assertEqual(b.personal_signature(one['id']),one['signature'])
            result=b.save_preferences({'appearance':{'signature_id':['invalid'],'signature_presets':[None,{'id':'../x','name':'bad'}]}})
            self.assertTrue(result['ok']);self.assertEqual(result['config']['appearance']['signature_id'],'')
    @unittest.skipUnless(shutil.which("node"),"Node runtime unavailable")
    def test_actual_signature_card_ui_routes_actions(self):
        source=Path(__file__).with_name("appearance.js").read_text("utf8")
        section=source[source.index("let signatureLibraryKey="):source.index("function renderSignaturePreview(")]
        prefix=r"""
const assert=require('node:assert/strict');
class El {
 constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.hidden=false}
 append(...els){this.children.push(...els)}
 replaceChildren(...els){this.children=els}
 setAttribute(k,v){this.attributes[k]=v}
 removeAttribute(k){delete this.attributes[k]}
 querySelectorAll(){return []}
 cloneNode(){return new El(this.tag)}
 focus(){}
 select(){}
}
const root=new El('root'),$=()=>root;
const document={createElement:t=>new El(t),createElementNS:(_,t)=>new El(t)};
const tr=(zh,en)=>en,signature={viewbox:[0,0,100,60],stroke:4,paths:['M4 48 L92 18']};
const window={pywebview:{api:{personal_signature:async()=>signature}}};
let materialDraft={signature_id:'one',signature_presets:[{id:'official',name:'LumeGlide Official Signature Example',builtin:true},{id:'one',name:'One'}]},signatureCacheId='',signatureCache=null,signatureFetchId='',saved=0;
const original=new El('svg');
function renderPersonalSignature(d){renderSignatureLibrary(d,original)}
function saveAppearanceDraft(){saved++}
"""
        suffix=r"""
(async()=>{
 renderSignatureLibrary(materialDraft,original);await Promise.resolve();
 assert.equal(root.children.length,3);assert.equal(root.children[0].children.length,1);assert.equal(root.children[1].children.length,1);
 assert.equal(root.children[2].children[0].attributes['aria-pressed'],'true');
 root.children[0].children[0].onclick();assert.equal(materialDraft.signature_id,'');
 root.children[1].children[0].onclick();assert.equal(materialDraft.signature_id,'official');
 root.children[2].children[0].onclick();assert.equal(materialDraft.signature_id,'one');
 let actions=root.children[2].children[1],name=actions.children[2];actions.children[0].onclick();assert.equal(name.hidden,false);name.value='Renamed';name.onchange();
 assert.equal(materialDraft.signature_presets[1].name,'Renamed');
 addSignaturePreset({id:'one',signature},'Duplicate');assert.equal(materialDraft.signature_presets.length,2);
 root.children[2].children[1].children[1].onclick();assert.equal(materialDraft.signature_id,'');assert.equal(materialDraft.signature_presets.length,1);
 assert.equal(root.children.length,2);assert.equal(saved,5);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        with tempfile.TemporaryDirectory() as td:
            script=Path(td)/"signature-ui.js";script.write_text(prefix+section+suffix,"utf8")
            run=subprocess.run([shutil.which("node"),str(script)],capture_output=True,text=True,encoding="utf8",timeout=15)
            self.assertEqual(run.returncode,0,run.stderr)
if __name__=='__main__':unittest.main()
