$ErrorActionPreference = 'Stop'
$project = 'cp-browser-' + [guid]::NewGuid().ToString('N').Substring(0, 12)
$compose = @('compose', '-p', $project, '-f', 'compose.yaml', '-f', 'compose.browser.yaml')
$previousPassword = $env:POSTGRES_PASSWORD
$previousMode = $env:CP_BROWSER_TEST
$previousProject = $env:CP_BROWSER_PROJECT
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
    docker @compose up -d --build --wait web worker
    if ($LASTEXITCODE -ne 0) { throw 'Disposable rehearsal stack failed to start.' }

    $env:CP_BROWSER_TEST = '1'
    $env:CP_BROWSER_PROJECT = $project
    Push-Location apps/web
    try {
        npm.cmd run e2e
        if ($LASTEXITCODE -ne 0) { throw 'Authenticated browser tests failed.' }
    } finally {
        Pop-Location
    }
} finally {
    try {
        docker @compose down --volumes --rmi local
        if ($LASTEXITCODE -ne 0) { throw "Cleanup failed for $project." }
    } finally {
        $env:POSTGRES_PASSWORD = $previousPassword
        $env:CP_BROWSER_TEST = $previousMode
        $env:CP_BROWSER_PROJECT = $previousProject
        Pop-Location
    }
}
