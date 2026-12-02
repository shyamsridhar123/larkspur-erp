# larkspur-erp

ERPNext v16.61.0 sandbox for **Larkspur Field Supply Co.**, a fictitious wholesale distributor of
irrigation supplies. Every company, person, and number here is made up. The repository is the
test bed for `ontofactory`, a software factory that takes a GitHub issue to a merged, deployed and
smoke-tested change. Microsoft Decision-1.1 picks each issue's lane from the issue text, and Claude
Code agents on Microsoft Foundry write the plan, the code and the fixes. The code graph and the
ontology of this repository's DocTypes feed the agents' briefs, impact lists and check rules.

| Path | What it is |
| --- | --- |
| `larkspur/` | The `larkspur` Frappe app (customizations on top of ERPNext) |
| `sandbox/` | Docker Compose sandbox derived from frappe_docker `pwd.yml`; `up.sh` creates the site and firm, `deploy.sh` releases a commit, `test-app.sh` runs the app's tests on a throwaway site (`--drop` removes that site) |
| `docs/policy/` | The firm's written business policies (the source decision cards are answered from) |
| `specs/` | PDD artifacts per work item: intent, build plan and receipt, plus decision cards and contracts for a proof-lane item such as LFS-1 |
| `tests/smoke/` | Smoke scenarios run against the live sandbox after each deploy; `observe.py` finds Error Log entries that are new since `factory-runs/errorlog-baseline.json` |
| `.ontofactory/config.toml` | The factory's settings for this repository: Decision-1.1 routing, the Claude Code engine, the test, deploy and smoke commands, and the simulated approver |
| `.ontofactory/vendor/` | The pinned ontofactory wheel that the `Factory verify` workflow installs |
| `.github/workflows/` | `ci.yml` runs the app's tests on a real site (the `Server` job); `factory-verify.yml` runs `ontofactory prove --ci --no-trusted-run` on every spec |

The factory keeps its run record, `factory-runs/lifecycle.json`, and its log,
`factory-runs/attempts.jsonl`, in the working copy and never commits them.

```bash
bash sandbox/up.sh        # first run: build image, create site, install app, bootstrap the firm
bash sandbox/deploy.sh    # release the current commit
bash sandbox/test-app.sh  # the app's tests on test.localhost, never the live site
python tests/smoke/run.py # smoke scenarios against http://localhost:8088
```

To run the factory on an issue here, see the ontofactory README. Approvals in this sandbox are
simulated, and every artifact says so.

Sandbox credentials in `sandbox/.env.example` are throwaway local values.
