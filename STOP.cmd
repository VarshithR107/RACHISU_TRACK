@echo off
powershell -NoProfile -Command "foreach ($p in 4000,8000) { $c = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue; if ($c) { $c | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; \"stopped $p\" } else { \"nothing on $p\" } }"
