# Documentación técnica de Readora

El [README principal](../README.md) describe el proyecto y cómo ponerlo en marcha. Aquí se explica cómo está hecho.

- [Arquitectura](arquitectura.md): capas, flujo de una pregunta al chat, sesiones y caché.
- [Decisiones técnicas](decisiones.md): decisiones principales, con sus alternativas y consecuencias.
- [Tools del agente](tools.md): qué hace cada tool, cuándo la usa el agente y cómo añadir una nueva.
- [Agente](agente.md): opciones del modelo, endpoint `POST /chat` y reglas de las instrucciones.
- [Interfaz de chat](frontend.md): la página de NiceGUI en `/chat-ui/`, cómo habla con el agente, tema y limitaciones.
- [Pruebas](pruebas.md): organización de las pruebas, cómo se simulan las APIs y Foundry, y cobertura.
- [Despliegue en Azure](despliegue.md): Terraform en `infra/` y `scripts/deploy.ps1`, paso a paso.
- [Evaluación del agente](../eval/README.md): dataset, métricas de DeepEval y cómo ejecutar la evaluación.
