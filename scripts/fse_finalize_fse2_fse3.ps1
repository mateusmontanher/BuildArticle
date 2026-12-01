# FSE-2 close-out and FSE-3 run: evaluate (after all commits) -> export -> status -> analysis -> clean-room compare.
Set-Location -LiteralPath 'C:\Users\leand\projects\BuildArticle'
$root = 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1'
$T = @('A1-R1', 'A2-R1', 'D1-R1', 'D2-R1', 'A1-R2', 'A2-R2', 'D1-R2', 'D2-R2')
$C = @('--freeze-manifest', "$root\manifest\FSE2_REPLAY_ADDENDUM_V2.json", '--freeze-sha256', '247fba69cfc3a62b3a56a8f6a3e56b50488153cb56fb465890e1ce1fa2ff0a90', '--handoff', "$root\HANDOFF_FSE1.json", '--out', "$root\fse2", '--authorization', 'configs/fse/budget_authorization_100day_v1.json', '--ledger', "$root\manifest\route_smoke\budget.sqlite3")
& .\.venv\Scripts\python.exe scripts\fse_replay_run.py evaluate @C --trajectories @T 1> "$root\fse2\logs\evaluate_all.json" 2> "$root\fse2\logs\evaluate_all.err"
"evaluate_exit=$LASTEXITCODE"
& .\.venv\Scripts\python.exe scripts\fse_replay_run.py export @C --trajectories @T 1> "$root\fse2\logs\export_all.json" 2> "$root\fse2\logs\export_all.err"
"export_exit=$LASTEXITCODE"
& .\.venv\Scripts\python.exe scripts\fse_replay_run.py status @C 1> "$root\fse2\logs\status_final_main_ledger.json" 2> "$root\fse2\logs\status_final.err"
"status_exit=$LASTEXITCODE"
& .\.venv\Scripts\python.exe scripts\fse_analysis.py --trajectories-dir "$root\fse1\trajectories" --replay-dir "$root\fse2" --out "$root\fse3" --benchmark-json runs\fse-v1\benchmark\benchmark_p_b2.json --predictions-source commits --bootstrap-replicates 10000 1> "$root\fse2\logs\analysis_final.out" 2> "$root\fse2\logs\analysis_final.err"
"analysis_exit=$LASTEXITCODE"
& .\.venv\Scripts\python.exe scripts\fse_independent_reproduce.py compute --trajectories-dir "$root\fse1\trajectories" --predictions-dir "$root\fse2\predictions" --out "$root\fse3_independent\independent_metrics.json" 1> "$root\fse2\logs\independent_compute.out" 2> "$root\fse2\logs\independent_compute.err"
"independent_exit=$LASTEXITCODE"
& .\.venv\Scripts\python.exe scripts\fse_independent_reproduce.py compare --mine "$root\fse3_independent\independent_metrics.json" --results "$root\fse3\results.json" --tol 1e-9 1> "$root\fse3_independent\compare.txt" 2> "$root\fse3_independent\compare.err"
"compare_exit=$LASTEXITCODE"
