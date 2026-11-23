# Sube el código a la web app que creó Terraform (infra/).
# Empaqueta lo que está en el último commit (git archive), así que .env y los ficheros ignorados no viajan.
# Desde la raíz del proyecto: .\scripts\deploy.ps1

$infra = Join-Path $PSScriptRoot "..\infra"
$zip = Join-Path $env:TEMP "readora-deploy.zip"

$app = terraform "-chdir=$infra" output -raw web_app_name
if ($LASTEXITCODE -ne 0) { throw "No encuentro la web app. Ejecuta antes 'terraform apply' en infra/." }
$rg = terraform "-chdir=$infra" output -raw resource_group_name

git status --porcelain --untracked-files=no | ForEach-Object { Write-Warning "Sin commitear (no se despliega): $_" }

git archive --format=zip --output=$zip HEAD
if ($LASTEXITCODE -ne 0) { throw "git archive falló" }

Write-Host "Desplegando en $app (grupo $rg)..."
az webapp deploy --resource-group $rg --name $app --src-path $zip --type zip
if ($LASTEXITCODE -ne 0) { throw "az webapp deploy falló" }

Remove-Item $zip
Write-Host "Listo: $(terraform "-chdir=$infra" output -raw chat_ui_url)"
Write-Host "La primera carga en F1 tarda un rato porque Azure instala las dependencias."
