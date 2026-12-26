import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from skillevo.merge import merge

status,merged=merge(**json.loads(sys.stdin.buffer.read()))
print(json.dumps(dict(status=status,merged=merged)))
