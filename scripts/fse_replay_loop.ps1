param([string[]]$Trajectories, [int]$Workers = 1, [int]$MaxPasses = 6, [string]$Tag = 'loop')
# Bounded FSE-2 replay loop (D-37): run commit; on budget stop (exit 3) reconcile provider-rejected
# holds, wait, and resume. Never retries a rejected request (the cache blocks identical resends).
Set-Location -LiteralPath 'C:\Users\leand\projects\BuildArticle'
$root = 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1'
$C = @('--freeze-manifest', "$root\manifest\FSE2_REPLAY_ADDENDUM_V2.json", '--freeze-sha256', '247fba69cfc3a62b3a56a8f6a3e56b50488153cb56fb465890e1ce1fa2ff0a90', '--handoff', "$root\HANDOFF_FSE1.json", '--out', "$root\fse2", '--authorization', 'configs/fse/budget_authorization_100day_v1.json', '--ledger', "$root\manifest\route_smoke\budget.sqlite3")
$R = @('--ledger', "$root\manifest\route_smoke\budget.sqlite3", '--cache', "$root\fse2\cache", '--authorization', 'configs/fse/budget_authorization_100day_v1.json')
for ($i = 1; $i -le $MaxPasses; $i++) {
  $out = "$root\fse2\logs\commit_${Tag}_pass$i"
  & .\.venv\Scripts\python.exe scripts\fse_replay_run.py commit @C --trajectories @Trajectories --workers $Workers --max-retries 2 1> "$out.json" 2> "$out.err"
  $code = $LASTEXITCODE
  "pass=$i exit=$code"
  if ($code -ne 3) { break }
  & .\.venv\Scripts\python.exe scripts\fse_reconcile_rejected.py @R --apply
  Start-Sleep -Seconds 60
}
