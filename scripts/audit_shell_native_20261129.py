"""Retrospective shell-interface audit: private aggregates only, no command replay."""
import argparse,ast,hashlib,json,re
from collections import Counter,defaultdict
from pathlib import Path
from scripts.audit_four_arm_evidence_20261127 import commands,response,unwrap
from scripts.audit_paired_31b_feedback_v2 import _classify_tokens
from scripts.render_shell_native_paired_20261129 import assess,RESULT,choose

def command_labels(cmd):
    # Here-doc bodies are not shell command segments. Parse simple Python
    # here-docs without execution, and conservatively flag possible writes.
    head=cmd.splitlines()[0] if cmd.splitlines() else ""
    heredoc=re.search(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z_0-9]*)['\"]?",head)
    if heredoc:
        labels={_classify_tokens(t) for t in commands(head)}
        lines=cmd.splitlines()[1:]
        ends=[i for i,l in enumerate(lines) if l.strip()==heredoc.group(1)]
        if len(ends)==1 and re.search(r"\bpython(?:3)?\b",head):
            try:
                tree=ast.parse("\n".join(lines[:ends[0]]))
                calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call)]
                names={n.func.attr for n in calls if isinstance(n.func,ast.Attribute)}
                if names&{"write_text","write_bytes","write","replace","rename","unlink","mkdir"}:
                    # str.replace alone is not a mutation. Require a write-ish call.
                    if names&{"write_text","write_bytes","write","rename","unlink","mkdir"}:
                        labels.add("source_mutation")
                for n in calls:
                    if isinstance(n.func,ast.Name) and n.func.id=="open":
                        mode=n.args[1] if len(n.args)>1 else next((k.value for k in n.keywords if k.arg=="mode"),None)
                        if isinstance(mode,ast.Constant) and isinstance(mode.value,str) and any(c in mode.value for c in "wax+"):
                            labels.add("source_mutation")
                if any(isinstance(n,ast.Assert) for n in ast.walk(tree)):labels.add("inline_assert")
            except SyntaxError:labels.add("unparsed_heredoc")
        return labels or {"unavailable"},False
    parts=commands(cmd)
    labels={_classify_tokens(t) for t in parts}
    if any(t[:2]==["git","grep"] for t in parts):labels.add("source_read")
    if re.search(r"\.write_text\s*\(|\.write_bytes\s*\(",cmd):labels.add("source_mutation")
    return labels or {"unavailable"},len(parts)>1

def state(obs):
    # Official trace variants: direct observation/content and nested results;
    # inspect numeric metadata only, never infer exit code from stdout.
    def candidates(x,depth=0):
        if depth>8:return []
        if isinstance(x,str):
            try:return candidates(json.loads(x),depth+1)
            except (ValueError,TypeError):return []
        if isinstance(x,list):return [v for item in x for v in candidates(item,depth+1)]
        if not isinstance(x,dict):return []
        d=x.get("details")
        if not isinstance(d,dict):d={}
        rc=x.get("exit_code",d.get("exit_code"))
        if type(rc) is int:return ["zero" if rc==0 else "nonzero"]
        inner=[v for k in ("results","content","text","result","response") if k in x for v in candidates(x[k],depth+1)]
        if inner:return inner
        if x.get("error_type")=="TimeoutExceeded" or x.get("status")=="timeout":return ["timeout"]
        if x.get("status")=="error":return ["tool_error"]
        return []
    vals=candidates(obs)
    return vals[0] if len(vals)==1 else "unknown"

def reduce(trace):
    assert isinstance(trace.get("steps"),list)
    c=Counter();seen=set();last=None;mutation_seen=False
    for step in trace["steps"]:
        calls=step.get("tool_calls") or []
        if not isinstance(calls,list):continue
        for call in calls:
            if not isinstance(call,dict):continue
            name=call.get("function_name")
            if not isinstance(name,str):continue
            c["recorded_tool_requests"]+=1
            if name in ("edit_file","write_file"):
                mutation_seen=True
                c["native_edit_requests"]+=1
            if name!="run_command":continue
            c["shell_requests"]+=1
            args=call.get("arguments")
            cmd=args.get("command") if isinstance(args,dict) else None
            if not isinstance(cmd,str) or not cmd.strip():
                c["missing_command"]+=1;continue
            key=hashlib.sha256(cmd.encode()).digest()
            repeated=key in seen
            c["exact_repeat_requests"]+=int(repeated)
            c["adjacent_shell_repeat_requests"]+=int(key==last)
            seen.add(key);last=key
            labels,multi=command_labels(cmd)
            c["multi_segment_lexical"]+=int(multi)
            c["pre_mutation_shell_requests"]+=int(not mutation_seen)
            if "source_mutation" in labels:
                mutation_seen=True
                primary="mutation_hint"
            elif labels&{"explicit_test","inline_assert"}:primary="test_hint"
            elif labels&{"source_read","git_inspect"}:primary="read_or_git_inspect"
            elif labels&{"compile_lint"}:primary="lint_hint"
            else:primary="other_or_opaque"
            c["primary_"+primary]+=1
            c["repeat_"+primary]+=int(repeated)
            s=state(step.get("observation")) if len(calls)==1 else "unknown"
            c["response_"+s]+=1
            c["attributable_response"]+=int(s!="unknown")
            c["nonzero_"+primary]+=int(s=="nonzero")
    assert sum(c["primary_"+k] for k in ("mutation_hint","test_hint","read_or_git_inspect","lint_hint","other_or_opaque"))+c["missing_command"]==c["shell_requests"]
    return c

def smoke():
    assert state({"content":json.dumps({"status":"ok","details":{"exit_code":1}})})=="nonzero"
    assert state({"results":[{"content":json.dumps({"status":"ok","exit_code":0})}]})=="zero"
    assert state({"content":"unstructured output"})=="unknown"
    assert "source_mutation" in command_labels("python - <<'PY'\nfrom pathlib import Path\nPath('x').write_text('y')\nPY")[0]
    assert "source_mutation" not in command_labels("python - <<'PY'\ns='a'.replace('a','b')\nprint(s)\nPY")[0]
    assert command_labels("git grep x && sed -n '1,30p' y")[1]
    t={"steps":[{"tool_calls":[{"function_name":"run_command","arguments":{"command":"git grep x"}}],"observation":{"content":'{"details":{"exit_code":1}}'}}]*2}
    c=reduce(t);assert c["exact_repeat_requests"]==1 and c["response_nonzero"]==2

def run(root,previous):
    d=json.loads((root/RESULT).read_text());summary=assess(d,previous)
    ids=choose(previous);rows={(r["instance_id"],r["arm"]):r for r in d["results"]}
    traces={}
    for p in root.rglob("trace_*.json"):
        t=p.stem.removeprefix("trace_")
        if t not in ids:continue
        arms=[a for a in ("champion","shell_native") if a in p.relative_to(root).parts]
        if len(arms)!=1:raise ValueError("ambiguous trace arm")
        key=(t,arms[0])
        if key in traces:raise ValueError("duplicate trace")
        traces[key]=p
    assert set(traces)==set(rows),"trace coverage incomplete"
    groups=defaultdict(Counter)
    for (t,arm),row in rows.items():
        c=reduce(json.loads(traces[t,arm].read_text()))
        assert c["shell_requests"]==row["shell_requests"],"recorded shell count drift"
        c["episodes"]=1
        c["resolved"]=int(row["resolved"])
        c["scorer_calls"]=row["tool_calls"]
        c["call_count_exact_match"]=int(c["recorded_tool_requests"]==row["tool_calls"])
        c["patches"]=int(row["has_patch"])
        label="rescued" if rows[t,"shell_native"]["resolved"] and not rows[t,"champion"]["resolved"] else "other"
        groups[arm].update(c)
        groups[arm+"_"+label].update(c)
    return {"groups":groups,"n":len(ids),"reused":True,"raw_export":False,"model_inference":False,
            "scope":"lexical action hints and structured response metadata, no execution or semantic relevance judgment",
            "repeat_may_be_intentional":True,"nonzero_not_necessarily_error":True,"no_official_submission":True}

if __name__=="__main__":
    smoke()
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--previous",type=Path,required=True)
    a=p.parse_args();print("SHELL_AUDIT="+json.dumps(run(a.root,a.previous),sort_keys=True),flush=True)
