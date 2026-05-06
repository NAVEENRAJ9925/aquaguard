$Python = "C:\Users\navee\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if (-not $env:DATABASE_URL) {
    $env:DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/aquaguard"
}
$Existing = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($Existing) {
    $Existing | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
        Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 1
}
& $Python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
