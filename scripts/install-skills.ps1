# Link every skill in this repo into %USERPROFILE%\.claude\skills (directory junctions, no admin needed)
# and install the leadhunter command. Run from anywhere: powershell -File scripts\install-skills.ps1
$repo = Split-Path -Parent $PSScriptRoot
$target = Join-Path $env:USERPROFILE ".claude\skills"
New-Item -ItemType Directory -Force $target | Out-Null
Get-ChildItem (Join-Path $repo "skills") -Directory | ForEach-Object {
    $link = Join-Path $target $_.Name
    if (Test-Path $link) {
        Write-Host "skip  $($_.Name) (already exists)"
    } else {
        cmd /c mklink /J "$link" "$($_.FullName)" | Out-Null
        Write-Host "link  $($_.Name)"
    }
}
python -m pip install -e "$repo"
Write-Host "Done. Optional: pip install playwright openpyxl; python -m playwright install chromium"
