---
name: run-nyse-taq-benchmarks
description: Run the KX NYSE TAQ benchmark suite end-to-end. Use when the user wants to benchmark in-memory query engines (KDB-X, KDB-X SQL, Polars, DuckDB, chDB, Pandas, pykx) or compare KDB-X attributes/table formats on NYSE TAQ data — i.e. selecting a data SIZE, downloading PSV files, generating kdb+/Parquet databases, and running queryEngines.sh or kdbAttributes.sh and reading the PSV results.
---

# Run the NYSE TAQ Benchmarks

Guide a user through running this suite from a clean checkout to a populated
results PSV. The workflow has four ordered steps — **each depends on the
previous one**, so do not skip ahead. Confirm the user has completed (or wants
help with) each step before moving on.

The canonical reference is the project [README.md](../../../README.md); this
skill is the operational playbook for driving it. When a command or table here
disagrees with the README, the README wins — re-read it.

## Before you start: orient the user

Ask (or infer from the request) two things:

1. **Which benchmark?**
   - *In-memory query engine* (`benchmarks/inmemory/queryEngines.sh`) — compares
     KDB-X, KDB-X SQL, DuckDB, chDB, Polars (eager and lazy), Pandas, pykx.
     Needs **both** kdb+ and Hive-partitioned Parquet databases.
   - *KDB-X attribute / table-format* (`benchmarks/inmemory/kdbAttributes.sh`) —
     measures the impact of sort columns, `sym`/`time` attributes, and table-dict
     layout. Needs **only** the kdb+ database.
2. **What `SIZE`?** This controls download volume and memory needs (see Step 1).
   Larger sizes require more resources (network, disk, and memory) and take
   longer to run the benchmark. When unsure, recommend `small` for a first run,
   `tiny` for KDB-X Community Edition (it has a memory cap).
3. **Is the data already generated?** Steps 2–3 (download + DB generation) are
   the slow, expensive part and are often already done from a previous run. A
   common case is wanting to **re-run queries with different parameters** (e.g.
   other thread counts, a different engine subset, or a query-index filter) on
   data that already exists. Always check this **before** Step 1 — see the next
   section.

## Before you start: is the data already there?

Do **not** assume a clean checkout. Ask the user whether they want to start from
scratch or reuse existing data, and verify on disk. The expected layout is
`${NYSEBENCHMARKDIR}/${SIZE}/{kdb,parquet/rowgroup}` (set `NYSEBENCHMARKDIR` and
`SIZE` first — see Steps 1–2).

```bash
# What sizes / formats already exist?
ls -d ${NYSEBENCHMARKDIR}/*/ 2>/dev/null
du -sh ${NYSEBENCHMARKDIR}/${SIZE}/kdb ${NYSEBENCHMARKDIR}/${SIZE}/parquet/rowgroup 2>/dev/null
```

Decide where to enter the workflow:

- **Start from scratch** (nothing exists, or the user wants a fresh dataset) →
  do Steps 1–4 in order.
- **Reuse existing data** (the directories above are populated for the chosen
  `SIZE`, and the data format matches the benchmark — kdb+ for either benchmark,
  Parquet additionally for the query-engine benchmark) → **skip Steps 2–3 and go
  straight to [Step 4](#step-4--run-the-benchmark)**. This is the right path when
  the user just wants to re-run with different thread counts or other query
  parameters. Still confirm `SIZE` and `DATADATE` match what was generated, and
  that the format required by the chosen benchmark is present.
- **Partially present** (e.g. kdb+ exists but Parquet does not, and the
  query-engine benchmark needs both) → run only the missing part of Step 3, then
  go to Step 4.

If unsure whether the on-disk data is complete/valid, regenerate the missing
format rather than guessing — a half-generated DB causes confusing failures.

## Prerequisites

Check these before running anything; a missing one causes a confusing
mid-pipeline failure:

- **KDB-X (`q`) installed and on `PATH`** — required for the kdb+ parser and all
  kdb/sql runs. The suite relies on modules, so KDB-X is required; it does not
  run on kdb+ versions prior to 5.0. See
  https://code.kx.com/kdb-x/get_started/kdb-x-install.html
- **`uv`** (Astral) — runs every Python engine and the Parquet parser.
  https://docs.astral.sh/uv/getting-started/installation/
- **Git submodule initialized** — the suite calls scripts from the KDB-X taq
  module:
  ```bash
  git submodule update --init --recursive
  ```
  For the kdb+ parser, the taq module's own dependencies must also be installed
  to the standard KX module path (see the README's *kdb+ Parser* section).
- **KX OS module** (`kx.os`) — the q scripts read environment variables and run
  programs with it. https://code.kx.com/kdb-x/modules/os/os.html
- **`/usr/bin/time`** (GNU time) and **`iostat`** (package `sysstat`) — used by
  the drivers and the KDB-X runner. Usually installed already; `IOSTAT=false`
  does without `iostat`.
- **`numactl`** — only if the user wants NUMA pinning via `NUMANODE` (optional).
- Disk space and RAM matching the chosen `SIZE` (see the Disk/Memory columns below).

## Step 1 — Select a data size

```bash
export SIZE=tiny   # tiny | small | medium | large | xlarge | full
```

Statistics below are for data from 2026-04-01 (see the README's *Step 1* table):

| `SIZE`   | Use for                                    | Symbol first letters | Memory (GB) | Disk (GB) | # quote symbols | # quotes      |
| -------- | ------------------------------------------ | -------------------- | ----------: | --------: | --------------: | ------------: |
| `tiny`   | pipeline testing, KDB-X Community Edition  | Z                    | 1           | 1         | 259             | 9,422,051     |
| `small`  | pipeline testing / quick familiarization   | X–Z                  | 17          | 9         | 909             | 143,336,607   |
| `medium` | first realistic run                        | T–Z                  | 70          | 39        | 4,018           | 588,006,863   |
| `large`  | unlimited license, limited RAM             | P–Z                  | 142         | 83        | 8,964           | 1,283,196,520 |
| `xlarge` | large machine                              | I–Z                  | 153         | 124       | 15,127          | 1,901,235,410 |
| `full`   | most thorough                              | A–Z                  | 296         | 187       | 26,396          | 2,860,612,301 |

> **Warning:** `tiny` and `small` are not representative of client data volumes —
> use them to check the pipeline runs end-to-end, not to draw conclusions from
> query results.

You are not limited to these presets: both parsers accept an arbitrary
first-letter interval via `-letters` (e.g. `C-G`) — see the README's *Custom
sizes* section.

`SIZE` must stay consistent across every later step — the parameter files in
`artifacts/parameters/${SIZE}` and the symbol subset all key off it. If the user
changes `SIZE`, re-run Steps 2–3.

## Step 2 — Download the PSV files

```bash
export NYSEBENCHMARKDIR=$PWD/DATA   # where PSVs + DBs live (under the repo's DATA dir, gitignored)

# Latest available date on the NYSE FTP server:
export DATADATE=$(curl -s https://ftp.nyse.com/Historical%20Data%20Samples/DAILY%20TAQ/ \
  | grep -oE 'EQY_US_ALL_TRADE_2[0-9]{7}' | grep -oE '2[0-9]{7}' | head -1)

./external/kx/taq/scripts/downloadTAQ.sh \
  --csvdir ${NYSEBENCHMARKDIR}/${SIZE}/psv --dates ${DATADATE} --size ${SIZE}
./external/kx/taq/scripts/preparePSVs.sh \
  --csvdir ${NYSEBENCHMARKDIR}/${SIZE}/psv --dates ${DATADATE} --size ${SIZE}
```

Notes:
- Downloads use `curl -C` and **resume** if interrupted — safe to re-run.
- If the user already has the gzipped TAQ files (e.g. saved to S3 because NYSE
  only keeps a date for a few months), copy them into the `psv` directory and
  run only `preparePSVs.sh`.
- `${DATADATE}` is reused by every later command; keep it exported in the session.
- This is the slow, network-heavy step. Do **not** delete the `psv` directory
  until the binary databases are generated and verified (Step 3).

## Step 3 — Generate the binary database(s)

`./generateDB.sh <csvdir> <dstdir> <date>` wraps the kdb+ and Parquet parsers;
the format is chosen by the `DATAFORMAT` env var.

**Which format does each engine need?** For the query-engine benchmark the
required format depends on the `--engines` subset — the KDB-X engines read kdb+,
the Python dataframe/SQL engines read Parquet:

| `--engines` value | Engine | Required format |
| --- | --- | --- |
| `kdb` | KDB-X (q-sql) | kdb+ |
| `kdbxsql` | KDB-X SQL | kdb+ |
| `pykx` | KDB-X Python (`pykx`) | kdb+ |
| `duckdb` | DuckDB | Parquet |
| `chdb` | chDB (embedded ClickHouse) | Parquet |
| `polars` | Polars — two solutions, `Polars (Eager)` and `Polars (Lazy)` | Parquet |
| `pandas` | Pandas | Parquet |

So generate only kdb+ if restricting to `kdb`/`kdbxsql`/`pykx`, only Parquet if
restricting to `duckdb`/`chdb`/`polars`/`pandas`, and **both** for the default
(all engines). The attribute benchmark always needs kdb+ only.

**For the query-engine benchmark with all engines — generate BOTH formats:**
```bash
DATAFORMAT=kdb ./generateDB.sh \
  ${NYSEBENCHMARKDIR}/${SIZE}/psv ${NYSEBENCHMARKDIR}/${SIZE}/kdb ${DATADATE}

SYMBOLSTOREDAS=ROWGROUP DATAFORMAT=parquet ./generateDB.sh \
  ${NYSEBENCHMARKDIR}/${SIZE}/psv ${NYSEBENCHMARKDIR}/${SIZE}/parquet/rowgroup ${DATADATE}
```

**For the attribute benchmark — kdb+ only:**
```bash
DATAFORMAT=kdb ./generateDB.sh \
  ${NYSEBENCHMARKDIR}/${SIZE}/psv ${NYSEBENCHMARKDIR}/${SIZE}/kdb ${DATADATE}
```

The benchmark scripts expect the layout `${NYSEBENCHMARKDIR}/${SIZE}/{kdb,parquet/rowgroup}`,
so keep these exact destination paths.

Once binaries exist and a benchmark has run cleanly, the PSVs can be reclaimed:
```bash
rm -rf ${NYSEBENCHMARKDIR}/${SIZE}/psv
```

## Step 4 — Run the benchmark

`--db-dir` is the per-size directory (`${NYSEBENCHMARKDIR}/${SIZE}`), **not** the
`kdb`/`parquet` subdirectory — the scripts append those themselves.

Results are written under the directory given by `--result-dir`. Use a per-run
subdirectory (e.g. a timestamp) so successive runs don't overwrite each other.

### Query-engine benchmark
```bash
export NUMANODE=0   # optional: pins CPU+memory to NUMA node 0 via numactl
TESTTIME="$(date +%Y%m%d_%H%M)"
./benchmarks/inmemory/queryEngines.sh \
  --db-dir   ${NYSEBENCHMARKDIR}/${SIZE} \
  --param-dir ./artifacts/parameters/${SIZE} \
  --datadate ${DATADATE} \
  --threads  "0 4 16 64" \
  --result-dir ./results/inmemory/${SIZE}/${TESTTIME}
```

### Attribute / table-format benchmark
```bash
export NUMANODE=0
TESTTIME="$(date +%Y%m%d_%H%M)"
./benchmarks/inmemory/kdbAttributes.sh \
  --db-dir   ${NYSEBENCHMARKDIR}/${SIZE} \
  --param-dir ./artifacts/parameters/${SIZE} \
  --datadate ${DATADATE} \
  --threads  "0 4 16 64" \
  --result-dir ./results/inmemory/${SIZE}/${TESTTIME}
```

### Arguments

Mandatory: `--db-dir`, `-p/--param-dir`, `-d/--datadate`.

Optional:
| Flag | Meaning | Default |
| --- | --- | --- |
| `-t`, `--threads` | space-separated secondary-thread counts to test; each engine runs once per value (`0` = no secondary threads) | `"1 4"` |
| `-e`, `--engines` | (queryEngines only) comma-separated subset of `kdb,kdbxsql,duckdb,chdb,polars,pykx,pandas` | all |
| `-s`, `--solutions` | (queryEngines only) comma-separated subset of the named variants within those engines, or `"ALL"` for every variant. Polars contributes `Polars (Eager)` and `Polars (Lazy)`; picking the `polars` engine alone runs neither unless one of those names is selected | `"KDB-X,DuckDB (Index),Polars (Lazy),Pandas"` |
| `-i`, `--idx` | run a subset of queries: `42`, `32,42,50`, or range `40-44` | all |
| `-q`, `--query-output-dir` | persist each solution's query outputs as `queryoutput_<idx>.csv` (per-solution subdir, e.g. `Polars_Eager_`) for cross-engine correctness checks | not persisted |
| `-r`, `--result-dir` | directory for the merged `results.psv`, plus per-solution stats (`<solution>/stats.yaml` + `os.txt`) and `environment.yaml` | `./results/inmemory` |
| `-h`, `--help` | usage | — |

Tips for narrowing a run while iterating:
- Use `--engines kdb,duckdb` and `--idx 40-44` to do a fast sanity run before a
  full sweep.
- Pin engine library versions by editing the inline script metadata in
  `pysrc/queryrunner/main.py` (e.g. `"pykx==4.0.0"`).
- `NUMANODE` launches every engine under `numactl -N <n> -m <n>`. Leave it unset
  on machines without NUMA or when pinning is not wanted.
- Engine-specific env vars are read at runtime — `export` them before launching.
  Notably `SYMENUMBYTABLE` (`duckdb`, default `false`): when `false` a single
  shared `sym_enum` is applied to all three tables; when truthy (`true`/`1`/`yes`)
  each table gets its own ENUM built from only its distinct symbols.
- To verify engines return equivalent results, pass `-q/--query-output-dir` to
  persist per-engine outputs, then compare two engines with
  `q src/compareOutput.q -querymeta ... -queryoutput1 <dirA> -queryoutput2 <dirB>`.
  See the README's *Verifying Query Output Correctness* section.

## Reading the results

Both scripts emit one merged **pipe-separated (PSV)** file, `results.psv`, in the
`--result-dir`: a header row, one row per query, plus setup rows. Key columns:

- `runner` / `engine` — harness and engine (e.g. `KDB-X`/`kdb`, `Python`/`duckdb_con`).
- `solution` — distinguishes runs of the same engine with different sort/index
  options (e.g. `kdb`, `kdbParted`, `kdbTimeSorted`, `kdbTableDict`).
- `sortcols` / `indexon` — sort columns and applied attribute (`sym`, `time`, …).
- `threadcount` — secondary threads used (`0` = none).
- `idx` — query index. Positive = a benchmark query; non-positive = setup:
  `0` load partition, `-1` transform, `-2` sort, `-3` index.
- `status` — `success`, `error`, `idxfiltered`, `tagfiltered`, or `instrumentfiltered`.
- `run1timeNS` (cold) / `run2timeNS`, `run3timeNS` (warm) — each query runs
  3×; `run3memKB` is peak memory of run 3; `ressizeKB` is result size.
  IO columns should be ~0 for these in-memory benchmarks.

When comparing engines, compare warm runs (`run2`/`run3`) at the same
`threadcount` and `idx`. Per-table stats and OS `time -v` output land in
per-solution subdirectories of `--result-dir` (`<solution>/stats.yaml` and
`<solution>/os.txt`).

## Troubleshooting

- **`command not found: q` / `uv`** — install the missing prerequisite (above).
- **`downloadTAQ.sh: No such file`** — the submodule isn't initialized; run
  `git submodule update --init --recursive`.
- **kdb+ parser errors about missing modules** — the taq module's dependencies
  aren't on the KX module path; see the README *kdb+ Parser* section.
- **`No result PSV files found … nothing to merge`** — every engine run failed
  (often a missing DB or wrong `--db-dir`). Re-check Step 3 produced
  `${SIZE}/kdb` and/or `${SIZE}/parquet/rowgroup`.
- **Out-of-memory on `medium`+ with Community Edition** — drop to `small`, or use
  a non-Community KDB-X license.
- A single engine erroring shows up as `status=error` rows rather than aborting
  the suite — inspect those rows and the per-solution `os.txt` under
  `--result-dir` for the cause.
