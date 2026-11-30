# Deployment on Azure with Terraform

`infra/` creates everything Readora needs in Azure and `scripts/deploy.ps1` uploads the code. It works in any subscription: the names carry a random suffix and no key is stored in the repository.

## What it creates

| Resource | Detail |
|---|---|
| Resource group | `rg-readora-<suffix>` |
| Azure AI Foundry account | `AIServices` type, with the `gpt-4.1-mini` deployment (Global Standard) |
| App Service plan | Linux, **F1** tier (free) |
| Web app | Python 3.12, starts with gunicorn and has WebSockets enabled (`/chat-ui/` needs them) |

Terraform fills in the web app's app settings: `FOUNDRY_ENDPOINT`, `FOUNDRY_KEY` (read from the account), `FOUNDRY_CHAT_DEPLOYMENT`, `STORAGE_SECRET` (randomly generated), `GOOGLE_BOOKS_API_KEY` and `HARDCOVER_TOKEN`. Each person provides the last two.

## Requirements

- An Azure subscription with `gpt-4.1-mini` Global Standard quota in the chosen region.
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) and [Terraform](https://developer.hashicorp.com/terraform/install) (>= 1.5), for example with `winget install Hashicorp.Terraform`.
- Git, with the project cloned and the code committed.
- A Google Books key and a Hardcover token.

## Steps (PowerShell, from the project root)

```powershell
az login
az account show --query id -o tsv      # your subscription_id

cd infra
Copy-Item terraform.tfvars.example terraform.tfvars
# fill in subscription_id, google_books_api_key and hardcover_token
terraform init
terraform apply
cd ..

.\scripts\deploy.ps1
```

`deploy.ps1` packages the latest commit with `git archive` and uploads it with `az webapp deploy`. Azure installs `requirements.txt` during deployment (`SCM_DO_BUILD_DURING_DEPLOYMENT=true`), so the first load on F1 takes a few minutes. When it finishes it prints the `/chat-ui/` URL; the `/docs` one comes from `terraform output docs_url`.

## Variables

| Variable | Required | Default |
|---|---|---|
| `subscription_id` | yes | |
| `google_books_api_key` | yes | |
| `hardcover_token` | yes | |
| `prefix` | no | `readora` |
| `location` | no | `swedencentral` |
| `chat_model_name`, `chat_model_version` | no | `gpt-4.1-mini`, `2025-04-14` |
| `chat_capacity` | no | `50` (thousands of tokens per minute) |

If `terraform apply` fails because of the model quota, lower `chat_capacity` or change `location`.

## Keys and state

- `infra/terraform.tfvars` and the state (`terraform.tfstate`) are in `.gitignore`. **Do not commit them**: the state contains the keys in plain text.
- The state is local, so whoever runs Terraform is the one who can delete the resources with `terraform destroy`.
- If the state is lost, Terraform no longer knows what it created. The resource group has to be deleted by hand.

## Limitations

- Only what is in the latest commit is deployed; `deploy.ps1` warns if there are uncommitted changes.
- It does not include the deployment of the `eval/` judge model (only used locally) or the pieces of the recommendations extension.
- Sessions and cache are in memory and are lost when the web app restarts (see [architecture](arquitectura.md)).
