# larkspur-erp

ERPNext v16 sandbox for **Larkspur Field Supply Co.**, a fictitious wholesale distributor of
irrigation supplies. Every company, person, and number here is made up. The repository is the
test bed for `ontofactory`, a software factory that combines an AST graph, a lifecycle ontology,
and decision-model routing with Proof-Driven Development gates.

| Path | What it is |
| --- | --- |
| `larkspur/` | The `larkspur` Frappe app (customizations on top of ERPNext) |
| `sandbox/` | Docker Compose sandbox derived from frappe_docker `pwd.yml`; `up.sh` creates the site and firm, `deploy.sh` releases a commit |
| `docs/policy/` | The firm's written business policies (the source decision cards are answered from) |
| `specs/` | PDD artifacts per work item: intent, decision cards, contracts, build plan, receipt |
| `tests/smoke/` | Smoke scenarios run against the live sandbox after each deploy |
| `factory-runs/lifecycle.json` | The factory's record of every work item and stage |

```bash
bash sandbox/up.sh        # first run: build image, create site, install app, bootstrap the firm
bash sandbox/deploy.sh    # release the current commit
python tests/smoke/run.py # smoke scenarios against http://localhost:8088
```

Sandbox credentials in `sandbox/.env.example` are throwaway local values.
