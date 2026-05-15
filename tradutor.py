"""
Tradutor OzMafia - CSV para Português Brasileiro
Usa a API do Claude (Haiku) com retomada de progresso e contagem de tokens.
"""

import os
import csv
import json
import time
import glob
from pathlib import Path
from dotenv import load_dotenv
import anthropic

# ── Configurações ──────────────────────────────────────────────────────────────
load_dotenv()

INPUT_DIR   = "texto original"      # pasta com os CSVs originais
OUTPUT_DIR  = "texto traduzido"     # pasta onde os CSVs traduzidos serão salvos
PROGRESS_FILE = "progresso.json"    # arquivo que salva o progresso
LOG_FILE      = "tokens.log"        # log de tokens consumidos

CHUNK_SIZE  = 30   # linhas por chamada à API (ajuste conforme necessário)
MODEL       = "claude-haiku-4-5-20251001"
MAX_TOKENS  = 2048

SYSTEM_PROMPT = """Você é um tradutor especializado em visual novels japonesas, traduzindo para português brasileiro.

Regras obrigatórias:
- Traduza APENAS o conteúdo dentro das aspas, nunca as aspas em si
- Preserve nomes de personagens: Fuka, Axel, Caramia, Kyrie, Caesar, Scarlett, Alfani
- Preserve caracteres especiais como ｜ (pipe de largura total) exatamente como estão
- Preserve reticências ．．． como ．．．
- Preserve linhas que são só pontuação (como "．．．") sem alteração
- Mantenha o tom emocional: romance leve, linguagem natural e cotidiana
- Retorne APENAS as linhas traduzidas, no mesmo formato CSV com as mesmas aspas
- A quantidade de linhas retornadas DEVE ser exatamente igual à quantidade recebida
- NÃO adicione comentários, explicações ou texto extra"""

# ── Estado de tokens ───────────────────────────────────────────────────────────
token_stats = {"input": 0, "output": 0, "requests": 0}

def load_progress() -> dict:
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_progress(progress: dict):
    with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
        json.dump(progress, f, ensure_ascii=False, indent=2)

def load_token_stats() -> dict:
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except Exception:
                pass
    return {"input": 0, "output": 0, "requests": 0}

def save_token_stats(stats: dict):
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    custo_input  = (stats["input"]  / 1_000_000) * 1.00   # $1/MTok
    custo_output = (stats["output"] / 1_000_000) * 5.00   # $5/MTok
    custo_total  = custo_input + custo_output
    print(f"  💰 Tokens | entrada: {stats['input']:,}  saída: {stats['output']:,}  "
          f"| requisições: {stats['requests']}  | custo estimado: US$ {custo_total:.4f}")

def read_csv_lines(filepath: str) -> list[str]:
    """Lê todas as linhas do CSV preservando o conteúdo exato."""
    lines = []
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if row:
                lines.append(row[0])   # cada linha tem uma coluna
            else:
                lines.append("")
    return lines

def write_csv_lines(filepath: str, lines: list[str]):
    """Escreve as linhas de volta no formato CSV com aspas."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_ALL)
        for line in lines:
            writer.writerow([line])

def format_chunk_for_api(lines: list[str]) -> str:
    """Formata o bloco de linhas para enviar à API."""
    numbered = []
    for i, line in enumerate(lines):
        numbered.append(f'{i+1}|"{line}"')
    return "\n".join(numbered)

def parse_api_response(response_text: str, expected_count: int) -> list[str] | None:
    """
    Extrai as linhas traduzidas da resposta da API.
    Retorna None se a contagem não bater.
    """
    result = []
    for raw_line in response_text.strip().splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        # Remove numeração "N|" se presente
        if "|" in raw_line and raw_line.split("|")[0].strip().isdigit():
            raw_line = raw_line.split("|", 1)[1].strip()
        # Remove aspas externas
        if raw_line.startswith('"') and raw_line.endswith('"'):
            raw_line = raw_line[1:-1]
        result.append(raw_line)

    if len(result) != expected_count:
        return None
    return result

def translate_chunk(client: anthropic.Anthropic, lines: list[str], stats: dict) -> list[str]:
    """Traduz um bloco de linhas com retentativas."""
    prompt = (
        f"Traduza as {len(lines)} linhas abaixo para português brasileiro.\n"
        f"Retorne exatamente {len(lines)} linhas no mesmo formato numerado.\n\n"
        + format_chunk_for_api(lines)
    )

    for attempt in range(1, 4):
        try:
            resp = client.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            stats["input"]    += resp.usage.input_tokens
            stats["output"]   += resp.usage.output_tokens
            stats["requests"] += 1

            translated = parse_api_response(resp.content[0].text, len(lines))
            if translated is not None:
                return translated

            print(f"    ⚠️  Contagem errada na tentativa {attempt}, repetindo...")
            time.sleep(2)

        except anthropic.RateLimitError:
            wait = 30 * attempt
            print(f"    ⏳ Rate limit. Aguardando {wait}s...")
            time.sleep(wait)
        except Exception as e:
            print(f"    ❌ Erro na tentativa {attempt}: {e}")
            time.sleep(5)

    # Fallback: retorna original se todas as tentativas falharem
    print("    ⚠️  Usando original após 3 tentativas falhas.")
    return lines

def translate_file(
    client: anthropic.Anthropic,
    input_path: str,
    output_path: str,
    progress: dict,
    stats: dict,
    file_key: str,
):
    """Traduz um arquivo CSV inteiro, retomando do ponto salvo."""
    original_lines = read_csv_lines(input_path)
    total = len(original_lines)

    # Carrega tradução parcial se existir
    translated_lines: list[str | None] = progress.get(file_key, {}).get("lines", [None] * total)
    if len(translated_lines) != total:
        translated_lines = [None] * total

    start_chunk = progress.get(file_key, {}).get("next_chunk", 0)
    chunks = range(start_chunk * CHUNK_SIZE, total, CHUNK_SIZE)
    total_chunks = (total + CHUNK_SIZE - 1) // CHUNK_SIZE

    if start_chunk >= total_chunks:
        print(f"  ✅ Já completo: {os.path.basename(input_path)}")
        return

    print(f"  📄 {os.path.basename(input_path)} | {total} linhas | "
          f"retomando do chunk {start_chunk + 1}/{total_chunks}")

    for chunk_start in range(start_chunk * CHUNK_SIZE, total, CHUNK_SIZE):
        chunk_idx = chunk_start // CHUNK_SIZE
        chunk_end = min(chunk_start + CHUNK_SIZE, total)
        chunk     = original_lines[chunk_start:chunk_end]

        print(f"    chunk {chunk_idx + 1}/{total_chunks} "
              f"(linhas {chunk_start + 1}–{chunk_end})", end=" ", flush=True)

        result = translate_chunk(client, chunk, stats)
        translated_lines[chunk_start:chunk_end] = result

        # Salva progresso
        progress[file_key] = {
            "next_chunk": chunk_idx + 1,
            "lines": translated_lines,
        }
        save_progress(progress)
        save_token_stats(stats)
        print("✓")

        time.sleep(0.3)   # pausa mínima entre chamadas

    # Escreve arquivo final
    write_csv_lines(output_path, translated_lines)
    print(f"  💾 Salvo em: {output_path}")

    # Limpa as linhas da memória do progresso (mantém só o marcador)
    progress[file_key] = {"next_chunk": total_chunks, "lines": []}
    save_progress(progress)

# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        print("❌ ANTHROPIC_API_KEY não encontrada no .env")
        return

    client   = anthropic.Anthropic(api_key=api_key)
    progress = load_progress()
    stats    = load_token_stats()

    csv_files = sorted(glob.glob(os.path.join(INPUT_DIR, "*.csv")))
    if not csv_files:
        print(f"❌ Nenhum CSV encontrado em '{INPUT_DIR}'")
        return

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print(f"🎮 OzMafia Tradutor — {len(csv_files)} arquivo(s) encontrado(s)")
    print(f"   Modelo: {MODEL} | Chunk: {CHUNK_SIZE} linhas\n")

    for i, input_path in enumerate(csv_files, 1):
        filename   = os.path.basename(input_path)
        output_path = os.path.join(OUTPUT_DIR, filename)
        file_key   = filename

        print(f"[{i}/{len(csv_files)}] {filename}")
        translate_file(client, input_path, output_path, progress, stats, file_key)
        print()

    total_cost = (stats["input"] / 1_000_000) * 1.00 + (stats["output"] / 1_000_000) * 5.00
    print("=" * 55)
    print(f"✅ Tradução concluída!")
    print(f"   Tokens de entrada : {stats['input']:,}")
    print(f"   Tokens de saída   : {stats['output']:,}")
    print(f"   Requisições       : {stats['requests']}")
    print(f"   Custo estimado    : US$ {total_cost:.4f}")
    print(f"   Arquivos salvos em: {OUTPUT_DIR}/")

if __name__ == "__main__":
    main()