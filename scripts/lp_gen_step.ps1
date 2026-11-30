# L4 generation step: ingest available simulator responses and emit the next day's requests
# for both pilot trajectories. Prints one compact status line per trajectory.
param([string]$RunDir = 'runs\longitudinal-pilot-v1')
$o = @('--run-dir', $RunDir, '--option', 'bank_dir=runs/longitudinal-pilot-v1/bank',
       '--budget', 'configs/longitudinal/budget_pilot_v1.json')
foreach ($t in 'lp1-A-r1', 'lp1-D-r1') {
    $raw = & .venv\Scripts\python.exe scripts\lp_run.py @o generate --trajectory $t --simulator external 2>&1 | Out-String
    try {
        $r = $raw | ConvertFrom-Json
        "$t $($r.status) done=$($r.completed_days) pending=$($r.pending_day) seal=$($r.seal_id)"
    } catch {
        "$t ERROR"
        $raw.Substring([Math]::Max(0, $raw.Length - 1500))
    }
}
