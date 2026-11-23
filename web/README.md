# Interface web do Revisio Studio

React + Vite + TypeScript + Tailwind, com TanStack Query e tipos gerados do OpenAPI da API (`src/api/schema.d.ts`).

```bash
npm install
npm run build     # gera dist/, que o `uv run studio web` (ou `studio up --web`) serve em http://localhost:8000
npm run dev       # desenvolvimento em http://localhost:5173 (precisa da API rodando na 8000)
npm run gen:api   # regenera os tipos depois de mudar a API
```

- `src/api/`: cliente (openapi-fetch), tipos e hooks de consulta e ação.
- `src/hooks/useEvents.ts`: uma conexão SSE para o app inteiro; atualiza as telas e mostra os avisos.
- `src/pages/`: Painel, Histórias, Séries, Série e Capítulo (`story/` tem uma aba por arquivo).
- `src/components/ui/`: componentes base no estilo shadcn/ui.
