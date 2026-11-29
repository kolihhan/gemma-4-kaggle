"""Shell-native action interface: exact Champion baseline, same global budgets.

All repository operations go through the existing sandboxed run_command tool.
No host controller, optional skill, extra model or protected-test modifications.
This is a joint tool-interface+compatible-prompt intervention, not a pure
tool-count ablation or demonstrated improvement.
"""
import argparse,hashlib,json,re
from pathlib import Path
from scripts.build_behavioral_probe_timeout_safe_20261123 import _source_files,_pack,CHAMPION_SHA256,MODEL

TOOLS=("run_command","get_status","submit_patch")
PROMPT="""You are an offline software maintenance engineer fixing one GitHub issue in /workspace.
Deliver a minimal complete source change implementing the reported behavior.
Your only repository operation interface is run_command, executing a fresh Bash
command in /workspace. get_status reports the remaining budget; submit_patch
captures the working tree. Do not use other tools, network, grader artifacts
or hidden/reference tests. Do not modify harness/configuration or tests to
manipulate grading.

Use focused git grep, rg if installed, and bounded sed or Python reads to find
the relevant implementation and caller. Avoid long directory listings and
large output: select specific files, symbols and line ranges. Combine closely
related independent reads in one command when their results will be useful
together; do not combine speculative changes or broad searches.

When evidence supports a fix, make a narrow source edit with a Python heredoc
or a small unified diff. For a Python replacement, read the real file, check
that the old exact text occurs the intended number of times, and only then
write the modified content. For a unified diff, check it applies before applying.
Never overwrite unrelated code or pretend a command succeeded.
Inspect git diff --stat and targeted hunks; use git diff --check.
If a focused existing test or a minimal issue-visible reproduction is useful,
run it with a short OS timeout (e.g. timeout 15s python -m pytest path -q -x).
Use actual stdout/stderr and exit status. Missing dependencies, timeouts and
unrelated failures are not a pass or a known regression. Do not run broad
suites or install packages. Keep temporary experiments outside the repository.
Do not spend the whole budget exploring or testing. Preserve the best
evidence-supported source change and call submit_patch before the hard stop.
"""

def arms(source):
    control=_source_files(source)
    assert hashlib.sha256(_pack(control)).hexdigest()==CHAMPION_SHA256
    c=dict(control)
    root=c["agent.yaml"]
    expected={"run_command","read_file","edit_file","write_file","get_status","submit_patch","get_code_neighbors","search_similar_code","get_code_subgraph"}
    actual=re.findall(r"(?m)^  - ([a-z_]+)$",root)
    assert len(actual)==len(expected) and set(actual)==expected
    for name in sorted(expected-set(TOOLS)):
        line="  - "+name+"\n"
        assert root.count(line)==1
        root=root.replace(line,"",1)
    assert set(re.findall(r"(?m)^  - ([a-z_]+)$",root))==set(TOOLS)
    c["agent.yaml"]=root
    c["prompts/system.md"]=PROMPT
    assert set(c)==set(control)
    assert {k for k in c if c[k]!=control[k]}=={"agent.yaml","prompts/system.md"}
    return {"champion":control,"shell_native":c}

def main(source,out):
    from adk_submission import compile_submission,validate_directory,ToolRegistry,ModelRegistry
    from google.adk.models.base_llm import BaseLlm
    from swegemma.config import build_submission_limits
    import tempfile
    class NoInference(BaseLlm):
        async def generate_content_async(self,llm_request,stream=False):
            raise AssertionError("no model inference permitted")
            yield
    reg=ToolRegistry()
    def run_command(command:str):raise AssertionError("no command execution in compile gate")
    def get_status():raise AssertionError("no command execution in compile gate")
    def submit_patch():raise AssertionError("no command execution in compile gate")
    for tool in (run_command,get_status,submit_patch):reg.register(tool.__name__,tool)
    models=ModelRegistry();models.register(MODEL,NoInference(model=MODEL))
    files=arms(source)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for path,body in files["shell_native"].items():
            p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(body)
        limits,constraints=build_submission_limits()
        validate_directory(root,limits=limits)
        agent=compile_submission(submission_dir=root,model_registry=models,tool_registry=reg,limits=limits,generation_constraints=constraints)
        actual=[getattr(t,"name",getattr(t,"__name__",None)) for t in agent.tools]
        assert set(actual)==set(TOOLS) and len(actual)==3,actual
        assert type(agent).__name__=="LlmAgent"
    package=_pack(files["shell_native"])
    out.write_bytes(package)
    print("SHELL_NATIVE_CPU_GATE="+json.dumps({"sha256":hashlib.sha256(package).hexdigest(),"tools":actual,"same_sampling_and_budget":True,"gpu":False,"inference":False,"official_submission":False}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();main(a.source.read_bytes(),a.out)
