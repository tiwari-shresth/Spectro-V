# MemoryMesh v0.2

**AI-assisted, local working draft for SpectoV AI challenge SNH-AI-03.**
Review, adapt, and understand this starter before deciding whether to submit. Disclose assistance and technologies per the [organizer's official rules](https://snh.hiringspectov.com/rules/). It is independent of CareSync. The fictional Harbor Helpdesk data is bundled; no employer, customer, patient or other private data is included or needed.

## Start

Requires Python 3.10+ (verified on Python 3.12). No pip install, API key, or network connection. Run this from the repository root (or from the extracted `memorymesh` folder if using the ZIP).

```sh
python3 app.py
```

Open **http://127.0.0.1:8765** on the same computer. Use `--port 8766` if that port is busy. Changes persist to `local-state.json` after the first successful new claim. For an untouched demo, run `python3 app.py --state ./fresh-demo.json` and start with a filename that does not exist.

Click **Current**, **Historical**, and **Contradiction** in that order. Current returns 30 days; Historical returns 14 days and explains when it ceased to be valid; Contradiction shows the two sources and deliberately gives no answer. Try changing the context to `Marketplace` for the current return window: 21 days. Try the optional shortcut: **What was the return window for Harbor Helpdesk in UK web as of 2026-11-10?** It parses one documented sentence pattern and shows the exact fields used; it does not guess unsupported queries. Compare the graph's revision, conflicting evidence and dependency links. Then add `45 days` as an explicit later revision of the `30 days` return-window claim and query after its effective date. The dependent refund reminder no longer has valid supporting evidence.

## What the engine does

`Structured claim → validate/reconcile → local claim graph → effective-date retrieval → answer + evidence`

- The key is (entity, attribute, context). Other contexts coexist without leaking into a query.
- Claims are immutable. An explicit revision ends the targeted claim when the replacement begins; a date is either before or at/after that boundary, never both. A newer source never silently wins just because it is new or more confident.
- Repeated identical evidence is deduplicated; a different source supporting the same value is preserved. Contradictory active claims cause abstention. A prerequisite must still be valid and undisputed. A conflicting active claim makes derived answers abstain rather than carrying the conflict downstream as fact.
- Sources and editable confidence scores are visible. Confidence is a supplied heuristic, not a measured probability; it does not resolve contradictions.
- Implementation: Python standard library, a local HTTP API, atomic JSON persistence, and plain HTML/CSS/JavaScript. This is a symbolic reasoning baseline. It does not extract facts from arbitrary prose, authenticate sources, deploy publicly, or use an LLM. Do not represent it as trained ML, semantic retrieval, or a production service.

## Verify and measure

```sh
python3 -m unittest -v
python3 benchmark.py
```

The benchmark exercises the actual localhost HTTP endpoint for three representative scenarios, with three warmups and 30 samples each. It measures request through JSON decode, not browser rendering or external-network time. The app also displays its own browser request/decode and server timings. Results in `benchmark-example.json` are local example results; rerun on the machine used for your demo. Models, model tokens, training, GPUs and datasets beyond the synthetic fixtures are not applicable. Do not infer throughput or production latency from this six-claim sample.

Before submission: adapt the example and run it yourself, add an applied scenario, record your real results, explain the conflict decision and gaps, and prepare the deck, source link and demo video. Project code `SNH-AI-03` identifies the public MemoryMesh challenge; confirm the exact submission Project ID if organizer instructions use a separate identifier.
