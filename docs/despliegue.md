# Despliegue en Azure con Terraform

`infra/` crea en Azure todo lo que necesita Readora y `scripts/deploy.ps1` sube el código. Funciona en cualquier suscripción: los nombres llevan un sufijo aleatorio y no hay ninguna clave en el repositorio.

## Qué crea

| Recurso | Detalle |
|---|---|
| Grupo de recursos | `rg-readora-<sufijo>` |
| Cuenta de Azure AI Foundry | tipo `AIServices`, con el despliegue `gpt-4.1-mini` (Global Standard) |
| Plan de App Service | Linux, nivel **F1** (gratuito) |
| Web app | Python 3.12, arranca con gunicorn y WebSockets activados (los necesita `/chat-ui/`) |

Los app settings de la web app los rellena Terraform: `FOUNDRY_ENDPOINT`, `FOUNDRY_KEY` (leída de la cuenta), `FOUNDRY_CHAT_DEPLOYMENT`, `STORAGE_SECRET` (generado al azar), `GOOGLE_BOOKS_API_KEY` y `HARDCOVER_TOKEN`. Estas dos últimas las pone cada persona.

## Requisitos

- Una suscripción de Azure con cuota de `gpt-4.1-mini` Global Standard en la región elegida.
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) y [Terraform](https://developer.hashicorp.com/terraform/install) (>= 1.5), por ejemplo con `winget install Hashicorp.Terraform`.
- Git, con el proyecto clonado y el código commiteado.
- Una clave de Google Books y un token de Hardcover.

## Pasos (PowerShell, desde la raíz del proyecto)

```powershell
az login
az account show --query id -o tsv      # tu subscription_id

cd infra
Copy-Item terraform.tfvars.example terraform.tfvars
# rellena subscription_id, google_books_api_key y hardcover_token
terraform init
terraform apply
cd ..

.\scripts\deploy.ps1
```

`deploy.ps1` empaqueta el último commit con `git archive` y lo sube con `az webapp deploy`. Azure instala `requirements.txt` durante el despliegue (`SCM_DO_BUILD_DURING_DEPLOYMENT=true`), así que la primera carga en F1 tarda unos minutos. Al terminar imprime la URL de `/chat-ui/`; la de `/docs` sale con `terraform output docs_url`.

## Variables

| Variable | Obligatoria | Por defecto |
|---|---|---|
| `subscription_id` | sí | |
| `google_books_api_key` | sí | |
| `hardcover_token` | sí | |
| `prefix` | no | `readora` |
| `location` | no | `swedencentral` |
| `chat_model_name`, `chat_model_version` | no | `gpt-4.1-mini`, `2025-04-14` |
| `chat_capacity` | no | `50` (miles de tokens por minuto) |

Si `terraform apply` falla por la cuota del modelo, baja `chat_capacity` o cambia `location`.

## Claves y estado

- `infra/terraform.tfvars` y el estado (`terraform.tfstate`) están en `.gitignore`. **No los subas**: el estado contiene las claves en claro.
- El estado es local, así que quien ejecuta el Terraform es quien puede borrar los recursos con `terraform destroy`.
- Si se pierde el estado, Terraform ya no sabe qué creó. Hay que borrar el grupo de recursos a mano.

## Limitaciones

- Solo se despliega lo que está en el último commit; `deploy.ps1` avisa si hay cambios sin commitear.
- No incluye el despliegue del modelo del juez de `eval/` (solo se usa en local) ni las piezas de la ampliación de recomendaciones.
- Las sesiones y la caché están en memoria y se pierden al reiniciar la web app (ver [arquitectura](arquitectura.md)).
