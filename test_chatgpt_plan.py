import json,time,unittest
from urllib.parse import urlsplit,parse_qs,urlencode
import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from chatgpt_plan import Attempt,PlanProtocol,PlanError,new_host_id,ISSUER,RESOURCE,TOKEN,JWKS,SCOPES,REVOKE

class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cls.key.public_key()))
        cls.jwk.update(kid="fixture",use="sig")

    def setUp(self):
        self.a=Attempt.create(new_host_id(),1455)
        self.calls=[];self.subject="fixture-subject";self.scope=SCOPES
        self.completed=True
        self.nonce=self.a.nonce

    def token(self,client="oaiapp_fixture"):
        return jwt.encode({"iss":ISSUER,"aud":client,"exp":int(time.time())+120,"sub":self.subject,
            "nonce":self.nonce,"email":"fixture@example.test"},self.key,algorithm="RS256",headers={"kid":"fixture"})

    def client(self,req):
        self.calls.append((req.method,str(req.url),req))
        if str(req.url)==TOKEN:
            return httpx.Response(200,json={"token_type":"Bearer","access_token":"fixture-access","refresh_token":"fixture-refresh",
                "id_token":self.token(),"scope":self.scope,"expires_in":3600})
        if str(req.url)==JWKS:return httpx.Response(200,json={"keys":[self.jwk]})
        if str(req.url)==RESOURCE+"/models":
            return httpx.Response(200,json={"models":[{"slug":"fixture-a","display_name":"Fixture A","visibility":"list"},
                {"slug":"hidden","display_name":"Hidden","visibility":"hidden"},{"slug":"fixture-b","display_name":"Fixture B","visibility":"list"}]})
        if str(req.url)==RESOURCE+"/responses":
            events=[{"type":"response.output_text.delta","delta":"Hello "},{"type":"response.output_text.delta","delta":"world"}]
            if self.completed:events.append({"type":"response.completed","response":{"status":"completed","usage":{"input_tokens":12,"output_tokens":2,"total_tokens":14}}})
            return httpx.Response(200,text="".join("data: "+json.dumps(e)+"\n\n" for e in events),headers={"content-type":"text/event-stream"})
        if str(req.url)==REVOKE:return httpx.Response(200)
        raise AssertionError(req.url)

    def callback(self,a=None,**kw):
        a=a or self.a
        return "/auth/callback?"+urlencode(dict(state=a.state,code="fixture-code",client_id="oaiapp_fixture",**kw))

    def test_login_exchange_catalog_and_response(self):
        q=parse_qs(urlsplit(self.a.login_url()).query)
        self.assertEqual(q["client_id"],["dynamic_agent_client"]);self.assertEqual(q["agent_name_hint"],["RyoLume"])
        self.assertEqual(q["code_challenge_method"],["S256"])
        with httpx.Client(transport=httpx.MockTransport(self.client),follow_redirects=False) as h:
            p=PlanProtocol(h)
            s=p.exchange(self.a,self.callback())
            self.assertEqual(s.client_id,"oaiapp_fixture")
            self.assertNotIn("fixture-access",repr(s))
            fields=parse_qs(self.calls[0][2].content.decode())
            self.assertEqual(fields["client_id"],["oaiapp_fixture"])
            self.assertEqual(fields["code_verifier"],[self.a.verifier])
            self.assertEqual(fields["redirect_uri"],[self.a.redirect_uri])
            self.assertEqual([r["id"] for r in p.models(s)],["fixture-a","fixture-b"])
            out=[]
            result=p.text(s,"fixture-b","hello",out.append)
            self.assertEqual(out,["Hello ","world"])
            self.assertEqual(result["usage"]["total_tokens"],14)
            payload=json.loads(self.calls[-1][2].content)
            self.assertEqual(set(payload),{"model","input","store","stream"})
            self.assertFalse(payload["store"]);self.assertTrue(payload["stream"])
            self.assertEqual(self.calls[-1][2].headers["Authorization"],"Bearer fixture-access")
            new=p.refresh(s);self.assertEqual(new.subject,s.subject)
            p.revoke(new)

    def test_documented_reasoning_values_are_mapped_and_unknown_is_rejected(self):
        with httpx.Client(transport=httpx.MockTransport(self.client)) as h:
            p=PlanProtocol(h);s=p.exchange(self.a,self.callback())
            p.text(s,"gpt-6.3-astra","hello",reasoning_effort="xhigh")
            self.assertEqual(json.loads(self.calls[-1][2].content)["reasoning"],{"effort":"xhigh"})
            p.text(s,"gpt-6-luna","hello",reasoning_effort="none")
            self.assertEqual(json.loads(self.calls[-1][2].content)["reasoning"],{"effort":"none"})
            calls=len(self.calls)
            with self.assertRaises(PlanError):p.text(s,"gpt-6.3-astra","hello",reasoning_effort="none")
            with self.assertRaises(PlanError):p.text(s,"unknown-model","hello",reasoning_effort="high")
            self.assertEqual(len(self.calls),calls)

    def test_invalid_callback_and_identity_do_not_authorize(self):
        with httpx.Client(transport=httpx.MockTransport(self.client)) as h:
            p=PlanProtocol(h)
            with self.assertRaises(PlanError):p.exchange(self.a,self.callback().replace(self.a.state,"bogus"))
            self.assertEqual(self.calls,[])
            self.nonce="incorrect"
            with self.assertRaises(PlanError):p.exchange(self.a,self.callback())
            self.nonce=self.a.nonce;self.scope="openid email"
            with self.assertRaises(PlanError):p.exchange(self.a,self.callback())

    def test_returning_account_binding_and_partial_stream(self):
        a=Attempt.create(self.a.host_id,54321,"oaiapp_fixture",self.subject)
        self.nonce=a.nonce
        q=parse_qs(urlsplit(a.login_url()).query);self.assertNotIn("agent_name_hint",q)
        with httpx.Client(transport=httpx.MockTransport(self.client)) as h:
            p=PlanProtocol(h)
            with self.assertRaises(PlanError):p.exchange(a,self.callback(a).replace("oaiapp_fixture","another"))
            s=p.exchange(a,self.callback(a))
            self.completed=False
            with self.assertRaises(PlanError):p.text(s,"fixture-a","hello")
            with self.assertRaisesRegex(PlanError,"cancelled"):p.text(s,"fixture-a","hello",stopped=lambda:True)
