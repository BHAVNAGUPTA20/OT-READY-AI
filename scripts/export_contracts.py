"""Write each agent's JSON-schema API contract to docs/contracts/."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from otready.agents.bid import BidAgent  # noqa: E402
from otready.agents.interface import InterfaceAgent  # noqa: E402
from otready.agents.orchestrator import Orchestrator  # noqa: E402
from otready.agents.spec import SpecAgent  # noqa: E402

out = ROOT / "docs" / "contracts"
out.mkdir(parents=True, exist_ok=True)
for a in (SpecAgent(), BidAgent(), InterfaceAgent(), Orchestrator()):
    (out / f"{a.name.lower()}.json").write_text(json.dumps(a.contract(), indent=2))
    print("wrote", out / f"{a.name.lower()}.json")
