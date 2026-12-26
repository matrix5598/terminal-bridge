import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from watcher import detect_prompt, rule_answer, Watch, load_rules
from guard import check
from pathlib import Path
CC_BASH = """
╭──────────────────────────────────────────────────────────╮
│ Bash command                                             │
│                                                          │
│   npm test                                               │
│   Run the test suite                                     │
│                                                          │
│ Do you want to proceed?                                  │
│ ❯ 1. Yes                                                 │
│   2. Yes, and don't ask again for npm test commands      │
│   3. No, and tell Claude what to do differently (esc)    │
╰──────────────────────────────────────────────────────────╯
"""
CC_EDIT = """ Edit file
 src/pricing.py
 Do you want to make this edit to pricing.py?
 ❯ 1. Yes
   2. Yes, allow all edits during this session (shift+tab)
   3. No, and tell Claude what to do differently (esc)
"""
CC_RISKY = CC_BASH.replace("npm test   ", "rm -rf ~   ")
YN = "Overwrite existing config? [y/N] "
NONE = "$ ls\nREADME.md  src\n$ "
ok=0; bad=0
def t(name, cond):
    global ok, bad
    print(("PASS " if cond else "FAIL ")+name); ok+=cond; bad+=not cond
p=detect_prompt(CC_BASH); t("bash prompt", p and p["kind"]=="choice" and p["options"][0]==("1","Yes") and "proceed" in p["question"].lower())
p2=detect_prompt(CC_EDIT); t("edit prompt", p2 and len(p2["options"])==3 and "edit" in p2["question"])
t("yes/no prompt", (detect_prompt(YN) or {}).get("kind")=="yesno")
t("no prompt on plain shell", detect_prompt(NONE) is None)
rules={"auto_answer":[{"session":"*","match":"make this edit","key":"1"}]}
t("rule answers safe edit", rule_answer(rules,"shop",p2,check)=="1")
t("rule ignores bash prompt", rule_answer(rules,"shop",p,check) is None)
rp=detect_prompt(CC_RISKY); rules2={"auto_answer":[{"session":"*","match":"proceed","key":"1"}]}
t("rule never answers risky prompt", rp is not None and rule_answer(rules2,"shop",rp,check) is None)
w=Watch(); R=load_rules(Path("/nonexistent")); R["idle_seconds"]=10; R["min_active_seconds"]=5
ev=[]
for i,txt in enumerate(["a","ab","abc","abcd"]): ev+=w.feed("s",txt,R,now=100+i*3)
ev+=w.feed("s","abcd",R,now=125)
t("idle after work", [e[0] for e in ev]==["idle"])
ev=w.feed("s","abcd",R,now=140); t("idle only once", ev==[])
w2=Watch(); e1=w2.feed("x",CC_BASH,R,now=1); e2=w2.feed("x",CC_BASH,R,now=3)
t("prompt reported once", [e[0] for e in e1]==["prompt"] and e2==[])
print(f"{ok} passed, {bad} failed"); sys.exit(1 if bad else 0)
