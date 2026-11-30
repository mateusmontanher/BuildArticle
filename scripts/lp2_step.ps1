# LP2 generation round: ingest the latest Haiku responses (with harness-reported usage) and
# dispatch the next requests for both trajectories. One compact line per trajectory.
param([string]$Usage = '', [string]$RunDir = 'runs/longitudinal-pilot-v2/lp2')
$common = [System.IO.File]::ReadAllText((Join-Path (Get-Location) 'runs/longitudinal-pilot-v2/freeze/lp2_common_args.txt')).Trim()
$raw = & .venv\Scripts\python.exe scripts\lp2_gen_step.py --run-dir $RunDir --trajectories lp2-A-r1,lp2-D-r1 --lp-run-args $common --reported-usage $Usage 2>&1 | Out-String
try {
    $r = $raw | ConvertFrom-Json
    foreach ($t in 'lp2-A-r1', 'lp2-D-r1') {
        $x = $r.$t
        "$t | $($x.response) | $($x.status) done=$($x.completed_days) next=$(if ($x.dispatch) { Split-Path $x.dispatch -Leaf } else { '-' }) $(if ($x.seal_id) { 'SEALED ' + $x.seal_id })"
    }
} catch {
    "ERROR"; $raw.Substring([Math]::Max(0, $raw.Length - 2500))
}
