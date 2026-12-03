# Installation complète en une commande, sur une machine vierge (Docker Desktop démarré) :
#   .\scripts\installer.ps1 -LlmApiKey gsk_xxx
# Enchaîne les étapes d'INSTALL.md : .env (mots de passe aléatoires), téléchargement des données,
# base, rôles et schémas, authentification par mot de passe, chargement, vue matérialisée, application.
# Idempotent : relancé, il saute ce qui est déjà fait (fichiers présents, données déjà chargées).
# Sous macOS / Linux : pwsh ./scripts/installer.ps1 -LlmApiKey gsk_xxx
param(
    [string]$LlmApiKey = $env:LLM_API_KEY,   # clé gratuite sur https://console.groq.com
    [switch]$SansDonnees                      # démarrer sans télécharger ni charger DVF/INSEE
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'      # accélère Invoke-WebRequest sous PowerShell 5.1
$Racine = Split-Path -Parent $PSScriptRoot
Set-Location $Racine
$debut = Get-Date

function Write-Etape([string]$Texte) { Write-Host "`n== $Texte" -ForegroundColor Cyan }

# ---- 0. Prérequis ----
Write-Etape 'Prerequis'
docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) { throw 'Docker ne repond pas : demarrez Docker Desktop puis relancez.' }
Write-Host 'Docker OK'

# ---- 1. Configuration (.env) ----
Write-Etape 'Configuration (.env)'
if (-not (Test-Path '.env')) {
    function New-MotDePasse { -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ }) }
    $contenu = [IO.File]::ReadAllText((Join-Path $Racine '.env.example'), [Text.Encoding]::UTF8)
    foreach ($cle in 'POSTGRES_PASSWORD', 'IMMO_ADMIN_PASSWORD', 'ANALYST_RO_PASSWORD', 'APP_AGENT_PASSWORD') {
        $contenu = $contenu -replace "(?m)^$cle=a_remplacer", "$cle=$(New-MotDePasse)"
    }
    if ($LlmApiKey) { $contenu = $contenu -replace '(?m)^LLM_API_KEY=a_remplacer', "LLM_API_KEY=$LlmApiKey" }
    [IO.File]::WriteAllText((Join-Path $Racine '.env'), $contenu, (New-Object Text.UTF8Encoding($false)))
    Write-Host '.env cree avec des mots de passe aleatoires (jamais versionne).'
} else {
    Write-Host '.env existant conserve.'
}
if ((Get-Content '.env' -Raw) -match '(?m)^LLM_API_KEY=(a_remplacer)?\s*$') {
    Write-Warning "LLM_API_KEY absente de .env : l'application demarre, mais l'agent ne pourra pas repondre. Relancez avec -LlmApiKey."
}

. (Join-Path $PSScriptRoot '_common.ps1')

# ---- 2. Données brutes ----
if (-not $SansDonnees) {
    Write-Etape 'Donnees brutes (data/raw)'
    New-Item -ItemType Directory -Force 'data/raw' | Out-Null
    if (-not (Test-Path 'data/raw/dvf_2025.csv')) {
        $api = Invoke-RestMethod 'https://www.data.gouv.fr/api/1/datasets/5cc1b94a634f4165e96436c1/'
        $dvf = $api.resources | Where-Object { $_.title -eq 'DVF 2025' -and $_.format -eq 'csv.gz' } | Select-Object -First 1
        if (-not $dvf) { throw 'Ressource DVF 2025 introuvable sur data.gouv.fr (cf. INSTALL.md, section 5.1).' }
        Write-Host "Telechargement DVF 2025 (environ 116 Mo) : $($dvf.url)"
        Invoke-WebRequest -Uri $dvf.url -OutFile 'data/raw/dvf_2025.csv.gz' -UseBasicParsing
        $in = [IO.File]::OpenRead((Resolve-Path 'data/raw/dvf_2025.csv.gz').Path)
        $unz = New-Object IO.Compression.GZipStream($in, [IO.Compression.CompressionMode]::Decompress)
        $out = [IO.File]::Create((Join-Path (Resolve-Path 'data/raw').Path 'dvf_2025.csv'))
        $unz.CopyTo($out); $out.Close(); $unz.Close(); $in.Close()
    }
    if (-not (Test-Path 'data/raw/v_commune_2026.csv')) {
        Write-Host 'Telechargement COG 2026'
        Invoke-WebRequest -Uri 'https://www.insee.fr/fr/statistiques/fichier/8740222/v_commune_2026.csv' -OutFile 'data/raw/v_commune_2026.csv' -UseBasicParsing
    }
    if (-not (Test-Path 'data/raw/populations_reference_2023/donnees_communes.csv')) {
        Write-Host 'Telechargement populations de reference 2023'
        Invoke-WebRequest -Uri 'https://www.insee.fr/fr/statistiques/fichier/8680726/ensemble.zip' -OutFile 'data/raw/populations_reference_2023_ensemble.zip' -UseBasicParsing
        Expand-Archive -Force -Path 'data/raw/populations_reference_2023_ensemble.zip' -DestinationPath 'data/raw/populations_reference_2023'
    }
    Get-Item data/raw/dvf_2025.csv, data/raw/v_commune_2026.csv, data/raw/populations_reference_2023/donnees_communes.csv |
        Select-Object Name, Length | Format-Table -AutoSize | Out-Host
}

# ---- 3. Base : rôles, schémas, tables, vues ----
Write-Etape 'Base de donnees'
& (Join-Path $PSScriptRoot 'init-db.ps1')
# Mot de passe exigé aussi pour les connexions locales (INSTALL.md, section 6.3) ; sans effet si déjà fait
docker compose exec -T -u postgres db sed -i -E '/^[[:space:]]*#/! s/[[:space:]]+trust[[:space:]]*$/ scram-sha-256/' /var/lib/postgresql/data/pg_hba.conf
$env:PGPASSWORD = Get-RolePassword $DotEnv['POSTGRES_USER']
docker compose exec -T -e PGPASSWORD db psql -X -q -U $DotEnv['POSTGRES_USER'] -d $DotEnv['POSTGRES_DB'] -c 'SELECT pg_reload_conf();' | Out-Null

# ---- 4. Chargement (une seule fois : le chargement refuse les doublons) ----
if (-not $SansDonnees) {
    Write-Etape 'Chargement des donnees'
    $env:PGPASSWORD = Get-RolePassword 'immo_admin'
    $lignes = docker compose exec -T -e PGPASSWORD db psql -X -tA -U immo_admin -d $DotEnv['POSTGRES_DB'] -c 'SELECT count(*) FROM immo.dvf_mutations'
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    if ([int64]($lignes | Select-Object -Last 1) -gt 0) {
        Write-Host "Donnees deja chargees ($($lignes | Select-Object -Last 1) lignes DVF) : etape sautee."
    } else {
        & (Join-Path $PSScriptRoot 'load.ps1')
    }
    & (Join-Path $PSScriptRoot 'create-mat-view.ps1')
}
Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue

# ---- 5. Application ----
Write-Etape 'Application (image Docker : interface React + API FastAPI + modeles ML)'
docker compose up -d --build backend
if ($LASTEXITCODE -ne 0) { throw 'docker compose up backend a echoue.' }
$port = if ($DotEnv['APP_PORT']) { $DotEnv['APP_PORT'] } else { '8000' }
for ($i = 0; $i -lt 60; $i++) {
    try {
        $sante = Invoke-RestMethod "http://127.0.0.1:$port/health/db" -TimeoutSec 3
        if ($sante.status -eq 'connected') { break }
    } catch { Start-Sleep -Seconds 2 }
}
if (-not $sante -or $sante.status -ne 'connected') { throw "L'application ne repond pas : docker compose logs backend" }

Write-Host ("`nInstallation terminee en {0:N0} s." -f ((Get-Date) - $debut).TotalSeconds) -ForegroundColor Green
Write-Host "Application : http://127.0.0.1:$port   (creez un compte, puis posez une question)" -ForegroundColor Green
