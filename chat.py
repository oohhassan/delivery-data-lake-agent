"""Chat in the terminal: python chat.py"""

from agent import settings
from agent.graph import answer_approval, ask, build_graph, waiting_for_approval
from agent.lake import Lake
from agent.load_lake import load_lake

print("Loading the data lake...")
lake = Lake()
load_lake(lake)
graph = build_graph(settings.get_model(), lake)
print(f"Ready. Model: {settings.MODEL or 'demo mode (fixed rules, no AI)'}. Press Enter on an empty line to stop.\n")

while text := input("You: ").strip():
    out = ask(graph, text)
    while waiting := waiting_for_approval(out):
        reply = input(f"Approve {', '.join(waiting)}? (yes/no): ")
        out = answer_approval(graph, out, reply.strip().lower() == "yes")
    for step in out["steps"]:
        print(f"   - {step}")
    if out.get("sql"):
        print("\n" + out["sql"] + "\n")
    if out.get("result"):
        print("   " + " | ".join(out["result"]["columns"]))
        for row in out["result"]["rows"][:10]:
            print("   " + " | ".join(str(v) for v in row))
    print(f"\nAgent: {out['messages'][-1].text}\n")
