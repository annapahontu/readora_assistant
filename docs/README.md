# Readora technical documentation

The [main README](../README.md) describes the project and how to get it running. This documentation explains how it is built.

- [Architecture](arquitectura.md): layers, the flow of a chat question, sessions and cache.
- [Technical decisions](decisiones.md): the main decisions, with their alternatives and consequences.
- [Agent tools](tools.md): what each tool does, when the agent uses it and how to add a new one.
- [Agent](agente.md): model options, the `POST /chat` endpoint and the instruction rules.
- [Chat interface](frontend.md): the NiceGUI page at `/chat-ui/`, how it talks to the agent, theme and limitations.
- [Tests](pruebas.md): how the tests are organized, how the APIs and Foundry are simulated, and coverage.
- [Deployment on Azure](despliegue.md): Terraform in `infra/` and `scripts/deploy.ps1`, step by step.
- [Agent evaluation](../eval/README.md): dataset, DeepEval metrics and how to run the evaluation.
