# Tradutor OzMafia — CSV → Português BR

## Estrutura esperada

```
tradutor_ozmafia/
├── tradutor.py
├── requirements.txt
├── .env                  ← crie a partir do .env.exemplo
├── texto original/       ← coloque os CSVs aqui
│   ├── yst00005.csv
│   ├── yst00010.csv
│   └── ...
└── texto traduzido/      ← gerado automaticamente
```

## Instalação

```bash
pip install -r requirements.txt
```

## Configuração

1. Copie `.env.exemplo` para `.env`
2. Substitua a chave pelo seu valor real do console.anthropic.com

## Uso

```bash
python tradutor.py
```

## Retomada de progresso

- O arquivo `progresso.json` salva o estado após cada chunk
- Se o script for interrompido, basta rodar novamente — ele continua de onde parou
- O arquivo `tokens.log` acumula o consumo entre sessões

## Estimativa de custo (69.130 linhas)

| Cenário              | Tokens aprox.  | Custo estimado |
|----------------------|---------------|----------------|
| Só entrada (input)   | ~1,5M tokens  | US$ 1,50       |
| Só saída (output)    | ~1,5M tokens  | US$ 7,50       |
| **Total estimado**   |               | **~US$ 9,00**  |

> Com $5 você traduz aproximadamente metade do projeto (~35.000 linhas).
> O `progresso.json` garante que nada é perdido ao pausar.

## Ajustes no script

| Variável      | Default | Descrição                          |
|---------------|---------|------------------------------------|
| `CHUNK_SIZE`  | 30      | Linhas por chamada à API           |
| `INPUT_DIR`   | `texto original` | Pasta dos CSVs originais  |
| `OUTPUT_DIR`  | `texto traduzido` | Pasta de saída           |