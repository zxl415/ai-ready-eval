# ai-ready-eval

**English** | [简体中文](https://github.com/zxl415/ai-ready-eval/blob/main/README.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](tests/check_no_deps.py)
[![CI](https://github.com/zxl415/ai-ready-eval/actions/workflows/ci.yml/badge.svg)](https://github.com/zxl415/ai-ready-eval/actions/workflows/ci.yml)

<!-- Replace zxl415 above with your GitHub username. Once published to PyPI, add:
     [![PyPI](https://img.shields.io/pypi/v/ai-ready-eval.svg)](https://pypi.org/project/ai-ready-eval/)
-->

**AI-readiness assessment for datasets**: an evidence-gathering probe, pluggable
assessment frameworks, level determination, and a prioritized remediation plan.

It answers one question: **can this dataset go straight into AI training and
deployment? What is missing? What should be fixed first?**

## What you get

Excerpt from [`examples/report.md`](examples/report.md) (120 synthetic records,
probe output before any human review):

```
## Summary

- Recommended level: L0 raw (provisional)
- L0 sub-status: processing started, below L1. Two L1 baseline items already meet
  or partially meet the bar (12 format consistency, 29 documentation completeness),
  so AI-oriented processing has begun. This is not what the guideline's L0 defines
  as "no systematic AI-oriented processing at all" — but the L1 anchors are not all
  met, so L1 is not awarded.
- Key gaps: 29 documentation completeness (partially met, L1 anchor);
  S1 missing-value handling (insufficient evidence, blocks L1);
  S2 outlier filtering (insufficient evidence, blocks L1)
- Evidence gaps: 40 items
- Distance to L1: anchor gaps 29, S1, S2, S3

## Remediation plan (ordered by what each item unlocks)

| Priority | Item                        | Problem                        | Unlocks      | Action                                  |
| -------- | --------------------------- | ------------------------------ | ------------ | --------------------------------------- |
| P0       | 29 documentation completeness | partially met, L1 anchor     | reach L1     | complete the data dictionary and collection spec, trace back to collection batches |
| P0       | S1 missing-value handling   | insufficient evidence, blocks L1 | reach L1  | produce per-field missing-rate stats and handling rules, keep before/after counts |
| P0       | 41 source legitimacy        | insufficient evidence, compliance veto | lift potential cap | complete the authorization chain per source |
```

Three things worth noticing:

- **The report is more than a level number.** It states why that level, what is
  missing for the next one, and which items are *unverified* rather than *not done*.
- **The large number of "needs verification" is by design.** The probe produces
  evidence, never verdicts. The excerpt is the initial state before human review;
  items converge once `judgment` is filled in.
- **The remediation plan is ordered by what each item unlocks**, not by item number.
  Ordered by number, an L0 dataset's first entries would be L4 anchors and the
  reader would not know where to start.

## Quick start

```bash
# Scan the data directory, create the assessment skeleton, backfill evidence
python3 scripts/probe.py --path ./data --init assessment.json \
  --dataset "my dataset" --target-task "instruction tuning"

# Determine the level and write the report
python3 scripts/score_readiness.py assessment.json --out report.md --json result.json
```

**Zero third-party dependencies** — standard library only, runs on bare `python3`.
Frameworks and probe rules are JSON, not YAML, so no dependency is pulled in just
to read a config file (skills get installed in many environments; "won't install"
is the most common failure mode).

## How it differs from similar tools

These are **differences in design orientation, not a ranking**. The three projects
solve different problems, and this one has real limitations (last row).

| | [AIDRIN](https://aidrin.org/) | [Snowflake AI-Ready Data](https://github.com/Snowflake-Labs/ai-ready-data) | **ai-ready-eval** |
|---|---|---|---|
| Form | PyPI package + web + CLI + MCP + Claude Code skill | Open-source agent skill + in-platform SQL checks | Agent skill + scripts + PyPI package |
| Measurement | Seven dimensions, quantitative scoring | 6 factors, 62 requirements, each scored 0–1 | **Anchors + veto items, no scoring** |
| When evidence is missing | Recorded as a low score | Recorded as a low score | **No level awarded, marked provisional** |
| Delivery vs design track | Not distinguished | Not distinguished | **Two tracks, conclusions never mixed** |
| Remediation | Built-in | Agent-guided, step-by-step approval | Plan only, never modifies data |
| Basis | Peer-reviewed (2024–2025) | Vendor open standard | **CAICT guideline + FAIR original text, with every operational mapping labeled** |
| Formats | CSV / Excel / JSON / Parquet / HDF5 / Zarr / ROOT | In-warehouse schema / table / column | JSON / JSONL / CSV / TSV / text |
| **Limitations** | — | — | **No binary formats (probe reports "unparsed"); no remediation; no web UI** |

> Verified against the three projects' public documentation on 2026-12-16.
> If anything is out of date, please open an issue.

Three choices that differ in orientation from the two above:

1. **Anchors and veto items instead of scoring.** The CAICT guideline states that
   dimensions are parallel; a weighted total hides single-dimension failures — a
   dataset scoring 0 on compliance and full marks elsewhere can still pass.
   Both AIDRIN and Snowflake use continuous scoring. That is a different route,
   not a mistake on their part.
2. **No level when evidence is missing.** A scoring system must fold "no evidence"
   into a number. This project treats "not checked" and "not done" as different facts.
3. **Separate delivery and design tracks.** Assessing a delivered dataset and
   assessing a product plan with no delivered artifact are different things.
   The design track can only state a "support ceiling", never "the dataset reaches Lx".

## Built-in frameworks

### `caict-2026` — CAICT *Guideline for Building High-Quality AI Datasets* (2026)

A Chinese national-level guideline: 7 dimensions, 47 indicators plus 7 supplemental
checks, levels L0–L4. **Levels are awarded.**

> **Scope note**: the level definitions come from the guideline. The
> indicator-to-anchor mapping, supplemental checks and veto items are
> **operational mappings made by this project, not CAICT's published criteria**.
> Reports and external material must say so. The guideline's "one assessment,
> nationally recognized" mechanism is still being built — never claim that an
> assessment has national recognition.

### `fair` — FAIR Guiding Principles (Wilkinson et al. 2016)

4 dimensions, 15 principles, each taken from
[doi:10.1038/sdata.2016.18](https://doi.org/10.1038/sdata.2016.18). **No levels.**

FAIR publishes principles only, with **no grading model**. This framework therefore
awards no level — inventing L0–L4 for it would imply an official scale exists.
It outputs per-dimension coverage, dimension-level gaps, and a remediation plan.

FAIR measures findability, accessibility, interoperability and reusability. That is
a different question from "can this go straight into AI training". Both can be run;
their conclusions do not substitute for each other.

### Adding a framework

Add `frameworks/<id>.json` and register it in `registry.json`. **No code changes.**
Automatic evidence gathering needs only `probes/<id>.json`.
Format spec: [`frameworks/README.md`](frameworks/README.md).

```bash
python3 scripts/validate_framework.py --check-docs   # self-consistency and doc drift
```

## The probe and its three hard rules

```bash
python3 scripts/probe.py --path ./data --out measurements.json
```

**1. The probe produces evidence, never verdicts.** Suggested judgments go into
`probe_hint`; `judgment` stays empty unless `--apply` is passed, and anything written
is tagged "probe suggestion, pending review".

**2. PII and content-safety items are capped at "needs verification".** Zero regex
hits does not prove the data is clean (only 5 fixed patterns are covered — names,
addresses and indirect identifiers are not). Non-zero hits do not prove real personal
data either. Hits are classified into *unverified* / *placeholder* / *technical artifact*.
Technical artifacts are recognized by numeric shape only, never by keywords like
"example" — keyword matching would discard real PII. Better to leave more items
unverified than to miss one.

**3. "Not found in this directory" is always "needs verification".** The artifact may
live in a data platform, a wiki, or CI. Only after a human confirms it does not exist
outside the directory may it be marked "not met".

The probe also cross-checks license statements: whether frontmatter, the license file
and the body text contradict each other.

## Install

Both forms share one source. Requires Python 3.8+, **no other dependencies**.

**pip** — local command line:

```bash
pip install ai-ready-eval        # PyPI
# or from the repo
pip install .

ai-ready-eval probe --path ./data --init assessment.json
ai-ready-eval score assessment.json --out report.md --json result.json
```

Subcommands map one-to-one onto the scripts: `probe` / `init` / `score` / `validate` /
`export-skill`, with identical arguments.

> A subcommand's `--version` is the **version of the dataset being assessed**, not the
> package version. Use `ai-ready-eval --version` for the package.

**Skill** — for agent platforms (`SKILL.md` follows the
[Agent Skills spec](https://agentskills.io/specification); frontmatter has only
`name` and `description`):

```bash
# skills.sh ecosystem: the CLI detects your agents and installs into the right place
npx skills add zxl415/ai-ready-eval

# or export from the pip package
ai-ready-eval export-skill ./ai-ready-eval
```

Or clone the repo:

```bash
git clone <repo> && cd ai-ready-eval
python3 scripts/probe.py --help
```

The two forms cannot drift: the pip package installs the repository as-is, keeping
`scripts/` and `frameworks/` as siblings, so the data-location logic needs no
per-form branching.

## Repository layout

```
ai-ready-eval/
├── SKILL.md                    # skill entry point
├── pyproject.toml              # pip packaging (zero dependencies)
├── __init__.py / cli.py        # package entry and subcommand dispatch
├── frameworks/                 # single source of truth for indicators
├── probes/                     # probe rules: measurements -> indicator-level evidence
├── profiles/                   # scenario baselines: pre-filled "not applicable"
├── references/                 # human-readable docs
├── scripts/                    # framework, probe, scoring, validation, export
└── tests/                      # 50 regression scenarios + zero-dependency guard
```

**No script hardcodes an indicator number** — indicators, anchors, veto items and
applicability conditions are all read from framework files.

## Tests

```bash
python3 tests/run_tests.py              # all 50 scenarios
python3 tests/run_tests.py grading      # grading regression only
```

All test data is synthesized by the scripts; no real data is included.

| Suite | Scenarios | Covers |
| --- | --- | --- |
| `grading` | 19 | dimension attribution, not-applicable mechanism, compliance caps, L0 sub-status, remediation ordering, post-cap upgrade guidance, legacy format |
| `fair` | 13 | ungraded mode, 15 principle ids, dimension gaps, not-applicable downgrade, invalid frameworks rejected |
| `probe` | 18 | PII three-way classification, narrow-window isolation, license conflict detection, framework matching, verdict caps |

## Contributing

- **New framework**: write `frameworks/<id>.json`, register it, run
  `validate_framework.py --check-docs`
- **New probe rule**: write `probes/<id>.json`; rules produce evidence and suggested
  verdicts, never conclusions
- **New profile**: write `profiles/<id>.json`, pre-filling items that are inherently
  not applicable to that scenario

Indicator definitions must be traceable to source text — the validator rejects
indicators without a `definition`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT, see [LICENSE](LICENSE).

## References

- CAICT, *Guideline for Building High-Quality AI Datasets* (2026), in Chinese.
  [PDF](https://www.caict.ac.cn/kxyj/qwfb/ztbg/202612/P020261208387426129978.pdf)
- Wilkinson, M. D. et al. (2016). *The FAIR Guiding Principles for scientific data
  management and stewardship*. Scientific Data 3:160018.
  [doi:10.1038/sdata.2016.18](https://doi.org/10.1038/sdata.2016.18)
