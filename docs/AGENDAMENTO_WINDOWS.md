# Agendamento automatico (Agendador de Tarefas do Windows)

Este documento so contem instrucoes. **Nenhuma tarefa foi criada automaticamente** —
o sistema nunca cria tarefas agendadas sem autorizacao explicita, mesmo em modo
executor. Siga os passos abaixo manualmente (ou peca para eu rodar os comandos
`schtasks` por voce, se quiser).

## O que cada opcao faz

- **iniciar_dashboard.bat**: sobe o servidor local (`python main.py dashboard --server`)
  e o deixa rodando, atualizando sozinho a cada 30 minutos enquanto a janela
  estiver aberta. Ideal para: ligar de manha e deixar rodando o dia todo.
- **Tarefas agendadas as 09:00 / 15:00 / 21:00**: uma alternativa/complemento —
  regeneram o dashboard uma vez em cada horario, mesmo que o servidor nao esteja
  rodando (usam `python main.py dashboard --nao-abrir`, sem servidor). Uteis se
  voce prefere nao deixar uma janela aberta o tempo todo.

Combine como preferir: o servidor (`iniciar_dashboard.bat`) ja atualiza sozinho a
cada 30 min enquanto estiver ligado — as tarefas agendadas fazem sentido
principalmente como um "empurrao" extra em horarios fixos, ou como unica forma de
atualizacao se voce nao quiser deixar o servidor ligado o dia todo.

## Criar as 3 tarefas (09:00, 15:00, 21:00) pelo Agendador de Tarefas (interface grafica)

1. Abra o **Agendador de Tarefas** (pesquise "Task Scheduler" no menu Iniciar).
2. **Acao -> Criar Tarefa...**
3. Aba **Geral**: nomeie como `JDN Dashboard 09h` (repita para 15h/21h com nomes
   diferentes). Marque "Executar estando o usuario conectado ou nao" se quiser
   que rode mesmo sem estar logado (vai pedir a senha do Windows).
4. Aba **Disparadores -> Novo...**: "Diariamente", horario `09:00:00` (depois
   `15:00:00` e `21:00:00` nas outras duas tarefas).
5. Aba **Acoes -> Nova...**:
   - Programa/script: `C:\Users\Vitor\OneDrive\Desktop\JDN_AI\.venv\Scripts\python.exe`
   - Argumentos: `main.py dashboard --nao-abrir`
   - Iniciar em: `C:\Users\Vitor\OneDrive\Desktop\JDN_AI`
6. Aba **Condicoes**: desmarque "Iniciar a tarefa somente se o computador estiver
   com energia CA" se for notebook e quiser que rode na bateria tambem.
7. OK para salvar. Repita para as outras duas.

## Ou via linha de comando (schtasks) — copie e rode manualmente, se preferir

Abra um `cmd` como administrador e rode um destes por vez (ajuste o caminho se o
projeto estiver em outro lugar):

```bat
schtasks /Create /TN "JDN Dashboard 09h" /TR "\"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\.venv\Scripts\python.exe\" \"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\main.py\" dashboard --nao-abrir" /SC DAILY /ST 09:00 /F

schtasks /Create /TN "JDN Dashboard 15h" /TR "\"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\.venv\Scripts\python.exe\" \"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\main.py\" dashboard --nao-abrir" /SC DAILY /ST 15:00 /F

schtasks /Create /TN "JDN Dashboard 21h" /TR "\"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\.venv\Scripts\python.exe\" \"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\main.py\" dashboard --nao-abrir" /SC DAILY /ST 21:00 /F
```

`/TR` e o comando a executar, `/SC DAILY /ST HH:MM` e o disparo diario naquele
horario, `/F` sobrescreve se ja existir uma tarefa com o mesmo nome.

### Atualizacao a cada 30 minutos via tarefa agendada (alternativa ao --server)

Se preferir NAO deixar o servidor rodando e so confiar em tarefas agendadas:

```bat
schtasks /Create /TN "JDN Dashboard a cada 30min" /TR "\"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\.venv\Scripts\python.exe\" \"C:\Users\Vitor\OneDrive\Desktop\JDN_AI\main.py\" dashboard --nao-abrir" /SC MINUTE /MO 30 /F
```

## Remover uma tarefa

```bat
schtasks /Delete /TN "JDN Dashboard 09h" /F
```

## Verificar as tarefas criadas

```bat
schtasks /Query /TN "JDN Dashboard 09h"
```

## Observacoes

- Essas tarefas SO regeneram `reports/dashboard.html` (modo arquivo, sem abrir
  navegador — `--nao-abrir`). Elas nao substituem o servidor: se voce quer o
  botao "ATUALIZAR AGORA" e os endpoints `/api/*`, precisa do servidor rodando
  (`iniciar_dashboard.bat`).
- Todas as chamadas continuam somente leitura — nada disso alarma, altera ou
  pausa campanhas na Meta.
- Se o `.env` (token/ad account) nao estiver configurado quando a tarefa rodar,
  o dashboard e gerado mesmo assim, so que com "Meta Offline" e os dados
  manuais/estimados disponiveis — nao trava nem falha silenciosamente.
