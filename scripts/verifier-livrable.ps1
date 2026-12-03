# Vérifie le livrable comme sur une machine vierge : clone propre du dépôt (hors du dossier de travail),
# présence des livrables, aucun secret versionné, construction de l'image depuis ce clone, modèles chargés.
# Rapport final : CONFORME ou NON CONFORME (code de sortie 0 ou 1).
#   .\scripts\verifier-livrable.ps1                  # branche courante, dépôt local
#   .\scripts\verifier-livrable.ps1 -Ref v1.0.0      # un tag précis
#   .\scripts\verifier-livrable.ps1 -SansDocker      # contrôles rapides seulement
param(
    [string]$Ref = '',
    [string]$Source = (Split-Path -Parent $PSScriptRoot),
    [switch]$SansDocker
)

$ErrorActionPreference = 'Stop'
$resultats = New-Object System.Collections.Generic.List[object]
function Test-Point([string]$Nom, [scriptblock]$Controle) {
    try { $ok = [bool](& $Controle) } catch { $ok = $false; $Nom += " ($($_.Exception.Message))" }
    $resultats.Add([pscustomobject]@{ Controle = $Nom; Resultat = $(if ($ok) { 'OK' } else { 'ECHEC' }) })
}

$clone = Join-Path ([IO.Path]::GetTempPath()) ("dataagent-livrable-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
Write-Host "Clone propre dans $clone" -ForegroundColor Cyan
git clone --quiet $Source $clone
if ($LASTEXITCODE -ne 0) { throw 'git clone a echoue.' }
Push-Location $clone
try {
    if ($Ref) { git checkout --quiet $Ref; if ($LASTEXITCODE -ne 0) { throw "Reference inconnue : $Ref" } }
    Write-Host ("Version verifiee : " + (git log -1 --format='%h %s')) -ForegroundColor Cyan

    # ---- Livrables attendus dans le dépôt (grille : tout dans le dépôt 48 h avant) ----
    $livrables = 'README.md', 'INSTALL.md', 'CHANGELOG.md', 'docker-compose.yml', 'backend/Dockerfile',
                 'backend/requirements.txt', 'ml/requirements.txt', '.env.example', 'params.yaml', 'dvc.yaml',
                 'dvc.lock', 'MLproject', '.github/workflows/ci.yml', 'docs/compte-rendu.md',
                 'docs/fiches-suivi.md', 'evaluation/RESULTATS.md', 'ml/models/prix_regression.joblib',
                 'ml/models/niveau_classification.joblib', 'ml/models/metrics.json', 'scripts/installer.ps1'
    foreach ($f in $livrables) { Test-Point "Fichier present : $f" { Test-Path $f } }

    # ---- Aucun secret versionné ----
    Test-Point '.env absent du depot' { -not (git ls-files '.env' '**/.env') }
    Test-Point 'Aucune cle API Groq dans les fichiers suivis' {
        -not (git grep -I -E 'gsk_[A-Za-z0-9]{20,}' -- . ':!*.md' 2>$null)
    }
    Test-Point 'Registre MLflow et donnees brutes non versionnes' {
        -not (git ls-files 'mlflow.db' 'mlartifacts' 'data/raw/*.csv' 'data/ml/*.parquet')
    }

    # ---- Dépendances figées ----
    Test-Point 'Dependances Python figees (==)' {
        $lignes = Get-Content backend/requirements.txt, ml/requirements.txt |
            Where-Object { $_ -match '^[A-Za-z]' }
        -not ($lignes | Where-Object { $_ -notmatch '==' })
    }
    Test-Point 'Meme version de scikit-learn pour l''entrainement et l''application' {
        $a = Select-String -Path backend/requirements.txt -Pattern '^scikit-learn==(.+)$'
        $b = Select-String -Path ml/requirements.txt -Pattern '^scikit-learn==(.+)$'
        $a.Matches[0].Groups[1].Value -eq $b.Matches[0].Groups[1].Value
    }
    Test-Point 'Metriques du modele servi au-dessus des seuils de promotion' {
        $m = Get-Content ml/models/metrics.json -Raw -Encoding UTF8 | ConvertFrom-Json
        $reg = $m.regression.resultats.($m.regression.retenu).centre_commune
        $cla = $m.classification.resultats.($m.classification.retenu).centre_commune
        ($reg.R2 -ge 0.70) -and ($reg.erreur_mediane_pct -le 20) -and ($cla.F1_macro -ge 0.70)
    }

    # ---- Construction depuis le clone (aucun fichier local du poste de l'équipe) ----
    if (-not $SansDocker) {
        Test-Point 'Image Docker construite depuis le clone' {
            docker build -q -f backend/Dockerfile -t dataagent:livrable . | Out-Null
            $LASTEXITCODE -eq 0
        }
        Test-Point 'L''image charge les modeles d''estimation' {
            $sortie = docker run --rm -e ANALYST_RO_PASSWORD=x -e APP_AGENT_PASSWORD=x --entrypoint python `
                dataagent:livrable -c "from app.agent.estimation import _charger; _charger(); print('ok')"
            ($LASTEXITCODE -eq 0) -and ($sortie -contains 'ok')
        }
        Test-Point 'docker compose config valide' {
            Copy-Item .env.example .env
            docker compose config --quiet
            $code = $LASTEXITCODE
            Remove-Item .env
            $code -eq 0
        }
    }
}
finally {
    Pop-Location
    Remove-Item -Recurse -Force $clone -ErrorAction SilentlyContinue
}

$resultats | Format-Table -AutoSize | Out-Host
$echecs = @($resultats | Where-Object Resultat -eq 'ECHEC').Count
if ($echecs -eq 0) {
    Write-Host "CONFORME : $($resultats.Count) controles reussis." -ForegroundColor Green
    exit 0
}
Write-Host "NON CONFORME : $echecs controle(s) en echec sur $($resultats.Count)." -ForegroundColor Red
exit 1
