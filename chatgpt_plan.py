"""Experimental official Sign in with ChatGPT plan protocol.

No Codex login files are read. All requests target the documented public
OpenAI authorization, JWKS and Responses endpoints. UI wiring is separate.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit, parse_qs
from contextlib import contextmanager
import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid

ISSUER = "https://auth.openai.com"
AUTH = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
JWKS = ISSUER + "/.well-known/jwks.json"
REVOKE = ISSUER + "/api/accounts/oauth/revoke"
RESOURCE = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_SCOPES = frozenset(("resource.invoke", "chatgpt.tokens.use.direct"))
CALLBACK_PATH = "/auth/callback"


class PlanError(RuntimeError):
    """Public error messages are intentionally redacted."""
    def __init__(self,message,status=None,*,code=None,usage=None):
        self.status=status
        self.code=code
        self.usage=usage
        super().__init__(message)


def new_host_id():
    return "urn:uuid:" + str(uuid.uuid4())


def _string(value, limit=20000):
    if not isinstance(value,str) or not value or len(value)>limit or any(ord(c)<32 for c in value):
        raise PlanError("Invalid authorization data")
    return value


@dataclass(frozen=True)
class Attempt:
    host_id: str
    redirect_uri: str
    state: str
    nonce: str
    verifier: str
    client_id: str = "dynamic_agent_client"
    subject: str = ""

    @classmethod
    def create(cls, host_id, port, client_id="dynamic_agent_client", subject=""):
        try:
            if not host_id.startswith("urn:uuid:") or str(uuid.UUID(host_id[9:]))!=host_id[9:]:
                raise ValueError()
        except (ValueError,AttributeError):
            raise PlanError("Invalid host identifier") from None
        if type(port) is not int or not 1<=port<=65535:
            raise PlanError("Invalid loopback port")
        if client_id!="dynamic_agent_client" and not subject:
            raise PlanError("Returning account identity required")
        return cls(host_id, f"http://127.0.0.1:{port}{CALLBACK_PATH}",
            secrets.token_urlsafe(32),secrets.token_urlsafe(32),secrets.token_urlsafe(64),
            _string(client_id,256),subject)

    @property
    def new(self):
        return self.client_id=="dynamic_agent_client"

    def login_url(self):
        challenge=base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode("ascii")).digest()).decode().rstrip("=")
        params=dict(client_id=self.client_id,ext_agent_host_id=self.host_id,response_type="code",
            redirect_uri=self.redirect_uri,scope=SCOPES,resource=RESOURCE,state=self.state,
            nonce=self.nonce,code_challenge_method="S256",code_challenge=challenge)
        if self.new:
            params["agent_name_hint"]="RyoLume"
        return AUTH+"?"+urlencode(params)

    def accept(self, path):
        parsed=urlsplit(path)
        if parsed.path!=CALLBACK_PATH or parsed.scheme or parsed.netloc or parsed.fragment:
            raise PlanError("Invalid callback path")
        try: q=parse_qs(parsed.query,max_num_fields=12,keep_blank_values=True)
        except ValueError:raise PlanError("Invalid callback") from None
        if any(len(v)!=1 for v in q.values()):
            raise PlanError("Duplicate callback field")
        get=lambda k:q.get(k,[""])[0]
        if not hmac.compare_digest(get("state"),self.state):
            raise PlanError("Authorization state mismatch")
        if get("iss") and get("iss")!=ISSUER:
            raise PlanError("Authorization issuer mismatch")
        if get("error"):
            raise PlanError("Authorization declined or failed")
        client=get("client_id") or ("" if self.new else self.client_id)
        if not client or client=="dynamic_agent_client" or (not self.new and client!=self.client_id):
            raise PlanError("Authorization client mismatch")
        return _string(client,256),_string(get("code"),4096)


@dataclass(frozen=True,repr=False)
class PlanSession:
    client_id: str
    subject: str
    email: str
    access_token: str
    refresh_token: str
    id_token: str
    scopes: tuple
    expires_at: float

    def __repr__(self):
        return "<PlanSession redacted>"

    def public(self):
        return {"client_id":self.client_id,"subject":self.subject,"email":self.email,
            "authorized":PLAN_SCOPES.issubset(self.scopes),"expires_at":self.expires_at}


def _public_error(status):
    if status==429:
        return PlanError("ChatGPT usage limit reached; manage usage in ChatGPT Settings.",status)
    if status in (401,403):
        return PlanError("ChatGPT authorization unavailable; sign in again or review plan access.",status)
    return PlanError("OpenAI request failed ("+str(status)+")",status)


class PlanProtocol:
    def __init__(self, client, clock=time.time):
        # Production callers must disable redirects; caller owns client lifetime.
        self.client=client
        self.clock=clock

    def _json(self,method,url,**kwargs):
        try:
            res=self.client.request(method,url,follow_redirects=False,**kwargs)
            if res.status_code!=200:raise _public_error(res.status_code)
            if len(res.content)>2_000_000:raise PlanError("OpenAI response exceeds limit")
            data=res.json()
            if not isinstance(data,dict):raise PlanError("Invalid OpenAI response")
            return data
        except PlanError:raise
        except Exception:raise PlanError("OpenAI request unavailable") from None

    def _verified_identity(self, token, client_id, nonce=None):
        import jwt
        try:
            header=jwt.get_unverified_header(token)
            if header.get("alg")!="RS256":raise ValueError()
            keys=self._json("GET",JWKS).get("keys",[])
            matching=[k for k in keys if isinstance(k,dict) and k.get("kid")==header.get("kid") and k.get("kty")=="RSA" and k.get("use","sig")=="sig"]
            if len(matching)!=1:raise ValueError()
            public_key=jwt.PyJWK.from_dict(matching[0],algorithm="RS256").key
            claims=jwt.decode(token,public_key,algorithms=["RS256"],audience=client_id,issuer=ISSUER,
                options={"require":["exp","iss","aud","sub"]})
            if isinstance(claims.get("aud"),list) and len(claims["aud"])>1 and claims.get("azp")!=client_id:
                raise ValueError()
            if claims.get("azp") not in (None,client_id):raise ValueError()
            if nonce is not None and not hmac.compare_digest(str(claims.get("nonce","")),nonce):
                raise ValueError()
            return _string(claims["sub"],512),str(claims.get("email",""))[:320]
        except Exception:
            raise PlanError("OpenAI identity verification failed") from None

    def _tokens(self,data,client_id,nonce=None,old=None,expected=""):
        try:
            if data.get("token_type","").casefold()!="bearer":raise ValueError()
            access=_string(data.get("access_token"))
            refresh=_string(data.get("refresh_token") or (old.refresh_token if old else ""))
            identity=_string(data.get("id_token") or (old.id_token if old else ""))
            scope=data.get("scope")
            scopes=tuple(sorted(set(scope.split()))) if isinstance(scope,str) else (old.scopes if old else ())
            if not PLAN_SCOPES.issubset(scopes):
                raise PlanError("ChatGPT plan permission was not granted")
            expires=data.get("expires_in")
            if type(expires) is not int or not 1<=expires<=86400*30:raise ValueError()
            if data.get("id_token"):
                subject,email=self._verified_identity(identity,client_id,nonce)
            elif old:
                subject,email=old.subject,old.email
            else:raise ValueError()
            if (expected and subject!=expected) or (old and subject!=old.subject):
                raise PlanError("Returning account identity changed")
            return PlanSession(client_id,subject,email,access,refresh,identity,scopes,self.clock()+expires)
        except PlanError:raise
        except Exception:raise PlanError("Invalid token exchange response") from None

    def exchange(self,attempt,callback):
        client_id,code=attempt.accept(callback)
        data=self._json("POST",TOKEN,data=dict(grant_type="authorization_code",client_id=client_id,code=code,
            code_verifier=attempt.verifier,redirect_uri=attempt.redirect_uri,resource=RESOURCE))
        return self._tokens(data,client_id,nonce=attempt.nonce,expected=attempt.subject)

    def refresh(self,old):
        data=self._json("POST",TOKEN,data=dict(grant_type="refresh_token",client_id=old.client_id,
            refresh_token=old.refresh_token,resource=RESOURCE))
        return self._tokens(data,old.client_id,old=old)

    def revoke(self,session):
        try:
            response=self.client.post(REVOKE,follow_redirects=False,data=dict(
                token=session.refresh_token,token_type_hint="refresh_token",client_id=session.client_id))
            if response.status_code!=200:raise _public_error(response.status_code)
        except PlanError:raise
        except Exception:raise PlanError("Remote revocation not confirmed") from None

    def models(self,session):
        if not PLAN_SCOPES.issubset(session.scopes):raise PlanError("Plan permission unavailable")
        data=self._json("GET",RESOURCE+"/models",headers={"Authorization":"Bearer "+session.access_token})
        rows=[];seen=set()
        for model in data.get("models",[]):
            if not isinstance(model,dict) or model.get("visibility")!="list":continue
            slug=model.get("slug");label=model.get("display_name")
            if not isinstance(slug,str) or not slug or len(slug)>240 or slug in seen or any(ord(c)<32 for c in slug):continue
            seen.add(slug)
            item={"id":slug,"label":label[:120] if isinstance(label,str) and label else slug}
            # Optional account metadata is a restriction, never a source of invented tiers.
            tiers=model.get("service_tiers")
            if isinstance(tiers,list):
                item["plan_priority"]=any(t=="priority" or isinstance(t,dict) and t.get("id")=="priority" for t in tiers)
            levels=model.get("supported_reasoning_levels")
            if isinstance(levels,list):
                item["plan_efforts"]=[x.get("effort") if isinstance(x,dict) else x for x in levels[:12]]
            rows.append(item)
            if len(rows)>=500:break
        if not rows:raise PlanError("No eligible models returned by account catalog")
        return rows

    def text(self,session,model,input_text,emit=lambda text:None,stopped=lambda:False,instructions=None,reasoning_effort=None,*,before_send=None):
        """Text-only first protocol proof; no unsupported Responses fields or tools."""
        if not PLAN_SCOPES.issubset(session.scopes):raise PlanError("Plan permission unavailable")
        if stopped():raise PlanError("Task cancelled")
        request={"model":_string(model,240),"input":[{"role":"user","content":input_text}],"store":False,"stream":True}
        if instructions:request["instructions"]=instructions
        if reasoning_effort is not None:
            from model_capabilities import plan_reasoning_efforts
            if reasoning_effort not in plan_reasoning_efforts(model):raise PlanError("Unsupported reasoning effort for this model")
            request["reasoning"]={"effort":reasoning_effort}
        if before_send is not None:before_send(request)  # exact wire payload, before any transport
        parts=[];count=0;complete=False;usage=None
        try:
            with self.client.stream("POST",RESOURCE+"/responses",follow_redirects=False,
                    headers={"Authorization":"Bearer "+session.access_token},json=request) as response:
                if response.status_code!=200:raise _public_error(response.status_code)
                for line in response.iter_lines():
                    if stopped():raise PlanError("Task cancelled")
                    if not line.startswith("data:"):continue
                    payload=line[5:].strip()
                    if not payload or payload=="[DONE]":continue
                    if len(payload)>2_000_000:raise PlanError("Response event exceeds limit")
                    e=json.loads(payload)
                    kind=e.get("type")
                    if kind=="response.output_text.delta":
                        text=e.get("delta")
                        if not isinstance(text,str):raise PlanError("Invalid text event")
                        count+=len(text)
                        if count>500_000:raise PlanError("Response exceeds local display limit")
                        parts.append(text)
                        if not stopped():emit(text)
                    elif kind in ("response.failed","response.incomplete","error"):
                        data=e.get("response")
                        if kind=="response.incomplete" and isinstance(data,dict):
                            details=data.get("incomplete_details")
                            if isinstance(details,dict) and details.get("reason")=="max_output_tokens":
                                usage=data.get("usage") if isinstance(data.get("usage"),dict) else None
                                raise PlanError("OpenAI response output limit",200,code="output_limit",usage=usage)
                        raise PlanError("OpenAI response failed or incomplete")
                    elif kind=="response.completed":
                        data=e.get("response",{})
                        if data.get("status")!="completed":raise PlanError("Response did not complete")
                        usage=data.get("usage") if isinstance(data.get("usage"),dict) else None
                        complete=True
                        break
        except PlanError:raise
        except Exception:raise PlanError("OpenAI streaming request unavailable") from None
        if stopped():raise PlanError("Task cancelled")
        if not complete or not "".join(parts).strip():raise PlanError("No completed text response")
        return {"text":"".join(parts),"usage":usage}
