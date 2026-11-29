"""Exact ADK lifecycle falsifier, not a model-quality test.

Same scripted action-branch request with skip_summarization True vs False.
Build a candidate from the pinned Champion only when False proves the
parent receives a branch result and can continue to its native edit tool.
No model inference, training, competition submission, or task data.
"""
from __future__ import annotations
import argparse,asyncio,hashlib,json
from pathlib import Path
import tempfile
from scripts.build_behavioral_probe_timeout_safe_20261123 import _source_files,_pack,CHAMPION_SHA256,MODEL
from scripts.build_recovery_decision_candidate import deterministic_zip

ROLE="alternative_action"
ROOT_EXTRA="""
## Optional independent action proposal
When existing code observations leave two genuinely plausible next steps and
choosing the wrong one would consume meaningful remaining budget, you may call
alternative_action ONCE before committing to a source edit. Supply the original
issue and a short factual packet of observed code, paths and runtime evidence.
Do not include your preferred diagnosis or proposed edit in the packet.
The alternative is a hypothesis, not verified evidence. Compare it with your
own planned next action; execute only an evidence-supported action using the
normal tools. If the answer is unhelpful, continue the original workflow.
Never call for an already clear repair, or when under 90 seconds remain.
Keep the original source editing, budget and submission policy.
"""
CHILD_PROMPT="""You are an independent next-action proposer, not a verifier or coder.
You have no tools or access to the repository except the factual packet.
Return exactly one concrete next action different in approach where the
provided evidence permits it, with the expected observable result that would
support or reject it. If no defensible action can be inferred, return
INSUFFICIENT. Do not invent file contents, test results or hidden requirements.
Keep your response short.
"""

def build_files(source,skip):
    control=_source_files(source)
    assert hashlib.sha256(_pack(control)).hexdigest()==CHAMPION_SHA256
    files=dict(control)
    root=files["agent.yaml"]
    marker="\ngenerate_content_config:"
    assert root.count(marker)==1 and "agent_tool:" not in root
    tool="  - agent_tool:\n      config_path: sub_agents/action.yaml\n      skip_summarization: "+str(skip).lower()+"\n"
    files["agent.yaml"]=root.replace(marker,"\n"+tool+"generate_content_config:",1)
    files["prompts/system.md"]=control["prompts/system.md"].rstrip()+"\n"+ROOT_EXTRA
    files["sub_agents/action.yaml"]=f"""agent_class: LlmAgent
name: {ROLE}
model: {MODEL}
description: Propose one independent next action from the supplied factual packet.
instruction: !include action.md
include_contents: none
tools: []
generate_content_config:
  temperature: 0.2
  top_p: 0.95
  max_output_tokens: 768
  thinking_config:
    include_thoughts: true
    thinking_budget: 256
"""
    files["sub_agents/action.md"]=CHILD_PROMPT
    assert all(files[k]==control[k] for k in ("configs/sampling.yaml","eval_config.yaml"))
    return files

async def probe(files):
    from adk_submission import compile_submission,validate_directory,ModelRegistry,ToolRegistry
    from google.adk.apps.app import App,EventsCompactionConfig
    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.llm_response import LlmResponse
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types
    from swegemma.config import build_submission_limits
    state={"turn":0,"branch_reached":False,"parent_received":False,"edited":False}
    with tempfile.TemporaryDirectory() as tmp:
        package=Path(tmp)/"package";package.mkdir()
        for path,body in files.items():
            p=package/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(body)
        limits,constraints=build_submission_limits()
        validate_directory(package,limits=limits)
        registry=ToolRegistry()
        def edit_file(filepath:str,old_string:str,new_string:str):
            assert filepath=="sample.py" and old_string=="return 2" and new_string=="return 3"
            state["edited"]=True
            return {"status":"ok"}
        registry.register("edit_file",edit_file)
        for name in ("run_command","read_file","write_file","get_status","submit_patch","get_code_neighbors","search_similar_code","get_code_subgraph"):
            def forbidden():
                raise AssertionError("unexpected scripted tool")
            forbidden.__name__=name;registry.register(name,forbidden)
        class Scripted(BaseLlm):
            async def generate_content_async(self,llm_request,stream=False):
                t=state["turn"];state["turn"]+=1
                history=getattr(llm_request,"contents",[]) or []
                result=[p.function_response for msg in history for p in (getattr(msg,"parts",None) or []) if p.function_response]
                if t==0:
                    part=types.Part(function_call=types.FunctionCall(name=ROLE,args={"request":"Issue result should be 3. Observed sample.py return 2. Consider next action."}))
                elif t==1:
                    state["branch_reached"]=True
                    assert "sample.py return 2" in str(history),"child packet missing"
                    part=types.Part(text="BRANCH_MARKER: replace return 2 with return 3")
                elif t==2:
                    assert result and result[-1].name==ROLE
                    assert "BRANCH_MARKER" in str(result[-1].response),"result not delivered"
                    state["parent_received"]=True
                    part=types.Part(function_call=types.FunctionCall(name="edit_file",args={"filepath":"sample.py","old_string":"return 2","new_string":"return 3"}))
                elif t==3:
                    assert result and result[-1].name=="edit_file"
                    part=types.Part(text="Synthetic action complete")
                else:raise AssertionError("unexpected scripted turn")
                yield LlmResponse(content=types.Content(role="model",parts=[part]))
        models=ModelRegistry();models.register(MODEL,Scripted(model=MODEL))
        agent=compile_submission(submission_dir=package,model_registry=models,tool_registry=registry,limits=limits,generation_constraints=constraints)
        assert type(agent).__name__=="LlmAgent"
        child=[t for t in agent.tools if getattr(t,"name",None)==ROLE]
        assert len(child)==1
        assert not child[0].agent.tools
        app=App(name="actionprobe",root_agent=agent,events_compaction_config=EventsCompactionConfig(compaction_interval=15,overlap_size=2,token_threshold=14336,event_retention_size=5))
        sessions=InMemorySessionService()
        session=await sessions.create_session(app_name=app.name,user_id="cpu")
        runner=Runner(app=app,session_service=sessions)
        events=[]
        async for event in runner.run_async(user_id="cpu",session_id=session.id,new_message=types.Content(role="user",parts=[types.Part(text="Fix sample.py")])):
            for part in (getattr(getattr(event,"content",None),"parts",None) or []):
                if part.function_call:events.append("call:"+part.function_call.name)
                if part.function_response:events.append("result:"+part.function_response.name)
        assert state["branch_reached"]
        return dict(state,events=events)

async def main(source,out):
    results={}
    for skip in (True,False):
        files=build_files(source,skip)
        results[str(skip).lower()]=await probe(files)
    print("ACTION_BRANCH_LIFECYCLE="+json.dumps(results,sort_keys=True),flush=True)
    assert results["false"]["parent_received"] and results["false"]["edited"]
    candidate=deterministic_zip(build_files(source,False))
    out.write_bytes(candidate)
    print("ACTION_BRANCH_CPU_PACKAGE="+json.dumps({"sha256":hashlib.sha256(candidate).hexdigest(),"scripted_only":True,"model_quality_unproven":True,"gpu":False,"submission":False}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();asyncio.run(main(a.source.read_bytes(),a.out))
