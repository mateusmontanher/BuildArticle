param([int]$Pass, [string[]]$Trajectories)
# D-38: retry provider-rejected (HTTP 4xx/5xx, REJECTED, no usage) paid calls.
# 1) archive each rejected call record (evidence kept under fse2\cache_rejected\pass<N>\calls),
# 2) re-run commit for the trajectories with an isolated retry ledger fse2\retry_ledgers\pass<N>.sqlite3
#    (same budget policy and authorization; the main ledger refuses any existing request key).
# Valid commits are reused without calls; valid cached replies (e.g. Jev) are served from cache.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\Users\leand\projects\BuildArticle'
$R0 = @('--ledger', 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\route_smoke\budget.sqlite3', '--cache', 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse2\cache', '--authorization', 'configs/fse/budget_authorization_100day_v1.json')
& .\.venv\Scripts\python.exe scripts\fse_reconcile_rejected.py @R0 --apply  # settle/estimate main-ledger holds before archiving
$root = 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1'
$cache = "$root\fse2\cache"
$arch = "$root\fse2\cache_rejected\pass$Pass\calls"
$ledger = "$root\fse2\retry_ledgers\pass$Pass.sqlite3"
if (Test-Path -LiteralPath $ledger) { throw "retry ledger pass $Pass already exists" }
New-Item -ItemType Directory -Force $arch, (Split-Path $ledger) | Out-Null
$moved = @()
Get-ChildItem -LiteralPath "$cache\calls" -Filter *.json | ForEach-Object {
  $j = Get-Content -LiteralPath $_.FullName -Raw | ConvertFrom-Json
  if ($j.validation.verdict -eq 'REJECTED') {  # D-38 (HTTP errors) and D-39 (content-invalid replies)
    Move-Item -LiteralPath $_.FullName -Destination (Join-Path $arch $_.Name)
    $moved += [ordered]@{ request_key = $j.request_key; route = $j.route; http = $j.http_status; reason = $j.validation.reason; reply_sha256 = $j.reply_sha256 }
  }
}
[ordered]@{ pass = $Pass; at_utc = (Get-Date).ToUniversalTime().ToString('o'); archived = $moved; retry_ledger = $ledger; decision = 'D-38' } | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 "$root\fse2\cache_rejected\pass$Pass\manifest.json"
"archived=$($moved.Count)"
$ErrorActionPreference = 'Continue'  # native stderr must not terminate (PS 5.1)
$C = @('--freeze-manifest', "$root\manifest\FSE2_REPLAY_ADDENDUM_V2.json", '--freeze-sha256', '247fba69cfc3a62b3a56a8f6a3e56b50488153cb56fb465890e1ce1fa2ff0a90', '--handoff', "$root\HANDOFF_FSE1.json", '--out', "$root\fse2", '--authorization', 'configs/fse/budget_authorization_100day_v1.json', '--ledger', $ledger)
& .\.venv\Scripts\python.exe scripts\fse_replay_run.py commit @C --trajectories @Trajectories --workers 1 --max-retries 2 1> "$root\fse2\logs\retry_pass$Pass.json" 2> "$root\fse2\logs\retry_pass$Pass.err"
"retry_exit=$LASTEXITCODE"
& .\.venv\Scripts\python.exe scripts\fse_reconcile_rejected.py --ledger $ledger --cache $cache --authorization configs/fse/budget_authorization_100day_v1.json --apply
