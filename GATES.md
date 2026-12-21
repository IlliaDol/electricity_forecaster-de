# Gates: DE-LU forecaster v1 follow-up changes

OWNS: forecaster/**, tests/**, .github/workflows/daily_forecast.yml, README.template.md, README.md, forecast.png, docs/**, GATES.md

Scope: Implement the five owner-requested changes — DST-aware summer cron, day-ahead wind/solar features, fetch retry with gap repair, benchmark-tuned model defaults, and forecasting the last published day — without weakening existing contracts.

- [x] G1: price fetch retries transient failures, repairs short gaps and rejects long gaps
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_prices.py -q && echo PRICES_CONTRACT_PASSED
  EXPECT: PRICES_CONTRACT_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=3dcce527d228d96686829d37fdb8f95115cfc8321f3820437a7d42a18dd15f22; exit=0; EXPECT=matched; output-sha256=f33bf929f1d47905cd417f27063e0a97848260b46e583df32a03460ed47c0bb9; output-bytes=125; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G2: the model accepts aligned wind/solar features and rejects misaligned ones
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_model.py -q && echo MODEL_EXOG_PASSED
  EXPECT: MODEL_EXOG_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=8d9182634c027d05d55a924c9ed8fc24635f0302166a31259105ca738bbf58a8; exit=0; EXPECT=matched; output-sha256=357cefbaed7d153ca1791121f6873280eaf34468339ff14a7f1a74ec6c88d36f; output-bytes=120; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G3: the pipeline forecasts the last published day, falls back without features and writes outputs
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_cli.py tests/test_chart.py tests/test_report.py tests/test_recommend.py -q && echo PIPELINE_TESTS_PASSED
  EXPECT: PIPELINE_TESTS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=2e4e70c8071cf30de52e5d2af13a5cff6d3c3811603a76d0803a04128ec46827; exit=0; EXPECT=matched; output-sha256=c8e6af5c3569e73c27270ebc58bbeac3b026865eb7094292e929db3c54b87ec3; output-bytes=124; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G4: the workflow schedules both UTC crons and gates every later step on the Berlin 18:00 hour
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_workflow.py -q && echo WORKFLOW_GUARD_PASSED
  EXPECT: WORKFLOW_GUARD_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=81c61186da78f59408a2b9152c7a8fe037144e9b8ffe26aed113ef07f300240f; exit=0; EXPECT=matched; output-sha256=c202a8035b7ea705920c88c8f1cdc38f540792ab2bc090c8aea6412db24fe76f; output-bytes=123; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G5: the full offline test suite passes
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo ALL_OFFLINE_TESTS_PASSED
  EXPECT: ALL_OFFLINE_TESTS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=94972e8b8da852fdc7010dba9ec361c4a2b519ea8558c22890fbedad2d820e89; exit=0; EXPECT=matched; output-sha256=cd4e5f1c15097e136e464957b351b33a314c6caee5932b0a711fc0c10867c860; output-bytes=208; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G6: a live run writes README.md and forecast.png and prints the recommendation
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 forecast.py && echo LIVE_RUN_PASSED
  EXPECT: LIVE_RUN_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=93404064cd7afa7838508626d07eee84f0b0c2f6010f22e0443e1b1e32810be3; exit=0; EXPECT=matched; output-sha256=e6fb76b805a3733d3a31c9af6b76ceac501f269213a5de566ceecc3cc367f40f; output-bytes=191; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G7: benchmark results on live data justify the chosen default spec, history and folds
  EVIDENCE: bench_run.py on 59 live days (2026-10-24..2026-12-21) with 5 rolling folds (120 h): no-exog (0,1,1)(0,1,1,24) pooled RMSE 3.568 ct/kWh at 1.38 s/fit (lowest among 4 specs; naive 3.511); exog 5.071 at 4.25 s/fit for the same spec (5.025-5.121 across specs, 4.25-6.35 s/fit); folds 3/5/7 -> 2.908/3.568/3.683; history 30/45/59 -> 4.449/3.833/3.568; 14-fold spot check 5.301 vs exog 5.544. Owner chose to keep wind/solar features on; defaults (0,1,1)(0,1,1,24), 60 days, 5 folds recorded in docs/architecture.md and docs/architecture.html.

- [x] G8: architecture docs, README template and visual docs describe the implemented behavior
  EVIDENCE: README.template.md, docs/architecture.md (all placeholders filled), docs/architecture.html, docs/file-map.html and docs/repo-map.notes.json rewritten for retry/gap repair, wind/solar features, hybrid forecast day, dual-cron Berlin-18:00 guard, benchmarked defaults and 80 tests; docs/repo-map.html regenerated; placeholder and stale-text grep clean.
