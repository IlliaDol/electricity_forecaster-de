# Gates: repo-map multi-branch views

Scope: add `git branch -a` listing with the current branch marked, per-branch pages, an in-page branch selector to the repo-map skill, then regenerate the repo's maps; vendor the generator and add the Repository map workflow that commits updated maps on every push.

- [x] G1: `--branches` writes one page per branch and a combined page with the branch payload
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\test_branches.py" && echo BRANCHES_FIXTURE_PASSED
  EXPECT: BRANCHES_FIXTURE_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=6fb3b503ed284cee7dec5b41e25b4dcef1302787829304e1bb5f7ac88adb2c19; exit=0; EXPECT=matched; output-sha256=8ee76a3e2f360703bee364f8b030fb2681048f96dfe0043175f612ce62745c88; output-bytes=1231; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G2: the generated page lists branches (current marked) and its selector switches branch data
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\test_branches_cdp.mjs" && echo BRANCHES_CDP_PASSED
  EXPECT: BRANCHES_CDP_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=57af95179953ad03638b4b9468223115e71cbafd062545ed9fa0361be442710e; exit=0; EXPECT=matched; output-sha256=ec932e52a5c2f9c8528ebc1df1aab00f145c23871b1a113c1f37a72eee72696e; output-bytes=686; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G3: repo pages regenerated: repo-map.html, repo-map.main.html, project-map.html with branch list
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && echo REPO_PAGES_PASSED
  EXPECT: REPO_PAGES_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=4697cbcde9d3a1a274a0eedfd51fae95a9ae59aa507b384e0e36b3ba20c86957; exit=0; EXPECT=matched; output-sha256=2be516f003f38362eab6ba3f664864ebe2bc3df8f61a26f5824a4489059c58a1; output-bytes=760; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G4: project-map.html keeps tabs, draggable boxes, persistence and reset after regeneration
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && echo PROJECT_MAP_CDP_PASSED
  EXPECT: PROJECT_MAP_CDP_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=8c42fb04fd4e82323374c4d130a0e7be6fdaeb09896114daff73e2b07a0ade07; exit=0; EXPECT=matched; output-sha256=547c4f428fed5bcbcda0f25d10fc04c0dc0fa43df7c6d0d5a7907ba72652cba9; output-bytes=1031; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] G5: skill docs describe --branches, the branch list and the selector
  EVIDENCE: repo-map SKILL.md documents --branches (per-branch pages, temporary worktrees, selector), the branch list with current marked, the multi-branch verification step and the per-branch files written.

- [x] H1: workflow contract tests pin triggers, all-branch fetch, vendored tools and commit-back
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_repo_map_workflow.py -q && echo REPO_MAP_WORKFLOW_PASSED
  EXPECT: REPO_MAP_WORKFLOW_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=c74264b79e9312f1eb8487d76a3c191cd97f0d201a1c4b87b62ea789213733a7; exit=0; EXPECT=matched; output-sha256=8b66abb6890c1024baab4bb1e1cfc542fa27225fbc167cb008ee3f62b11f782c; output-bytes=126; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] H2: vendored tools regenerate the repo maps from any working directory
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_vendored_toolchain.py" && echo VENDORED_TOOLCHAIN_PASSED
  EXPECT: VENDORED_TOOLCHAIN_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=5646b96905d7ce5dc4903a974762cf31c270f674537d8d512790352bcb973b0d; exit=0; EXPECT=matched; output-sha256=e4162139a24f093ecb13f464fb2b9ae24d5e3222aa814248e260992c4e0bffbb; output-bytes=570; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] I1: repository-map workflow deploys docs/ to GitHub Pages from main behind ENABLE_PAGES
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_repo_map_workflow.py -q && echo REPO_MAP_PAGES_PASSED
  EXPECT: REPO_MAP_PAGES_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=3a7b5e835a7532162a8d510bfcd0fe163b96dd3d4cf68b245c8761f99a4baa8f; exit=0; EXPECT=matched; output-sha256=fcb83c8d7eb835e39ceee363500a17f08012825114a96e64f74a73860c6303b2; output-bytes=123; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] I2: changes committed and pushed; Repository map workflow runs on main; Pages state known
  EVIDENCE: pushed a59c22f (workflow deploy job gated on vars.ENABLE_PAGES); Repository map run 50798219666 succeeded - map job regenerated and committed maps a8bc91f, deploy job skipped (ENABLE_PAGES unset); gh api POST pages returned 422 "current plan does not support GitHub Pages for this repository" (private repo, free plan; Pages 404). Deploy activates after the repo is made public or the plan supports Pages, Pages Source is set to GitHub Actions, and the repository variable ENABLE_PAGES=true is added.

- [x] J1: live dashboard markup and workflow pins pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_repo_map_workflow.py -q && echo LIVE_DASHBOARD_TESTS_PASSED
  EXPECT: LIVE_DASHBOARD_TESTS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=d7f9d6dd0497af7f5d9ed8c3eb2b27657294c9175caef776ef4bcbf5c0e9c140; exit=0; EXPECT=matched; output-sha256=63ca26155acc95b8e1de0afb6b0cbb6aee2adc941c801ccc03e21d412d359558; output-bytes=129; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] J2: dashboard renders README data, auto-updates on change, handles offline and chart zoom
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\dashboard_cdp.mjs" && echo DASHBOARD_CDP_PASSED
  EXPECT: DASHBOARD_CDP_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=aaf11287c4046784b0920d9f2d26ce1affeb054cf7db9b6afbd0dabb660bd47a; exit=0; EXPECT=matched; output-sha256=b88b5c95b27aa3cb443faf0696bb96b46ddd3d9ff83c7b77feb7865a1d97805d; output-bytes=578; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] J3: dashboard pushed and live at the Pages root reading the current README/forecast
  EVIDENCE: pushed 803bbec; Repository map run 50800409574 succeeded (map + deploy); headless check of https://illiadol.github.io/electricity_forecaster-de/ rendered the live dashboard from raw README/forecast.png (2026-12-22, 02:00–05:00, 14.44 ct/kWh forecast, RMSE 3.57 vs naive 3.51, 5 folds · 120 h, chart + zoom, no console errors); J2 proves focus refresh picks up changed README data, published-source badge, offline retention.

- [x] K1: forecast.json export, CLI writes it atomically, daily workflow commits it
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_report.py tests/test_cli.py tests/test_workflow.py -q && echo FORECAST_JSON_TESTS_PASSED
  EXPECT: FORECAST_JSON_TESTS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=aa503d6351335c68aaa9da05859ba971f690cd7ccd70d5b3a05dbe26936dc341; exit=0; EXPECT=matched; output-sha256=c95922fbe19733cd63153f8aa7a053823d7f3480991b20fc411881304157bbf5; output-bytes=130; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] K2: price graph page renders history, forecast band, window, hover, ranges, pan, zoom, refresh and offline
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\prices_cdp.mjs" && echo PRICES_CDP_PASSED
  EXPECT: PRICES_CDP_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=c7c06b2b573dc6d9411b5daf0d08b11d84458123c72c342302fbcce574c561c2; exit=0; EXPECT=matched; output-sha256=68563a5bcc53eb2b2e0746a6e2780684b1302351c0235f78838be70deac1217b; output-bytes=875; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] K3: price page and trimmed graph pages deployed live; forecast.json readable from the public repo
  EVIDENCE: pushed fe149fa; Repository map run 50803164906 success (map + deploy); live headless verification: prices.html renders the interactive SVG chart from raw forecast.json (Cheapest 3 h · 2026-12-22 00:00–03:00 · 14.56 ct/kWh · published prices; RMSE 3.54 vs naive 3.32, 5 folds/120 h; hover tooltip works), index.html shows the same run with a Price graph link, and project-map.html/repo-map.html contain no Selection/Entry points/External services/Environment panels.

- [x] L1: GBDT model, calibrated band, speculative outlook and SARIMAX window tests pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo GBDT_SUITE_PASSED
  EXPECT: GBDT_SUITE_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=c180b21c171c250556ec5154dc0422f647244f7b8ab77efad7c7ea07cf0693d4; exit=0; EXPECT=matched; output-sha256=11b42abd9855a6697c47e98e8fda921093ec10ba98a46dcf328fd01783bf4528; output-bytes=202; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] L2: 28-fold rolling benchmark and band calibration measured on 3-year cached data
  EVIDENCE: 2026-11-24..2026-12-21 pooled hourly RMSE: naive 11.069; SARIMAX(60 d) 9.552; SARIMAX(365 d) 9.410; SARIMAX(60 d)+wind/solar 9.057; GBDT calendar+lags 9.278; GBDT load-only 9.203; GBDT wind/solar-only 7.358; GBDT full 365 d 6.436; 730 d 5.565; 700-iter 5.256; regularized 5.477; GBDT full 1095 d 5.278 (-52.3%, better on 23/28 days). 90-day: GBDT full 4.216 vs naive 8.041 (70/90 days), w365 4.669, load-only 7.084. Quantile band raw coverage 80.4% at width 10.49; centred on the mean with x1.35 width gives 95.4% coverage (width 14.15, 26/28 days >=90%). Production build_feature_frame matched the benchmark frame on 0 mismatched cells and gbdt_forecast matched the benchmark fold mean exactly (max diff 0.0).

- [x] L3: live 3-year forecast run writes README.md, forecast.png and forecast.json with speculative outlook
  EVIDENCE: python forecast.py exit 0 at 2026-12-21 14:32 CET; fetched 1095 days (26,280 history hours); wind/solar day-ahead forecasts for 2026-12-22 were not yet in the API (available_until 2026-12-21 23:45 vs load/price 2026-12-22 23:45), so it warned and ran the SARIMAX 60-day fallback; forecast.json: forecast_day 2026-12-22, 24 forecast rows, 48 outlook rows (Dec 23-24; band widens to -23.68..55.48 on the last hour), backtest naive 3.32 / SARIMA 3.51 (5 folds, 120 h), recommendation 2026-12-22 00:00-03:00 avg 14.56 ct/kWh (published day-ahead prices).

- [x] L4: price page, dashboard and regenerated maps pass local headless checks
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\prices_cdp.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\dashboard_cdp.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && echo LOCAL_PAGES_PASSED
  EXPECT: LOCAL_PAGES_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=5118e47df93b2f567eed8870bea368b3b44eb0abf0d22351715ddaff885f5362; exit=0; EXPECT=matched; output-sha256=013f166244fa27bb755aaf3c2a34be44056c0550c53943e094257e0ab9dc158b; output-bytes=7598; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] L5: pushed to main; Repository map workflow succeeded (map + deploy); live Pages verified
  EVIDENCE: pushed 90da2aa; Repository map run 50812805896 succeeded (map 7s, deploy 16s) and committed bot maps 9fe228d (pulled fast-forward). Live headless check final_live_check.mjs passed (exit 0): prices.html reads raw forecast.json (Cheapest 3 h · 2026-12-22 00:00–03:00 · 14.56 ct/kWh · published prices; Backtest RMSE · SARIMA 3.51 · naive 3.32 ct/kWh · 5 folds, 120 h; 48-point violet outlook mean line with no polygon band, caption "Speculative outlook · 23 Dec – 24 Dec · plain SARIMA (no wind/solar), mean only — its 95% band widens to ±40 ct/kWh · indicative only", hover works); index.html shows 4 tiles (GBDT —, SARIMA 3.51, naive 3.32, 5 · 120 h), published badge and chart; deployed repo-map.html/project-map.html contain gbdt.py, GBDT and outlook with side panels gone; raw forecast.json has 26,280 history hours, 24 forecast rows and 48 outlook rows.

- [x] M1: round-2 model candidates, calibration and multi-day outlook skill measured honestly on 28 rolling folds against naive and current GBDT
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_round2_bench.py" && echo ROUND2_BENCH_PASSED
  EXPECT: ROUND2_BENCH_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=6b42fc6066ce1efbf5b01462efd7909bbadd3a57d80ba8571faab62ce04ae750; exit=0; EXPECT=matched; output-sha256=c8846369306bbf2d14c3fc5931a7c363e5cdb84a22694a837ecefff207acc6b2; output-bytes=364; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] M2: band calibration, adopted model changes and the raised backtest-fold default pass the full test suite
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo ROUND2_TESTS_PASSED
  EXPECT: ROUND2_TESTS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=8793998fe5890ebd170f55eac5359e55b0e4eeddfa2e9836f805661b949b2e1b; exit=0; EXPECT=matched; output-sha256=d17872f3344a003b38b4e5a46457244b95703bbb1616e637eb472b395b80febf; output-bytes=204; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] M3: speculative 2-3 day outlook view renders per-day summaries labelled lower confidence and passes the price-page CDP check
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\prices_cdp.mjs" && echo PRICES_CDP_PASSED
  EXPECT: PRICES_CDP_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=c7c06b2b573dc6d9411b5daf0d08b11d84458123c72c342302fbcce574c561c2; exit=0; EXPECT=matched; output-sha256=0bcde4f904d82dcebf6949d8e302b4e342f05f3a5ca21103962183bdfe124524; output-bytes=1343; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] M4: maps, notes and README regenerated and verified locally after the round-2 changes
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && echo REPO_PAGES_PASSED
  EXPECT: REPO_PAGES_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=4697cbcde9d3a1a274a0eedfd51fae95a9ae59aa507b384e0e36b3ba20c86957; exit=0; EXPECT=matched; output-sha256=7948d5836b4f9ebdb0d59b6343c771d1bd9b099910dde983fa07eeb3af8d8364; output-bytes=906; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] M5: round-2 changes pushed, deployed by the Repository map workflow, and verified on live Pages
  EVIDENCE: pushed a72ea59; Repository map run 50818895479 succeeded (map + deploy) and committed bot maps aa72d7b (pulled fast-forward). Live final_live_check.mjs passed (exit 0): prices.html shows the revised backtest line (SARIMA 5.36 · naive 4.28 · 14 folds, 336 h), the 72-point violet outlook mean line with no polygon band, caption "Speculative outlook (3 days) · 23 Dec – 25 Dec · lower confidence — plain SARIMA (no wind/solar), mean only; its 95% band widens to ±51 ct/kWh · indicative only", and a 3-row per-day outlook table with the lower-confidence badge; index.html shows 14 · 336 h, SARIMA 5.36, naive 4.28, updated 15:06 CET; deployed project-map.html and repo-map.html contain prior-day price context, conformal/CQR, 14-fold and 3-day notes; raw forecast.json has 26,280 history hours, 24 forecast rows, 72 outlook rows and the 14-fold backtest.

- [x] N1: dashboard debug panel reproduces ground values, applies local tweaks/readouts/chart, resets, persists browser-locally and never alters staged repo files
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\dashboard_cdp.mjs" && echo DASHBOARD_CDP_PASSED
  EXPECT: DASHBOARD_CDP_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=aaf11287c4046784b0920d9f2d26ce1affeb054cf7db9b6afbd0dabb660bd47a; exit=0; EXPECT=matched; output-sha256=ace7af9a51f5bb931281e3404e584b53282e3216c3e60450265c45a02a6ac3bb; output-bytes=4672; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] N2: full offline test suite and regenerated maps pass with the debug panel changes
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && echo DEBUG_LOCAL_PASSED
  EXPECT: DEBUG_LOCAL_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=7cb028146f31186db6068c8b0a821581ceea24713d0967fff1f966a42b40fa45; exit=0; EXPECT=matched; output-sha256=b9d2e39abcc02ddea846d72d4900ba88d195f8b5f3c73b9b817c88cf20bc310b; output-bytes=1090; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] N3: debug panel pushed, deployed by the Repository map workflow and verified on live Pages
  EVIDENCE: pushed 4bce5f2; Repository map run 50821710908 succeeded (map + deploy) and committed bot maps 64f0323 (pulled fast-forward). Live final_live_check.mjs passed (exit 0): debug panel opened on https://illiadol.github.io/electricity_forecaster-de/ with ground 00:00–03:00 · 14.56 ct/kWh and custom identical at defaults, forecast-day mean 19.18 · avg 95% band ±17.89 ct/kWh, 3 outlook rows and all chart layers; bias +5 changed only the custom mean to 24.18 while ground stayed 19.18; Reset restored the ground values and cleared localStorage (`resetStorage: null`). dashboard_cdp additionally proved staged README.md and forecast.json are byte-identical after all tweaks, reload and reset.

- [x] O1: hourly forecast workflow and workflow contract tests pin the hourly schedule, serialized commit flow and repo-map workflow_run refresh
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest tests/test_workflow.py tests/test_repo_map_workflow.py -q && echo HOURLY_WORKFLOW_TESTS_PASSED
  EXPECT: HOURLY_WORKFLOW_TESTS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=dafaaeaa23e1d377e265752ee3bef39d7d2785ff3429664e56a50d2367498677; exit=0; EXPECT=matched; output-sha256=3ab4706f2f58a0c3312671334c1cd7809612b3267d4dfe632d0723cec17dd7cc; output-bytes=130; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] O2: full test suite and regenerated maps pass with the hourly workflow and workflow_run docs/notes updates
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && echo HOURLY_MAPS_PASSED
  EXPECT: HOURLY_MAPS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=acdded933c0be3047dfc22d10957eda03d4ba4f027ae08c5064117c4a2608c39; exit=0; EXPECT=matched; output-sha256=26fe700ffe7d4e67509c6089c38331be9a91212ff7124f1ff29ddc36c864451c; output-bytes=1090; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] O3: hourly workflow dispatched on GitHub commits outputs; its workflow_run refreshes/deploys maps and live pages verify
  EVIDENCE: pushed b634afd (Repository map push run 50825633517 succeeded, bot maps 2d589c7). Manual workflow_dispatch of "Hourly price forecast" (run 50825812514) succeeded in 1m21s: pytest, forecast.py and "Commit updated outputs" succeeded, committing aaeefda "chore: update hourly forecast" (README Updated 15:06→15:46 CET, forecast.json updated_at 2026-12-21T15:46+01:00, forecast.png 85,604→99,011 bytes). Its completion triggered Repository map via event workflow_run (run 50826112072), succeeded map 9s + deploy 12s, committing maps 8a59413. After pull, live https://illiadol.github.io/electricity_forecaster-de/project-map.html is byte-identical to raw main and local (230,459 bytes), payload meta.git.head aaeefda, and contains "Hourly price forecast", "0 * * * *" and "workflow_run" markers; raw forecast.json shows the 15:46 update. `gh workflow list` shows "Hourly price forecast" active (cron 0 * * * * UTC).

- [x] P1: Runtime flow overview synced with current hourly forecast workflow, repo-map workflow_run, gbdt.py and forecast.json and pinned by tests; full suite and regenerated maps pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && echo RUNTIME_FLOW_SYNC_PASSED
  EXPECT: RUNTIME_FLOW_SYNC_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=2367a1beae72e106164c513338f77494c24bd83f5a9e6cc6e168ebcf6123e04d; exit=0; EXPECT=matched; output-sha256=c9d6b72e32c72a3eb1324b6ca09ba8202a9f9e9eac15e50e6e456b7a32c345e2; output-bytes=1095; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] P2: runtime-flow sync pushed and deployed; live project-map Runtime flow shows current pipeline
  EVIDENCE: pushed 14a59f5; Repository map push run 50827321075: map job succeeded and committed maps 101b62f (pulled), first deploy attempt failed transiently with "Found 0 artifact(s)" from deploy-pages@v4, and rerunning failed jobs succeeded (status completed, conclusion success; updatedAt 2026-12-21T14:55:18Z). Live https://illiadol.github.io/electricity_forecaster-de/project-map.html is byte-identical to raw main and local (234,787 bytes), payload head 14a59f5; its Runtime flow tab contains gbdt.py, forecast.json, repo-map.yml, workflow_run, Hourly price forecast, cron 0 * * * * and "maintained by hand in docs/file-map.html", with no stale guard / crons 0 16 / two UTC crons text.

- [x] Q1: graph boxes visibly enlarged in project-map/repo-map with bigger type and text fitting inside; CDP geometry assertions pass
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && echo BOX_GEOMETRY_PASSED
  EXPECT: BOX_GEOMETRY_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=44bfb313592be4cd68a0444a786d72e85626a22398e402061cb6f13ba723e449; exit=0; EXPECT=matched; output-sha256=36cd27449f04a012452e64a88de676ed5b19f89b0849afe9d675e21714a9b302; output-bytes=2415; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] Q2: vendored and skill templates identical; full tests, toolchain check and regenerated maps pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_vendored_toolchain.py" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && echo BOX_TOOLCHAIN_PASSED
  EXPECT: BOX_TOOLCHAIN_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=29f7392fae8d8df855eb728d0c91043c505958c5343840dbe77d447d737978cf; exit=0; EXPECT=matched; output-sha256=62b23a18f110e7796e8235b96b606d36095602c64293f8aac59ff9360f3e06b0; output-bytes=1773; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] Q3: bigger-box maps pushed and deployed; live project-map graph boxes measured/enlarged
  EVIDENCE: pushed 3897f19; Repository map run 50829094368 succeeded (map + deploy) and committed bot maps 8cd7055 (pulled). Local verify_graph_boxes.mjs passed for project-map (box 145.5×49.5 px in a 723.2 px stage, label 12.2px/sub 9.8px, no text overflow, 27 nodes) and repo-map (same enlarged geometry thresholds). Live final_live_check.mjs passed (LIVE_ALL_PASSED) and measured project-map graphBox: stageH 723.19, w 145.48, h 49.52, labelFont 12.2px. Live project-map is byte-identical to raw main and local (235,170 bytes, payload head 3897f19) with markers "var W = 188, H = 64, GX = 24, GY = 38", "clamp(620px, 80vh, 860px)" and "font-size: 12.2px". Before: 85.7×26.3 px in a 560 px stage.

- [x] R1: dashboard debug preview explains the orange dashed ground window and supports hour labels plus hover time/value readout; dashboard CDP passes
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\dashboard_cdp.mjs" && echo DEBUG_PREVIEW_PASSED
  EXPECT: DEBUG_PREVIEW_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=2656f454cc5ad1994340d91c15845d4a6392aa14cf735e2112ef83cc8ddabd2d; exit=0; EXPECT=matched; output-sha256=6f043a3cb966e791bef65cd81a9dacdba8f033bc219383a22e48e2c686afa438; output-bytes=5323; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] R2: debug preview fix pushed/deployed and verified live on Pages
  EVIDENCE: pushed 49b982e; Repository map run 50830500752 succeeded (map + deploy) and committed bot maps 1aced82 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): debug legend = "repo forecast + outlook (ground) | your tweak + 95% band | orange dashed = repo window (ground) | green = your window"; 16 hour ticks (00/06/12/18) and 4 day ticks (Tue 22 Dec–Fri 25 Dec); hover at chart center returned "Wed 23 Dec, 22:00 · speculative outlook · repo 17.45 → your 17.45" with guide line and 2 dots, then cleared on pointerleave; debug ground/default and bias/reset checks still pass; project-map graph box check still passes.

- [x] S1: dashboard/price-page cleanup (status pill, debug JSON, short subtitle, live eyebrow, shared Berlin footer) passes CDP, tests and map regeneration
  CHECK: "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\dashboard_cdp.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\prices_cdp.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && echo CLEANUP_LOCAL_PASSED
  EXPECT: CLEANUP_LOCAL_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=87b5907115fc46b2bf58f5aaa6a9e60244497f823db3adda7c8dc7647302d1cb; exit=0; EXPECT=matched; output-sha256=9c79b1a4759703048177930d21aa2d107aac8976a11c0ca1c9eb90a8688c6b8c; output-bytes=8513; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] S2: cleanup pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 0c5f155; Repository map run 50832751674 succeeded (map + deploy) and committed bot maps c8ba83c (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): prices.html stamp "Updated 2026-12-21 15:46 (Berlin) · checked 16:21:47", footer links index.html/project-map.html/repo-map.html/GitHub and no status pill; index.html stamp "Updated 2026-12-21 15:46 (Berlin) · checked 16:21:49", same four footer links, no status button/dbgMore/eyebrow, debug subtitle "tweak the model for your preferences", removed strings absent; debug legend/hover still works (Wed 23 Dec, 22:00 · speculative outlook · repo 17.45 → your 17.45), graph box 145.48×49.52 px, 27 nodes. 100 pytest tests pass; gate S1 automatic evidence exit=0.

- [x] T1: graph box typography enlarged (17px titles / 13.4px subtitles in 220×84 boxes) with bigger rendered text, no overflow/overlap; tests and maps pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo BIG_GRAPH_TEXT_PASSED
  EXPECT: BIG_GRAPH_TEXT_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=515ff5615f36500c1bdb6b6a09956324305067083720140ec263e3baa93fde26; exit=0; EXPECT=matched; output-sha256=75e011ce69b7de943169a468f945e1238d818d2cf8ea7e7302cb4e97cff4afb8; output-bytes=4175; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] T2: bigger graph typography pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 6631807; Repository map run 50834738925 succeeded (map + deploy) and committed bot maps be61db1 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): project-map graphBox = 154.67×59.05 px (was 145.48×49.52), label font 17px CSS / 11.98px rendered (was 12.2px / 9.47px), sub font 13.4px CSS / 9.45px rendered (was 9.8px / 7.6px), stage 723.19px, 27 nodes; labels still fit (test runs: verify_graph_boxes BOX_GEOMETRY_PASSED with no horizontal/vertical overflow or line overlap, PROJECT_MAP_CDP_PASSED, 100 pytest tests, gate T1 automatic evidence exit=0).

- [x] U1: graph drawing overlay (line, arrow, rect, circle; white/black; thin/medium/thick; select/pan) works on project-map and repo-map and reset clears drawings
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo GRAPH_DRAWING_PASSED
  EXPECT: GRAPH_DRAWING_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=fb522e137084e691be25fe6774a0482bc03d7517e42b54dbb205583b9a31fad3; exit=0; EXPECT=matched; output-sha256=5939de2bae907636f956fb1a326f5eae7fc11c65edf8f2ab98d77b0a5a3d9a07; output-bytes=4439; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] U2: graph drawing overlay pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed b857395; Repository map run 50837009554 succeeded (map + deploy) and committed bot maps fd1ecd2 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): live project-map has drawbar tools ["select","line","arrow","rect","circle"], drew a line (shapes=1) and reset cleared it (afterReset=0), reset title "Reset moved boxes and clear drawings"; graph boxes 154.67×59.05 px. Local U1 automatic evidence exit=0: pm_cdp_final confirms line/arrow/rect/circle, white/black, widths 4/8/2, no pan while drawing, reset clears all 4 shapes; repo-map also has drawbar/drawLayer; 101 pytest tests pass.

- [x] V1: graph layout strategy wraps the topological sequence into stage-aware balanced rows for repo/branch graphs and synthetic long-chain/star graphs; same-row edges route straight
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_layout_generic.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo BALANCED_GRAPH_LAYOUT_PASSED
  EXPECT: BALANCED_GRAPH_LAYOUT_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=006d928f36ad8c83a9bb9e2c110b2da0daf70bd6715c16886f3fed75a195db60; exit=0; EXPECT=matched; output-sha256=4687dd8b489c559cf469ad73294dd4194085142be7fe1cb63fd0aaf4ecac6553; output-bytes=5405; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] V2: balanced graph layout pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 90e73d4; Repository map run 50839149745 succeeded (map + deploy) and committed bot maps f9f2658 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): live project-map layoutRows [5,5,5,4,4,4], graph boxes 214.70×81.98 px, label 17px CSS / 16.64px rendered, sub 13.4px CSS / 13.11px rendered, drawing toolbar + reset still pass. Local V1 automatic evidence exit=0: synthetic long-chain (20 nodes) wraps into 5 rows [4,4,4,4,4] and wide-star (18 nodes) into 5 rows [4,4,4,3,3], no overlaps, straight same-row edges; current graph rows [5,5,5,4,4,4]; 102 pytest tests pass; maps regenerated.

- [x] W1: graph search isolates matching box with directly connected boxes and incident lines identically to box selection; clearing restores the graph
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo GRAPH_SEARCH_ISOLATION_PASSED
  EXPECT: GRAPH_SEARCH_ISOLATION_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=51e961ff670b8dc4ae42d6007567de9e63b64ec6216444e4fd76005fbcb8cdf9; exit=0; EXPECT=matched; output-sha256=4ef3899681e4850da52293fedc4b921847f499f8d63e6587126c424d0d31f6e3; output-bytes=5020; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] W2: graph search isolation pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed fde05fc; Repository map run 50840209539 succeeded (map + deploy) and committed bot maps 64f305e (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): searching "forecaster/gbdt.py" keeps bright nodes [forecaster/cli.py, forecaster/gbdt.py, forecaster/model.py, forecaster/prices.py, tests/test_cli.py, tests/test_gbdt.py] and hot edges [cli->gbdt, gbdt->model, gbdt->prices, test_cli->gbdt, test_gbdt->gbdt], matching click isolation exactly; clearing search restores 0 dim/hit/hot nodes/edges; layoutRows [5,5,5,4,4,4]. Local W1 automatic evidence exit=0; 103 pytest tests pass.

- [x] X1: every live page and text source is refreshed to current hourly workflow, 103+ tests, 44 files, full map/tooling and page UI features; local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\dashboard_cdp.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\prices_cdp.mjs" && echo ALL_PAGES_UPDATED_PASSED
  EXPECT: ALL_PAGES_UPDATED_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=6fdf45b7f5b6b9b4d0cbb19b7b34104cdcaeb1cf7563320dc987591aad817e11; exit=0; EXPECT=matched; output-sha256=c974c35f532ecbe50bf7496cf5356d9ffd5409505ac2b816c985783fa8ec4871; output-bytes=12435; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] X2: all updated pages pushed/deployed by Repository map workflow and live copy verified across the site
  EVIDENCE: pushed 38081e2; Repository map run 50842687159 succeeded (map + deploy) and committed bot maps fa0287b (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): liveCopy archUpdated=true, fileMapUpdated=true (44 file cards, tools/repo-map, balanced layout copy), projectMapUpdated=true, repoMapUpdated=true; dashboard, prices, debug/search/drawing, geometry and live layoutRows [5,5,5,5,4,4] pass. Local X1 automatic evidence exit=0: 104 pytest tests pass; repo-map 28 nodes/51 edges; maps regenerated.

- [x] Y1: Draw dock is bottom-left matching zoom, a single Draw button opens tools to its right, Free tool draws freehand polyline, reset clears drawings; local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo DRAW_DOCK_FREEHAND_PASSED
  EXPECT: DRAW_DOCK_FREEHAND_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=f6e7cf0198ac92788d56f90fe7e098cffe824169e12b12d3eadc68619d23748c; exit=0; EXPECT=matched; output-sha256=931091e10bb918b641d5dcc156134fbb2803cb3cf514b6e4385842d2df2098aa; output-bytes=5119; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] Y2: Draw dock + freehand drawing pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 82e3cc3; Repository map run 50844143304 succeeded (map + deploy) and committed bot maps 3ab9967 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): projectMapDraw reports tools select/free/line/arrow/rect/circle, Draw panel initially hidden/aria-expanded=false then opens visible/aria-expanded=true, freehand draw produced 1 shape with 4 polyline points, reset cleared it (0 shapes), closing returned to Select with draw-mode off; reset title "Reset moved boxes and clear drawings"; liveCopy all true. Local Y1 automatic evidence exit=0: dock measured left <=12px, same bottom as zoom, left of zoom; 104 pytest tests pass.

- [x] Z1: numeric Radius input 1-20 replaces Thin/Medium/Thick; Rubber tool has 1-20 radius erasing drawings via mask; reset clears drawings and erasers; local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo RUBBER_RADIUS_PASSED
  EXPECT: RUBBER_RADIUS_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=93d99508d9b3e89a93883da4a8b496d6283d437754812a93725709028e4b3bef; exit=0; EXPECT=matched; output-sha256=e476409f7d139c345de82f4c7dfe3dbb3e606f5b83dba890f75c9f5c91f0cd6b; output-bytes=5130; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] Z2: numeric radius + Rubber eraser pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 17dc6f9; Repository map run 50845913225 succeeded (map + deploy) and committed bot maps f6da3f5 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): tools select/free/line/arrow/rect/circle/rubber; Width input min=1 max=20 initial=4 and Rubber input min=1 max=20 initial=8; Draw panel opens/closes; freehand width 5 produced 1 shape with 4 polyline points; Rubber radius 7 produced mask eraser stroke-width 14; reset cleared drawings and erasers (0/0). Local Z1 automatic evidence exit=0: mask cuts drawn ink only, 104 pytest tests pass, dock geometry unchanged.

- [x] AA1: real mouse drag over graph labels moves the box without selecting/hovering other block text; local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo DRAG_NO_TEXT_SELECTION_PASSED
  EXPECT: DRAG_NO_TEXT_SELECTION_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=6b1b92d499c4297a4ff5eb562331808616803f2c930afda26079fc7e21b01af8; exit=0; EXPECT=matched; output-sha256=d0e7b370701e6310fb0f3cb9667015edab2f1838698a13e89b3992059a038aaf; output-bytes=5315; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AA2: drag text-selection fix pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 59d6e82; Repository map run 50847082725 succeeded (map + deploy) and committed bot maps 802390e (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): projectMapDrag moved=true, mid-drag selection="" / ranges=0, post-drop selection="" / ranges=0, svgUserSelect="none"; reset restored positions and drawing/search checks still pass. Local AA1 automatic evidence exit=0: real mouse drag over labels moved node with no selection; 105 pytest tests pass; graph boxes and maps still validate.

- [x] AB1: arrow drawing uses a larger distinct arrowhead and shaft stops at arrowhead base; local tests/maps pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo ARROW_DISTINCT_PASSED
  EXPECT: ARROW_DISTINCT_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=ddf8d316192d207f0580b8548994066d052e000dce470d54e42247e450c44b43; exit=0; EXPECT=matched; output-sha256=02ccefaab5147c4322e80b25b241f0b91a8dd834d5faa00807313e783fa101a0; output-bytes=5307; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AB2: distinct arrowhead change pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 8267af0; Repository map run 50848109046 succeeded (map + deploy) and committed bot maps 2377ad3 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED) with liveCopy.arrowUpdated=true (project-map/repo-map contain head = Math.min(len, Math.max(14, width * 2.8)) and polygon.arrowhead); all drawing/freehand/rubber/drag/search/geometry checks still pass. Local AB1 automatic evidence exit=0: screenshot shows larger arrowhead with shaft ending at base; 105 pytest tests pass.

- [x] AC1: Rubber only masks drawings that existed when erased; new drawings over erased areas stay visible; red (#ef4444) drawing color available; regenerate/checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo ERASER_REDRAW_RED_COLOR_PASSED
  EXPECT: ERASER_REDRAW_RED_COLOR_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=e07249753fa3b0f9927aaa80d6c8feb048b66efe137e4376d051b7ce5ddbece0; exit=0; EXPECT=matched; output-sha256=ea7d86d358177e6db06ac48a97296acdaf67f19ea4301284323a8122bf2ec8f6; output-bytes=5316; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AC2: temporal Rubber eraser + red color pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed f340bef; Repository map run 50850951351 succeeded (map + deploy) and committed bot maps 73fa4c5 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): liveCopy archUpdated/fileMapUpdated/projectMapUpdated/repoMapUpdated/arrowUpdated/eraserFixDeployed all true; projectMapDraw colors ["#ffffff","#000000","#ef4444"], free width 5 and Rubber radius 7 (stroke 14), then red line drawn across erased area -> shapes 2, masks 1, oldMask url(#drawMask0), newMask null (new red stroke unmasked/visible), newColor/newStroke #ef4444; live Rubber preview masked new generation with url(#drawMaskLive) and restored newMask null on cancel; reset cleared shapes/erasers/masks (0/0/0). Local AC1 automatic evidence exit=0: 106 pytest tests pass; pm_cdp_final confirms temporal generations, live preview/cancel and red color; verify_graph_boxes and dashboard/prices CDP pass. Pixel probe on local project-map.png: whiteKeep (387,452)=rgb(255,255,255), erasedGap (684,445)=rgb(16,24,39) background so old ink is cut, newRed (684,452)=rgb(239,68,68) so the post-eraser red stroke renders over the erased gap; screenshot eraser_draw.png inspected.

- [x] AD1: real mouse click/double-click a graph box isolates it and stays selected; background double-click fits after zoom; pointer capture deferred until drag; local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo GRAPH_DOUBLE_CLICK_PASSED
  EXPECT: GRAPH_DOUBLE_CLICK_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=da529af3253a4c4d91df892ab3c4f5dcde76a70509dacdf70e0d258aaab17d6c; exit=0; EXPECT=matched; output-sha256=82d3a031b5a377f16ce6f5eaf008d94efe10efa06253da50e8bde392dedd2a22; output-bytes=5311; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AD2: double-click/real-click graph fix pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 0131ced; Repository map run 50853136191 succeeded (map + deploy) and committed bot maps 98dc300 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): liveCopy archUpdated/fileMapUpdated/projectMapUpdated/repoMapUpdated/arrowUpdated/eraserFixDeployed/doubleClickDeployed all true; real mouse click on live box forecaster/gbdt.py selects it (selected=["forecaster/gbdt.py"], bright nodes/hot edges identical to search isolation); real double-click on the same box leaves sel=["forecaster/gbdt.py"], dimNodes=22, hotEdges=5 and viewBox unchanged; real wheel zoom changes viewBox to 1082.24x657.70 then real background double-click restores fitted viewBox -26 -67.494 1216 738.988 with sel=[]/dimNodes=0; real drag still moves node with zero text selection. Local AD1 automatic evidence exit=0: 107 pytest tests pass; pm_cdp_final uses real Chrome clicks/double-clicks for click isolation, double-click retention and background fit; verify_graph_boxes, dashboard and prices CDP and generic layout pass.

- [x] AE1: shared Berlin-time Updated/checked footer with Summary/Project map/Repository map/GitHub links is present and rendered on every live page (index, prices, architecture, file-map, project-map, repo-map*); local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_local_footers.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\dashboard_cdp.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\prices_cdp.mjs" && echo EVERY_PAGE_SHARED_FOOTER_PASSED
  EXPECT: EVERY_PAGE_SHARED_FOOTER_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=4e24f0c514210a8b8144e010823877c590df78c85fbb1656c69b62a6926139de; exit=0; EXPECT=matched; output-sha256=ed82879b198ca40615ce273d5fc6d02c2dc413162884d6b831e9b60c6bae45b8; output-bytes=15022; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AE2: shared footer fix pushed/deployed by Repository map workflow and verified live on every page
  EVIDENCE: pushed 7e6958c; Repository map run 50855434090 succeeded (map + deploy) and committed bot maps c8ae568 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): liveFooters checks all pages have exactly one footer.foot + #stamp and links [index.html, project-map.html, repo-map.html, GitHub]: architecture.html, file-map.html, project-map.html, repo-map.html, repo-map.main.html, repo-map.origin-main.html all render "Updated 2026-12-21 15:46 (Berlin) · checked 18:15:2x" matching the live forecast updated_at; prices stamp checked 18:15:17 and index checked 18:15:18 also match; liveCopy archUpdated/fileMapUpdated/projectMapUpdated/repoMapUpdated/arrowUpdated/eraserFixDeployed/doubleClickDeployed all true; graph/drawing/search/drag checks still pass. Local AE1 automatic evidence exit=0: verify_repo_pages checks footer markup/fallback on all generated pages, verify_local_footers renders 6 static/map pages with valid stamp/links, 107 pytest tests pass, pm_cdp_final checks project-map/repo-map footers and real clicks, dashboard/prices CDP pass.

- [x] AF1: runtime-flow tab typography is a bit smaller (row 11px, note 11.5px, panel h3 12px, card h2 14.5px, SVG title 12px, sub 9.6px, edge-label 9px); local tests/maps pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_local_footers.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo RUNTIME_FLOW_FONT_SMALLER_PASSED
  EXPECT: RUNTIME_FLOW_FONT_SMALLER_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=673a806d7414e53951d64f98e4ee2658fb3e2ceafe9327ca3b8accb6e861bce0; exit=0; EXPECT=matched; output-sha256=a23d10375c96c0b68455f9e1656383bd6478c469c7e4275fa517cb6d77669a15; output-bytes=7603; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AF2: runtime-flow font reduction pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed 279895e; Repository map run 50856472031 succeeded (map + deploy) and committed bot maps 062cfd5 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): live projectMapRuntimeFonts measured h2=14.5px, note=11.5px, panel h3=12px, row=11px, code=10.23px, SVG title=12px, sub=9.6px, edge-label=9px (down from 16/12.5/13/12/11.16/13.2/10.4/9.8px); liveCopy all true, 6 footer pages and graph/drawing/search/double-click/drag checks still pass. Local AF1 automatic evidence exit=0: pm_cdp_final validates exact runtime font sizes, verify_repo_pages, verify_local_footers, verify_graph_boxes and 107 pytest tests pass.

- [x] AG1: intro/lede paragraph spans full content width on architecture.html and project-map.html (max-width none; width matches parent); local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_local_footers.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo LEDE_FULL_WIDTH_PASSED
  EXPECT: LEDE_FULL_WIDTH_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=0cb0b07465d9470c0579392a8f1f6c7c25d934de18948fc7df35a639333baefa; exit=0; EXPECT=matched; output-sha256=38ea32b0d6ffab2fed58b79b4caa227eafa77328bb53b60970f98ccb31c5678e; output-bytes=7592; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AG2: full-width intro paragraph pushed/deployed by Repository map workflow and verified live on architecture + project map
  EVIDENCE: pushed d2a542d; Repository map run 50857322451 succeeded (map + deploy) and committed bot maps 1f88188 (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): liveFooters.architecture.html lede width=1367px parentWidth=1367px maxWidth="none"; liveFooters.project-map.html lede width=1220px parentWidth=1220px maxWidth="none"; all footer/font/graph/drawing/search/double-click/drag checks still pass. Local AG1 automatic evidence exit=0: pm_cdp_final asserts full-width .pm-lede, verify_repo_pages/verify_local_footers/verify_graph_boxes and 107 pytest tests pass.

- [x] AH1: six architecture/project-map hero chips (Energy-Charts API, 15-min, GBDT primary, hourly cron, ct/kWh, source line) removed; local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_local_footers.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo HERO_CHIPS_REMOVED_PASSED
  EXPECT: HERO_CHIPS_REMOVED_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=792b2f09e9e993a4fcf4d7d27b6ec62f8ec9ddf5ddc0884f6d1b1faae94c20a8; exit=0; EXPECT=matched; output-sha256=2670e060a5db66e8465639e114f711b43e74cad7251ab55c8fd46c6b06929e0b; output-bytes=7595; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AH2: hero chips removal pushed/deployed by Repository map workflow and verified gone live on architecture + project map
  EVIDENCE: pushed 804e9ba; Repository map run 50858205971 succeeded (map + deploy) and committed bot maps afd711c (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): liveCopy.chipsRemoved=true (architecture and project-map HTML no longer contain Energy-Charts/15-min/GBDT primary/hourly cron/ct-kWh/source chips) and live projectMap.chipsGone=true (no .pm-chips element or chip text in browser DOM); all footer/font/graph/drawing/search/double-click/drag checks still pass. Local AH1 automatic evidence exit=0: 107 pytest tests pass, verify_repo_pages, pm_cdp_final, verify_local_footers and verify_graph_boxes pass.

- [x] AI1: remote repository name removed from map metadata line (branches/HEAD/counts/generated kept); local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_local_footers.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo META_REMOTE_REMOVED_PASSED
  EXPECT: META_REMOTE_REMOVED_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=82c6a97821a4d4460bd454f6406fc18d2f810c861435825b8f7acd024bfa0b61; exit=0; EXPECT=matched; output-sha256=27eba7bc42986040a8bb91ca3be5acc4d2e798b1b62cc11f14464d120195db3f; output-bytes=7547; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AI2: metadata remote-name removal pushed/deployed by Repository map workflow and verified live on project-map/repo-map*
  EVIDENCE: pushed 821a14f; Repository map run 50859152803 succeeded (map + deploy) and committed bot maps df62e1e (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): project-map, repo-map.html, repo-map.main.html and repo-map.origin-main.html metaText reads "branches main (current) · origin/mainHEAD 821a14f44 files20 021 lines53 connections2026-12-21 17:33 UTC" with no electricity_forecaster-de remote span; all footer/lede/font/graph/drawing/search/double-click/drag checks still pass. Local AI1 automatic evidence exit=0: pm_cdp_final asserts meta lacks remote repo name for project-map and repo-map, 107 pytest tests pass, verify_repo_pages, verify_local_footers and verify_graph_boxes pass.

- [x] AJ1: runtime flow edge labels fixed — Recommendation centered on recommend→chart horizontal edge (x=285 y=384 middle) and Forecast moved to vertical gbdt→chart edge (x=46 y=340); local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_local_footers.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo RUNTIME_FLOW_LABELS_FIXED_PASSED
  EXPECT: RUNTIME_FLOW_LABELS_FIXED_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=d5a2d45538af0de3a8912259e30fae8cd883e554b795f7026f585974e5c80a28; exit=0; EXPECT=matched; output-sha256=0838746948391c44092a6956396356283f786e7d57670acf57cc66022fa2dcab; output-bytes=7553; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [x] AJ2: runtime-flow label fixes pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pushed a088487; Repository map run 50860064735 succeeded (map + deploy) and committed bot maps 32d211e (pulled). Live final_live_check.mjs passed (LIVE_ALL_PASSED): live runtime-flow labels Recommendation x=285 y=384 text-anchor=middle on recommend->chart horizontal edge and Forecast x=46 y=340 on gbdt->chart vertical edge; all footer/lede/font/graph/drawing/search/double-click/drag checks still pass. Local AJ1 automatic evidence exit=0: rendered screenshot inspected showing both labels clear of boxes/connectors; pm_cdp_final and pytest assert coordinates; 107 pytest tests, verify_repo_pages, verify_local_footers and verify_graph_boxes pass.

- [x] AK1: graph adopts dependency-order prototype (Forecast run/Tests/Map tooling zones, module/test/map-shelf placement, 220x84 cards with role subtitles, Manhattan orthogonal arrows + arrowheads, hover edge tooltips, edge toggles) with all existing features preserved; local checks pass
  CHECK: "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 "C:\Users\illya\AppData\Local\Temp\opencode\verify_repo_pages.py" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\pm_cdp_final.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_graph_boxes.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_layout_generic.mjs" && "C:\Program Files\nodejs\node.exe" "C:\Users\illya\AppData\Local\Temp\opencode\verify_local_footers.mjs" && "C:\Users\illya\AppData\Local\Python\pythoncore-3.14-64\python.exe" -X utf8 -m pytest -q && echo DEPENDENCY_ORDER_GRAPH_PASSED
  EXPECT: DEPENDENCY_ORDER_GRAPH_PASSED
  EVIDENCE: automatic-evidence=v1; definition-sha256=c0333db6d8744058ebba8101ce12f0a027530a7cb46faf1155198664bc702cfc; exit=0; EXPECT=matched; output-sha256=42f9529676d8e0753b4c4b1c61ee50e58ca1ad674a0e3419ef07d63de2d93abf; output-bytes=8245; shell=C:\WINDOWS\system32\cmd.exe; cwd=C:\Users\illya\electricity_forecaster-de; path=9b13fa260204/53 entries

- [ ] AK2: dependency-order graph pushed/deployed by Repository map workflow and verified live on Pages
  EVIDENCE: pending
