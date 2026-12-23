"""Bounded opt-in long-task policy for the local agent, not a hosted API."""
BOUNDS={"max_model_requests":(1,100),"max_total_tokens":(500,2_000_000),"max_seconds":(10,3600),"max_tool_calls":(1,60)}
def persistent_limits(value,path,provider_kind):
    if value is None:return None
    if not isinstance(value,dict) or set(value)!=set(BOUNDS):
        raise ValueError("Invalid Persistent budget")
    for name,(lo,hi) in BOUNDS.items():
        v=value[name]
        if type(v) is not int or not lo<=v<=hi:raise ValueError("Invalid Persistent budget: "+name)
    if provider_kind=="chatgpt_plan":
        raise ValueError("ChatGPT text preview does not support local Persistent tool execution")
    # Direct greetings, document questions and local terminal do not launch extra model work.
    return dict(value) if path=="tools" else None
