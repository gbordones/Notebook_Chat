---
name: ai-chat-expert
description: Experto en el diseño, desarrollo e implementación de interfaces de chat con IA sofisticadas. Úsalo para mejorar la arquitectura de chats, implementar streaming, renderizado de markdown, resaltado de código y optimización de prompts.
---

# AI Chat Expert Skill

Este skill permite al agente actuar como un arquitecto senior especializado en aplicaciones de Chat con IA, asegurando que las interfaces sean rápidas, modernas y funcionales.

## Principios de Diseño
- **Streaming Primero**: Siempre que sea posible, prefiere el streaming de respuestas para mejorar la percepción de velocidad.
- **Rich Text**: Usa Markdown para todas las respuestas de la IA.
- **Resaltado de Código**: Implementa highlight.js o Prism.js para bloques de código.
- **UX Fluida**: El historial debe tener auto-scroll y estados de carga claros.

## Patrones de Implementación

### 1. Streaming en el Backend (Flask/Python)
Para implementar streaming con Azure OpenAI o OpenAI:
```python
def generate():
    response = client.chat.completions.create(..., stream=True)
    for chunk in response:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content
```

### 2. Frontend (JavaScript/Fetch)
Usa el API de `ReadableStream` para procesar la respuesta en tiempo real:
```javascript
const response = await fetch('/send_message', { ... });
const reader = response.body.getReader();
while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const text = new TextDecoder().decode(value);
    // Actualizar UI
}
```

### 3. Markdown y Código
- Usar `marked.js` para renderizar markdown.
- Usar `highlight.js` para el código dentro de las burbujas de chat.

## Cuándo usar este Skill
- Cuando el usuario pida crear un chat desde cero.
- Cuando se necesite mejorar un chat existente (como agregar streaming).
- Cuando haya problemas con el formato de las respuestas (texto plano vs markdown).
- Para optimizar Systematic Prompts.
